import asyncio
import json
import time
import uuid
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from core.connection import ConnectionHandler
from contextvars import copy_context

from addressee_detector import on_connection
from bian_meter import Meter, current
from core.handle.abortHandle import handleAbortMessage
from core.handle.intentHandler import speak_txt
from core.handle.sendAudioHandle import SentenceType, send_stt_message
from core.utils import bian_voice
from core.utils.output_counter import check_device_output_limit
from core.utils.rover_fast_cmd import try_handle_rover_fast_command
from core.utils.util import audio_to_data

TAG = __name__


async def handleAudioMessage(conn: "ConnectionHandler", pcm_frame):
    # 当前片段是否有人说话
    have_voice = conn.vad.is_vad(conn, pcm_frame)
    # 如果设备刚刚被唤醒，短暂忽略VAD检测
    if getattr(conn, "just_woken_up", False) and not getattr(conn, "bian_moving", False):
        have_voice = False
        # 设置一个短暂延迟后恢复VAD检测
        if not hasattr(conn, "vad_resume_task") or conn.vad_resume_task.done():
            conn.vad_resume_task = asyncio.create_task(resume_vad_detection(conn))
        return
    # 服务端AEC功能需要实时触发打断
    if conn.client_aec and have_voice and not getattr(conn, "bian_echo", False):
        if conn.client_is_speaking and conn.client_listen_mode != "manual":
            await handleAbortMessage(conn)
    # 设备长时间空闲检测，用于say goodbye
    await no_voice_close_connect(conn, have_voice)
    # 接收音频
    await conn.asr.receive_audio(conn, pcm_frame, have_voice)


async def resume_vad_detection(conn: "ConnectionHandler"):
    # 等待2秒后恢复VAD检测
    await asyncio.sleep(2)
    conn.just_woken_up = False


async def startToChat(conn: "ConnectionHandler", text):
    speaker = None
    if not isinstance(text, str):
        return
    if text.lstrip().startswith("{"):
        try:
            obj = json.loads(text)
            speaker, text = obj.get("speaker"), obj.get("content", "")
        except (ValueError, AttributeError):
            return
    if not isinstance(text, str) or not text or len(text) > 2000:
        return
    conn.current_speaker = speaker
    config = getattr(conn, "config", {})
    turn = Meter(config.get("bian_journal"), config.get("bian_prices")).turn()
    turn.attempt("asr")  # the external provider does not report billable seconds here
    token = current.set(turn)
    outcome = "failed"
    try:
        choice = on_connection(conn, text, turn)
        if choice.address in ("NO", "STANDBY"):
            outcome = "ignored"
            if choice.address == "STANDBY":
                await conn.close()
            return
        if conn.client_is_speaking:
            await handleAbortMessage(conn)
        if choice.intent == "silence":
            outcome = "cancelled"
            return
        if choice.intent == "brake":
            await try_handle_rover_fast_command(conn, text, speak_txt)
            outcome = "replied"
            return
        if conn.need_bind:
            await check_bind_device(conn)
            outcome = "denied"
            return
        if conn.max_output_size > 0 and check_device_output_limit(
                conn.headers.get("device-id"), conn.max_output_size):
            await max_out_size(conn)
            outcome = "denied"
            return
        if choice.intent in ("move", "app") and choice.allowed:
            if await try_handle_rover_fast_command(conn, text, speak_txt):
                outcome = "replied"
                return
        await send_stt_message(conn, text)
        conn.client_abort = False
        conn.sentence_id = uuid.uuid4().hex
        turn.attempt("tts")  # actual synthesis is outside this mirror
        if choice.address == "ASK":
            speak_txt(conn, "你指的是哪一个？")
            outcome = "clarify"
            return
        if choice.intent != "chat":
            speak_txt(conn, "未执行，请在控制台确认。")
            outcome = "denied"
            return
        quick = bian_voice.quick_reply(text) if hasattr(bian_voice, "quick_reply") else None
        if quick:
            kind, answer = quick
            conn.dialogue.put(bian_voice.Message(role="user", content=text))
            speak_txt(conn, answer)
            outcome = "replied"
            state = await bian_voice.context(conn, text, speak_txt)
            if kind != "wake" and state.get("paired") and "epoch" in state and not conn.client_abort:
                await asyncio.to_thread(bian_voice.request, conn.device_id, "record",
                                        text=text, reply=answer, epoch=state["epoch"])
            return
        state = await bian_voice.context(conn, text, speak_txt)
        if state.get("reply"):
            speak_txt(conn, state["reply"])
            outcome = "replied"
            return
        ctx = copy_context()
        future = conn.executor.submit(ctx.run, bian_voice.shared_chat, conn, text, state)
        def finished(job):
            if job.cancelled() or conn.client_abort:
                turn.finish("cancelled")
            else:
                turn.finish("failed" if job.exception() else "replied")
        future.add_done_callback(finished)
        outcome = None
    except asyncio.CancelledError:
        outcome = "cancelled"
        raise
    finally:
        current.reset(token)
        if outcome:
            turn.finish(outcome)


async def no_voice_close_connect(conn: "ConnectionHandler", have_voice):
    if have_voice:
        conn.last_activity_time = time.time() * 1000
        return
    # 只有在已经初始化过时间戳的情况下才进行超时检查
    if conn.last_activity_time > 0.0:
        no_voice_time = time.time() * 1000 - conn.last_activity_time
        close_connection_no_voice_time = int(
            conn.config.get("close_connection_no_voice_time", 120)
        )
        if (
            not conn.close_after_chat
            and no_voice_time > 1000 * close_connection_no_voice_time
        ):
            conn.close_after_chat = True
            conn.client_abort = False
            end_prompt = conn.config.get("end_prompt", {})
            if end_prompt and end_prompt.get("enable", True) is False:
                conn.logger.bind(tag=TAG).info("结束对话，无需发送结束提示语")
                await conn.close()
                return
            prompt = end_prompt.get("prompt")
            if not prompt:
                prompt = "请你以```时间过得真快```未来头，用富有感情、依依不舍的话来结束这场对话吧。！"
            await startToChat(conn, prompt)


async def max_out_size(conn: "ConnectionHandler"):
    # 播放超出最大输出字数的提示
    conn.client_abort = False
    text = "不好意思，我现在有点事情要忙，明天这个时候我们再聊，约好了哦！明天不见不散，拜拜！"
    await send_stt_message(conn, text)
    file_path = "config/assets/max_output_size.wav"
    opus_packets = await audio_to_data(file_path)
    conn.tts.tts_audio_queue.put((SentenceType.LAST, opus_packets, text))
    conn.close_after_chat = True


async def check_bind_device(conn: "ConnectionHandler"):
    if conn.bind_code:
        # 确保bind_code是6位数字
        if len(conn.bind_code) != 6:
            conn.logger.bind(tag=TAG).error("无效的绑定码格式")
            text = "绑定码格式错误，请检查配置。"
            await send_stt_message(conn, text)
            return

        text = f"请登录控制面板，输入{conn.bind_code}，绑定设备。"
        await send_stt_message(conn, text)

        # 播放提示音
        music_path = "config/assets/bind_code.wav"
        opus_packets = await audio_to_data(music_path)
        conn.tts.tts_audio_queue.put((SentenceType.FIRST, opus_packets, text))

        # 逐个播放数字
        for i in range(6):  # 确保只播放6位数字
            try:
                digit = conn.bind_code[i]
                num_path = f"config/assets/bind_code/{digit}.wav"
                num_packets = await audio_to_data(num_path)
                conn.tts.tts_audio_queue.put((SentenceType.MIDDLE, num_packets, None))
            except Exception as e:
                conn.logger.bind(tag=TAG).error(f"播放数字音频失败: {type(e).__name__}")
                continue
        conn.tts.tts_audio_queue.put((SentenceType.LAST, [], None))
    else:
        # 播放未绑定提示
        conn.client_abort = False
        text = "没有找到该设备的版本信息，请正确配置 OTA地址，然后重新编译固件。"
        await send_stt_message(conn, text)
        music_path = "config/assets/bind_not_found.wav"
        opus_packets = await audio_to_data(music_path)
        conn.tts.tts_audio_queue.put((SentenceType.LAST, opus_packets, text))
