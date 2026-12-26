"use strict";
const el = id => document.getElementById(id);
const pcNames = {ready:"本机模型可选", restricted:"未授权", offline:"离线", disabled:"未启用", incompatible:"需要升级", unknown:"未核实",
    unpaired:"未配对", paired:"已配对", no_device:"桥在线"};
const modelLabel = " · 模型回答 · 只读对话，看不到屏幕，不能执行任务";
const labels = {gateway:"云端 · 本地规则", gateway_model:"云端"+modelLabel, windows_model:"电脑"+modelLabel,
    qwen:"硅基流动 · 日常快答"+modelLabel,qwen_partial:"日常快答 · 正文未完，未加入历史",
    gemini:"联网 Gemini"+modelLabel, gemini_partial:"联网 Gemini · 正文未完，未加入历史",
    local_task:"日常问答 · 本地模型，未外发",local_limit:"联网额度不足或无法核验 · 本地模型，未外发"};
let thread="", token = "", state = null, generation = 0, poll = 0, pending = false, sequence = 0, brakeSequence = 0;
const failures = {400:"请求格式有误。",401:"访问码无效、已过期或已撤销。请核对软件码或向维护者领取新码，重新连接。",
    403:"访问来源不匹配。",409:"连接已变化或请求重复，未重发。请刷新核对。",
    429:"上次请求尚未结束，未排队。",503:"当前无法核验请求，请稍后检查。"};
const deltaType="application/x-ndjson";
async function readAnswer(response,controller,provider){
    const reader=response.body.getReader(),decoder=new TextDecoder("utf-8",{fatal:true});
    let buffer="",size=0,result=null,characters=0;
    try{
        for(;;){
            const {value,done}=await reader.read();
            if(controller.signal.aborted)throw Error();
            size+=value?.byteLength||0;
            if(size>512000)throw Error();
            buffer+=decoder.decode(value,{stream:!done});
            let at;
            while((at=buffer.indexOf("\n"))>=0){
                const frame=JSON.parse(buffer.slice(0,at));
                buffer=buffer.slice(at+1);
                if(result)throw Error();
                if(frame.result){result=frame.result;continue;}
                if(frame.provider!==provider||typeof frame.delta!=="string"||
                   (characters+=frame.delta.length)>16384)throw Error();
                preview(controller,provider,frame.delta);
            }
            if(done)break;
        }
        if(buffer||!result)throw Error();
        return result;
    }finally{
        if(!result)reader.cancel().catch(()=>{});
        reader.releaseLock();
    }
}
async function send(data,controller=new AbortController()) {
    const chatLimit=state?.text_timeout;
    const deadline = setTimeout(()=>controller.abort(), data.op==="state"?3500:
        data.op==="chat"&&chatLimit>0&&chatLimit<=60?(Math.max(8,chatLimit)+6)*1000:
        ["silence","stop"].includes(data.op)?5000:70000);
    try {
        const provider=data.op==="chat"&&state?.remote&&(data.provider||(data.permit&&!state.transition_local?"qwen":null));
        const r = await fetch("api", {method:"POST",credentials:"omit",cache:"no-store",redirect:"error",
            headers:{"Content-Type":"application/json","Authorization":"Bearer "+token,
                ...(provider?{Accept:deltaType}:{})},
            body:JSON.stringify(data),signal:controller.signal});
        if (!r.ok) throw r.status;
        if(provider&&r.headers.get("Content-Type")?.split(";")[0]===deltaType)
            return await readAnswer(r,controller,provider);
        return await r.json();
    } finally { clearTimeout(deadline); }
}
function logout(note="") {
    discardAccess();
    ownerGrants={};
    finishWait();
    localDraft=appliedDraft="";
    resetPage();
    token=""; generation++; poll++; sequence++; pending=false; state=null;
    for (const name of ["text","words","token","recoverToken","recoverPassword","recoverRepeat"]) el(name).value="";
    el("recoverLocal").open=false;
    badge("recoverNote","");
    el("messages").replaceChildren();
    el("receipt").textContent="尚未发送操作";
    el("receipt").className="";
    el("brakeReceipt").hidden=true;
    el("brakeReceipt").textContent="";
    el("usePc").checked=false;
    el("routeState").textContent=el("model").textContent="";
    el("loginNote").textContent=note||"刷新或退出后需重新输入，聊天记录会清空。请勿输入设备密钥。";
    el("loginNote").className=note?"hint warn":"hint";
    el("links").hidden=el("float").hidden=el("panel").hidden=el("logout").hidden=true;
    el("login").hidden=false;
}
function badge(id,text,css="") {
    el(id).textContent=text;
    el(id).className=css;
}
let permit="", changing=false, offered=null, autoNotice="";
let offeredPair=null, topicEpoch=0, topicBusy=false, topicTimer, sharing=false;
const topic=el("topic");
function resetTopic(){
    topicEpoch++;topicBusy=false;sharing=false;offeredPair=null;
    clearTimeout(topicTimer);
    topic.close();
    el("topicItems").onchange=null;
    el("topicItems").replaceChildren();
    el("topicCode").value="";
    el("displayCode").textContent=el("pairPreview").textContent=el("topicHint").textContent="";
    el("topicTake").hidden=el("topicSend").hidden=el("topicReceive").hidden=true;
    el("topicClose").disabled=false;
}
function topicBody(op,fields={}){
    return {op,thread,view:state.view,id:crypto.randomUUID().replaceAll("-",""),...fields};
}
function withdraw(){
    if(sharing&&state&&token)send(topicBody("discard")).catch(()=>{});
    resetTopic();
}
function showPair(row){return "我 · "+row.user+"\n彼岸 · "+row.reply;}
function expirePreview(){
    clearTimeout(topicTimer);
    topicTimer=setTimeout(()=>{
        withdraw();
        voiceNote("接续已关闭，过期后须重新生成。");
    },90000);
}
async function exchange(op,fields={}){
    if(topicBusy||pending||permit||changing||!state?.continuation)return;
    const stamp=topicEpoch,session=thread;
    topicBusy=true;
    el("topicClose").disabled=true;
    if(["share","peek"].includes(op))sharing=true;
    const hint=text=>badge("topicHint",text);
    hint("正在核验…");
    try{
        const data=await send(topicBody(op,fields));
        if(stamp!==topicEpoch||session!==thread)return;
        if(op==="topics"){
            el("topicReceive").hidden=false;
            hint(data.items.length?"请选择一轮，核对完整内容后再生成。":"最近两轮暂无可选内容。仅支持简短中文普通问答。");
            const select=el("topicItems");
            select.add(new Option("请选择一轮问答",""));
            el("topicShare").disabled=true;
            for(const row of data.items){
                const option=document.createElement("option");
                option.textContent=row.user.slice(0,18);
                option.value=row.ref;
                el("topicItems").append(option);
            }
            if(data.items.length){
                el("topicItems").onchange=()=>{
                    const row=data.items.find(r=>r.ref===el("topicItems").value);
                    el("topicShare").disabled=!row;
                    el("pairPreview").textContent=row?showPair(row):"";
                };
                el("topicItems").onchange();
                el("topicSend").hidden=false;
            }
        }else if(op==="share"){
            el("topicReceive").hidden=el("topicSend").hidden=true;
            el("displayCode").textContent=data.code;
            hint("请在本人另一端输入接续码。90 秒内有效，保持此窗口打开。");
            expirePreview();
        }else if(op==="peek"){
            el("topicReceive").hidden=el("topicSend").hidden=true;
            el("topicTake").hidden=false;
            offeredPair={...data,code:fields.code};
            el("pairPreview").textContent=showPair(data.pair);
            hint("请核对上方内容。确认后替换本页对话，下一题由网关回答。");
            expirePreview();
        }else if(op==="take"){
            if(!/^[a-f0-9]{32}$/.test(data.thread))throw Error();
            const pair=offeredPair.pair;
            endOnline();
            thread=data.thread;poll++;bookFocus=null;
            resetTopic();
            stopListening();window.speechSynthesis?.cancel();
            el("messages").replaceChildren();el("text").value="";
            el("usePc").checked=false;
            bubble(pair.user);bubble(pair.reply,"本人接续 · 网关旧回答");
            voiceNote("已接续一轮，可继续提问");
            refresh();
        }else resetTopic();
    }catch(code){
        if(stamp!==topicEpoch||session!==thread)return;
        if(code===401){logout(failures[code]);return;}
        if(op==="discard"){
            resetTopic();voiceNote("撤销未确认，接续码最多保留 90 秒");return;
        }
        el("topicTake").hidden=el("topicSend").hidden=el("topicReceive").hidden=true;
        hint(code===409?"接续已过期、撤销或无法核对，请关闭后重新发起。":
            "结果未确认，未重试。请关闭，接续码最多保留 90 秒。");
    }finally{
        if(stamp===topicEpoch){topicBusy=false;el("topicClose").disabled=false;}
    }
}
el("topicOpen").onclick=()=>{
    if(pending||changing)return;
    resetTopic();topic.showModal();
    if(!state?.continuation||permit){
        badge("topicHint",permit?"请先关闭自动模式。自动会话的历史不可转交。":
            "请在同一网关分别登录已开通接续的个人软件码。设备码、旧版及共享授权不可用。");
    }else exchange("topics");
};
el("topicShare").onclick=()=>exchange("share",{ref:el("topicItems").value});
el("topicPeek").onclick=()=>{
    const code=el("topicCode").value.trim().toLowerCase();
    el("topicCode").value="";
    if(!/^[a-f0-9]{16}$/.test(code)){badge("topicHint","请输入 16 位接续码。");return;}
    exchange("peek",{code});
};
el("topicTake").onclick=()=>{
    if(offeredPair)exchange("take",{code:offeredPair.code,proof:offeredPair.proof});
};
el("topicClose").onclick=()=>{
    if(!sharing){resetTopic();return;}
    if(!state){withdraw();voiceNote("撤销未确认，90 秒后自动失效");return;}
    exchange("discard");
};
topic.oncancel=e=>{e.preventDefault();if(!topicBusy)el("topicClose").click();};

function switchOff(){
    endOnline();
    bookFocus=null;
    finishWait();
    withdraw();
    if(permit && token)send({op:"cancel",thread,permit}).catch(()=>{});
    permit="";
    if(state){delete state.route;delete state.auto_mode;}
    offered=null;
    changing=false;
    el("consent").close();
    el("pcMark").textContent="";
    el("usePc").checked=false;
    autoNotice="";
    thread=crypto.randomUUID().replaceAll("-","");
    poll++;
}
let onlineRef="",ownerGrants={};
// A page proof lives only in this document. An administrator sees a request
// containing its digest and an owner/provider binding, never the proof.
const pages=new Map(),accessDialog=el("remoteDialog");
const names={qwen:"硅基流动",ag:"AG Gemini 深思考"};
// This suggestion is local to the composer. It neither approves a provider
// nor forwards the draft to a classifier. Both approvals are required.
function suggested(text){
    return /深入|深度|仔细|推理|推导|证明|分析|比较|对比|权衡|利弊|规划|方案|多角度|分步骤|详细/.test(text)
        ||text.trim().length>60?"ag":"qwen";
}
function availableChoice(provider){
    return provider==="smart"?proofFor("qwen")&&proofFor("ag"):proofFor(provider);
}
function proofFor(provider){
    if(state?.remote?.[provider]&&ownerGrants[provider])return {provider,owner_grant:ownerGrants[provider]};
    const page=pages.get(provider);
    return state?.remote?.[provider]&&page?.until?{provider,proof:page.proof}:null;
}
function requireChoice(){
    endOnline();
    el("onlineMode").value="expired";
    onlineChoice();
    controls();
}
function clearProvider(provider,expired=true){
    const mode=el("onlineMode").value;
    if(mode==="smart-once"||mode.startsWith(provider+"-")||provider==="qwen"&&permit||waiting?.provider===provider){
        const draft=waiting?.provider===provider&&waiting.text;
        switchOff();
        if(expired){
            requireChoice();
            if(draft)bubble("许可变化，结果未知，未补发。请核对后再发送。","未确认",draft);
        }
    }
    for(const row of [...el("messages").children])if(row.dataset.provider===provider)row.remove();
    if(lastProvider===provider){
        lastReply="";lastProvider=null;window.speechSynthesis?.cancel();
    }
}
function discardAccess(){
    for(const page of pages.values()){
        clearProvider(page.provider);
        if(page.until&&token)send({op:"release",provider:page.provider,proof:page.proof}).catch(()=>{});
    }
    pages.clear();
    accessDialog.close();
    el("accessTicket").value=el("accessHint").textContent="";
}
function showAccess(note=""){
    const provider=el("accessProvider").value,page=pages.get(provider);
    el("accessModel").textContent=names[provider];
    el("accessCheck").hidden=!!ownerGrants[provider];
    el("accessTicket").hidden=!page?.request||!!page.until;
    el("accessTicket").value=page?.request||"";
    el("accessDrop").hidden=!page?.until;
    el("accessCheck").disabled=!!page?.busy||!state?.remote?.[provider];
    el("accessCheck").textContent=page?"检查许可":"生成申请串";
    badge("accessHint",ownerGrants[provider]?"已开通本人自用，重登无需申请。关闭后自行选择，默认不外发。":
        note||(page?.until?"已获准至 "+new Date(page.until*1000).toLocaleString("zh-CN")+"，请关闭后选择。":
        page?.request?"等待管理员批准，自动检查。申请串 10 分钟有效。":"请在本人专属页面申请，勿在共享设备操作。"));
}
el("remoteManage").onclick=()=>{
    const current=el("accessProvider");
    for(const option of current.options)option.disabled=!state?.remote?.[option.value];
    if(!state?.remote?.[current.value])current.value=state?.remote?.qwen?"qwen":"ag";
    showAccess();
    accessDialog.showModal();
};
el("accessClose").onclick=()=>accessDialog.close();
el("accessProvider").onchange=()=>showAccess();
el("accessTicket").onclick=()=>el("accessTicket").select();
async function verifyPage(page,drop=false){
    const {provider,proof}=page;
    const active=()=>pages.get(provider)===page;
    if(page.busy&&!drop)return;
    if(drop)pages.delete(provider);
    page.busy=true;
    let message="";
    try{
        const model=!drop&&provider==="qwen"&&state?.fast_model;
        const result=await send({op:drop?"release":"access",provider,proof,...(model?{fast_model:model}:{})});
        if(drop)return result.released;
        if(!active())return;
        if(page.until&&!result.until){
            page.until=0;
            clearProvider(provider);
            message="许可失效或已撤销。请重新申请。";
            pages.delete(provider);
            autoNotice=message;
        }else{
            page.until=result.until;
            if(!page.request||Date.now()-page.issued>=600000){
                page.request=result.request;
                page.issued=Date.now();
            }
            if(page.until)autoNotice="";
        }
    }catch(code){
        if(active()&&code===401){logout(failures[401]);return;}
        if(active()&&code===403){
            clearProvider(provider);
            pages.delete(provider);
            message="许可已停用，已清除本页对应的远端对话。";
            autoNotice=message;
            return;
        }
        message="本次未能核验，请检查连接和服务配置。";
    }finally{
        page.busy=false;
        if(!drop&&generation===page.generation&&state&&(active()||message&&!pages.has(provider))){
            if(el("accessProvider").value===provider&&accessDialog.open)showAccess(message);
            routing(state);
        }
    }
}
el("accessCheck").onclick=()=>{
    const provider=el("accessProvider").value;
    if(!state?.remote?.[provider]||ownerGrants[provider])return;
    if(!pages.has(provider)){
        const proof=Array.from(crypto.getRandomValues(new Uint8Array(32)),b=>b.toString(16).padStart(2,"0")).join("");
        pages.set(provider,{provider,proof,generation});
    }
    verifyPage(pages.get(provider));
    showAccess("正在核验…");
};
el("accessDrop").onclick=async()=>{
    const provider=el("accessProvider").value,page=pages.get(provider);
    if(!page)return;
    clearProvider(provider,false);
    const result=verifyPage(page,true);
    routing(state);
    showAccess("正在撤销…");
    const ok=await result;
    if(page.generation===generation&&el("accessProvider").value===provider)
        showAccess(ok?"已撤销，未修改软件码。":"本页已停用，服务端撤销未确认。请联系管理员。");
};
function onlineChoice(){
    const online=state?.online,remote=state?.remote;
    const select=el("onlineMode");
    for(const option of select.options){
        if(!option.value||option.value==="expired")continue;
        const provider=option.value.split("-")[0];
        option.disabled=option.hidden=state?.transition_local?
            !(option.value==="ag-once"&&proofFor("ag")||option.value==="ag-start"&&ownerGrants.ag):
            option.value.includes("-")?!availableChoice(provider):
            !online||option.value==="task"&&!online.task_mode;
    }
    const choice=select.value;
    el("onlineChoice").hidden=(!online&&!proofFor("qwen")&&!proofFor("ag")&&choice!=="expired")||!!permit||el("usePc").checked;
    el("localName").textContent=state?.transition_local?"网关回环 · "+state.transition_local:
        remote?"仅规则与本页工具":"本地 · "+(online?.local||"本地主模型");
    const name=remote?names[choice.split("-")[0]]:"Gemini";
    const hint=choice==="expired"?"对话已结束，请重新选择回答端。":
        choice==="smart-once"?"仅本题，按需建议 "+names[suggested(el("text").value)]+"，可手动改选。":
        choice.endsWith("start")?"当前 "+name+"，只外发本题和开启后该模型最近两轮普通问答。切换或闲置 15 分钟结束上下文。":
        choice==="task"?"日常问答留在本地。长问题、分析和解释等会把本题发给 Gemini。":
        choice.endsWith("once")?"仅向 "+name+" 发送本题，不带历史。":"未选择外部推理。";
    el("onlineNote").textContent=hint+(choice&&choice!=="expired"?" 联网可能计费，请勿输入隐私。"+
        (online?.local_on_limit?"本地额度检查未通过时改用本地单题。":""):"");
}
function endOnline(){
    if(onlineRef&&token)send({op:"end_online",thread,ref:onlineRef}).catch(()=>{});
    onlineRef="";
    el("onlineMode").value="";
    onlineChoice();
}
el("onlineMode").onchange=()=>{
    const mode=el("onlineMode").value;
    endOnline();
    el("onlineMode").value=mode;
    autoNotice="";
    routing(state);
    controls();
};
el("usePc").onchange=()=>{endOnline();controls();};
el("text").addEventListener("input",()=>{if(el("onlineMode").value==="smart-once")onlineChoice();});
function routing(s){
    const remote=s?.remote;
    if(remote){
        names.ag="AG Gemini"+(s.deep_model?" · "+s.deep_model:"");
        labels.gemini="联网 Gemini"+(s.deep_model?" · "+s.deep_model:"")+modelLabel;
        labels.gemini_partial=names.ag+" · 正文未完，未加入历史";
        names.qwen="硅基流动 · "+(s.fast_model||"Qwen/Qwen2.5-7B-Instruct");
        labels.qwen="外部推理 · "+names.qwen+modelLabel;
        labels.qwen_partial=names.qwen+" · 正文未完，未加入历史";
        el("autoFast").textContent=names.qwen;
    }
    const selected=el("onlineMode").value;
    if(permit||el("usePc").checked)endOnline();
    else if(selected&&selected!=="expired"&&!s?.online&&(!remote||!availableChoice(selected.split("-")[0])))requireChoice();
    onlineChoice();
    const why={pc:"电脑优先 · 已核对",offline:"电脑离线 · 网关接续",
        model_offline:"电脑模型未连接 · 网关接续",expired:"授权已失效 · 请关闭后重新选择"};
    const button=el("automatic");
    button.hidden=!permit&&(!s?.offer||!!remote&&!s?.transition_local&&!proofFor("qwen"));
    button.disabled=changing||(!permit&&pending);
    button.textContent=permit?"关闭自动":"自动切换";
    el("permission").hidden=!!permit||!s?.windows;
    const info=!s?"连接中断，未重发":permit?(why[s.auto_mode]||"正在复核授权"):
        autoNotice||(s.offer?"默认网关 · 可选本次会话电脑优先":"");
    badge("routeState",info);
    el("remoteManage").hidden=!remote||!Object.values(remote).some(Boolean);
    if(remote){
        const unavailable=Object.keys(remote).filter(p=>!remote[p]).map(p=>names[p]+" 凭据不可用");
        const providers=Object.keys(remote).filter(p=>remote[p]).map(p=>names[p]+
            (ownerGrants[p]?" 已开通自用":proofFor(p)?" 本页已获准":" 可申请"));
        const status=providers.length?providers.join("、")+"。":"未配置可用远端模型。";
        if(s.transition_local){
            badge("model","网关回环 "+s.transition_local+"。"+status+unavailable.join("。"));
            return;
        }
        badge("model","网关不运行模型。"+status+unavailable.join("。"));
        if(permit){
            const where={pc:"电脑优先 · 已核对",offline:"电脑离线 · 新问题使用"+names.qwen,
                model_offline:"电脑模型离线 · 新问题使用"+names.qwen,expired:"许可失效，请关闭自动"};
            badge("routeState",where[s.auto_mode]||"正在核验，不会补发");
        }else badge("routeState",autoNotice||(s.offer&&proofFor("qwen")?"可选电脑优先，离线时使用硅基流动快答":""));
        return;
    }
    if(permit)badge("model","自动会话 · 仅共享新问答最近两轮，勿输入隐私");
    else if(s&&!s.offer)el("pcNote").textContent+=" 自动切换需网关本地模型及可信电脑开启 automatic_chat，先到设置核实。";
}
el("automatic").onclick=()=>{
    if(permit){
        switchOff();autoNotice="自动已关闭 · 从新对话开始";
        render(state);refresh();return;
    }
    if(!state?.offer||pending||changing)return;
    offered=state;
    el("localConsent").hidden=!!state.remote&&!state.transition_local;
    el("remoteConsent").hidden=!state.remote||!!state.transition_local;
    el("pcMark").textContent=state.auto_id;
    el("consent").showModal();
};
el("decline").onclick=()=>el("consent").close();
el("agree").onclick=async()=>{
    el("consent").close();
    if(!offered||offered.offer!==state?.offer||changing||pending){
        autoNotice="连接已变化，请重新核对";routing(state);return;
    }
    const start=generation;
    withdraw();
    thread=crypto.randomUUID().replaceAll("-","");
    const session=thread;
    changing=true;poll++;controls();
    try{
        endOnline();
        const result=await send({op:"prefer",view:state.view,offer:offered.offer,...(state.remote?proofFor("qwen"):{}),
            thread,id:crypto.randomUUID().replaceAll("-","")});
        if(start!==generation||thread!==session)return;
        if(!/^[a-f0-9]{32}$/.test(result.permit))throw Error();
        permit=result.permit;
        el("usePc").checked=false;
        autoNotice="";
    }catch(code){
        if(start!==generation||thread!==session)return;
        if(code===401){logout(failures[code]);return;}
        autoNotice="开启未确认，仍用逐题模式";
    }finally{
        if(start===generation&&thread===session){
            changing=false;render(state);refresh();
        }
    }
};
el("routeHome").onclick=()=>openPage("home");

function controls() {
    el("onlineMode").disabled=pending||changing;
    el("usePc").disabled=pending||changing;
    el("topicOpen").disabled=changing||pending;
    for(const op of ["volume","battery","speak","silence","stop","chat"]){
        const button=el(op==="chat"?"ask":op);
        const reason=state?.actions?.[op]??"网关未连接或版本不兼容";
        button.disabled=reason!=="" || (pending && !["stop","silence"].includes(op)) ||
            (op==="chat" && (changing||!!permit&&!state?.route||el("onlineMode").value==="expired"));
        button.title=reason;
    }
    el("automatic").disabled=changing||(!permit&&pending);
    for(const b of document.querySelectorAll(".chips button")) b.disabled=el("ask").disabled;
}
function render(s) {
    const selectedProvider=el("accessProvider").value;
    const accessChanged=s&&ownerGrants[selectedProvider]!==s.remote_owner?.[selectedProvider];
    const interrupted=el("onlineMode").value&&(!s||state&&s.view!==state.view);
    if(s&&state&&s.view!==state.view)discardAccess();
    el("fileTools").hidden=!s?.software;
    if(!s?.software||s.view!==state?.view)closeBookFile();
    if(interrupted)requireChoice();
    if(s){
        const grants=s.remote_owner||{};
        for(const p of ["ag","qwen"]){
            if(grants[p]===ownerGrants[p])continue;
            if(ownerGrants[p]||pages.get(p)?.until){
                clearProvider(p);
                autoNotice="远端许可已变化，旧对话已结束。";
            }
            pages.delete(p);
        }
        ownerGrants=grants;
    }
    if (!s || s.windows!==state?.windows) el("usePc").checked=false;
    if (state && (!s || state.view!==s.view)) badge("receipt","设备会话已变化，先前的读数已失效。");
    if(topic.open&&(!s||s.view!==state?.view||!s.continuation&&state?.continuation))withdraw();
    state=s;
    const u=s?.usage;
    el("cost").textContent=u?`${u.turns} 轮 · ${u.calls} 次调用 · 已知费用 ${u.known}（含 ${u.estimated} 次估算），未定价 ${u.unpriced} 次。`+
        (u.unpriced?"未定价调用可能产生费用。":""):"当前统计不可用。";
    badge("cloud",s?"在线":"失联",s?"online":"warn");
    badge("robot",!s?"未知":s.device?"在线":"离线",s?.device?"online":"");
    badge("pc",s?pcNames[s.computer]:"未知",s?.computer==="paired"?"online":
        ["incompatible","unknown","unpaired"].includes(s?.computer)?"warn":"");
    el("headline").textContent=!s?"无法连接云端":!s.device?"等待机器人上线":
        s.computer==="paired"?"云端与电脑已协同":"云端独立运行";
    el("route").textContent=!s?"请检查网络，操作不会自动重发。":
        s.playing?"网关正在发送播报":s.preparing?"正在合成语音，尚未发送":"云端处理 · "+(s.device?"设备已连接":"文字问答可用");
    el("note").textContent=!s?"连接中断，设备状态未知。":!s.device?"设备离线，无法操作。":
        [(s.reads?"读数以设备本次回传为准。":"设备未提供读数工具。"),
         s.speak?"":"本地播报或按键能力未就绪。",s.stop?"":"未发现只停能力。",
         s.uplink==="button-half-v1"?"播报期间无法收音。":""].join("");
    el("pcNote").textContent=!s?"电脑状态未知。":s.computer==="paired"?
        "程序"+(s.apps?"已配置":"未开放")+"，任务"+(s.task?"已启用":"未启用")+"。文件、私人记忆和审批仅限电脑端。":
        (s.computer==="incompatible"?"请成套升级并重新配对。":s.computer==="unpaired"?
        "请在电脑端核实并确认配对。":s.computer==="unknown"?"请检查版本、配对和连接。":"")+
        "电脑程序、文件、私人记忆和审批当前不可用，不会在恢复后补做。";
    el("model").textContent=!s?"云端连接中断。":s.model?"优先使用云端规则。已配置本地模型，可用性以本次应答为准。":
        "基础问答由云端处理。"+(s.windows?"可单次选择电脑模型。":"未配置可用的本地模型。");
    if(s&&!s.actions)el("model").textContent="请成套升级网关，操作已禁用。";
    if(s?.software){
        badge("robot","未授权");
        badge("headline","软件陪伴 · 无需机器人");
        badge("route","软件码没有设备权限。请退出后使用另行签发的设备主人码。");
        badge("note","设备读数、车端收音、播报和制动均不可用。");
        badge("pcNote",s.windows?"可逐次授权电脑回答当前问题，不转交历史、任务或私人记忆。":
            "转交需电脑在线并单独开启软件问答授权。无需配对机器人。");
        badge("model",s.model?"模型参考近两轮普通问答。明确事实仅限当前会话，闲置 15 分钟失效，刷新会退出。":"网关仅基础问答，未配置本地模型。");
    }
    routing(s);
    if(accessChanged&&accessDialog.open)showAccess();
    controls();
}
function bubble(text,source,draft,provider) {
    el("forget").textContent="清空本页对话";
    const div=document.createElement("div");
    if(provider)div.dataset.provider=provider;
    if (!source) div.className="mine";
    else {
        const title=document.createElement("small");
        title.textContent=source;div.append(title);
    }
    if(source){lastReply=text;lastProvider=provider;}
    if(text.length>40)div.classList.add("long");
    const msg=document.createElement("span");
    msg.textContent=text;div.append(msg);
    if(source===labels.gemini_partial||source===labels.qwen_partial){
        const end=document.createElement("small");
        end.textContent="回答未完，可能已计费。本轮未加入历史，未重试。";
        div.append(end);
    }
    if(draft){
        const recover=document.createElement("button");
        recover.className="recover";
        recover.textContent="取回原文";
        recover.onclick=()=>{
            if(el("text").value){voiceNote("请先处理当前草稿");return;}
            el("text").value=draft;el("text").focus();
            localDraft=source==="本页工具"?draft:"";
            voiceNote("已取回，核对后再发送");
        };
        div.append(recover);
    }
    const box=el("messages");
    box.append(div);
    while(box.childElementCount>40) box.firstChild.remove();
    box.scrollTop=box.scrollHeight;
    return div;
}
let waiting=null;
function preview(controller,provider,text){
    if(controller!==waiting?.controller||controller.signal.aborted||!proofFor(provider))return;
    const box=el("messages");
    if(!waiting.row){
        const row=document.createElement("div"),title=document.createElement("small");
        row.className="preview";row.dataset.provider=provider;
        title.textContent=names[provider]+" · 生成中，尚未确认";
        row.append(title,document.createElement("span"));
        waiting.row=row;box.append(row);
    }
    waiting.row.lastChild.append(text);
    box.scrollTop=box.scrollHeight;
}
function finishWait(){
    if(!waiting)return;
    waiting.row?.remove();
    clearInterval(waiting.timer);
    waiting.controller.abort();
    waiting=null;
    el("waiting").hidden=true;
    el("progress").textContent="";
}
function beginWait(online,provider){
    const since=performance.now();
    const update=()=>{
        const seconds=Math.floor((performance.now()-since)/1000);
        badge("progress",(online?"正在等待答复 · 可能计费 · ":"正在等待回复 · ")+seconds+" 秒"+(el("text").value?
            " · 草稿未发送、未排队":seconds>=8?" · 无需重复发送":""));
    };
    waiting={controller:new AbortController(),timer:setInterval(update,1000),provider};
    el("waiting").hidden=false;
    el("text").oninput=()=>{if(waiting)update();};
    update();
    return waiting.controller;
}
el("endWait").onclick=()=>{
    if(!waiting)return;
    switchOff();
    bubble("已停止等待并开始新对话。网关可能仍在处理，联网请求可能已计费。迟到回复不会显示。草稿未发送。","本页");
    render(state);
};
async function refresh(login=false) {
    if(!token) return;
    const stamp=++poll;
    try {
        const s=await send(permit?{op:"state",thread,permit}:{op:"state"});
        if(stamp!==poll)return;
        if(typeof s?.view!=="string"||s.view.length!==64||!s.actions)throw 503;
        render(s);
        for(const page of pages.values())verifyPage(page);
        if(login){
            el("login").hidden=true;
            el("links").hidden=el("float").hidden=el("logout").hidden=el("panel").hidden=false;
            bubble(s.software?"我在。可以问我问题，也可以说「添加待办：买牛奶」。":"我在。想聊什么？","彼岸");
            voiceNote(s.software?"便签和待办仅在本页":"只聊天，不执行操作");
            initStorage();
        }
    } catch(code) {
        if(stamp!==poll)return;
        if(login||code===401) logout(failures[code]||"暂时无法连接，请检查网络和网关。");
        else render(null);
    }
}
async function action(op,text,shortcut=false) {
    const urgent=op==="stop"||op==="silence";
    if(state?.actions?.[op]!==""||(!urgent&&pending))return;
    const session=thread, start=generation, seq=op==="stop"?++brakeSequence:++sequence;
    const data={op,id:crypto.randomUUID().replaceAll("-",""),view:state.view};
    let provider,question;
    if(text)data.text=text;
    if(op==="chat"){
        stopListening();
        if(changing||permit&&!state.route||el("onlineMode").value==="expired")return;
        if(appliedDraft===text){
            voiceNote("本页已更改，未重复执行。请到记忆页重试保存。");
            return;
        }
        const intent=bookIntent(text);
        const online=state.software&&(state.online||state.remote)&&!permit&&!el("usePc").checked&&el("onlineMode").value;
        if(!intent&&(localDraft===text||book.some(row=>row.text.length>=(online||permit?1:4)&&text.includes(row.text)))){
            voiceNote("含本页内容，未发送。请明确指定便签或待办操作。");
            return;
        }
        if(intent){
            const separate=permit||el("usePc").checked;
            el("usePc").checked=false;
            if(separate||!state.software){
                voiceNote("本页工具请使用软件码的普通模式，未发送。");
                return;
            }
            await localTurn(intent,text);
            return;
        }
        if(!shortcut){bookFocus=null;localDraft="";}
        if(permit&&/密码|口令|令牌|验证码|密钥|私密|私人记忆|审批|文件|password|bearer|api[_-]?key|secret|token|[a-z0-9_-]{32,}/i.test(text.replace(/\s/g,""))){
            voiceNote("疑似私密内容，未发送。请在本机处理。");return;
        }
        if(permit){voiceNote("只聊天，不执行操作");Object.assign(data,{permit,thread,route:state.route});}
        else if(el("usePc").checked && state.windows)data.windows=state.windows;
        else if(online){
            const [choice,remoteMode]=online.split("-");
            const destination=choice==="smart"?suggested(text):choice;
            const mode=remoteMode||online;
            if(remoteMode){
                const grant=proofFor(destination);
                if(!grant||!availableChoice(choice)){requireChoice();voiceNote("远端许可失效，未发送");return;}
                Object.assign(data,grant);
            }
            data[remoteMode?"remote":"ag"]=mode==="start"&&onlineRef?"follow":mode;
            if(mode==="start"&&onlineRef){data.ref=onlineRef;onlineRef="";}
            if(!remoteMode&&mode!=="start")endOnline();
        }
        if(state.software)data.thread=thread;
        el("usePc").checked=false;
        provider=data.provider||(data.permit&&state.remote&&!state.transition_local?"qwen":null);
        question=bubble(text,null,null,provider);
        if(!shortcut)el("text").value="";
    } else if(op==="stop"){
        el("brakeReceipt").hidden=false;
        badge("brakeReceipt","正在请求制动，请现场确认。");
    } else badge("receipt","正在处理…");
    if(!urgent){pending=true;controls();}
    try {
        const controller=op==="chat"?beginWait(data.ag||data.remote||permit&&provider&&state.auto_mode!=="pc",provider):undefined;
        if(provider&&waiting)waiting.text=text;
        const result=await send(data,controller);
        if(start!==generation)return;
        if(op==="chat"){
            if(session!==thread)return;
            if(data.view!==state?.view||typeof result?.message!=="string"||!result.message.trim()||
                !Object.hasOwn(labels,result.via)||!["replied","denied","unknown","unavailable"].includes(result.outcome))throw Error();
            const ok=result.outcome==="replied";
            const local=data.remote&&result.remote_status==="local";
            if(data.remote){
                if(local||result.remote_status==="ended")delete question.dataset.provider;
                if(result.remote_status==="ended")requireChoice();
                else if(data.remote==="once"){
                    if(!local)endOnline();
                }else if(/^[0-9a-f]{32}$/.test(result.online_ref||""))onlineRef=result.online_ref;
                else if(data.remote==="follow"||!result.remote_status)requireChoice();
                if(!ok&&(local||result.remote_status==="ended")&&!el("text").value)el("text").value=text;
            }else if(data.ag&&el("onlineMode").value.endsWith("start")){
                if(ok&&result.via===(data.provider==="qwen"?"qwen":"gemini")&&/^[0-9a-f]{32}$/.test(result.online_ref||""))onlineRef=result.online_ref;
                else endOnline();
            }
            const source=result.source==="fact"?"会话事实 · 仅当前会话":
                state.transition_local&&result.via==="gateway_model"?"网关回环 · "+state.transition_local+modelLabel:
                state.online&&result.via==="gateway_model"?"本地 · "+state.online.local+modelLabel:labels[result.via];
            const partial=result.via.endsWith("_partial");
            const failure=(provider?names[provider]+" · ":"")+(result.outcome==="denied"?"未执行":"未确认 · 未补发");
            bubble(result.message,ok||partial?source:failure,
                ok?null:text,local||!ok&&!partial?null:provider);
        }
        else if(op==="stop"){
            if(seq===brakeSequence)badge("brakeReceipt","上次制动请求 · "+result.message);
        } else if(seq===sequence && data.view===state?.view)badge("receipt",result.message,["unknown","unavailable"].includes(result.outcome)?"warn":"");
    } catch(code) {
        if(start!==generation)return;
        if(code===401){logout(failures[code]);return;}
        const note=code===403&&data.remote?"远端许可失效，未派发。请重新核验。":
            failures[code]||"未获得结果，不会自动重发。请核对设备。";
        if(op==="chat"){
            if(session!==thread)return;
            if(data.remote){
                delete question.dataset.provider;
                if(code===403||code===409||!failures[code])requireChoice();
                else if(data.ref)onlineRef=data.ref;
                if(code===403&&!el("text").value)el("text").value=text;
                bubble(failures[code]?note:"未取得有效回复，上游可能已收到并计费。未自动重发。",
                    names[provider]+" · 未确认",text);
            }else if(!failures[code]){
                switchOff();
                render(state);
                bubble("未取得有效回复，可能断线或超时。已开始新对话，未自动重发。","结果未知",text,provider);
            }else{
                if(data.ag)endOnline();
                bubble(note,"未确认",text,provider);
            }
        }
        else if(op==="stop"){
            if(seq===brakeSequence)badge("brakeReceipt","制动未确认。"+note);
        } else if(seq===sequence)badge("receipt",note,"warn");
    } finally {
        if(start===generation){
            if(op==="chat")finishWait();
            if(permit&&data.permit===permit&&state)delete state.route;
            if(!urgent)pending=false;
            controls();
            refresh();
        }
    }
}
el("loginForm").onsubmit=async e=>{
    e.preventDefault();
    clearRecovery();
    generation++;
    thread=crypto.randomUUID().replaceAll("-","");
    token=el("token").value.trim();el("token").value="";
    if(!/^[A-Za-z0-9_-]{43}$/.test(token)){logout(failures[401]);return;}
    if(!token)return;
    el("loginNote").textContent="正在核验访问码…";
    await refresh(true);
};
el("logout").onclick=()=>logout();
el("refresh").onclick=()=>refresh();
for(const id of ["volume","battery","stop","silence"])el(id).onclick=()=>action(id);
for(const b of document.querySelectorAll(".chips button"))b.onclick=()=>action("chat",b.textContent,true);
for(const [form,input,op] of [["speech","words","speak"],["question","text","chat"]]){
    el(form).onsubmit=e=>{
        e.preventDefault();
        const value=el(input).value.trim();
        if(value)action(op,value);
    };
}
window.addEventListener("pagehide",()=>logout());
window.addEventListener("offline",()=>{poll++;render(null);});
window.addEventListener("online",()=>{if(!el("panel").hidden)refresh();});
document.addEventListener("visibilitychange",()=>{if(!document.hidden&&!el("panel").hidden)refresh();});
setInterval(()=>{if(!el("panel").hidden&&!document.hidden)refresh();},4000);

function openPage(id){
    if(id!=="home")stopListening();
    if(id!=="home"&&!pip&&!small.hidden&&innerWidth<=700)fold();
    if(id==="tasks")el("alarm").hidden=true;
    for(const page of document.querySelectorAll(".page"))page.hidden=page.id!==id;
    for(const button of document.querySelectorAll("nav button")){
        if(button.dataset.page===id)button.setAttribute("aria-current","page");
        else button.removeAttribute("aria-current");
    }
    el(id).scrollTop=0;
}
for(const button of document.querySelectorAll("nav button"))button.onclick=()=>openPage(button.dataset.page);
el("more").onclick=()=>openPage("device");
for(const button of document.querySelectorAll(".handoff"))button.onclick=()=>{
    openPage("device");el("transfer").open=true;el("transfer").scrollIntoView({block:"nearest"});
};

// No account or storage lookup before successful login. Encrypt only local
// notes and deadlines with a per-grant key, never credentials or dialogue.
let book=[], bookFocus=null, localDraft="", appliedDraft="", vault=null, writing=Promise.resolve();
const timers=new Set(), encode=s=>new TextEncoder().encode(s);
// Only the user's current form submission enters this parser. The resulting
// plan is scoped to this document, never inferred from model text or history.
const kinds={便签:"notes",笔记:"notes",备忘录:"notes",待办:"queue",待办事项:"queue",提醒:"queue"};
const bookName=kind=>kind==="notes"?"便签":"待办";
function minutes(value){
    if(/^\d+$/.test(value))return Number(value);
    const digit=x=>"零一二三四五六七八九".indexOf(x);
    value=value.replace("两","二");
    const m=value.match(/^([一二三四五六七八九]?)十([一二三四五六七八九]?)$/);
    return m?(m[1]?digit(m[1]):1)*10+(m[2]?digit(m[2]):0):digit(value);
}
function bookIntent(input){
    const text=input.trim().replace(/[。！!]+$/,"")
        .replace(/^(?:彼岸[，, ]*)?(?:(?:请你?|麻烦你?|帮我|替我|给我|我想要?)\s*)+/,"");
    const named=text.match(/便签|笔记|备忘录|待办事项|待办|提醒/);
    const kind=named&&kinds[named[0]];
    const no=message=>({message});
    const hint=no("未更改。请说明要新增、查看、修改或取消哪条便签或待办。");
    const recent=bookFocus?.snapshot===book&&performance.now()<bookFocus.until?bookFocus:null;
    if((kind||recent&&/改|删|撤|取消|移除/.test(text))&&/^(?:不要|别|如果|假如|假设|能不能|能否|想问|不需要|请问)/.test(text))
        return no("未更改列表。请直接说明要执行的本页操作。");
    if(/^(?:算了|不用了|取消|不改了|取消修改|别改了|不要了|撤销修改|不记了)$/.test(text))
        return no("已停止本页操作，列表未更改。要删除已有条目，请指明便签或待办。");
    // Only an explicit ordinal may complete a pending selection. Stale or
    // ambiguous references never pick a different row after a list edit.
    const pick=text.match(/^(?:选|就)?第([一二三四五六七八九十\d]+)(?:条|个|项)$/);
    if(pick&&recent?.plan)return {...recent.plan,index:minutes(pick[1]),choices:recent.rows};
    const reminder=text.match(/^(?:在)?([一二两三四五六七八九十\d]+)分钟(?:后|以后)提醒我[，,:：\s]*(.+)$/);
    if(reminder){
        const delay=minutes(reminder[1]);
        if(delay<1||delay>99)return no("仅支持 1 至 99 分钟后的本页提醒，未添加。");
        return {op:"add",kind:"queue",text:reminder[2],delay};
    }
    if(/^(?:记下|记住|记一[下笔]|记个|记录|记条|记一条)/.test(text)&&
       !kind&&!/编号|卡号|记住我|记住这个数字/.test(text)){
        const note=text.match(/^(?:记下|记一下|记一笔|记个事|记录一下|记一条|记录)[，,:：\s]*(.+)$/);
        if(note)return {op:"add",kind:"notes",text:note[1]};
        return hint;
    }
    const add=text.match(/^(?:新建|新增|添加|增加|加上?|创建|写下?|存下?|记录?|记下|记一下|记上|设为|列为)?(?:一?[个项条份张则])?(?:新的?)?(便签|笔记|备忘录|待办事项|待办)([：:,，\s]*)(.*)$/);
    if(add&&(!text.startsWith(add[1])||add[2])&&!/[?？]$/.test(text)&&
       !/^(?:改|修改|更正|换成|删除|取消|有哪些|是|都|还有)/.test(add[3]))
        return {op:"add",kind:kinds[add[1]],text:add[3]};
    const append=text.match(/^把(.+?)(?:添加到|加到|记在|记到|存到|记为|列为|设为)(?:我的)?(便签|笔记|备忘录|待办事项|待办)(?:里|中|列表)?$/);
    if(append)return {op:"add",kind:kinds[append[2]],text:append[1]};
    const edit=text.match(/^(?:(?:说错了|不对|我说错了|等等|错了)[，,\s]*)?(?:把|将)?(.*?)(?:更正为|改成了?|改为|换成|修改为|改一下[，,：:])[，,：:\s]*(.*)$/);
    const suffix=text.match(/^把(.+?)(取消|删除|删掉|去掉|移除|划掉)(?:了)?$/);
    const remove=text.match(/^(取消|删除|删掉|去掉|移除|完成|划掉|撤销)(.*)$/)||
        (suffix&&[null,suffix[2],suffix[1]]);
    if((kind||recent)&&(edit||remove)){
        if(/[？?]$|然后|并且|顺便|再帮我|不要|或者|还是|一并|同时/.test(text))return hint;
        const target=(edit?edit[1]:remove[2]).replace(/^(?:我的|之前的?|刚刚的?|刚才的?|上一个|上一条|那[条个项]|这[条个项]|它|最后一条|的)*/,"")
            .replace(/便签|笔记|备忘录|待办事项|待办|提醒/,"").replace(/^[：:“「\s]+|[」”\s]+$/g,"");
        const ordinal=target.match(/^第([一二三四五六七八九十\d]+)(?:条|个|项)$/);
        if(!kind&&target&&!ordinal)return edit&&/^(?:语气|句子|语句|文案|风格|祝福|这句话)/.test(target)?null:hint;
        if(/全部|所有|都|和|或者|以及|不要|别|不是/.test(target))return hint;
        const scope=kind||recent.kind;
        if(!scope)return hint;
        const implicit=!target&&(!kind||/刚才|上一个|上一条|这条|这个|它/.test(edit?edit[1]:remove[2]));
        if(implicit&&(!recent||scope!==recent.kind))return hint;
        const timer=edit?.[2].match(/^([一二两三四五六七八九十\d]+)分钟后(?:提醒我(.+))?$/);
        if(scope==="queue"&&edit&&/分钟后|提醒我/.test(edit[2])&&!timer)
            return no("未更改。请指定 1 至 99 分钟后的提醒。");
        const delay=scope==="queue"&&timer?minutes(timer[1]):null;
        if(delay!==null&&(delay<1||delay>99))return no("仅支持 1 至 99 分钟后的本页提醒，未更改。");
        return {op:edit?"edit":"remove",kind:scope,match:ordinal?"":target,
            index:ordinal?minutes(ordinal[1]):undefined,choices:implicit?recent.rows:null,
            delay,text:delay?timer[2]:edit?.[2],complete:remove?.[1]==="完成",timed:named?.[0]==="提醒"};
    }
    if(kind&&/^(?:我|有|还|看|列|读|查|显示|说说|刚才|我的|给我|哪|之前|所有|全部|都)/.test(text)
        ||kind&&/(?:有哪些|有什么|是什么|几条|有多少|列表|有哪些事)[？?]?$/.test(text)
        ||kind&&text===named[0])return {op:"list",kind,timed:named[0]==="提醒"};
    if(recent&&/^(?:(?:我?刚才|之前|上面)(?:记|写|存|加|的那条)|那条|这条|还有什么[？?]?$|还有哪些[？?]?$|再看|再查|还剩|查一下|列一下|都有什么[？?]?$)/.test(text))
        return {op:"list",kind:recent.kind};
    if(bookFocus&&(edit||remove||pick))return hint;
    if(kind||/^(?:记个|记一条|刚才记|刚才的待办|修改便|更正便)/.test(text)){
        if(/^(?:为什么|如何|怎么)/.test(text)&&!recent&&!/我的|刚才|[：:]/.test(text))return null;
        return kind==="queue"&&named[0]==="提醒"?
            no("未设置。可说「十分钟后提醒我休息」。仅本页提醒，关闭后不提醒，后台可能延迟。"):hint;
    }
    return null;
}
function planBook(plan){
    const {op,kind,index,match,choices,delay,complete}=plan;
    const name=bookName(kind);
    const label=r=>r.text+(r.due?"（"+new Date(r.due).toLocaleString("zh-CN")+" 到期）":"");
    const rows=book.filter(r=>r.kind===kind&&(!plan.timed||r.due));
    const summary=items=>items.map((r,i)=>(i+1)+". "+label(r)).join("\n");
    if(plan.message)return plan;
    if(op==="list")return {message:rows.length?"本页"+name+"共 "+rows.length+" 条\n"+summary(rows):"本页没有"+name+"。",rows};
    let text=plan.text?.trim();
    if(op!=="remove"&&!(op==="edit"&&delay&&!text)&&(!text||text.length>(kind==="notes"?120:80)))
        return {message:"内容为空或过长，未更改。请缩短后重发。",recover:true};
    if(text&&/然后|并且|顺便|再帮我|或者|还是|[？?]$/.test(text))
        return {message:"请每次明确提供一项内容。未更改。",recover:true};
    if(op==="add"&&book.length>=100)return {message:"已达 100 项上限，未添加。请先整理。",recover:true};
    let row;
    if(op!=="add"){
        let candidates=choices||rows;
        if(match){
            const exact=candidates.filter(r=>r.text===match);
            candidates=exact.length?exact:candidates.filter(r=>r.text.includes(match));
        }
        if(index!==undefined)candidates=candidates.slice(index-1,index);
        if(!candidates.length||index<=0)return {message:"没有找到对应的"+name+"，未更改。"};
        if(candidates.length!==1)return {message:"请说第几条，或说「算了」。未更改。\n"+summary(candidates),
            rows:candidates,plan:{...plan,match:""}};
        row=candidates[0];
        if(!rows.includes(row)||complete&&kind!=="queue")return {message:"条目不匹配，未更改。"};
        if(op==="remove")return {next:book.filter(r=>r!==row),receipt:"本页已"+(complete?"完成":"移除")+name+"「"+row.text+"」。"};
    }
    if(!text&&row&&delay)text=row.text;
    if(book.some(r=>r.kind===kind&&r.text===text&&(!delay||r!==row)))return {message:"已有同名"+name+"，未重复写入。"};
    const item={text,kind,due:delay?Date.now()+delay*60000:row?.due??null};
    const next=row?book.map(r=>r===row?item:r):[...book,item];
    return {next,rows:[item],receipt:"本页"+name+(row?"已改为":"已添加")+"「"+label(item)+"」。"+
        (item.due?"关闭页面后不提醒，后台可能延迟。":kind==="queue"?"未设置提醒。":"")};
}

async function localTurn(intent,text){
    // Authenticate without sending the request, book, receipt or any model
    // history. The document generation, thread and immutable array fence
    // delayed authorization, manual edits, sign-out and account replacement.
    const stamp=generation,session=thread,view=state.view,previous=book;
    const current=()=>stamp===generation&&thread===session;
    pending=true;controls();localDraft=text;voiceNote("正在核对本页授权，未发送正文");
    try{
        const auth=await send({op:"state"});
        if(!current())return;
        if(!auth?.software||view!==auth.view||state?.view!==view||auth.actions?.chat!==""||previous!==book){
            voiceNote("授权或列表已变化，未执行。请重新核对。");return;
        }
        const result=planBook(intent);
        localDraft="";
        bubble(text);
        if(el("text").value.trim()===text)el("text").value="";
        bookFocus=null;
        if(result.next){
            book=result.next;
            displayBook();
            const saved=await persist();
            if(!current())return;
            if(book!==result.next){
                bubble("列表又有更改，请以当前列表为准。","本页");return;
            }
            const status=saved==="saved"?"已加密保存在此浏览器。":
                saved==="page"?"仅本页保留，刷新会丢失。":"保存失败，更改仅在本页。请到记忆页检查保存状态。";
            if(saved==="failed")appliedDraft=text;
            bubble(result.receipt+status,"本页工具",saved==="failed"?text:null);
        }else bubble(result.message,"本页工具",result.recover?text:null);
        if(result.rows?.length)bookFocus={kind:intent.kind,rows:result.rows,plan:result.plan,
            snapshot:book,until:performance.now()+120000};
        voiceNote("仅本页处理，未发送给模型");
    }catch(code){
        if(!current())return;
        if(code===401){logout(failures[401]);return;}
        voiceNote("未能核实本页操作，请检查列表。未发送给模型。");
    }finally{
        if(stamp===generation){pending=false;controls();}
    }
}

function storageStatus(note){
    for(const id of ["taskStorage","storageStatus"])badge(id,note);
    el("saveLocal").disabled=!vault||vault.copy!==null&&!vault.retry;
    el("saveLocal").textContent=vault?.retry?"重试保存":"开启保存";
    el("eraseLocal").disabled=!vault||vault.copy===null;
    el("restoreLocal").disabled=!vault||vault.copy===null||vault.active;
}
function resetStorage(){
    closeBookFile();
    el("fileStatus").textContent="";
    vault=null;book=[];storageStatus("默认仅本页保留。");
}
async function deriveVault(code){
    const input=await crypto.subtle.importKey("raw",encode(code),"HKDF",false,["deriveKey","deriveBits"]);
    const params=purpose=>({name:"HKDF",hash:"SHA-256",salt:encode(location.origin),info:encode("bian-book-v1/"+purpose)});
    const key=await crypto.subtle.deriveKey(params("data"),input,{name:"AES-GCM",length:256},false,["encrypt","decrypt"]);
    const id=await crypto.subtle.deriveBits(params("slot"),input,128);
    const slot="bian.book."+Array.from(new Uint8Array(id),x=>x.toString(16).padStart(2,"0")).join("");
    return {key,slot};
}
async function decryptCopy(copy,key){
    if(typeof copy!=="string"||copy.length>400000)throw Error();
    const bytes=new Uint8Array(JSON.parse(copy));
    const raw=await crypto.subtle.decrypt({name:"AES-GCM",iv:bytes.slice(0,12)},key,bytes.slice(12));
    const entries=JSON.parse(new TextDecoder().decode(raw));
    if(!Array.isArray(entries)||entries.length>100||!entries.every(({kind,text,due})=>
        ["queue","notes"].includes(kind)&&typeof text==="string"&&text.length<=120&&
        (due===null||Number.isSafeInteger(due)&&due>0)))throw Error();
    return entries;
}
async function initStorage(){
    const stamp=generation;
    resetStorage();
    try{
        const {key,slot}=await deriveVault(token);
        if(generation!==stamp)return;
        const copy=localStorage.getItem(slot);
        vault={key,slot,copy,active:false};
        storageStatus(copy===null?"仅本页保留，尚未保存。":"有加密副本。请恢复或删除后再保存。");
    }catch{if(generation===stamp)storageStatus("浏览器无法加密保存，仅本页保留。");}
}
function conflict(store){
    if(store!==vault)return true;
    const current=localStorage.getItem(store.slot);
    if(current===store.copy)return false;
    store.copy=current;store.saved=null;store.active=false;store.retry=false;
    storageStatus("其他页面已更改副本，已暂停保存。请检查后恢复或重新保存。");return true;
}
async function encryptedCopy(store,rows){
    const iv=crypto.getRandomValues(new Uint8Array(12));
    const bytes=await crypto.subtle.encrypt({name:"AES-GCM",iv},store.key,encode(JSON.stringify(rows)));
    return JSON.stringify([...iv,...new Uint8Array(bytes)]);
}
// Serialize read/compare/write across this version's tabs. Legacy clients
// without Web Locks keep their previous local-save behavior.
function bookWrite(callback){
    return navigator.locks?navigator.locks.request("bian-book-write",callback):callback();
}
function persist(){
    const store=vault;
    if(!store?.active)return store?.retry?"failed":"page";
    storageStatus("正在保存，请稍候…");
    const snapshot=book;
    writing=writing.then(async()=>{
        if(store!==vault||!store.active)return "failed";
        const copy=await encryptedCopy(store,snapshot);
        return bookWrite(()=>{
            if(conflict(store)||!store.active)return "failed";
            localStorage.setItem(store.slot,copy);
            if(localStorage.getItem(store.slot)!==copy)throw Error();
            store.copy=copy;store.saved=snapshot;store.retry=false;appliedDraft="";
            storageStatus("已加密保存在此浏览器，更改将自动保存。");
            return "saved";
        });
    }).catch(()=>{
        if(store!==vault)return;
        store.active=false;store.retry=true;
        storageStatus("保存失败，更改仅在本页。请检查浏览器存储后重试保存。");
        return "failed";
    });
    return writing;
}
el("saveLocal").onclick=()=>{
    if(vault&&(vault.copy===null||vault.retry)){vault.active=true;persist();}
};
el("restoreLocal").onclick=async()=>{
    const store=vault, previous=book;
    if(!store||store.active||!store.copy)return;
    try{
        const entries=await decryptCopy(store.copy,store.key);
        if(conflict(store)||book!==previous||store.active)return;
        if((book.length||store.retry)&&!confirm("副本有 "+entries.length+" 项。恢复会替换本页 "+book.length+
            " 项，未保存的更改会丢失。建议先取消并导出本页备份。确认替换吗？"))return;
        book=entries;store.saved=book;bookFocus=null;store.active=true;store.retry=false;displayBook();
        storageStatus("已恢复，后续更改自动保存。");
    }catch{if(store===vault)storageStatus("无法验证此副本，未覆盖本页。");}
};
el("eraseLocal").onclick=async()=>{
    const store=vault, copy=store?.copy;
    if(!store||!confirm("删除此访问码的本机副本并关闭保存？本页暂时保留。"))return;
    try{
        await bookWrite(()=>{
            if(conflict(store)||store.copy!==copy)return;
            localStorage.removeItem(store.slot);
            store.active=false;store.copy=null;store.saved=null;store.retry=false;
            storageStatus("已删除副本并关闭保存。");
        });
    }catch{if(store===vault)storageStatus("删除未确认，请检查浏览器存储。");}
};
el("storageLink").onclick=()=>{openPage("memory");el("vault").scrollIntoView();};
// Portable files contain only authenticated, bounded book rows. They never
// carry a grant, an origin-bound key, a conversation or an executable plan.
const bookHeader=encode("BIANBOOK1"), fileLimit=100*1024;
async function fileKey(password,salt,usage){
    const source=await crypto.subtle.importKey("raw",encode(password),"PBKDF2",false,["deriveKey"]);
    return crypto.subtle.deriveKey({name:"PBKDF2",hash:"SHA-256",salt,iterations:600000},
        source,{name:"AES-GCM",length:256},false,[usage]);
}
function portableRows(rows){
    if(!Array.isArray(rows)||!rows.length||rows.length>100)throw Error();
    return rows.map(row=>{
        const {kind,text,due}=row;
        if(Object.keys(row).length!==3||!["notes","queue"].includes(kind)||
           typeof text!=="string"||!text.trim()||text.length>120||
           (due!==null&&(kind!=="queue"||!Number.isSafeInteger(due)||due<1||due>8640000000000000))||
           /[a-z0-9_-]{43}|bearer\s+\S|-----BEGIN .*PRIVATE KEY|(?:密钥|访问码|api[_-]?key|token)\s*[:：=]\s*\S/i.test(text))
            throw Error();
        return {kind,text,due};
    });
}
async function sealBook(rows,password){
    const salt=crypto.getRandomValues(new Uint8Array(16)),iv=crypto.getRandomValues(new Uint8Array(12));
    const key=await fileKey(password,salt,"encrypt");
    const data=await crypto.subtle.encrypt({name:"AES-GCM",iv,additionalData:bookHeader},key,
        encode(JSON.stringify(portableRows(rows))));
    const blob=new Blob([bookHeader,salt,iv,data],{type:"application/octet-stream"});
    if(blob.size>fileLimit)throw Error();
    return blob;
}
async function openBookFile(file,password){
    const n=bookHeader.length;
    if(!file||file.size<=n+44||file.size>fileLimit)throw Error();
    const bytes=new Uint8Array(await file.arrayBuffer());
    if(!bookHeader.every((b,i)=>bytes[i]===b))throw Error();
    const key=await fileKey(password,bytes.slice(n,n+16),"decrypt");
    const data=await crypto.subtle.decrypt({name:"AES-GCM",iv:bytes.slice(n+16,n+28),
        additionalData:bookHeader},key,bytes.slice(n+28));
    return portableRows(JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(data)));
}

const fileDialog=el("bookFile");
let fileSession=null;
function clearFileInputs(){
    for(const id of ["bookPassword","bookRepeat","bookSource"])el(id).value="";
}
function closeBookFile(){
    fileSession=null;
    clearFileInputs();
    el("fileDetails").open=false;
    el("fileRows").replaceChildren();
    for(const id of ["fileHint","fileCurrent"])el(id).textContent="";
    fileDialog.close();
}
el("fileCancel").onclick=closeBookFile;
fileDialog.oncancel=event=>{event.preventDefault();closeBookFile();};
function bookCounts(rows){
    const tasks=rows.filter(row=>row.kind==="queue").length;
    return "便签 "+(rows.length-tasks)+" 条，待办 "+tasks+" 条（含计时 "+rows.filter(row=>row.due).length+" 条）";
}
function startBookFile(exporting){
    if(!state?.software||fileSession)return;
    const drafts=["memo","todo"].filter(id=>el(id).value.trim()).length;
    const saved=vault?.saved||[];
    const unsaved=book.filter(r=>!saved.includes(r)).length;
    const removed=saved.filter(r=>!book.includes(r)).length;
    const current="本页"+bookCounts(book)+"。"+(unsaved?"其中 "+unsaved+" 项未保存。":"")+
        (removed?"另有 "+removed+" 项旧记录已更改或移除，尚未保存。":"")+
        (drafts?"\n另有 "+drafts+" 个未提交的输入框，不会备份或改动。":"");
    const hiddenCopy=vault?.copy!=null&&!vault.active;
    fileSession={exporting,rows:book,store:vault,copy:vault?.copy,view:state.view};
    el("fileStatus").textContent="";
    el("fileTitle").textContent=exporting?"导出加密备份":"预览加密备份";
    el("fileCurrent").textContent=current+(hiddenCopy?"\n还有未载入或保存失败前的副本。文件只含本页列表，导入前请先恢复副本或重试保存。":"");
    el("fileHelp").textContent=exporting?
        "仅导出上述列表，含未保存项。请先排除密钥等私密凭证。用至少 12 字的独立长口令，勿用访问码。口令遗失无法找回，请与文件分开保管。":
        "仅在本机解密。请使用本人备份，核对后再追加。不会替换已有项目，已到期的提醒只显示状态。";
    el("chooseFile").hidden=exporting;
    el("repeatPassword").hidden=!exporting;
    el("fileInputs").hidden=el("filePrepare").hidden=false;
    el("fileDetails").hidden=el("fileCommit").hidden=true;
    el("filePrepare").textContent=exporting?"加密并下载":"解密预览";
    el("filePrepare").disabled=exporting&&!book.length;
    if(el("filePrepare").disabled)badge("fileHint","本页列表为空。如有浏览器副本，请先恢复。","warn");
    fileDialog.showModal();
}
el("exportBook").onclick=()=>startBookFile(true);
el("importBook").onclick=()=>startBookFile(false);

// Recheck software access as for a local tool. Only the ordinary state request
// crosses the network. A closed or superseded dialog cannot use a late response.
function sameBook(s){
    return s===fileSession&&fileDialog.open&&state?.software&&state.view===s.view&&
        book===s.rows&&vault===s.store&&vault?.copy===s.copy;
}
async function authorizeBook(s){
    if(!sameBook(s))throw Error();
    const auth=await send({op:"state"});
    if(!sameBook(s)||!auth?.software||auth.view!==s.view||auth.actions?.chat!=="")throw Error();
}
function previewBook(s,rows){
    const extra=[];
    let duplicate=0,conflict=0;
    for(const row of rows){
        const same=entry=>entry.kind===row.kind&&entry.text===row.text;
        const exact=entry=>same(entry)&&entry.due===row.due;
        let status="追加";
        if(book.some(exact)||extra.some(exact)){status="重复，跳过";duplicate++;}
        else if(book.some(same)){
            const due=book.find(same).due;
            status="时间冲突，保留本页（"+(due?new Date(due).toLocaleString("zh-CN"):"未计时")+"）";
            conflict++;
        }
        else extra.push(row);
        const li=document.createElement("li");
        li.textContent=status+" · "+bookName(row.kind)+" · "+row.text+
            (row.due?" · "+(row.due<=Date.now()?"已到期 ":"")+new Date(row.due).toLocaleString("zh-CN"):"");
        el("fileRows").append(li);
    }
    const reason=!vault?"无法使用此浏览器的加密存储。":
        vault.copy!==null&&!vault.active?"请先恢复本机副本或重试保存。":
        !navigator.locks?"请使用支持网页锁的新版浏览器。":
        book.length+extra.length>100?"合计超过 100 项，未导入。":
        !extra.length?"没有可追加项。":"";
    badge("fileHint","备份含"+bookCounts(rows)+"。\n可追加 "+extra.length+" 项，重复 "+duplicate+
        " 项，时间冲突 "+conflict+" 项。重复和冲突都跳过。\n"+
        (reason||"确认后将本页全部内容一起加密保存到当前码，后续更改自动保存。"),reason?"warn":"");
    el("fileDetails").hidden=false;
    el("fileInputs").hidden=el("filePrepare").hidden=true;
    if(!reason){
        s.next=[...book,...extra];
        el("fileCommit").disabled=false;
        el("fileCommit").hidden=false;
    }
}
async function commitBook(s){
    const store=s.store;
    const copy=await encryptedCopy(store,s.next);
    await authorizeBook(s);
    // Never queue an already-authorized import behind another tab.
    await navigator.locks.request("bian-book-write",{ifAvailable:true},lock=>{
        if(!lock||!sameBook(s)||localStorage.getItem(store.slot)!==s.copy)throw Error();
        // One atomic storage write. No in-memory replacement on quota failure.
        localStorage.setItem(store.slot,copy);
        if(localStorage.getItem(store.slot)!==copy)throw Error();
        store.copy=copy;store.active=true;store.retry=false;store.saved=book=s.next;
        appliedDraft="";bookFocus=null;
        displayBook();
        storageStatus("已导入并加密保存，后续更改自动保存。");
        closeBookFile();
        badge("fileStatus","已追加 "+(book.length-s.rows.length)+" 项。请核对便签、待办与时间。");
    });
}
el("fileCommit").onclick=async()=>{
    const s=fileSession;
    if(!s?.next||el("fileCommit").disabled)return;
    el("fileCommit").disabled=true;
    badge("fileHint","正在核验并保存…");
    try{await commitBook(s);}
    catch(error){
        if(s!==fileSession)return;
        if(error===401){logout(failures[401]);return;}
        badge("fileHint","未导入。请检查授权、存储空间和其他页面的更改，再重新预览。","warn");
    }
};
el("filePrepare").onclick=async()=>{
    const s=fileSession;
    if(!s||el("filePrepare").disabled||s.next)return;
    const password=el("bookPassword").value,source=el("bookSource").files[0];
    const matches=password===el("bookRepeat").value;
    el("bookPassword").value=el("bookRepeat").value="";
    if(!password||s.exporting&&(!matches||Array.from(password.trim()).length<12||
        password.includes(token)||/^[a-z0-9_-]{43}$/i.test(password.trim()))){
        badge("fileHint","请检查口令。导出时两次输入须相同，至少 12 字，不能含访问码。","warn");return;
    }
    if(!s.exporting&&(!source||source.size>fileLimit)){
        badge("fileHint","请选择不超过 100 KiB 的备份文件。","warn");return;
    }
    el("filePrepare").disabled=true;
    el("fileInputs").hidden=true;
    badge("fileHint","正在本机处理…");
    try{
        await writing;
        if(!sameBook(s))throw Error();
        const result=s.exporting?await sealBook(s.rows,password):await openBookFile(source,password);
        await authorizeBook(s);
        if(!s.exporting){clearFileInputs();previewBook(s,result);return;}
        const link=document.createElement("a");
        link.href=URL.createObjectURL(result);
        link.download="bian-"+Date.now()+".bian";
        try{link.click();}finally{setTimeout(()=>URL.revokeObjectURL(link.href),10000);}
        closeBookFile();
        badge("fileStatus","已请求下载。换码前请确认文件已存到本机，再点「预览与导入」核对后取消。");
    }catch(error){
        if(s!==fileSession)return;
        if(error===401){logout(failures[401]);return;}
        el("filePrepare").disabled=false;
        el("fileInputs").hidden=false;
        badge("fileHint",s.exporting?"未导出。请检查授权、列表变化和疑似凭据，重新打开后再试。":
            "无法验证。请检查口令、文件、授权和列表状态。未更改本页。","warn");
    }
};

let recoverBusy=false;
function clearRecovery(note=""){
    for(const id of ["recoverToken","recoverPassword","recoverRepeat"])el(id).value="";
    el("recoverLocal").open=false;
    badge("recoverNote",note);
}
el("recoverCancel").onclick=()=>clearRecovery("已取消，未导出，原浏览器数据未被修改。");
el("recoverLocal").ontoggle=()=>{
    if(!el("recoverLocal").open)for(const id of ["recoverToken","recoverPassword","recoverRepeat"])el(id).value="";
};
el("recoverForm").onsubmit=async e=>{
    e.preventDefault();
    if(recoverBusy||!el("panel").hidden)return;
    const oldCode=el("recoverToken").value.trim();
    const password=el("recoverPassword").value;
    const repeat=el("recoverRepeat").value;
    for(const id of ["recoverToken","recoverPassword","recoverRepeat"])el(id).value="";
    if(!/^[A-Za-z0-9_-]{43}$/.test(oldCode)){
        badge("recoverNote","请填写本人持有的 43 位旧软件码。若已遗失旧码，本机密文无法恢复。","hint warn");return;
    }
    if(!password||password!==repeat||Array.from(password.trim()).length<12||
       password.includes(oldCode)||/^[a-z0-9_-]{43}$/i.test(password.trim())){
        badge("recoverNote","请检查独立备份口令：两次输入须相同，至少 12 字，不能含访问码。原浏览器数据未被修改。","hint warn");return;
    }
    recoverBusy=true;
    el("recoverExport").disabled=true;
    badge("recoverNote","正在本机解锁旧副本，不会联网…","hint");
    try{
        const {key,slot}=await deriveVault(oldCode);
        const copy=localStorage.getItem(slot);
        if(copy===null){
            badge("recoverNote","此浏览器未找到该旧码对应的本机副本。若未曾开启保存、已清理站点数据或更换了浏览器，则无法恢复。","hint warn");return;
        }
        let entries;
        try{entries=await decryptCopy(copy,key);}
        catch{badge("recoverNote","无法用此旧码在本机解密副本，原浏览器数据未被修改。","hint warn");return;}
        if(!entries.length){
            badge("recoverNote","该旧码的本机副本为空，没有可导出的便签或待办，原浏览器数据未被修改。","hint warn");return;
        }
        let blob;
        try{blob=await sealBook(entries,password);}
        catch{badge("recoverNote","未导出。副本中可能含疑似凭据或格式异常，原浏览器数据未被修改。","hint warn");return;}
        const link=document.createElement("a");
        link.href=URL.createObjectURL(blob);
        link.download="bian-recover-"+Date.now()+".bian";
        try{link.click();}finally{setTimeout(()=>URL.revokeObjectURL(link.href),10000);}
        badge("recoverNote","已在本机导出加密备份（"+bookCounts(entries)+"），未联网、未登录、未改动原浏览器副本。请用新软件码登录后，在「记忆 → 换码前备份 → 预览与导入」中核对导入。","hint");
    }catch{
        badge("recoverNote","浏览器无法在本机解锁副本，未导出，原浏览器数据未被修改。","hint warn");
    }finally{
        recoverBusy=false;
        el("recoverExport").disabled=false;
    }
};

const armed=new WeakSet();
function displayBook(){
    for(const timer of timers)clearTimeout(timer);
    timers.clear();el("alarm").hidden=true;
    for(const id of ["queue","notes"])el(id).replaceChildren();
    for(const row of book){
        const {text,kind,due}=row;
        const item=document.createElement("li"),label=document.createElement("span"),remove=document.createElement("button");
        const overdue=due&&due<=Date.now();
        label.textContent=(due?(overdue?"已到期":new Date(due).toLocaleString("zh-CN"))+" · ":"")+text;
        remove.textContent=kind==="notes"?"删除":due&&!overdue?"取消":"完成";
        remove.onclick=()=>{bookFocus=null;book=book.filter(entry=>entry!==row);displayBook();persist();};
        item.append(label,remove);el(kind).append(item);
        if(overdue&&armed.delete(row)){
            el("alarm").hidden=!el("tasks").hidden;el("alarm").textContent="有提醒到期，去任务查看";
        }else if(due&&!overdue){
            armed.add(row);
            timers.add(setTimeout(displayBook,Math.min(Math.max(1,due-Date.now()),2147483647)));
        }
    }
}
function addItem(kind,id,due=null){
    const text=el(id).value.trim();
    if(!text)return;
    if(book.length>=100){storageStatus("已达 100 项上限，请先整理。");return;}
    bookFocus=null;book=[...book,{text,kind,due}];el(id).value="";
    displayBook();persist();
}
el("jot").onsubmit=e=>{e.preventDefault();addItem("notes","memo");};
el("forget").onclick=()=>{
    switchOff();render(state);refresh();
    el("messages").replaceChildren();lastReply="";window.speechSynthesis?.cancel();
    el("forget").textContent="已清空本页对话";
};
el("schedule").onsubmit=e=>{
    e.preventDefault();
    const delay=el("minutes").valueAsNumber*60000;
    if(delay>=60000&&delay<=5940000)addItem("queue","todo",Date.now()+delay);
};
el("noTimer").onclick=()=>addItem("queue","todo");
el("alarm").onclick=()=>{el("alarm").hidden=true;openPage("tasks");};
let lastReply="",lastProvider=null,recognition=null;
const voiceNote=text=>badge("voiceNote",text);
function stopListening(){
    if(recognition){const old=recognition;recognition=null;old.abort();}
    el("listen").textContent="听写";
}
el("listen").onclick=async()=>{
    if(recognition){stopListening();voiceNote("听写已取消");return;}
    const Speech=window.SpeechRecognition||window.webkitSpeechRecognition;
    const stamp=generation;
    try{
        if(!Speech?.available||!("processLocally" in Speech.prototype))throw Error();
        const status=await Speech.available({langs:["zh-CN"],processLocally:true});
        if(stamp!==generation||el("home").hidden||recognition)return;
        if(status!=="available")throw Error();
        const rec=new Speech();
        rec.lang="zh-CN";rec.processLocally=true;rec.continuous=false;rec.interimResults=false;
        if(rec.processLocally!==true)throw Error();
        rec.onresult=e=>{
            if(recognition!==rec)return;
            el("text").value=e.results[0][0].transcript.slice(0,180);
            voiceNote("请核对后发送");
        };
        rec.onerror=()=>{if(recognition===rec)voiceNote("听写不可用，请检查权限");};
        rec.onend=()=>{if(recognition===rec){recognition=null;el("listen").textContent="听写";}};
        rec.start();recognition=rec;el("listen").textContent="取消";voiceNote("本机听写中…");
    }catch{if(stamp===generation)voiceNote("缺少本地中文听写，请用键盘");}
};
el("read").onclick=()=>{
    const voice=window.speechSynthesis?.getVoices().find(v=>v.localService&&/^zh/i.test(v.lang));
    if(!voice||!lastReply){voiceNote(!lastReply?"暂无回复":"未找到本机中文语音");return;}
    const speech=new SpeechSynthesisUtterance(lastReply);
    speech.voice=voice;speech.lang=voice.lang;
    speech.onerror=()=>voiceNote("朗读中断或不可用");
    speech.onstart=()=>voiceNote("本机朗读中");
    speech.onend=()=>voiceNote("朗读结束");
    window.speechSynthesis.cancel();window.speechSynthesis.speak(speech);
};
el("mute").onclick=()=>{window.speechSynthesis?.cancel();voiceNote("已取消本机朗读");};

const small=el("companion");
let pip,drag=null,opening=false;
function avatar(real){
    document.body.classList.toggle("real",real);small.classList.toggle("real",real);
    el("human").setAttribute("aria-pressed",real);
    el("miniature").setAttribute("aria-pressed",!real);
    small.querySelector("#swap").textContent=real?"Q 版":"真人";
}
el("miniature").onclick=()=>avatar(false);
el("human").onclick=()=>avatar(true);
el("swap").onclick=()=>avatar(!document.body.classList.contains("real"));
function fold(){
    small.hidden=true;document.body.append(small);
    const old=pip;pip=null;old?.close();
    el("float").textContent="◱ 小窗";
}
el("fold").onclick=fold;
el("float").onclick=async()=>{
    if(opening)return;
    if(!small.hidden){fold();return;}
    opening=true;
    const stamp=generation;
    try{
        const win=await window.documentPictureInPicture.requestWindow({width:270,height:345});
        if(stamp!==generation){win.close();return;}
        pip=win;
        // PiP's about:blank document may never load a cloned link. Use the
        // stylesheet already loaded from this origin, or fall back in-page.
        const source=document.querySelector("link[rel=stylesheet]").sheet;
        const sheet=new win.CSSStyleSheet();
        sheet.replaceSync(Array.from(source.cssRules,rule=>rule.cssText).join("\n"));
        win.document.adoptedStyleSheets=[sheet];
        win.document.body.className="floating";
        el("windowNote").textContent="陪伴小窗 · 拖动标题栏调整位置";
        win.document.body.append(small);
        small.hidden=false;
        if(small.querySelector(".portrait").offsetHeight<40)throw Error();
        win.addEventListener("pagehide",()=>{if(pip===win)fold();},{once:true});
    }catch{
        if(stamp!==generation)return;
        fold();
        el("windowNote").textContent="页内小窗 · 拖动左侧手柄";
    }finally{opening=false;}
    small.hidden=false;if(!pip)resize(0);el("float").textContent="收起小窗";
};
function inlineBottom(){
    if(innerWidth>700)return innerHeight;
    const limit=document.querySelector(el("home").hidden?"nav":".chips").getBoundingClientRect().top;
    return Math.min(innerHeight,limit-6);
}
function position(x,y){
    small.style.left=Math.max(0,Math.min(x,innerWidth-small.offsetWidth))+"px";
    small.style.top=Math.max(0,Math.min(y,inlineBottom()-small.offsetHeight))+"px";
}
el("drag").onpointerdown=e=>{
    e.target.setPointerCapture(e.pointerId);
    drag=[e.clientX-small.offsetLeft,e.clientY-small.offsetTop];
};
el("drag").onpointermove=e=>{if(drag)position(e.clientX-drag[0],e.clientY-drag[1]);};
el("drag").onlostpointercapture=()=>{drag=null;};
function resize(delta){
    if(pip||small.hidden)return;
    const mobile=innerWidth<=700;
    const width=Math.min(innerWidth,380,mobile?innerWidth*.48:380,
        Math.max(mobile?144:224,small.offsetWidth+delta));
    small.style.width=width+"px";small.style.height=Math.min(width*1.28,Math.max(110,inlineBottom()-(mobile?98:0)))+"px";
    position(small.offsetLeft,small.offsetTop);
}
el("larger").onclick=()=>resize(40);
el("smaller").onclick=()=>resize(-40);
window.addEventListener("resize",()=>resize(0));
if(window.ResizeObserver)new ResizeObserver(()=>resize(0)).observe(document.querySelector(".dock"));
function resetPage(){
    switchOff();resetStorage();thread="";fold();stopListening();openPage("home");window.speechSynthesis?.cancel();
    for(const timer of timers)clearTimeout(timer);
    timers.clear();lastReply="";
    for(const id of ["queue","notes","cost","pcNote","note","route","headline","alarm"])el(id).replaceChildren();
    el("alarm").hidden=true;
    el("memo").value=el("todo").value="";
    el("forget").textContent="清空本页对话";
    voiceNote("只聊天，不执行操作");
}
