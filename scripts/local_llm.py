"""Start only a pinned, manually imported GGUF on loopback; no downloader."""

import argparse
import http.client
import json
import os
import secrets
import socket
import sys
import subprocess
import tempfile
import time
from pathlib import Path

from bian_kit import digest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
from bian_assets import GGUF, SMALL_GGUF, PC_GGUF, inference_tree, tree


# Pinned llama.cpp predates an enable_thinking switch. Render just the
# tool-free roles and Qwen3's documented empty reasoning prefix.
PC_TEMPLATE = (
    r"{% for m in messages %}{{ '<|im_start|>' + m.role + '\n' + m.content + '<|im_end|>\n' }}{% endfor %}"
    r"{% if add_generation_prompt %}{{ '<|im_start|>assistant\n<think>\n\n</think>\n\n' }}{% endif %}"
)


def check_assets(binary,model,*,small=False,pc4=False):
    if pc4 and small:
        raise ValueError("conflicting model sizes")
    expected = PC_GGUF if pc4 else SMALL_GGUF if small else GGUF
    if (
        not binary.is_absolute()
        or not binary.is_file()
        or not os.access(binary, os.X_OK)
        or binary.is_symlink()
        or model.is_symlink()
        or not model.is_file()
        or digest(model) != expected
    ):
        raise ValueError("missing local inference assets or incorrect GGUF hash")


def command(binary, model, *, small=False, key_file=None, alias="bian-local", port=8080, context=4096,
            companion=False,pc4=False):
    if pc4 and not companion:
        raise ValueError("PC 4B must use its own non-thinking text profile")
    check_assets(binary,model,small=small,pc4=pc4)
    auth = []
    if key_file is not None:
        if (not key_file.is_absolute() or key_file.is_symlink() or not key_file.is_file()
                or not 32 <= key_file.stat().st_size <= 258):
            raise ValueError("expected a protected local inference key file")
        key = key_file.read_bytes().removesuffix(b"\n").removesuffix(b"\r")
        if not 32 <= len(key) <= 256 or not all(33 <= b <= 126 for b in key):
            raise ValueError("invalid local inference key")
        auth = ["--api-key-file", str(key_file)]
    if companion and (key_file is None or context != 2048):
        raise ValueError("companion requires a private key file and 2048 context")
    chat = ["--jinja","--chat-template",PC_TEMPLATE,"--reasoning-format","none"] if pc4 else ["--chat-template","chatml"]
    return [
        str(binary),
        "-m",
        str(model.resolve()),
        "--alias",
        alias,
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "-c",
        str(context),
        "-ngl",
        "0",
        "--no-webui",
        "--log-disable",
        *(["--parallel","1","--threads","2",*chat] if companion else []),
        *auth,
    ]


def template(messages,pc4=False):
    """Expected Qwen framing on this pinned, tool-free endpoint."""
    return "".join("<|im_start|>"+m["role"]+"\n"+m["content"]+"<|im_end|>\n"
                   for m in messages)+"<|im_start|>assistant\n"+("<think>\n\n</think>\n\n" if pc4 else "")


def inspect_companion(request,pc4=False):
    """Exercise an authenticated disposable process, never a live gateway."""
    props = request("/props")
    slot = props["default_generation_settings"]
    params = slot["params"]
    if (props["total_slots"] != 1 or slot["n_ctx"] != 2048 or params["ignore_eos"]
            or params["stop"] or props["eos_token"] != "<|im_end|>"):
        raise ValueError("incompatible context, concurrency or stop configuration")
    messages = [
        dict(role="system",content="用中文简短回答。"),
        dict(role="user",content="我在听雨。"),
        dict(role="assistant",content="雨声轻轻的。"),
        dict(role="user",content="只回复一个汉字：雨。"),
    ]
    body = dict(model="bian-local",messages=messages,max_tokens=32,stream=False,temperature=0)
    prompt = request("/apply-template",body)["prompt"]
    if prompt != template(messages,pc4):
        raise ValueError("unexpected role boundaries or generation prefix")
    count = len(request("/tokenize",dict(content=prompt,parse_special=True,add_special=True))["tokens"])
    result = request("/v1/chat/completions",body)
    choice = result["choices"][0]
    message = choice["message"]
    usage = result["usage"]
    content = message.get("content")
    if (choice["finish_reason"] != "stop" or message["role"] != "assistant"
            or not isinstance(content,str) or not content.strip() or message.get("reasoning_content")
            or any(tag in content for tag in ("<think>","</think>","<|im_start|>","<|im_end|>","<|endoftext|>"))
            or message.get("tool_calls") or message.get("function_call")
            or usage["prompt_tokens"] != count or not 0 < usage["completion_tokens"] <= 32):
        raise ValueError("incompatible chat response or incomplete generation")
    return dict(context=slot["n_ctx"],slots=props["total_slots"],prompt_tokens=count,
                completion_tokens=usage["completion_tokens"],exact=content.strip()=="雨",
                temperature=params["temperature"],top_k=params["top_k"],top_p=params["top_p"],
                min_p=params.get("min_p"))


def probe(binary,model,*,small=False,pc4=False):
    """Launch and stop a fresh process. Use only a temporary credential."""
    with tempfile.TemporaryDirectory() as folder:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            port = sock.getsockname()[1]
        key = secrets.token_urlsafe(32)
        secret = Path(folder).resolve()/"key"
        secret.write_text(key)
        argv = command(binary,model,small=small,port=port,context=2048,key_file=secret,companion=True,pc4=pc4)
        env = {k:os.environ[k] for k in ("PATH","SYSTEMROOT","WINDIR") if k in os.environ}
        env.update(HOME=folder,TMPDIR=folder,TEMP=folder,TMP=folder)
        def request(path,body=None):
            conn = http.client.HTTPConnection("127.0.0.1",port,timeout=25)
            try:
                conn.request("GET" if body is None else "POST",path,
                             None if body is None else json.dumps(body).encode(),
                             {"Authorization":"Bearer "+key,"Content-Type":"application/json"})
                response = conn.getresponse()
                if response.status != 200:
                    raise OSError("local probe request failed")
                return json.loads(response.read(1024*1024))
            finally:
                conn.close()
        with subprocess.Popen(argv,cwd=folder,env=env,stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL) as process:
            try:
                deadline = time.monotonic()+60
                while process.poll() is None and time.monotonic()<deadline:
                    try:
                        request("/health")
                    except OSError:
                        time.sleep(.15)
                    else:
                        return inspect_companion(request,pc4)
                raise ValueError("process exited or never became ready")
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("model", type=Path)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--check", action="store_true", help="static checks only; never run the executable")
    action.add_argument("--probe", action="store_true", help="start a temporary companion and test the real template and inference")
    size = parser.add_mutually_exclusive_group()
    size.add_argument("--small", action="store_true", help="pin Qwen2.5 0.5B Q4_K_M")
    size.add_argument("--pc-4b", action="store_true", help="pin Qwen3 4B Q4_K_M in non-thinking mode")
    parser.add_argument("--companion", action="store_true", help="local text only, 2048 context, one slot, two threads")
    parser.add_argument("--key-file", type=Path, help="private local key file, never include in media")
    pin = parser.add_mutually_exclusive_group()
    pin.add_argument("--inference-digest", help="bind both files to the target inference stock")
    pin.add_argument("--voice-digest", help="bind both files to an approved offline voice directory")
    args = parser.parse_args()
    if args.pc_4b:
        args.companion=True
    if args.inference_digest:
        root = args.model.parent
        target = {"win32": "windows", "linux": "linux"}.get(sys.platform)
        expected = "llama-server.exe" if target == "windows" else "llama-server"
        if (not target or args.binary != root / expected or args.model.name != "model.gguf"
                or inference_tree(root, target, small=args.small,pc4=args.pc_4b) != args.inference_digest):
            parser.error("incorrect target or inference stock")
    if args.voice_digest:
        if args.small or args.pc_4b:
            parser.error("this model needs separate inference stock")
        root = args.model.parent
        if (args.binary != root / "bin/llama-server" or args.model.name != "model.gguf"
                or tree(root) != args.voice_digest):
            parser.error("incorrect voice stock")
    if args.check and args.key_file is None:
        check_assets(args.binary,args.model,small=args.small,pc4=args.pc_4b)
        raise SystemExit(0)
    if args.probe:
        if args.key_file:
            parser.error("the isolated probe generates its own key")
        try:
            print(json.dumps(probe(args.binary,args.model,small=args.small,pc4=args.pc_4b)))
        except (ValueError,KeyError,TypeError,IndexError,OSError,http.client.HTTPException) as exc:
            parser.error("companion probe failed: "+type(exc).__name__)
        raise SystemExit(0)
    argv = command(args.binary, args.model, small=args.small, pc4=args.pc_4b, key_file=args.key_file,
                   companion=args.companion, context=2048 if args.companion else 4096)
    if not args.check:
        raise SystemExit(subprocess.call(argv))
