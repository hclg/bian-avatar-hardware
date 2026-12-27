using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text.Json.Nodes;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using Forms=System.Windows.Forms;
using static Bian.DesktopClient;

namespace Bian;
public partial class MainWindow : Window
{
    [DllImport("user32.dll")] static extern bool RegisterHotKey(IntPtr hwnd,int id,uint mod,uint key);
    [DllImport("user32.dll")] static extern bool UnregisterHotKey(IntPtr hwnd,int id);
    [DllImport("user32.dll")] static extern void keybd_event(byte key,byte scan,uint flags,UIntPtr info);
    [DllImport("shell32.dll",CharSet=CharSet.Unicode)] static extern uint ExtractIconExW(string lpszFile,int nIconIndex,out IntPtr phiconLarge,out IntPtr phiconSmall,uint nIcons);
    [DllImport("user32.dll")] static extern IntPtr SendMessage(IntPtr hWnd,uint msg,IntPtr wParam,IntPtr lParam);
    [DllImport("user32.dll",EntryPoint="SetClassLongPtrW")] static extern IntPtr SetClassLongPtr(IntPtr hWnd,int nIndex,IntPtr dwNewLong);
    [DllImport("user32.dll")] static extern bool DestroyIcon(IntPtr hIcon);
    const uint WM_SETICON=0x0080;
    const int GCLP_HICON=-14, GCLP_HICONSM=-34;
    IntPtr hIconBig,hIconSmall;
    readonly List<Turn> turns=new();
    readonly List<Button> tabs=new(), modes=new();
    readonly DispatcherTimer poll=new(){Interval=TimeSpan.FromSeconds(6)}, tip=new(){Interval=TimeSpan.FromSeconds(4)};
    readonly string config=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"BianDesktop",ScopedHub?"hub-settings.json":"settings.json");
    readonly string[] pages={"陪伴","对话","任务","设备","记忆","设置","云端"}, modeIds={"talk","focus","meeting"};
    readonly bool test;
    Forms.NotifyIcon? tray;
    CancellationTokenSource? request;
    dynamic? voice;
    string alias="玄冥",mode="talk",robot="正在连接",historyId="";
    string? lastEpoch;
    bool human,hub,reading,checking,exit;
    int page;
    JsonObject? state;
    IntPtr handle;
    readonly OwnerPanel owner=new();
    CompanionWindow? floating;
    Brush B(string key)=>(Brush)FindResource(key);
    TextBlock T(string text,double size=14,string color="Text")=>new(){Text=text,FontSize=size,Foreground=B(color),Margin=new Thickness(0,5,0,5)};
    Button Btn(string text,Action action,bool fill=false){
        var b=new Button{Content=text,Margin=new Thickness(3),Background=fill?B("Well"):Brushes.Transparent,BorderThickness=new Thickness(fill?1:0)};
        b.Click+=(_,_)=>action();return b;
    }
    void Toast(string text){Note.Text=text;Notice.Visibility=Visibility.Visible;tip.Stop();tip.Start();}
    public MainWindow(bool verify=false)
    {
        test=verify;InitializeComponent();
        Width=Math.Min(Width,SystemParameters.WorkArea.Width-30);Height=Math.Min(Height,SystemParameters.WorkArea.Height-25);
        try{
            var pref=JsonNode.Parse(File.ReadAllText(config))!;
            alias=pref["alias"]?.ToString()??alias;
            reading=pref["reading"]?.GetValue<bool>()??false;
            human=pref["human"]?.GetValue<bool>()??false;
        }catch{}
        var icons=new[]{"\uEB51","\uE8F2","\uE9D5","\uE7F4","\uE8F1","\uE713","\uE753"};
        for(int i=0;i<pages.Length;i++){
            var n=i;var b=Btn("",()=>Go(n));var stack=new StackPanel();
            var icon=T(icons[i],19);icon.FontFamily=new FontFamily("Segoe Fluent Icons, Segoe MDL2 Assets");
            icon.HorizontalAlignment=HorizontalAlignment.Center;icon.ClearValue(ForegroundProperty);icon.Margin=new Thickness(0,2,0,6);
            stack.Children.Add(icon);stack.Children.Add(new TextBlock{Text=pages[i],FontSize=12,HorizontalAlignment=HorizontalAlignment.Center});
            b.Content=stack;b.Padding=new Thickness(7,10,7,10);tabs.Add(b);(i==5?NavBottom:Nav).Children.Add(b);
        }
        for(int i=0;i<3;i++){
            var id=i;var b=Btn(new[]{"陪伴","专注","会议"}[i],()=>ChangeMode(modeIds[id]));b.Padding=new Thickness(18,6,18,6);
            modes.Add(b);Modes.Children.Add(b);
        }
        Quick.Children.Add(Btn("设备状态",()=>Go(3),true));
        Quick.Children.Add(Btn("云端 · 快答与深思考",()=>Go(6),true));
        Quick.Children.Add(Btn("切换会议",()=>ChangeMode(mode=="meeting"?"talk":"meeting"),true));
        tip.Tick+=(_,_)=>{Notice.Visibility=Visibility.Collapsed;tip.Stop();};
        Answer.Text=alias+"，今天想聊点什么？";
        DisplayForm();ShowState();Go(0);RenderSide();
        SizeChanged+=(_,_)=>Layout();
        PreviewKeyDown+=(_,e)=>{
            if(e.Key==Key.Escape){Interrupt();e.Handled=true;}
            if(e.Key==Key.K&&Keyboard.Modifiers==ModifierKeys.Control){Go(0);Input.Focus();e.Handled=true;}
        };
        SourceInitialized+=(_,_)=>ApplyWindowIcon();
        Closed+=(_,_)=>{
            if(hIconBig!=IntPtr.Zero){DestroyIcon(hIconBig);hIconBig=IntPtr.Zero;}
            if(hIconSmall!=IntPtr.Zero){DestroyIcon(hIconSmall);hIconSmall=IntPtr.Zero;}
        };
        if(test)return;
        Loaded+=async (_,_)=>{SetupTray();Input.Focus();poll.Tick+=async(_,_)=>await Refresh();poll.Start();await Refresh();};
        Closing+=(_,e)=>{if(!exit && tray!=null){e.Cancel=true;Hide();}else Quit();};
    }
    void ApplyWindowIcon(){
        try{
            Icon??=BitmapFrame.Create(new Uri("pack://application:,,,/Art/Bian.ico"));
        }catch{}
        try{
            var hwnd=new WindowInteropHelper(this).Handle;
            if(hwnd==IntPtr.Zero)return;
            var exe=Environment.ProcessPath;
            if(!string.IsNullOrEmpty(exe)&&ExtractIconExW(exe,0,out var big,out var small,1)>0){
                if(hIconBig!=IntPtr.Zero)DestroyIcon(hIconBig);
                if(hIconSmall!=IntPtr.Zero)DestroyIcon(hIconSmall);
                hIconBig=big;hIconSmall=small;
                if(big!=IntPtr.Zero){
                    SendMessage(hwnd,WM_SETICON,new IntPtr(1),big);
                    SetClassLongPtr(hwnd,GCLP_HICON,big);
                }
                var sm=small!=IntPtr.Zero?small:big;
                if(sm!=IntPtr.Zero){
                    SendMessage(hwnd,WM_SETICON,IntPtr.Zero,sm);
                    SetClassLongPtr(hwnd,GCLP_HICONSM,sm);
                }
            }
        }catch{}
    }
    void SetupTray(){
        handle=new WindowInteropHelper(this).Handle;
        HwndSource.FromHwnd(handle)?.AddHook((IntPtr h,int m,IntPtr w,IntPtr l,ref bool handled)=>{
            if(m==0x312){if(w.ToInt32()==1)RestoreMain();else ShowCompanion();handled=true;}return IntPtr.Zero;});
        bool one=RegisterHotKey(handle,1,0x4003,0x42),two=RegisterHotKey(handle,2,0x4003,0x4A);
        if(!one||!two)Toast("部分快捷键被占用，可用托盘菜单打开窗口。");
        var menu=new Forms.ContextMenuStrip();
        menu.Items.Add("打开彼岸    Ctrl + Alt + B",null,(_,_)=>RestoreMain());
        menu.Items.Add("置顶小窗    Ctrl + Alt + J",null,(_,_)=>ShowCompanion());
        menu.Items.Add("退出桌面",null,(_,_)=>Quit());
        tray=new Forms.NotifyIcon{Text="彼岸 · 原生桌面",Icon=System.Drawing.Icon.ExtractAssociatedIcon(Environment.ProcessPath!)??System.Drawing.SystemIcons.Application,ContextMenuStrip=menu,Visible=true};
        tray.DoubleClick+=(_,_)=>RestoreMain();
    }
    void Quit(){
        if(exit)return;exit=true;poll.Stop();Interrupt();owner.Logout("");floating?.Close();
        UnregisterHotKey(handle,1);UnregisterHotKey(handle,2);tray?.Dispose();Application.Current.Shutdown();
    }
    void Layout(){
        Aside.Visibility=page!=0&&ActualWidth>=1030?Visibility.Visible:Visibility.Collapsed;
        Quick.Visibility=page==0?Visibility.Visible:Visibility.Collapsed;
        Answer.FontSize=ActualWidth>=1030?32:23;Answer.LineHeight=Answer.FontSize*1.45;
        AnswerScroll.MaxHeight=Math.Max(90,ActualHeight*.31);
    }
    public void RestoreMain(){
        Show();if(WindowState==WindowState.Minimized)WindowState=WindowState.Normal;
        Activate();Input.Focus();
    }
    void DisplayForm(){
        Portrait.Source=CompanionWindow.Portrait(human);
        HumanForm.Background=human?B("Well"):Brushes.Transparent;
        QForm.Background=human?Brushes.Transparent:B("Well");
        floating?.Display((BitmapSource)Portrait.Source,human);
    }
    void SetForm(bool value){human=value;DisplayForm();if(!test)Save();}
    void ChooseForm(object sender,RoutedEventArgs e)=>SetForm(sender==HumanForm);
    void ShowCompanion(){
        floating??=new CompanionWindow(()=>SetForm(!human));
        floating.Display((BitmapSource)Portrait.Source,human);
        floating.Show();
    }
    void ToggleMini(object o,RoutedEventArgs e){
        if(floating?.IsVisible==true)floating.Hide();else ShowCompanion();
    }
    void Minimize(object o,RoutedEventArgs e)=>WindowState=WindowState.Minimized;
    void Maximize(object o,RoutedEventArgs e)=>WindowState=WindowState==WindowState.Normal?WindowState.Maximized:WindowState.Normal;
    void HideWindow(object o,RoutedEventArgs e)=>Hide();
    void Save(){
        Directory.CreateDirectory(Path.GetDirectoryName(config)!);
        File.WriteAllText(config,System.Text.Json.JsonSerializer.Serialize(new{alias=ScopedHub?null:alias,reading,human}));
    }
    void ToggleAudio(object o,RoutedEventArgs e){reading=!reading;Save();if(!reading)Silence();ShowState();Toast(reading?"已开启 Windows 语音朗读":"已关闭朗读");}
    void Silence(){try{voice?.Speak("",3);}catch{}}
    void Read(string text){
        if(!reading||mode!="talk"||test)return;
        try{voice??=Activator.CreateInstance(Type.GetTypeFromProgID("SAPI.SpVoice")!);voice?.Speak(text,19);}catch{Toast("未找到系统朗读语音");}
    }
    void Interrupt(){request?.Cancel();Silence();}
    static void KeyTap(byte key){keybd_event(key,0,0,0);keybd_event(key,0,2,0);}
    void Dictate(object o,RoutedEventArgs e){Input.Focus();keybd_event(0x5B,0,0,0);KeyTap(0x48);keybd_event(0x5B,0,2,0);}
    void InputChanged(object o,TextChangedEventArgs e)=>Hint.Visibility=Input.Text.Length==0?Visibility.Visible:Visibility.Collapsed;
    void InputKey(object o,KeyEventArgs e){if(e.Key==Key.Enter){e.Handled=true;Submit(o,e);}}
    void ShowState(){
        Orb.Quiet=mode!="talk";Orb.Busy=request!=null;Orb.InvalidateVisual();
        Mood.Text=Orb.Busy?"∿   正 在 思 考":Orb.Quiet?"∿   安 静 陪 伴":"∿   在 你 身 边";
        Audio.Content=reading?"\uE767":"\uE74F";Send.Content=Orb.Busy?"\uE71A":"\uE74A";
        Send.ToolTip=Orb.Busy?"打断":"发送";
        for(int i=0;i<modes.Count;i++){modes[i].Foreground=B(mode==modeIds[i]?"Ice":"Dim");modes[i].Background=mode==modeIds[i]?B("Well"):Brushes.Transparent;}
    }
    async Task Update(string op,object value,string? id=null){
        if(!hub)return;
        try{
            await Post("update",new{op,value,id});
            await Refresh();
            if(op=="pair")Toast(value.ToString()==""?"已解除语音共享，重新配对请先重新发现设备。":"已提交配对，请核对当前设备状态。");
        }
        catch{Toast("中枢未确认更改");}
    }
    async void ChangeMode(string next){
        Silence();mode=next;ShowState();Toast(next=="talk"?"已恢复陪伴":"已暂停桌面朗读和普通提醒");
        if(hub)await Update("mode",next);
    }
    void RenderSide(){
        Nodes.Children.Clear();
        void Node(string glyph,string name,string detail,bool online){
            var line=new DockPanel{Margin=new Thickness(0,0,0,14)};
            var g=T(glyph,20,"Ice");g.FontFamily=new FontFamily("Segoe Fluent Icons, Segoe MDL2 Assets");g.HorizontalAlignment=HorizontalAlignment.Center;
            line.Children.Add(new Border{Width=43,Height=43,CornerRadius=new CornerRadius(13),Child=g,Background=B("Well"),Margin=new Thickness(0,0,12,0)});
            var dot=T("●",10,online?"Ice":"Dim");DockPanel.SetDock(dot,Dock.Right);line.Children.Add(dot);
            var stack=new StackPanel();stack.Children.Add(T(name));stack.Children.Add(T(detail,12,"Dim"));line.Children.Add(stack);Nodes.Children.Add(line);
        }
        Node("\uE7F4","我的电脑","Windows  ·  原生桌面",true);
        Node("\uE99A","彼岸机器人",robot,hub && Paired(state));
        Connection.Text=hub?"●   本机中枢已连接":"●   独立模式  ·  未连接中枢";
        Jobs.Text=hub?"暂无构建记录":"中枢离线，任务同步暂停";
        if(state?["tasks"] is JsonArray jobs&&jobs.FirstOrDefault() is JsonNode j)Jobs.Text=JobText(j);
        Recent.Children.Clear();
        foreach(var t in turns.AsEnumerable().Reverse().Take(3)){
            var item=T(t.user.Length>0?t.user:t.reply,13,"Dim");item.TextWrapping=TextWrapping.NoWrap;item.TextTrimming=TextTrimming.CharacterEllipsis;Recent.Children.Add(item);
        }
        if(turns.Count==0)Recent.Children.Add(T("你的对话会出现在这里",12,"Dim"));
    }
    static string JobText(JsonNode j)=>(j["kind"]?.ToString()=="firmware"?"机器人固件":"桌面应用")+"  ·  "+(j["status"]?.ToString() switch{"passed"=>"构建通过","failed"=>"构建失败","running"=>"构建中",_=>"结果未知"});
    string VoiceStatus()=>hub?PairingStatus(state):"桌面中枢未连接，语音共享暂停";
    async Task Refresh(){
        if(checking||test)return;checking=true;
        _=owner.Refresh();
        try{
            var old=hub;var was=robot;var previousVoice=VoiceStatus();var previousDevice=state?["candidate"]?.ToString();
            try{state=await Get("state");hub=state?["local"]?.GetValue<bool>()==true;}catch{state=null;hub=false;}
            robot=VoiceStatus();
            if(hub&&state!=null){
                if(ScopedHub){
                    alias=state["prefs"]?["alias"]?.ToString() is {Length:>0} name?name:"你";
                    var epoch=state["epoch"]?.ToString();
                    if(lastEpoch!=null && epoch!=lastEpoch){
                        turns.Clear();historyId="";Silence();Question.Text="";Answer.Text="";
                    }
                    lastEpoch=epoch;
                }else if(!old&&state["prefs"]?["alias"]?.ToString() is {Length:>0} saved)alias=saved;
                mode=state["prefs"]?["mode"]?.ToString()??mode;
                if(state["messages"] is JsonArray items && items.LastOrDefault() is JsonNode last && request==null){
                    var id=last["id"]!.ToString();
                    if(historyId!=id){
                        historyId=id;
                        foreach(var t in items.Where(x=>x!=null)){
                            var turn=new Turn(t!["user"]!.ToString(),t["reply"]!.ToString());
                            if(!turns.Contains(turn))turns.Add(turn);
                        }
                        if(last["source"]?.ToString()=="rover"){Question.Text=last["user"]!.ToString();Answer.Text=last["reply"]!.ToString();}
                    }
                }
                if(mode=="talk"&&(state["reminder"]?.GetValue<bool>()==true || (state["tasks"] is JsonArray tasks&&tasks.Any(t=>t?["delivery"]?.ToString()=="pending")))){
                    var info=await Post("claim",new{});
                    if(info["notice"] is JsonNode v){Toast(v.ToString());Read(v.ToString());}
                }
            }
            if(turns.Count>24)turns.RemoveRange(0,turns.Count-24);
            ShowState();RenderSide();
            if(page==2||page==3&&(old!=hub||was!=robot||previousVoice!=VoiceStatus()||previousDevice!=state?["candidate"]?.ToString()))Go(page);
        }catch{Toast("部分设备状态暂时不可用");}
        finally{checking=false;}
    }
    async Task<string> Brake(){
        try{return await Stop();}catch{return "刹车结果未知，请立即现场确认。";}
    }
    string? Local(string text){
        if(text is "电脑状态" or "机器人状态" or "系统状态")return "电脑已连接，机器人"+robot+"。"+(hub?"本机中枢在线。":"当前为独立桌面模式。");
        var key=text switch{"切换静音"=>173,"音量小一点"=>174,"音量大一点"=>175,"下一首"=>176,"上一首"=>177,"播放或暂停"=>179,_=>0};
        if(key>0){KeyTap((byte)key);return "已发送系统媒体按键。";}
        var app=text switch{"打开计算器"=>"calc.exe","打开记事本"=>"notepad.exe","打开资源管理器"=>"explorer.exe","打开任务管理器"=>"taskmgr.exe",_=>null};
        if(app!=null){Process.Start(new ProcessStartInfo(app){UseShellExecute=true});return "已向 Windows 提交启动请求。";}
        return null;
    }
    async void Submit(object sender,RoutedEventArgs e){
        var text=Input.Text.Trim();
        if(IsStop(text)){Input.Clear();Interrupt();Toast(await Brake());return;}
        if(text=="关闭记忆对照" && hub){
            Input.Clear();
            try{Toast((await DesktopClient.CloseMirror())["reply"]!.ToString());}
            catch{Toast("未确认关闭，请在本机核对记忆对照结果。");}
            return;
        }
        if(text=="取消任务" && hub){
            Input.Clear();
            try{Toast((await DesktopClient.CancelTask())["reply"]!.ToString());}
            catch{Toast("未确认取消，请在本机查看任务。");}
            return;
        }
        if(request!=null){
            if(sender==Send)Interrupt();
            else Toast("正在等待上一条回复，草稿未发送。按 Esc 停止等待。");
            return;
        }
        if(text=="")return;
        Input.Clear();Silence();Go(0);Question.Text=text;Answer.Text="正在等待回复，按 Esc 停止等待。";
        request=new CancellationTokenSource(TimeSpan.FromSeconds(40));ShowState();
        try{
            bool sensitive=false;
            var reply=Local(text)??await Chat(text,hub,alias,mode,turns.TakeLast(6).ToArray(),x=>{Answer.Text=x;AnswerScroll.ScrollToBottom();},request.Token,()=>sensitive=true,localOnly:true);
            Answer.Text=reply;
            if(sensitive){ Question.Text="\u672c\u673a\u4efb\u52a1";return; }
            turns.Add(new(text,reply));if(turns.Count>24)turns.RemoveAt(0);RenderSide();Read(reply);
        }catch(OperationCanceledException){Answer.Text="已停止等待或超时。结果未知，请核对本机状态，未补发。";}
        catch{Answer.Text="回复未确认，请核对本机中枢版本和配置。没有转交云端。";if(Input.Text.Length==0)Input.Text=text;}
        finally{request.Dispose();request=null;ShowState();Input.Focus();}
    }
    void Go(int n){
        page=n;Layout();
        for(int i=0;i<tabs.Count;i++){tabs[i].Background=i==n?B("Well"):Brushes.Transparent;tabs[i].Foreground=B(i==n?"Ice":"Dim");}
        Hero.Visibility=n==0?Visibility.Visible:Visibility.Collapsed;
        Details.Visibility=n==0?Visibility.Collapsed:Visibility.Visible;
        Composer.Visibility=n<=1?Visibility.Visible:Visibility.Collapsed;
        Body.Children.Clear();Details.ScrollToHome();
        if(n==0)return;
        void Line(string text,double size=14,string brush="Dim")=>Body.Children.Add(T(text,size,brush));
        void Heading(string text){var t=T(text,17);t.Margin=new Thickness(0,22,0,10);Body.Children.Add(t);}
        void Command(string title,Action action)=>Body.Children.Add(Btn(title,action,true));
        Line(pages[n],25,"Text");
        if(n==6){Body.Children.Add(owner);return;}
        void Draft(string text){
            if(request!=null){Toast("请先结束当前对话");return;}
            Go(0);Input.Text=text;Input.Focus();Input.CaretIndex=text.Length;
        }
        if(n==1){
            Line("本窗口保留最近 24 轮。本机输入只使用本机规则或本机主模型。");
            Command("云端 · 另开输入选择快答与深思考",()=>Go(6));
            if(turns.Count==0)Heading("暂无对话记录");
            foreach(var t in turns.AsEnumerable().Reverse()){Heading(t.user);Line(t.reply,15);}
        }
        if(n==2){
            Heading("本机提醒与审批");
            Line(state?["agent_enabled"]?.GetValue<bool>()==true?
                "点选后核对输入，再发送。待审操作需在本机查看任务，用本次六位码确认。":
                "未核实本机任务权限。需要同版中枢、本机 profile 和 agent 授权。");
            if(state?["agent_enabled"]?.GetValue<bool>()==true){
                var commands=new WrapPanel();Body.Children.Add(commands);
                foreach(var sample in new[]{"开启本机提醒","5分钟后提醒我喝水","关闭本机提醒","开启构建提醒","关闭构建提醒",
                    "查看任务","确认任务","继续任务","取消任务","安排听歌并核对","规划如果未运行则打开QQ音乐"})
                    commands.Children.Add(Btn(sample,()=>Draft(sample),true));
            }
            Heading("构建跟踪");Line(Jobs.Text);Line("在项目根目录运行任务命令。只构建，不发布。");
            foreach(var type in new[]{"desktop","firmware"})Command("复制"+(type=="desktop"?"桌面":"固件")+"构建命令",()=>{Clipboard.SetText("python scripts/bian_build.py "+type);Toast("已复制");});
            if(state?["tasks"] is JsonArray jobs)foreach(var t in jobs.Where(x=>x!=null)){
                Heading(JobText(t!));Line(DateTimeOffset.FromUnixTimeSeconds(t!["started"]!.GetValue<long>()).LocalDateTime.ToString("g"));
                if(t["status"]!.ToString()=="running"){Command("仅在失败时提醒",async()=>await Update("watch","failure",t["id"]!.ToString()));Command("取消提醒",async()=>await Update("watch","off",t["id"]!.ToString()));}
            }
        }
        if(n==3){
            Heading("我的电脑");Line(Connection.Text);
            var panel=new WrapPanel();Body.Children.Add(panel);
            foreach(var a in new[]{"打开计算器","打开记事本","打开资源管理器","打开任务管理器","切换静音","音量小一点","音量大一点","播放或暂停","下一首"})
                panel.Children.Add(Btn(a,()=>{try{Toast(Local(a)!);}catch{Toast("Windows 未确认这项操作");}},true));
            Heading("主人服务");
            Command("云端连接、音量、电量、播报与制动",()=>Go(6));
            Heading("彼岸机器人");Line(robot);
            Line("语音连接由 V5 中枢确认。当前实机禁动，紧急时请现场停机。");
            if(hub && ScopedHub)
                Command("请求急停并核验回执",async()=>Toast(await Brake()));
            if(hub && ScopedHub && Paired(state)){
                Heading("新板手控 · 仅仿真");
                Command("准备单次点动",async()=>Toast(await DesktopClient.Manual("prepare")));
                var controls=new WrapPanel();Body.Children.Add(controls);
                foreach(var (title,action) in new[]{("前进","forward"),("后退","backward"),("左转","turn_left"),("右转","turn_right")})
                    controls.Children.Add(Btn(title,async()=>Toast(await DesktopClient.Manual(action)),true));
            }
            Heading("跨端续聊");Line("车端按键开启语音，半双工收音最长 30 秒。不能远程开麦。");
            Line(VoiceStatus());
            if(hub&&CanDiscover(state))Command("重新发现语音设备",async()=>{
                try{
                    await Discover();
                    await Refresh();
                    Toast("请核实当前设备，再单独确认配对。");
                }catch{Toast("未确认当前设备，请检查网关、设备连接和注册状态后刷新。");}
            });
            const string consent="仅确认刚才已核实归属的在线设备。配对会清空中枢历史。若两端开启共享，最近两轮与称呼可传至网关。已授权的应用可被唤起，自动运动禁用。确认配对？";
            if(hub&&PairingOffer(state) is string offer)Command("确认配对当前语音设备",async()=>{
                if(MessageBox.Show(consent,"彼岸",MessageBoxButton.YesNo)==MessageBoxResult.Yes)await Update("pair",offer);
            });
            if(hub&&CanUnpair(state))Command("解除语音共享",async()=>await Update("pair",""));
            Command("刷新连接",async()=>{await Refresh();Go(3);});
        }
        if(n==4){
            Heading("我该怎么称呼你？");var box=new TextBox{Text=alias,Background=B("Well"),Foreground=B("Text"),Padding=new Thickness(12),MaxLength=16,BorderThickness=new Thickness(0)};Body.Children.Add(box);
            if(ScopedHub)Command("在中枢保存称呼",async()=>{
                if(!hub){Toast("中枢离线，未保存。");return;}
                await Update("alias",box.Text.Trim());
            });
            else Command("保存称呼",async()=>{alias=box.Text.Trim();if(alias=="")alias="玄冥";Save();await Update("alias",alias);Toast("已保存本机称呼");});
            Heading("本机私人记忆");
            Line("偏好支持饮品、颜色、称呼和音乐。核对后发送，写入需在任务中确认。记忆对照仅在已配置的本机服务上单独授权。");
            if(state?["agent_enabled"]?.GetValue<bool>()==true){
                var commands=new WrapPanel();Body.Children.Add(commands);
                foreach(var sample in new[]{"我的饮品是什么","记住我的饮品是茶然后核对","更正我的饮品为水并核对","忘记我的饮品",
                    "查看任务","开启记忆对照","关闭记忆对照","记忆对照结果","清除对照副本"})
                    commands.Children.Add(Btn(sample,()=>Draft(sample),true));
            }else Line("本机任务未开启或中枢未连接。");
            Heading("对话隐私");Line("独立模式的聊天历史仅保存在内存。清除不影响外部模型服务的记录。");
            Command("清空近期对话",async()=>{if(MessageBox.Show("确认清空当前桌面和已连接中枢的会话？","彼岸",MessageBoxButton.YesNo)!=MessageBoxResult.Yes)return;Interrupt();turns.Clear();Question.Text="";Answer.Text=alias+"，今天想聊点什么？";RenderSide();await Update("clear","");});
        }
        if(n==5){
            Heading("Windows 原生桌面   ·   5.0");Line("Ctrl + Alt + B   打开主窗     /     Ctrl + Alt + J   置顶小窗");Line("Ctrl + K   输入     /     Esc   中断回复或朗读");
            Command(reading?"关闭系统朗读":"打开系统朗读",()=>{ToggleAudio(this,new());Go(5);});
            Command("显示悬浮陪伴",ShowCompanion);
            Heading("本机对话模型");
            Line(!hub?"请用个人启动入口运行本机中枢。":state?["local_model"]?.GetValue<bool>()==true?
                "已配置本机模型。请另外启动模型服务，能否回答以实际应答为准。":
                "未检测到本机模型配置。请检查 hub.toml 的 llm 设置并启动模型服务。");
            Heading("软件问答授权");
            if(state?["auto_enabled"]?.GetValue<bool>()==true){
                Line(state["auto_id"]?.ToString() is {Length:>0} id?
                    $"自动切换电脑标识 {id} · 请在云端或网页核对。自动模式最多接收两轮已授权的问答。":"自动切换已暂停。");
            }
            if(state?["software_allowed"]?.GetValue<bool>()==true||state?["auto_enabled"]?.GetValue<bool>()==true){
                var enabled=state["prefs"]?["software_paused"]?.GetValue<bool>()!=true;
                Line("暂停会撤销自动模式和软件问答，跨重启保留。设备主人逐题授权仍须单独管理。");
                Command(enabled?"暂停接收软件问题":"恢复接收软件问题",async()=>{
                    try{
                        var result=await Post("update",new{op="software_paused",value=enabled});
                        if(result["ok"]?.GetValue<bool>()!=true)throw new InvalidOperationException();
                        await Refresh();Go(5);
                        Toast(enabled?"已暂停接收软件问题":"已恢复接收软件问题，自动模式需重新开启");
                    }catch{Toast("授权变化未确认，请刷新核实");}
                });
            }else Line("接收软件问题需本机模型、出站桥及 software_chat 授权。当前不可用。");
            Heading("用量与费用 · 本机中枢");
            Line(OwnerPanel.Usage(state?["usage"]));
            Line("本进程累计，按配置单价估算，未知未计入。网关用量在云端面板另列。");
            Command("打开云端面板",()=>Go(6));
            Heading("连接");Line(Connection.Text);Line("本机输入只走本机规则或本机主模型。网关需单独连接，私人内容不会自动转交。Windows 听写受系统隐私设置约束。直达急停需配置小车地址。");
            Command("退出桌面程序",Quit);
        }
    }
    internal static async Task Verify(string dir){
        try{
            var w=new MainWindow(true){ShowActivated=false,Left=-4000,Top=-3000,WindowStartupLocation=WindowStartupLocation.Manual};
            w.Show();await Task.Delay(350);
            for(int i=0;i<w.pages.Length;i++){w.Go(i);w.UpdateLayout();}
            w.SetForm(true);w.ShowCompanion();w.floating!.UpdateLayout();w.floating.Hide();w.SetForm(false);
            w.Go(0);w.UpdateLayout();
            var bmp=new RenderTargetBitmap((int)w.ActualWidth,(int)w.ActualHeight,96,96,PixelFormats.Pbgra32);bmp.Render(w);
            var enc=new PngBitmapEncoder();enc.Frames.Add(BitmapFrame.Create(bmp));
            using(var f=File.Create(Path.Combine(dir,"native.png")))enc.Save(f);
            File.WriteAllText(Path.Combine(dir,"verified.txt"),"WPF render OK");
            Application.Current.Shutdown(0);
        }catch(Exception ex){File.WriteAllText(Path.Combine(dir,"failed.txt"),ex.GetType().Name+" "+ex.StackTrace);Application.Current.Shutdown(1);}
    }
}
