"use strict";
const el = id => document.getElementById(id);
const pcNames = {ready:"本机模型可选", restricted:"未授权", offline:"离线", disabled:"未启用", incompatible:"需要升级", unknown:"未核实",
    unpaired:"未配对", paired:"已配对", no_device:"桥在线"};
const labels = {gateway:"云端 · 本地规则", gateway_model:"云端 · 模型回答，非操作回执", windows_model:"电脑 · 模型回答，非操作回执"};
let thread="", token = "", state = null, generation = 0, poll = 0, pending = false, sequence = 0, brakeSequence = 0;
const failures = {400:"请求格式有误。",401:"访问码无效、已过期或已撤销，请重新连接。",
    403:"访问来源不匹配。",409:"连接已变化或请求重复，未重发。请刷新核对。",
    429:"上次请求尚未结束，未排队。",503:"当前无法核验请求，请稍后检查。"};
async function send(data) {
    const controller = new AbortController();
    const deadline = setTimeout(()=>controller.abort(), data.op==="state"?3500:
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
    resetPage();
    token=""; generation++; poll++; sequence++; pending=false; state=null;
    for (const name of ["text","words","token"]) el(name).value="";
    el("messages").replaceChildren();
    el("receipt").textContent="尚未发送操作";
    el("receipt").className="";
    el("brakeReceipt").hidden=true;
    el("brakeReceipt").textContent="";
    el("usePc").checked=false;
    el("loginNote").textContent=note||"访问码只在本页内存中使用。请勿输入设备密钥。";
    el("loginNote").className=note?"hint warn":"hint";
    el("links").hidden=el("float").hidden=el("panel").hidden=el("logout").hidden=true;
    el("login").hidden=false;
}
function badge(id,text,css="") {
    el(id).textContent=text;
    el(id).className=css;
}
function controls() {
    for(const op of ["volume","battery","speak","silence","stop","chat"]){
        const button=el(op==="chat"?"ask":op);
        const reason=state?.actions?.[op]??"网关未连接或版本不兼容";
        button.disabled=reason!=="" || (pending && !["stop","silence"].includes(op));
        button.title=reason;
    }
    for(const b of document.querySelectorAll(".chips button")) b.disabled=el("ask").disabled;
}
function render(s) {
    if (!s || s.windows!==state?.windows) el("usePc").checked=false;
    if (state && (!s || state.view!==s.view)) badge("receipt","设备会话已变化，先前的读数已失效。");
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
        badge("model","软件会话 · "+(s.model?"网关本地模型保留最近两轮，闲置 15 分钟失效。":"网关仅基础问答，未配置本地模型。"));
    }
    el("permission").hidden=!s?.windows;
    controls();
}
function bubble(text,source) {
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
    const box=el("messages");
    box.append(div);
    while(box.childElementCount>40) box.firstChild.remove();
    box.scrollTop=box.scrollHeight;
}
async function refresh(login=false) {
    if(!token) return;
    const stamp=++poll;
    try {
        const s=await send({op:"state"});
        if(stamp!==poll)return;
        render(s);
        if(login){
            el("login").hidden=true;
            el("links").hidden=el("float").hidden=el("logout").hidden=el("panel").hidden=false;
            bubble("我在。想聊什么？",labels.gateway);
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
    const start=generation, seq=op==="stop"?++brakeSequence:++sequence;
    const data={op,id:crypto.randomUUID().replaceAll("-",""),view:state.view};
    if(text)data.text=text;
    if(op==="chat"){
        stopListening();
        if(el("usePc").checked && state.windows)data.windows=state.windows;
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
        const result=await send(data);
        if(start!==generation)return;
        if(op==="chat")bubble(data.view===state?.view?result.message:"连接已变化，结果未知，未补发。",labels[result.via]||"云端");
        else if(op==="stop"){
            if(seq===brakeSequence)badge("brakeReceipt","上次制动请求 · "+result.message);
        } else if(seq===sequence && data.view===state?.view)badge("receipt",result.message,["unknown","unavailable"].includes(result.outcome)?"warn":"");
    } catch(code) {
        if(start!==generation)return;
        if(code===401){logout(failures[code]);return;}
        const note=failures[code]||"未获得结果，不会自动重发。请核对设备。";
        if(op==="chat")bubble(note,"云端");
        else if(op==="stop"){
            if(seq===brakeSequence)badge("brakeReceipt","制动未确认。"+note);
        } else if(seq===sequence)badge("receipt",note,"warn");
    } finally {
        if(start===generation){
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
    if(!token)return;
    el("loginNote").textContent="正在核验设备授权…";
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

// Ephemeral, deliberately independent of the Hub and model.
const timers=new Set();
function addItem(list,text,action){
    const item=document.createElement("li");
    const label=document.createElement("span");
    label.textContent=text;
    const remove=document.createElement("button");
    remove.textContent=action;
    remove.onclick=()=>{item.remove();};
    item.append(label,remove);el(list).append(item);
    return {label,remove};
}
el("jot").onsubmit=e=>{
    e.preventDefault();
    if(el("memo").value.trim())addItem("notes",el("memo").value.trim(),"删除");
    el("memo").value="";
};
el("forget").onclick=()=>{
    thread=crypto.randomUUID().replaceAll("-","");
    el("messages").replaceChildren();lastReply="";window.speechSynthesis?.cancel();
    el("forget").textContent="已清空本页对话";
};
el("schedule").onsubmit=e=>{
    e.preventDefault();
    const title=el("todo").value.trim(), delay=el("minutes").valueAsNumber*60000;
    if(!title||!(delay>=60000&&delay<=5940000))return;
    el("todo").value="";
    const stamp=new Date(Date.now()+delay).toLocaleTimeString("zh-CN");
    const {label,remove}=addItem("queue",stamp+" · "+title,"取消");
    const timer=setTimeout(()=>{
        timers.delete(timer);label.textContent="到时间了 · "+title;remove.textContent="完成";
        el("alarm").hidden=false;el("alarm").textContent="有提醒到期，去任务查看";
        remove.onclick=()=>{label.parentElement.remove();el("alarm").hidden=true;};
    },delay);
    remove.addEventListener("click",()=>{clearTimeout(timer);timers.delete(timer);});
};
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
function position(x,y){
    small.style.left=Math.max(0,Math.min(x,innerWidth-small.offsetWidth))+"px";
    small.style.top=Math.max(0,Math.min(y,innerHeight-small.offsetHeight))+"px";
}
el("drag").onpointerdown=e=>{
    e.target.setPointerCapture(e.pointerId);
    drag=[e.clientX-small.offsetLeft,e.clientY-small.offsetTop];
};
el("drag").onpointermove=e=>{if(drag)position(e.clientX-drag[0],e.clientY-drag[1]);};
el("drag").onlostpointercapture=()=>{drag=null;};
function resize(delta){
    if(pip||small.hidden)return;
    const width=Math.min(innerWidth,innerHeight/1.28,380,Math.max(224,small.offsetWidth+delta));
    small.style.width=width+"px";small.style.height=width*1.28+"px";
    position(small.offsetLeft,small.offsetTop);
}
el("larger").onclick=()=>resize(40);
el("smaller").onclick=()=>resize(-40);
window.addEventListener("resize",()=>resize(0));
function resetPage(){
    thread="";fold();stopListening();openPage("home");window.speechSynthesis?.cancel();
    for(const timer of timers)clearTimeout(timer);
    timers.clear();lastReply="";
    for(const id of ["queue","notes","cost","pcNote","note","route","headline","alarm"])el(id).replaceChildren();
    el("alarm").hidden=true;
    el("memo").value=el("todo").value="";
    el("forget").textContent="清空本页对话";
    voiceNote("只聊天，不执行操作");
}
