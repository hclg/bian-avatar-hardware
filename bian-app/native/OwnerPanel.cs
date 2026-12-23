using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json.Nodes;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;

namespace Bian;

internal sealed class OwnerPanel : StackPanel
{
    readonly PasswordBox code=new(){MaxLength=43,Padding=new Thickness(10)};
    readonly TextBox draft=new(){MaxLength=180,Padding=new Thickness(10)};
    readonly CheckBox once=new(){Content="仅这次用电脑模型，基础问答仍由网关处理",Margin=new Thickness(0,10,0,6)};
    readonly Button login=new(){Content="连接主人服务"};
    readonly TextBlock status=Line(), cost=Line(), result=Line(), brake=Line(), chat=Line();
    readonly Dictionary<string,Button> buttons=new();
    readonly string origin=Environment.GetEnvironmentVariable("BIAN_OWNER_ORIGIN")??"";
    OwnerClient? client;
    JsonObject? snapshot;
    int poll, serial, stopSerial;
    bool pending;
    static TextBlock Line(string label="")=>new(){Text=label,Margin=new Thickness(0,7,0,7),TextWrapping=TextWrapping.Wrap};
    public static string Usage(JsonNode? u)=>u==null?"暂无用量统计":
        $"{u["turns"]} 轮 · {u["calls"]} 次调用 · 已知费用 {u["known"]}（含 {u["estimated"]} 次估算），未定价 {u["unpriced"]} 次";

    public OwnerPanel()
    {
        Children.Add(Line("输入限时软件码即可聊天，无需机器人。设备操作需另用设备主人码。不会转交本机历史、桌面令牌、文件或审批。退出清空面板，撤销需维护者操作。"));
        try{
            Children.Add(Line("受信来源  "+OwnerClient.ValidateOrigin(origin).GetLeftPart(UriPartial.Authority)));
        }catch{
            Children.Add(Line("未配置有效 BIAN_OWNER_ORIGIN。请由维护者设置可信 HTTPS 源并重启。不要输入设备密钥。"));
            return;
        }
        Children.Add(code);
        code.ToolTip="主人访问码";
        Children.Add(login);
        login.Click+=async (_,_)=>{
            if(client!=null){Logout("已退出主人服务");return;}
            try{client=new OwnerClient(origin,code.Password.Trim());}
            catch{status.Text="请检查专用主人访问码";return;}
            finally{code.Clear();}
            code.Visibility=Visibility.Collapsed;login.Content="退出主人服务";
            status.Text="正在核验…";
            await Refresh();
        };
        Children.Add(status);
        var refresh=new Button{Content="刷新连接"};
        refresh.Click+=async (_,_)=>{if(client==null)status.Text="请先连接主人服务";else await Refresh();};
        Children.Add(refresh);
        Children.Add(Line("本次问题或播报内容 · 最多 180 字。配对与解绑请在「设备」中操作。"));
        Children.Add(draft);Children.Add(once);
        var row=new WrapPanel();Children.Add(row);
        foreach(var (op,title) in new[]{("chat","发送问题"),("speak","机器人播报"),("silence","中止播报"),
                                         ("volume","查音量"),("battery","查电量"),("stop","请求制动")}){
            var button=new Button{Content=title,Margin=new Thickness(3),Background=(Brush)Application.Current.FindResource("Well")};
            if(op=="stop")button.Foreground=Brushes.Firebrick;
            button.Click+=async (_,_)=>await Act(op);
            buttons.Add(op,button);row.Children.Add(button);
        }
        brake.Foreground=Brushes.Firebrick;
        Children.Add(brake);Children.Add(result);Children.Add(chat);
        Children.Add(Line("停播不制动。回执不能证明实际静止，紧急时请现场停机。"));
        Children.Add(cost);
        Children.Add(Line("仅当前授权在网关本进程完成的普通请求，按配置单价估算，不含电脑和未知费用。"));
        Render(null);
    }

    public void Logout(string reason)
    {
        client?.Dispose();client=null;poll++;serial++;stopSerial++;pending=false;
        code.Clear();code.Visibility=Visibility.Visible;login.Content="连接主人服务";
        draft.Clear();result.Text=brake.Text=chat.Text="";Render(null);status.Text=reason;
    }

    void Render(JsonObject? next)
    {
        if(next==null || snapshot?["windows"]?.ToString()!=next["windows"]?.ToString())once.IsChecked=false;
        once.IsEnabled=next?["windows"]!=null;
        if(snapshot!=null && snapshot["view"]?.ToString()!=next?["view"]?.ToString())
            result.Text="会话已变化，之前的读数失效，未补发。";
        snapshot=next;
        cost.Text=Usage(next?["usage"]);
        draft.IsEnabled=next!=null;
        var limits=new HashSet<string>();
        foreach(var (op,button) in buttons){
            var why=next?["actions"]?[op]?.GetValue<string>()??"请先连接兼容的网关";
            button.IsEnabled=why=="" && (!pending || op is "stop" or "silence");
            if(why!="")limits.Add(why);
        }
        if(next==null){status.Text=client==null?"还未连接":"网关失联，不会补发。";return;}
        var pc=next["computer"]?.ToString() switch{
            "paired"=>"已配对","unpaired"=>"未配对","offline"=>"离线","disabled"=>"未启用",
            "ready"=>"本机模型可选","restricted"=>"未授权","no_device"=>"桥在线","incompatible"=>"需升级",_=>"未核实"};
        var model=next["model"]?.GetValue<bool>()==true?"网关规则与本地模型":"网关规则";
        var robot=next["device"]?.GetValue<bool>()==true?"在线":"离线";
        var software=next["software"]?.GetValue<bool>()==true;
        if(software)robot="未授权";
        status.Text=(software?"软件会话 · 网关本地模型最多保留两轮，15 分钟闲置失效。":"")+$"{model} · 电脑{pc} · 机器人{robot}。"+string.Join("。",limits)
            +(once.IsEnabled?"":software?" 转交需电脑开启软件问答授权。":" 电脑转交需当前配对与模型授权。")
            +(next["playing"]?.GetValue<bool>()==true?" 正在播报。":"");
    }

    public async Task Refresh()
    {
        var active=client;
        if(active==null)return;
        var stamp=++poll;
        try{
            var next=await active.State();
            if(stamp==poll)Render(next);
        }catch(UnauthorizedAccessException){if(active==client)Logout("主人码已失效或被撤销");}
        catch(NotSupportedException){if(active==client)Logout("请成套升级网关");}
        catch{if(stamp==poll)Render(null);}
    }

    async Task Act(string op)
    {
        var active=client;
        var state=snapshot;
        var urgent=op is "stop" or "silence";
        if(active==null||state==null||(!urgent&&pending))return;
        if(op is "chat" or "speak" && string.IsNullOrWhiteSpace(draft.Text)){
            result.Text="请先输入内容";return;
        }
        var useComputer=op=="chat" && once.IsChecked==true;
        var text=draft.Text;
        if(op=="chat"){once.IsChecked=false;draft.Clear();}
        var target=op=="stop"?brake:op=="chat"?chat:result;
        var stamp=op=="stop"?++stopSerial:op=="chat"?0:++serial;
        bool Current()=>active==client && stamp==(op=="stop"?stopSerial:op=="chat"?0:serial);
        if(!urgent)pending=true;
        Render(state);
        target.Text=op=="stop"?"正在请求制动，请现场确认。":"正在核验…";
        try{
            var answer=await active.Send(state,op,text,useComputer);
            if(!Current())return;
            var route=answer["via"]?.ToString() switch{
                "windows_model"=>"电脑模型 · 仅文字","gateway_model"=>"网关模型 · 仅文字",_=>"网关"};
            target.Text=state["view"]?.ToString()!=snapshot?["view"]?.ToString()?
                "会话变化，结果未知。请现场核实。":route+" · "+(answer["message"]?.ToString()??"未获有效回执");
        }catch(UnauthorizedAccessException){if(active==client)Logout("授权失效，未确认执行结果");}
        catch{if(Current())target.Text="结果未知，未补发。请现场核实。";}
        finally{
            if(active==client){
                if(!urgent)pending=false;
                Render(snapshot);await Refresh();
            }
        }
    }
}
