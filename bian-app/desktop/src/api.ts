export type Mode='talk'|'focus'|'meeting'
export type Task={id:string,kind:'desktop'|'firmware',status:'running'|'unknown'|'passed'|'failed',code:number,started:number,ended:number,notify:string,delivery:string}
export type Turn={id:string,source:'pc'|'task'|'rover',user:string,reply:string,at:number}
export type State={rev:number,local:boolean,epoch:string,messages:Turn[],tasks:Task[],candidate:string|null,voiceActive:boolean,
  prefs:{alias:string,mode:Mode,voice:boolean,autowatch:boolean,paired:string}}
export type Devices={pc:{cpu:number,ram:number},local:boolean,rover:{online:boolean,version:string,rssi:number,uptime_s:number,running_partition:string,power_mode:string,
  chassis?:{pca9685_online:boolean,moving:boolean,tof_online:boolean,mpu6050_online:boolean}}}
export type Result={ok:boolean,reply?:string,notice?:string}
let token=''
export function unlock(value:string){token=value.trim()}
export async function api<T>(url:string,body?:unknown,signal?:AbortSignal):Promise<T>{
  const headers:Record<string,string>={}
  if(token)headers.Authorization='Bearer '+token
  if(body)headers['Content-Type']='application/json'
  const r=await fetch('./api/v4/'+url,{headers,method:body?'POST':'GET',body:body?JSON.stringify(body):undefined,signal,cache:'no-store'})
  if(!r.ok)throw Error(r.status===401?'auth':r.status===403?'请在本机操作':r.status===400?'请求无效，请检查内容或刷新状态':'服务暂时没有响应，请稍后再试')
  return r.json()
}

export async function stream(message:string,signal:AbortSignal,change:(value:string)=>void):Promise<Result>{
  const response=await fetch('./api/v4/stream',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({message}),signal})
  if(!response.ok||!response.body)throw Error('会话暂时不可用')
  const reader=response.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer='',answer=''
  try{
    for(;;){
      const {done,value}=await reader.read()
      if(done)throw Error('回复中断，请稍后重试')
      buffer+=value
      const lines=buffer.split('\n')
      buffer=lines.pop()!
      for(const line of lines){
        if(!line)continue
        const item=JSON.parse(line)
        if(item.delta){answer+=item.delta;change(answer)}
        else if(typeof item.ok==='boolean')return item
      }
    }
  }finally{reader.cancel().catch(()=>{})}
}
