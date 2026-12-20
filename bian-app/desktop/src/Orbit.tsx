import { useEffect, useRef } from 'react'

export type Phase = 'rest'|'listen'|'think'|'speak'|'quiet'

export function Orbit({phase,still}: {phase:Phase, still:boolean}){
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(()=>{
    const canvas=ref.current!, ctx=canvas.getContext('2d')!
    let w=0,h=0,animation=0,last=0
    const tau=Math.PI*2, sin=Math.sin, cos=Math.cos
    const quiet=phase==='quiet', energetic=phase==='listen'||phase==='speak', thinking=phase==='think'
    const ice=thinking?'#ba96ff':quiet?'#92a9df':'#72f7ed'
    const motion=window.matchMedia('(prefers-reduced-motion: reduce)')
    function draw(t:number){
      if(!w||!h)return
      const r=Math.min(w*.285,h*.325), a=quiet?.25:energetic?1.25:.84
      ctx.clearRect(0,0,w,h)
      ctx.save()
      ctx.translate(w/2,h/2)
      const halo=ctx.createRadialGradient(0,0,r*.05,0,0,r*1.82)
      halo.addColorStop(0,'#112b4c75')
      halo.addColorStop(.48,thinking?'#7745fe30':'#395de52b')
      halo.addColorStop(1,'#3f4fef00')
      ctx.fillStyle=halo;ctx.fillRect(-w/2,-h/2,w,h)
      for(let i=0;i<210;i++){
        const x=sin(i*87.11)*w*.497,y=sin(i*214)*h*.48
        ctx.globalAlpha=(.3+.23*sin(t*.8+i))*(1-Math.abs(x)*1.65/w)
        ctx.fillStyle=i%3?'#92b5ee':ice;ctx.beginPath();ctx.arc(x,y,i%9?.7:1.3,0,tau);ctx.fill()
      }
      ctx.globalAlpha=.35;ctx.lineWidth=.7;ctx.strokeStyle='#7fa4ce'
      ctx.setLineDash([1,5]);ctx.beginPath();ctx.arc(0,0,r*1.36,0,tau);ctx.stroke();ctx.setLineDash([])
      for(let i=0;i<3;i++){
        const rx=r*[1.71,1.52,1.24][i], ry=r*[.53,.88,1.19][i]
        ctx.save();ctx.rotate([-.27,.32,.13][i]+.07*sin(t*.3+i))
        ctx.strokeStyle=i===1?'#b8abff':ice;ctx.globalAlpha=.21
        ctx.beginPath();ctx.ellipse(0,0,rx,ry,0,0,tau);ctx.stroke()
        const theta=t*(i%2?-.29:.23)*(thinking?2.8:1)+2.73*i+.12
        ctx.globalAlpha=.95;ctx.fillStyle=ctx.strokeStyle;ctx.shadowColor=ctx.fillStyle;ctx.shadowBlur=10
        ctx.beginPath();ctx.arc(rx*cos(theta),ry*sin(theta),i?2.1:3.1,0,tau);ctx.fill();ctx.restore()
      }
      const g=ctx.createLinearGradient(-r*.8,-r*.8,r*.74,r*.7)
      g.addColorStop(0,ice);g.addColorStop(.34,'#6abfff');g.addColorStop(.7,'#a280fd');g.addColorStop(1,ice)
      ctx.strokeStyle=g;ctx.globalCompositeOperation='lighter'
      const s=t*(energetic?1.95:thinking?1.55:.65), breath=1+.025*sin(t*1.4)
      for(let j=0;j<50;j++){
        const f=j/49, p=f*tau
        ctx.globalAlpha=(j%9===0?.58:.205)*(quiet?.54:1);ctx.lineWidth=j%9===0?1.08:.67
        ctx.beginPath()
        for(let i=0;i<151;i++){
          const u=tau*i/150
          const rad=r*breath*(.82+f*.18+a*(.10*sin(3*u+p+s)+.055*sin(5*u-p-s*1.45)+.047*cos(2*u-p*1.6+s*.9)))
          const x=rad*cos(u)+r*.08*sin(2*u+p+s),y=rad*.97*sin(u)+r*.048*sin(3*u-p+s)
          if(i)ctx.lineTo(x,y);else ctx.moveTo(x,y)
        }
        ctx.closePath();ctx.stroke()
      }
      ctx.fillStyle=ice
      for(let j=0;j<178;j++){
        const u=j*2.39996+t*.095, rr=r*(.56+.68*((j*79%181)/181))
        ctx.globalAlpha=.32+.23*sin(t+j)
        ctx.beginPath();ctx.arc(rr*cos(u),rr*sin(u),j%7?.62:1.35,0,tau);ctx.fill()
      }
      ctx.globalCompositeOperation='source-over'
      ctx.globalAlpha=1;ctx.shadowBlur=r*.16;ctx.shadowColor=ice
      const blink=quiet?.1:1-.91*Math.pow(Math.max(0,cos(t*1.36)),230)
      for(const side of [-1,1]){
        const width=r*(quiet?.19:.083),height=r*.25*blink
        ctx.beginPath();ctx.roundRect(side*r*.165-width/2,-height/2+sin(t*1.2)*2,width,height,12);ctx.fill()
      }
      ctx.restore()
    }
    function render(time:number){
      if(time-last>(energetic?16:33)){draw(time/1000);last=time}
      animation=requestAnimationFrame(render)
    }
    function resize(){
      cancelAnimationFrame(animation)
      if(document.hidden)return
      const d=Math.min(devicePixelRatio,2)
      w=canvas.clientWidth;h=canvas.clientHeight
      canvas.width=w*d;canvas.height=h*d;ctx.setTransform(d,0,0,d,0,0)
      draw(1.3)
      if(!motion.matches&&!still)animation=requestAnimationFrame(render)
    }
    const observer=new ResizeObserver(resize)
    observer.observe(canvas);document.addEventListener('visibilitychange',resize)
    motion.addEventListener('change',resize);resize()
    return ()=>{cancelAnimationFrame(animation);observer.disconnect();document.removeEventListener('visibilitychange',resize);motion.removeEventListener('change',resize)}
  },[phase,still])
  return <canvas ref={ref} className="orbit" aria-hidden="true"/>
}
