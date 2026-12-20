import {useEffect,useState,useRef} from 'react'
import {createRoot} from 'react-dom/client'
import {Orbit,Phase} from './Orbit'
import {api,stream,Devices,Mode,Result,State,Task,unlock} from './api'
import {Activity,ArrowUp,AudioLines,BookHeart,ChevronRight,CirclePause,Focus,Headphones,History,LayoutList,MessageCircle,Mic,Monitor,Orbit as Spark,PanelRightClose,PanelRightOpen,Play,Settings2,SkipForward,Square,Volume1,Volume2,VolumeX,Copy,Maximize2,Minimize2,RefreshCw,Terminal,ArrowUpRight,Notebook,Calculator,Globe,Link2} from 'lucide-react'
import './style.css'

const nav=[['陪伴',Spark],['对话',MessageCircle],['任务',LayoutList],['设备',Monitor],['记忆',BookHeart],['设置',Settings2]] as const
type Page=typeof nav[number][0]
const modes=[['talk','陪伴',AudioLines],['focus','专注',Focus],['meeting','会议',Headphones]] as const
const phases={rest:'在你身边',listen:'正在听',think:'正在思考',speak:'正在说话',quiet:'安静陪伴'}
const labels={running:'构建中',passed:'构建通过',failed:'构建失败',unknown:'结果未知'}
const title=(t:Task)=>t.kind==='desktop'?'桌面应用':'机器人固件'
const clock=(t:number)=>new Date(t*1000).toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit',hour12:false})
const err=(e:unknown)=>e instanceof Error?e.message:'连接异常'
function Logo(){return <svg viewBox="0 0 40 40" className="logo" aria-hidden><defs><linearGradient id="mark" x2="1" y2="1"><stop stopColor="#6af6e3"/><stop offset="1" stopColor="#a996ff"/></linearGradient></defs><g fill="none" stroke="url(#mark)" strokeWidth="1.8">{[0,60,120].map(n=><ellipse key={n} cx="20" cy="20" rx="8" ry="17" transform={'rotate('+n+' 20 20)'}/>)}</g><circle fill="#80f9ec" cx="20" cy="20" r="3"/></svg>}
const offline=location.protocol==='file:'
function App(){
  const [page,setPage]=useState<Page>('陪伴'),[side,setSide]=useState(true)
  const [compact,setCompact]=useState(location.hash==='#mini')
  useEffect(()=>{document.title=compact?'彼岸 · 悬浮陪伴':'彼岸 · Bian OS'},[compact])
  const [s,setS]=useState<State>(),[devices,setDevices]=useState<Devices>()
  const [network,setNetwork]=useState('连接中'),[retry,setRetry]=useState(0)
  const [feedback,setFeedback]=useState(''),[draft,setDraft]=useState(''),[busy,setBusy]=useState('')
  const [alias,setAlias]=useState(''),[speaking,setSpeaking]=useState(false),[listening,setListening]=useState(false)
  const [still,setStill]=useState(localStorage.still==='true'),[light,setLight]=useState(localStorage.light==='true')
  const [partial,setPartial]=useState('')
  const [temp,setTemp]=useState(''),[confirm,setConfirm]=useState('')
  const input=useRef<HTMLInputElement>(null),feedbackTimer=useRef(0), mic=useRef<any>(null)
  const active=useRef<AbortController|null>(null), latest=useRef(s)
  latest.current=s
  const mode=s?.prefs.mode||'talk',rover=devices?.rover,local=!!s?.local&&!network
  const turn=s?.messages.at(-1),task=s?.tasks[0],running=s?.tasks.filter(t=>t.status==='running').length||0
  const phase:Phase=listening?'listen':busy?'think':speaking?'speak':mode==='talk'?'rest':'quiet'
  function toast(msg:string){setFeedback(msg);clearTimeout(feedbackTimer.current);feedbackTimer.current=window.setTimeout(()=>setFeedback(''),4700)}
  function stop(){window.speechSynthesis?.cancel();setSpeaking(false);mic.current?.abort();setListening(false)}
  function say(msg:string){
    const p=latest.current?.prefs
    if(!p?.voice||p.mode!=='talk'||!window.speechSynthesis||document.hidden)return
    stop()
    const u=new SpeechSynthesisUtterance(msg)
    u.lang='zh-CN';u.rate=1.04
    u.onstart=()=>setSpeaking(true);u.onend=u.onerror=()=>setSpeaking(false)
    speechSynthesis.speak(u)
  }
  function listen(){
    if(listening){mic.current?.stop();return}
    stop()
    const Speech=(window as any).SpeechRecognition||(window as any).webkitSpeechRecognition
    if(!Speech){toast('当前环境不支持语音识别，试试 Win + H 听写');input.current?.focus();return}
    if(!localStorage.speechOK){
      if(!window.confirm('使用浏览器语音识别，音频可能由浏览器的在线服务处理。识别文本会先填入输入框，由你确认发送。'))return
      localStorage.speechOK='1'
    }
    const r=new Speech();r.lang='zh-CN';r.interimResults=true
    r.onresult=(e:any)=>setDraft(e.results[0][0].transcript)
    r.onerror=(e:any)=>{if(e.error!=='aborted')toast('听写未完成。也可以按 Win + H 使用系统听写。')}
    r.onend=()=>{setListening(false);input.current?.focus()}
    mic.current=r;setListening(true);r.start()
  }
  useEffect(()=>{
    if(offline){setNetwork('离线预览 · 未连接本机 Hub');return}
    const ctrl=new AbortController(),{signal}=ctrl
    const sleep=(ms:number)=>new Promise(resolve=>setTimeout(resolve,ms))
    let rev=-1
    async function events(){
      while(!signal.aborted){
        try{
          const v=await api<State>('state?since='+rev,undefined,signal)
          if(signal.aborted)return
          setS(v);setNetwork('');rev=v.rev
          if(v.local&&v.prefs.mode==='talk'&&!document.hidden&&v.tasks.some(t=>t.delivery==='pending'&&Date.now()/1000-t.ended<300)){
            const result=await api<Result>('claim',{},signal)
            if(result.notice){toast(result.notice);say(result.notice)}
          }
        }catch(e){
          if(signal.aborted)return
          setNetwork(err(e));setDevices(undefined)
          if(err(e)==='auth')return
          await sleep(3000)
        }
      }
    }
    async function status(){
      while(!signal.aborted){
        try{const next=await api<Devices>('devices',undefined,signal);if(!signal.aborted)setDevices(next)}
        catch(e){setDevices(undefined);if(err(e)==='auth')return}
        await sleep(document.hidden?25000:6000)
      }
    }
    events();status()
    return ()=>ctrl.abort()
  },[retry])
  useEffect(()=>{setAlias(s?.prefs.alias||'')},[s?.prefs.alias])
  useEffect(()=>{if(mode!=='talk'||!s?.prefs.voice)stop()},[mode,s?.prefs.voice])
  useEffect(()=>{
    function key(e:KeyboardEvent){
      if(e.key==='Escape'){stop();setConfirm('');setTemp('')}
      if(e.ctrlKey&&e.key.toLowerCase()==='k'){e.preventDefault();setPage('陪伴');setTimeout(()=>input.current?.focus(),50)}
    }
    function visibility(){if(document.hidden)stop();else setRetry(x=>x+1)}
    addEventListener('keydown',key);document.addEventListener('visibilitychange',visibility)
    return ()=>{removeEventListener('keydown',key);document.removeEventListener('visibilitychange',visibility)}
  },[])
  async function update(op:string,value?:string|boolean,id?:string){
    try{await api('update',{op,value,id});setTemp('');setConfirm('');if(op==='alias')toast('称呼已保存')}
    catch(e){toast(err(e))}
  }
  async function chat(text:string){
    const message=text.trim()
    if(!message||active.current||!local)return
    stop();setDraft('');setBusy(message);setTemp('');setPartial('')
    const c=new AbortController();active.current=c
    try{
      const result=await stream(message,c.signal,setPartial)
      if(c.signal.aborted)return
      if(!result.ok||['急停','停下','停车'].includes(message))setTemp(result.reply||'未确认结果')
      else if(result.reply)say(result.reply)
    }catch(e){if(!c.signal.aborted){toast(err(e));setDraft(message)}}
    finally{active.current=null;setBusy('')}
  }
  async function action(message:string){
    try{const r=await api<Result>('action',{message});toast(r.reply||'未确认结果')}catch(e){toast(err(e))}
  }
  function change(m:Mode){stop();update('mode',m)}
  function mini(){
    if(!offline&&location.hash==='#mini'&&window.opener){window.close();return}
    if(!offline&&!compact&&window.innerWidth>680){
      const win=window.open(location.pathname+'#mini','bianMini','popup,width=390,height=530')
      if(win){win.focus();return}
    }
    setCompact(!compact);setPage('陪伴')
  }
  const greeting=offline?'本机服务暂未连接。你可以先看看桌面。':mode==='meeting'?'会议中，我会把提醒留在这里。':mode==='focus'?'安心忙吧。普通提醒先放在一边。':(s?.prefs.alias||'玄冥')+'，今天想聊点什么？'
  const current=busy?(partial||'让我想想…'):temp||turn?.reply||greeting
  const heading=busy||(!temp&&turn?.user)
  const modeButtons=<div className="modes">{modes.map(([m,label,Icon])=><button key={m} disabled={!local} aria-pressed={mode===m} onClick={()=>change(m)}><Icon/>{label}</button>)}</div>
  const composer=<form className="composer" onSubmit={e=>{e.preventDefault();chat(draft)}}>
     <button type="button" disabled={!local} className={listening?'active':''} onClick={listen} title="语音听写"><Mic/></button>
     <input ref={input} aria-label="和彼岸说话" value={draft} onChange={e=>setDraft(e.target.value)} maxLength={2000} placeholder={offline?'连接本机服务后可对话':!local?'仅本机可对话':listening?'正在听…':'跟彼岸说点什么…'} disabled={!local}/>
     {speaking||listening?<button type="button" onClick={stop} title="打断"><Square/></button>:null}
     {busy&&<button type="button" onClick={()=>{active.current?.abort();setTemp('已停止接收回复。')}} title="停止接收"><CirclePause/></button>}
     <button className="send" disabled={!local||!!busy||!draft.trim()} title="发送"><ArrowUp/></button>
  </form>
  const devicesUI=<div className="nodes">
    <div><i><Monitor/></i><div><b>我的电脑</b><small>{devices?'CPU '+Math.round(devices.pc.cpu)+'%   ·   内存 '+Math.round(devices.pc.ram)+'%':'等待状态'}</small></div><em className={devices?'online':''}/></div>
    <div><i className="bot"><span/></i><div><b>彼岸 Rover</b><small>{rover?.online?'v'+rover.version+'   ·   '+rover.rssi+' dBm':devices?'当前离线':offline?'状态未知':'正在连接'}</small></div><em className={rover?.online?'online':''}/></div>
  </div>
  const speaker=<button title={s?.prefs.voice?'关闭桌面朗读':'开启桌面朗读'} disabled={!local} aria-pressed={!!s?.prefs.voice} onClick={()=>update('voice',!s?.prefs.voice)}>{s?.prefs.voice?<Volume2/>:<VolumeX/>}</button>
  if(network==='auth')return <div className="auth"><Logo/><h2>连接彼岸</h2><p>远程端提供设备和任务概览。密钥仅在本次页面中使用。</p><form onSubmit={e=>{e.preventDefault();unlock(String(new FormData(e.currentTarget).get('key')));setNetwork('连接中');setRetry(x=>x+1)}}><input type="password" name="key" placeholder="输入设备访问密钥" required/><button className="primary">连接</button></form></div>
  return <div className={'app '+(compact?'mini ':'')+(light?'light ':'')+(still?'still ':'')}>
    <header><div className="brand"><Logo/>彼岸 <span>BIAN OS</span></div>{modeButtons}
      <div className="tools">{speaker}<button title="切换浮窗" onClick={mini}>{compact?<Maximize2/>:<Minimize2/>}</button>
      {!compact&&<button className="toggle" title="设备侧栏" onClick={()=>setSide(!side)}>{side?<PanelRightClose/>:<PanelRightOpen/>}</button>}</div>
    </header>
    <nav>{nav.map(([label,Icon])=><button key={label} aria-pressed={page===label} onClick={()=>{setPage(label);setTemp('')}}><Icon/><span>{label}</span></button>)}</nav>
    <main>
    {network&&<div className="banner">{network}{offline&&<a href="http://127.0.0.1:8010/">重新连接 <ArrowUpRight/></a>}</div>}
    {s&&!s.local&&<div className="banner">远程只读 · 私人对话仅在本机显示</div>}
    {page==='陪伴'?<section className="home">
      <div className="orbwrap"><Orbit phase={phase} still={still}/></div>
      <div className="status"><AudioLines/>{phases[phase]}</div>
      <div className="words" aria-live="polite">
        {heading&&<p>{heading}</p>}
        <h1>{current.length>96?current.slice(0,94)+'…':current}</h1>
        {current.length>96&&<button className="link" onClick={()=>{setCompact(false);setPage('对话')}}>完整对话 <ChevronRight/></button>}
      </div>
      {!compact&&<div className="quick">
        <button disabled={!local} onClick={()=>chat('系统状态')}><Activity/>设备状态</button>
        <button onClick={()=>setPage('任务')}><Terminal/>{running?'查看构建':'盯着构建'}</button>
        <button disabled={!local} onClick={()=>change(mode==='meeting'?'talk':'meeting')}><Headphones/>{mode==='meeting'?'散会了':'我要开会'}</button>
      </div>}
      {composer}
    </section>:<section className="content">
      <div className="heading"><h1>{page}</h1><span>BIAN OS &nbsp; / &nbsp; 04</span></div>
      {page==='对话'&&<>
        <p>最近 24 轮 · 保存在本机 Hub 内存中。发送时，近期上下文会交给已配置的在线模型。</p>
        {composer}
        {!turn&&<p className="empty">说声你好，开始我们的第一段对话。</p>}
        {busy&&<p>{partial||'正在回应…'}</p>}
        {[...(s?.messages||[])].reverse().map(t=><article key={t.id}><small>{clock(t.at)} · {{pc:'桌面',rover:'机器人',task:'任务提醒'}[t.source]}</small>{t.user&&<h3>{t.user}</h3>}<div className="copy">{t.reply}</div></article>)}
      </>}
      {page==='任务'&&<>
        <p>从项目根目录运行以下命令，彼岸会跟踪退出码。构建不会部署服务或刷写机器人。</p>
        {['desktop','firmware'].map(type=><div key={type} className="row"><div><b>{type==='desktop'?'桌面应用':'机器人固件'}</b><code>python scripts/bian_build.py {type}</code></div><button title="复制命令" onClick={()=>navigator.clipboard.writeText('python scripts/bian_build.py '+type).then(()=>toast('命令已复制'),()=>toast('请手动复制命令'))}><Copy/></button></div>)}
        <label className="row">默认提醒新构建结果<input type="checkbox" disabled={!local} checked={!!s?.prefs.autowatch} onChange={e=>update('autowatch',e.target.checked)}/></label>
        {s?.tasks.map(t=><article key={t.id}><small>{new Date(t.started*1000).toLocaleString('zh-CN')} · {t.id.slice(0,6)}</small><h3>{title(t)} · {labels[t.status]}</h3>
          {t.status==='running'?<div className="line"><select disabled={!local} value={t.notify} onChange={e=>update('watch',e.target.value,t.id)}><option value="all">结束时提醒</option><option value="failure">仅失败提醒</option><option value="off">取消提醒</option></select>
            <button disabled={!local} onClick={()=>{if(window.confirm('仅结束跟踪，构建进程仍会继续。'))update('dismiss','',t.id)}}>结束跟踪</button></div>:
          <div className="line">{t.code!=null&&<span>退出码 {t.code} · {t.ended-t.started} 秒</span>}
          {t.delivery==='pending'?<button disabled={!local} onClick={()=>update('read','',t.id)}>标为已读</button>:<small>{{pc:'桌面已领取',rover:'机器人已领取',read:'已读',none:'无提醒'}[t.delivery]}</small>}</div>}
        </article>)}
        {!task&&<p className="empty">没有构建记录。仅跟踪通过以上入口启动的任务。</p>}
      </>}
      {page==='设备'&&<>
        {devicesUI}
        <h3>电脑快捷操作</h3><div className="grid">{([['打开记事本',Notebook],['打开计算器',Calculator],['打开浏览器',Globe],['播放或暂停',Play],['音量小一点',Volume1],['音量大一点',Volume2],['切换静音',VolumeX],['下一首',SkipForward]] as const).map(([name,Icon])=><button key={name} disabled={!local} onClick={()=>action(name)}><Icon/>{name}</button>)}</div>
        <div className="row"><b>Rover 底盘</b><button disabled={!local} className="danger" onClick={()=>action('急停')}><Square/>急停</button></div>
        <p>{rover?.online?rover.running_partition+' · '+(rover.chassis?.moving?'运动中':'静止')+' · 电机控制器'+(rover.chassis?.pca9685_online?'在线':'未就绪'):'暂无实时回执'}</p>
        <div className="row">本地语音与 OTA 端口<span>{devices?.local?'监听中':'未确认'}</span></div>
        <div className="row">会话共享<span>{s?.voiceActive?'最近有语音端活动':s?.prefs.paired?'已配对，等待会话':'未配对'}</span></div>
        {local&&<><p>先对机器人说一句话，再确认设备标识。启用后，近期电脑对话可供本地语音会话使用。更换配对会清空共享历史。</p>
          {s?.candidate&&<button className="primary" onClick={()=>{if(window.confirm('确认这是刚刚说话的机器人并允许共享近期对话？'))update('pair',s.candidate!)}}><Link2/>配对 {s.candidate}</button>}
          {s?.prefs.paired&&<button onClick={()=>update('pair','')}>解除配对 · {s.prefs.paired}</button>}
          <a href="./legacy">打开旧版高级控制台 <ArrowUpRight/></a></>}
      </>}
      {page==='记忆'&&<>
        <h3>我该怎么称呼你？</h3>
        <div className="line"><input value={alias} maxLength={16} placeholder="玄冥" onChange={e=>setAlias(e.target.value)}/><button className="primary" disabled={!local} onClick={()=>update('alias',alias)}>保存称呼</button></div>
        <p>称呼与提醒偏好保存在本机。聊天只使用最近 6 轮作为上下文。这里的清除仅影响 Hub，不清除语音服务或模型供应商的记录。</p>
        <div className="row"><b>共享对话 · {s?.messages.length||0} 轮</b><button className="danger" disabled={!local} onClick={()=>{if(confirm==='clear'){stop();update('clear')}else setConfirm('clear')}}>{confirm==='clear'?'确认清除':'清空对话'}</button></div>
      </>}
      {page==='设置'&&<>
        <h3>联动模式</h3>{modeButtons}
        <p>专注或会议模式下暂停桌面朗读与构建提醒。5 分钟内恢复时可领取未读结果。机器人直接问答仍可发声。</p>
        <label className="row">桌面语音朗读<input type="checkbox" disabled={!local} checked={!!s?.prefs.voice} onChange={e=>update('voice',e.target.checked)}/></label>
        <label className="row">减少动态效果<input type="checkbox" checked={still} onChange={e=>{setStill(e.target.checked);localStorage.still=e.target.checked}}/></label>
        <label className="row">浅色外观<input type="checkbox" checked={light} onChange={e=>{setLight(e.target.checked);localStorage.light=e.target.checked}}/></label>
        <p>运行 V4 托盘后，Ctrl + Alt + B 唤起主窗，Ctrl + Alt + J 唤起置顶小窗。Ctrl + K 聚焦输入框 · Esc 停止桌面听写或朗读 · Win + H 系统听写</p>
        {offline?<a href="http://127.0.0.1:8010/"><RefreshCw/>重新连接本机服务</a>:<button onClick={()=>setRetry(x=>x+1)}><RefreshCw/>刷新连接</button>}
      </>}
    </section>}
    </main>
    {side&&<aside>
      <div className="sectiontitle">此刻 <button title="设备详情" onClick={()=>setPage('设备')}><ChevronRight/></button></div>
      {devicesUI}
      <div className="sectiontitle split">任务动态 <button title="查看任务" onClick={()=>setPage('任务')}><ChevronRight/></button></div>
      {task?<button className="summary" onClick={()=>setPage('任务')}><Terminal/><span>{title(task)}<small>{labels[task.status]} · {clock(task.started)}</small></span></button>:<p>暂无进行中的任务</p>}
      <div className="sectiontitle split">最近对话 <button title="查看历史" onClick={()=>setPage('对话')}><History/></button></div>
      <div className="recents">{s?.messages.slice(-3).reverse().map(t=><button key={t.id} onClick={()=>setPage('对话')}><span>{t.user||t.reply}</span><small>{clock(t.at)}</small></button>)}{!turn&&<p>你的对话会出现在这里</p>}</div>
      <footer><em className={!network?'online':''}/>{offline?'离线预览':network?'等待连接':local?'本机 Hub 已连接':'远程只读'}</footer>
    </aside>}
    {!!feedback&&<div role="status" className="toast" onClick={()=>setFeedback('')}>{feedback}</div>}
  </div>
}
createRoot(document.getElementById('root')!).render(<App/>)
