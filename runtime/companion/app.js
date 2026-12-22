"use strict";
const el = id => document.getElementById(id);
const pcNames = {offline:"离线", disabled:"未启用", incompatible:"需要升级", unknown:"未核实",
    unpaired:"未配对", paired:"已配对", no_device:"桥在线"};
const labels = {gateway:"云端 · 本地规则", gateway_model:"云端 · 模型回答，非操作回执", windows_model:"电脑 · 模型回答，非操作回执"};
let token = "", state = null, generation = 0, poll = 0, pending = false, sequence = 0, brakeSequence = 0;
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
    el("panel").hidden=el("logout").hidden=true;
    el("login").hidden=false;
}
function badge(id,text,css="") {
    el(id).textContent=text;
    el(id).className=css;
}
function controls() {
    const s=state||{};
    for(const id of ["volume","battery"]) el(id).disabled=pending||!s.reads;
    el("speak").disabled=pending||!s.speak;
    el("silence").disabled=!s.device;
    el("stop").disabled=!s.stop;
    el("ask").disabled=pending||!state;
    for(const b of document.querySelectorAll(".chips button")) b.disabled=el("ask").disabled;
}
function render(s) {
    if (!s || s.windows!==state?.windows) el("usePc").checked=false;
    if (state && (!s || state.view!==s.view)) badge("receipt","设备会话已变化，先前的读数已失效。");
    state=s;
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
    el("permission").hidden=!s?.windows||s.model;
    controls();
}
function bubble(text,source) {
    const div=document.createElement("div");
    if (!source) div.className="mine";
    else {
        const title=document.createElement("small");
        title.textContent=source;div.append(title);
    }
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
            el("logout").hidden=el("panel").hidden=false;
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
    if(!state||(!urgent&&pending))return;
    const start=generation, seq=op==="stop"?++brakeSequence:++sequence;
    const data={op,id:crypto.randomUUID().replaceAll("-",""),view:state.view};
    if(text)data.text=text;
    if(op==="chat"){
        if(el("usePc").checked && state.windows && !state.model)data.windows=state.windows;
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
        if(op==="chat")bubble(result.message,labels[result.via]||"云端");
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
window.addEventListener("online",()=>refresh());
setInterval(()=>{if(!el("panel").hidden&&!document.hidden)refresh();},4000);
