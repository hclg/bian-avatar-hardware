"use strict";
const el = id => document.getElementById(id);
const pcNames = {ready:"本机模型可选", restricted:"未授权", offline:"离线", disabled:"未启用", incompatible:"需要升级", unknown:"未核实",
    unpaired:"未配对", paired:"已配对", no_device:"桥在线"};
const labels = {gateway:"云端 · 本地规则", gateway_model:"云端 · 模型回答，非操作回执", windows_model:"电脑 · 模型回答，非操作回执"};
let thread="", token = "", state = null, generation = 0, poll = 0, pending = false, sequence = 0, brakeSequence = 0;
const failures = {400:"请求格式有误。",401:"访问码无效、已过期或已撤销。请核对软件码或向维护者领取新码，重新连接。",
    403:"访问来源不匹配。",409:"连接已变化或请求重复，未重发。请刷新核对。",
    429:"上次请求尚未结束，未排队。",503:"当前无法核验请求，请稍后检查。"};
async function send(data,controller=new AbortController()) {
    const chatLimit=state?.text_timeout;
    const deadline = setTimeout(()=>controller.abort(), data.op==="state"?3500:
        data.op==="chat"&&chatLimit>0&&chatLimit<=60?(Math.max(8,chatLimit)+6)*1000:
        ["silence","stop"].includes(data.op)?5000:70000);
    try {
        const r = await fetch("api", {method:"POST",credentials:"omit",cache:"no-store",redirect:"error",
            headers:{"Content-Type":"application/json","Authorization":"Bearer "+token},
            body:JSON.stringify(data),signal:controller.signal});
        if (!r.ok) throw r.status;
        return await r.json();
    } finally { clearTimeout(deadline); }
}
function logout(note="") {
    finishWait();
    resetPage();
    token=""; generation++; poll++; sequence++; pending=false; state=null;
    for (const name of ["text","words","token"]) el(name).value="";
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
            thread=data.thread;poll++;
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
function routing(s){
    const why={pc:"电脑优先 · 已核对",offline:"电脑离线 · 网关接续",
        model_offline:"电脑模型未连接 · 网关接续",expired:"授权已失效 · 请关闭后重新选择"};
    const button=el("automatic");
    button.hidden=!permit&&!s?.offer;
    button.disabled=changing||(!permit&&pending);
    button.textContent=permit?"关闭自动":"自动切换";
    el("permission").hidden=!!permit||!s?.windows;
    const info=!s?"连接中断，未重发":permit?(why[s.auto_mode]||"正在复核授权"):
        autoNotice||(s.offer?"默认网关 · 可选本次会话电脑优先":"");
    badge("routeState",info);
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
        const result=await send({op:"prefer",view:state.view,offer:offered.offer,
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
    el("topicOpen").disabled=changing||pending;
    for(const op of ["volume","battery","speak","silence","stop","chat"]){
        const button=el(op==="chat"?"ask":op);
        const reason=state?.actions?.[op]??"网关未连接或版本不兼容";
        button.disabled=reason!=="" || (pending && !["stop","silence"].includes(op)) ||
            (op==="chat" && (changing||!!permit&&!state?.route));
        button.title=reason;
    }
    el("automatic").disabled=changing||(!permit&&pending);
    for(const b of document.querySelectorAll(".chips button")) b.disabled=el("ask").disabled;
}
function render(s) {
    if (!s || s.windows!==state?.windows) el("usePc").checked=false;
    if (state && (!s || state.view!==s.view)) badge("receipt","设备会话已变化，先前的读数已失效。");
    if(topic.open&&(!s||s.view!==state?.view||!s.continuation&&state?.continuation))withdraw();
    state=s;
    const u=s?.usage;
    el("cost").textContent=u?`${u.turns} 轮 · ${u.calls} 次调用 · 已知费用 ${u.known}（含 ${u.estimated} 次估算），未定价 ${u.unpriced} 次。`:"当前统计不可用。";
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
        badge("model",s.model?"网关问答 · 参考近两轮，闲置 15 分钟失效。刷新会退出。":"网关仅基础问答，未配置本地模型。");
    }
    routing(s);
    controls();
}
function bubble(text,source,draft) {
    el("forget").textContent="清空本页对话";
    const div=document.createElement("div");
    if (!source) div.className="mine";
    else {
        const title=document.createElement("small");
        title.textContent=source;div.append(title);
    }
    if(source)lastReply=text;
    if(text.length>40)div.classList.add("long");
    const msg=document.createElement("span");
    msg.textContent=text;div.append(msg);
    if(draft){
        const recover=document.createElement("button");
        recover.className="recover";
        recover.textContent="取回原文";
        recover.onclick=()=>{
            if(el("text").value){voiceNote("请先处理当前草稿");return;}
            el("text").value=draft;el("text").focus();
            voiceNote("已取回，核对后再发送");
        };
        div.append(recover);
    }
    const box=el("messages");
    box.append(div);
    while(box.childElementCount>40) box.firstChild.remove();
    box.scrollTop=box.scrollHeight;
}
let waiting=null;
function finishWait(){
    if(!waiting)return;
    clearInterval(waiting.timer);
    waiting.controller.abort();
    waiting=null;
    el("waiting").hidden=true;
    el("progress").textContent="";
}
function beginWait(){
    const since=performance.now();
    const update=()=>{
        const seconds=Math.floor((performance.now()-since)/1000);
        badge("progress","正在等待回复 · "+seconds+" 秒"+(el("text").value?
            " · 草稿未发送、未排队":seconds>=8?" · 无需重复发送":""));
    };
    waiting={controller:new AbortController(),timer:setInterval(update,1000)};
    el("waiting").hidden=false;
    el("text").oninput=()=>{if(waiting)update();};
    update();
    return waiting.controller;
}
el("endWait").onclick=()=>{
    if(!waiting)return;
    switchOff();
    bubble("已停止等待并开始新对话。网关可能仍在处理，迟到回复不会显示。草稿未发送。","本页");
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
        if(login){
            el("login").hidden=true;
            el("links").hidden=el("float").hidden=el("logout").hidden=el("panel").hidden=false;
            bubble("我在。想聊什么？","彼岸");
            initStorage();
        }
    } catch(code) {
        if(stamp!==poll)return;
        if(login||code===401) logout(failures[code]||"暂时无法连接，请检查网络和网关。");
        else render(null);
    }
}
async function action(op,text) {
    const urgent=op==="stop"||op==="silence";
    if(state?.actions?.[op]!==""||(!urgent&&pending))return;
    const session=thread, start=generation, seq=op==="stop"?++brakeSequence:++sequence;
    const data={op,id:crypto.randomUUID().replaceAll("-",""),view:state.view};
    if(text)data.text=text;
    if(op==="chat"){
        stopListening();
        if(changing||permit&&!state.route)return;
        if(permit&&/密码|口令|令牌|验证码|密钥|私密|私人记忆|审批|文件|password|bearer|api[_-]?key|secret|token|[a-z0-9_-]{32,}/i.test(text.replace(/\s/g,""))){
            voiceNote("疑似私密内容，未发送。请在本机处理。");return;
        }
        if(permit){voiceNote("只聊天，不执行操作");Object.assign(data,{permit,thread,route:state.route});}
        else if(el("usePc").checked && state.windows)data.windows=state.windows;
        if(state.software)data.thread=thread;
        el("usePc").checked=false;
        bubble(text);
        el("text").value="";
    } else if(op==="stop"){
        el("brakeReceipt").hidden=false;
        badge("brakeReceipt","正在请求制动，请现场确认。");
    } else badge("receipt","正在处理…");
    if(!urgent){pending=true;controls();}
    try {
        const result=await send(data,op==="chat"?beginWait():undefined);
        if(start!==generation)return;
        if(op==="chat"){
            if(session!==thread)return;
            if(data.view!==state?.view||typeof result?.message!=="string"||!result.message.trim()||
                !Object.hasOwn(labels,result.via)||!["replied","denied","unknown","unavailable"].includes(result.outcome))throw Error();
            const ok=result.outcome==="replied";
            bubble(result.message,ok?labels[result.via]:result.outcome==="denied"?"未执行":"未确认 · 未补发",
                ok?null:text);
        }
        else if(op==="stop"){
            if(seq===brakeSequence)badge("brakeReceipt","上次制动请求 · "+result.message);
        } else if(seq===sequence && data.view===state?.view)badge("receipt",result.message,["unknown","unavailable"].includes(result.outcome)?"warn":"");
    } catch(code) {
        if(start!==generation)return;
        if(code===401){logout(failures[code]);return;}
        const note=failures[code]||"未获得结果，不会自动重发。请核对设备。";
        if(op==="chat"){
            if(session!==thread)return;
            if(!failures[code]){
                switchOff();
                render(state);
                bubble("未取得有效回复，可能断线或超时。已开始新对话，未自动重发。","结果未知",text);
            }else bubble(note,"未确认",text);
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
for(const b of document.querySelectorAll(".chips button"))b.onclick=()=>action("chat",b.textContent);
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
let book=[], vault=null, writing=Promise.resolve();
const timers=new Set(), encode=s=>new TextEncoder().encode(s);
function storageStatus(note){
    for(const id of ["taskStorage","storageStatus"])badge(id,note);
    el("saveLocal").disabled=!vault||vault.copy!==null;
    el("eraseLocal").disabled=!vault||vault.copy===null;
    el("restoreLocal").disabled=!vault||vault.copy===null||vault.active;
}
function resetStorage(){
    vault=null;book=[];storageStatus("默认仅本页保留。");
}
async function initStorage(){
    const stamp=generation;
    resetStorage();
    try{
        const input=await crypto.subtle.importKey("raw",encode(token),"HKDF",false,["deriveKey","deriveBits"]);
        const params=purpose=>({name:"HKDF",hash:"SHA-256",salt:encode(location.origin),info:encode("bian-book-v1/"+purpose)});
        const key=await crypto.subtle.deriveKey(params("data"),input,{name:"AES-GCM",length:256},false,["encrypt","decrypt"]);
        const id=await crypto.subtle.deriveBits(params("slot"),input,128);
        if(generation!==stamp)return;
        const slot="bian.book."+Array.from(new Uint8Array(id),x=>x.toString(16).padStart(2,"0")).join("");
        const copy=localStorage.getItem(slot);
        vault={key,slot,copy,active:false};
        storageStatus(copy===null?"仅本页保留，尚未保存。":"有加密副本。请恢复或删除后再保存。");
    }catch{if(generation===stamp)storageStatus("浏览器无法加密保存，仅本页保留。");}
}
function conflict(store){
    if(store!==vault)return true;
    const current=localStorage.getItem(store.slot);
    if(current===store.copy)return false;
    store.copy=current;store.active=false;
    storageStatus("其他页面已更改副本，已暂停保存。请检查后恢复或重新保存。");return true;
}
function persist(){
    const store=vault;
    if(!store?.active)return;
    storageStatus("正在保存，请稍候…");
    const snapshot=encode(JSON.stringify(book));
    writing=writing.then(async()=>{
        if(store!==vault||!store.active)return;
        const iv=crypto.getRandomValues(new Uint8Array(12));
        const bytes=await crypto.subtle.encrypt({name:"AES-GCM",iv},store.key,snapshot);
        const copy=JSON.stringify([...iv,...new Uint8Array(bytes)]);
        if(conflict(store)||!store.active)return;
        localStorage.setItem(store.slot,copy);store.copy=copy;
        storageStatus("已加密保存在此浏览器，更改将自动保存。");
    }).catch(()=>{
        if(store!==vault)return;
        store.active=false;storageStatus("保存失败，仅本页的更改可能丢失。请检查浏览器存储。");
    });
}
el("saveLocal").onclick=()=>{
    if(vault&&vault.copy===null){vault.active=true;persist();}
};
el("restoreLocal").onclick=async()=>{
    const store=vault, previous=book;
    if(!store||store.active||!store.copy)return;
    if(book.length&&!confirm("恢复会替换本页便签和待办，继续吗？"))return;
    try{
        if(store.copy.length>400000)throw Error();
        const bytes=new Uint8Array(JSON.parse(store.copy));
        const raw=await crypto.subtle.decrypt({name:"AES-GCM",iv:bytes.slice(0,12)},store.key,bytes.slice(12));
        const entries=JSON.parse(new TextDecoder().decode(raw));
        if(!Array.isArray(entries)||entries.length>100||!entries.every(({kind,text,due})=>
            ["queue","notes"].includes(kind)&&typeof text==="string"&&text.length<=120&&
            (due===null||Number.isSafeInteger(due)&&due>0)))throw Error();
        if(conflict(store)||book!==previous)return;
        book=entries;store.active=true;displayBook();
        storageStatus("已恢复，后续更改自动保存。");
    }catch{if(store===vault)storageStatus("无法验证此副本，未覆盖本页。");}
};
el("eraseLocal").onclick=()=>{
    if(!vault||!confirm("删除此访问码的本机副本并关闭保存？本页暂时保留。"))return;
    try{
        if(conflict(vault))return;
        vault.active=false;
        localStorage.removeItem(vault.slot);vault.copy=null;
        storageStatus("已删除副本并关闭保存。");
    }catch{storageStatus("删除未确认，请检查浏览器存储。");}
};
el("storageLink").onclick=()=>{openPage("memory");el("vault").scrollIntoView();};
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
        remove.onclick=()=>{book=book.filter(entry=>entry!==row);displayBook();persist();};
        item.append(label,remove);el(kind).append(item);
        if(overdue){
            el("alarm").hidden=!el("tasks").hidden;el("alarm").textContent="有提醒到期，去任务查看";
        }else if(due){
            timers.add(setTimeout(displayBook,Math.min(Math.max(1,due-Date.now()),2147483647)));
        }
    }
}
function addItem(kind,id,due=null){
    const text=el(id).value.trim();
    if(!text)return;
    if(book.length>=100){storageStatus("已达 100 项上限，请先整理。");return;}
    book=[...book,{text,kind,due}];el(id).value="";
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
let lastReply="",recognition=null;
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
