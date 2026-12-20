using System;
using System.Windows;
using System.Windows.Media;
using System.Windows.Threading;
using static System.Math;

namespace Bian;
public sealed class Orbit : FrameworkElement
{
    public bool Quiet, Busy, Still;
    readonly DispatcherTimer timer = new() {Interval=TimeSpan.FromMilliseconds(40)};
    readonly Brush color = new LinearGradientBrush(new GradientStopCollection {
        new(Colors.Aquamarine,0), new(Color.FromRgb(103,185,255),.35),
        new(Color.FromRgb(171,136,255),.71), new(Colors.Turquoise,1)},45);
    readonly RadialGradientBrush glow = new(Color.FromArgb(72,71,137,248),Colors.Transparent);
    readonly RadialGradientBrush aura = new(Color.FromArgb(105,99,240,238),Colors.Transparent);
    public Orbit()
    {
        ClipToBounds=true;
        color.Freeze();glow.Freeze();aura.Freeze();
        timer.Tick+=(_,_)=>{if(!Still && Window.GetWindow(this)?.WindowState!=WindowState.Minimized) InvalidateVisual();};
        IsVisibleChanged+=(_,_)=>timer.IsEnabled=IsVisible;
    }
    protected override void OnRender(DrawingContext c)
    {
        var r=Min(ActualHeight*.316,ActualWidth*.278);
        if(r<4)return;
        var t=Still?1.2:Environment.TickCount64*.001;
        var a=Quiet?.3:Busy?1.24:.91;
        var s=t*(Busy?1.7:.72);
        var ice=Busy?Brushes.Plum:Brushes.PaleTurquoise;
        c.PushTransform(new TranslateTransform(ActualWidth/2,ActualHeight/2));
        c.DrawEllipse(glow,null,new Point(),r*1.7,r*1.58);
        c.PushOpacity(.34);
        for(int i=1;i<170;i++){
            var p=new Point(Sin(i*32.39)*ActualWidth*.47,Cos(i*91.9)*ActualHeight*.46);
            if(p.X*p.X+p.Y*p.Y>r*r*.38)c.DrawEllipse(i%2==0?ice:Brushes.CornflowerBlue,null,p,i%9==0?1:.55,i%9==0?1:.55);
        }
        c.DrawEllipse(null,new Pen(ice,.85){DashStyle=new DashStyle(new double[]{1,6},0)},new Point(),r*1.36,r*1.36);
        c.Pop();
        for(int i=0;i<3;i++){
            var rx=r*(1.72-.23*i);var ry=r*(.51+.33*i);
            c.PushTransform(new RotateTransform((i==0?-16:i==1?20:5)+4*Sin(t*.31+i)));
            c.PushOpacity(.2);
            c.DrawEllipse(null,new Pen(color,1),new Point(),rx,ry);
            c.Pop();
            var z=t*(i==1?-.27:.23)+2.74*i;
            var pt=new Point(rx*Cos(z),ry*Sin(z));
            c.DrawEllipse(aura,null,pt,11,11);
            c.DrawEllipse(i==0?ice:Brushes.LightSteelBlue,null,pt,2.6,2.6);
            c.Pop();
        }
        for(int j=0;j<42;j++){
            var geo=new StreamGeometry();
            using(var path=geo.Open()){
                var f=j/41.0;var p=f*Tau;
                for(int k=0;k<152;k++){
                    var u=k*Tau/152;
                    var d=r*(1+.023*Sin(t*1.42))*(.82+.19*f+a*(.1*Sin(3*u+p+s)+.059*Sin(5*u-p-1.45*s)+.052*Cos(2*u-1.55*p+.9*s)));
                    var point=new Point(d*Cos(u)+r*.08*Sin(2*u+p+s),d*.97*Sin(u)+r*.045*Sin(3*u-p+s));
                    if(k==0)path.BeginFigure(point,false,true);else path.LineTo(point,true,true);
                }
            }
            geo.Freeze();
            c.PushOpacity((j%9==0?.84:.32)*(Quiet?.53:1));
            c.DrawGeometry(null,new Pen(color,j%9==0?1.15:.78),geo);
            c.Pop();
        }
        var blink=Still?1:1-.93*Pow(Max(0,Cos(t*1.35)),215);
        var w=r*(Quiet?.18:.088);var h=Max(3,r*(Quiet?.043:.25*blink));
        foreach(var sign in new[]{-1,1}){
            var x=r*.164*sign;var y=2*Sin(t*1.2);
            c.DrawEllipse(aura,null,new Point(x,y),r*.21,r*.29);
            c.DrawRoundedRectangle(ice,null,new Rect(x-w/2,y-h/2,w,h),w/2,w/2);
        }
        c.Pop();
    }
}
