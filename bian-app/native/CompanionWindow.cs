using System;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace Bian;

internal sealed class CompanionWindow : Window
{
    const int ExtendedStyle=-20, NoActivate=0x08000000, MouseActivate=0x21;
    [DllImport("user32.dll",EntryPoint="GetWindowLongPtrW")]
    static extern IntPtr GetStyle(IntPtr window,int index);
    [DllImport("user32.dll",EntryPoint="SetWindowLongPtrW")]
    static extern IntPtr SetStyle(IntPtr window,int index,IntPtr value);

    readonly Image picture=new(){Stretch=Stretch.Uniform};
    readonly Button pin=new(){Content="取消置顶"};
    readonly Button swap=new(){Content="真人"};
    Point? grab;

    public static BitmapSource Portrait(bool human)
    {
        var file=human?"pair":"star";
        var bitmap=new BitmapImage(new Uri($"pack://application:,,,/Art/{file}.png"));
        BitmapSource image=human?new CroppedBitmap(bitmap,new Int32Rect(670,0,866,1024)):bitmap;
        image.Freeze();
        return image;
    }

    public CompanionWindow(Action change)
    {
        Title="彼岸 · 悬浮陪伴";
        ShowInTaskbar=false;ShowActivated=false;Focusable=false;Topmost=true;
        WindowStyle=WindowStyle.None;ResizeMode=ResizeMode.NoResize;
        AllowsTransparency=true;Background=Brushes.Transparent;
        Width=300;Height=380;
        Left=SystemParameters.WorkArea.Right-Width-24;
        Top=SystemParameters.WorkArea.Bottom-Height-24;
        SourceInitialized+=(_,_)=>{
            var handle=new WindowInteropHelper(this).Handle;
            SetStyle(handle,ExtendedStyle,new IntPtr(GetStyle(handle,ExtendedStyle).ToInt64()|NoActivate));
            HwndSource.FromHwnd(handle)?.AddHook((IntPtr h,int msg,IntPtr w,IntPtr l,ref bool handled)=>{
                if(msg!=MouseActivate)return IntPtr.Zero;
                handled=true;
                return new IntPtr(3); // MA_NOACTIVATE, still deliver pointer input
            });
        };
        var frame=new DockPanel();
        var bar=new StackPanel{Orientation=Orientation.Horizontal};
        var background=new Border{Background=Brushes.White,CornerRadius=new CornerRadius(16),
                                  Child=bar,HorizontalAlignment=HorizontalAlignment.Center};
        DockPanel.SetDock(background,Dock.Bottom);frame.Children.Add(background);
        void Add(Button b,Action action){
            b.Focusable=false;b.Padding=new Thickness(7,7,7,7);b.FontSize=13;
            b.Click+=(_,_)=>action();bar.Children.Add(b);
        }
        Add(new Button{Content="−"},()=>Scale(-40));
        Add(new Button{Content="＋"},()=>Scale(40));
        Add(swap,change);
        Add(pin,()=>{Topmost=!Topmost;pin.Content=Topmost?"取消置顶":"置顶";});
        Add(new Button{Content="收起"},Hide);
        picture.Cursor=Cursors.SizeAll;
        picture.ToolTip="拖动移动 · 滚轮缩放";
        picture.MouseLeftButtonDown+=(_,e)=>{
            if(picture.CaptureMouse())grab=e.GetPosition(this);
        };
        picture.MouseMove+=(_,e)=>{
            if(grab is not Point origin || !picture.IsMouseCaptured)return;
            var delta=e.GetPosition(this)-origin;
            Left+=delta.X;Top+=delta.Y;
        };
        picture.MouseLeftButtonUp+=(_,_)=>picture.ReleaseMouseCapture();
        picture.LostMouseCapture+=(_,_)=>grab=null;
        picture.MouseWheel+=(_,e)=>Scale(e.Delta>0?40:-40);
        frame.Children.Add(picture);Content=frame;
    }

    void Scale(int delta)
    {
        var width=Math.Clamp(Width+delta,260,540);
        Left+=Width-width;Width=width;
        var height=1.15*width+38;
        Top+=Height-height;Height=height;
    }

    public void Display(BitmapSource art,bool human)
    {
        picture.Source=art;
        swap.Content=human?"Q 版":"真人";
    }
}
