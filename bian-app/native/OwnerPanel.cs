using System;
using System.Collections.Generic;
using System.Linq;
using System.Net;
using System.Net.Http;
using System.Text.Json.Nodes;
using System.Threading;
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
    readonly Button automatic=new(){Content="自动切换"};
    readonly TextBlock direction=Line();
    bool changing;
    readonly Button login=new(){Content="连接主人服务"};
    readonly TextBlock status=Line(), cost=Line(), result=Line(), brake=Line(), chat=Line();
    readonly Dictionary<string,Button> buttons=new();
    readonly string origin=Environment.GetEnvironmentVariable("BIAN_OWNER_ORIGIN")??(DesktopClient.LocalV4?"https://bian-chat.hclogo.cn":"");
    OwnerClient? client;
    JsonObject? snapshot;
    int poll, serial, stopSerial;
    bool pending;
    CancellationTokenSource? waiting;
    string? lastProvider;
    readonly StackPanel remote=new();
    readonly ComboBox source=new(){ItemsSource=new[]{"硅基流动 · 日常快答","AG Gemini · 深思考"},SelectedIndex=0};
    readonly TextBox ticket=new(){IsReadOnly=true,TextWrapping=TextWrapping.Wrap};
    readonly Button check=new(){Content="生成申请串 / 检查许可"}, release=new(){Content="撤销本页许可"};
    readonly Button interrupt=new(){Content="停止等待",Visibility=Visibility.Collapsed};
    readonly Button recover=new(){Content="取回上次原文",Visibility=Visibility.Collapsed};
    string? failedDraft;
    string? pendingText;
    readonly TextBlock permission=Line(), routeHint=Line();
    static readonly string[] Choices={"只用规则或勾选电脑","按需选择 · 仅本题",
        "日常快答 · 仅本题","日常快答 · 连续对话","Gemini 深思考 · 仅本题","Gemini 深思考 · 连续对话"};
    static readonly string[] TransitionChoices={"网关回环快答或勾选电脑","Gemini 深思考 · 仅本题","Gemini 深思考 · 连续对话"};
    readonly ComboBox mode=new(){ItemsSource=Choices,SelectedIndex=0};
    string Selected=>source.SelectedIndex==1?"ag":"qwen";
    bool Transition=>mode.ItemsSource==TransitionChoices;
    bool Continuous=>Transition?mode.SelectedIndex==2:mode.SelectedIndex is 3 or 5;
    string? Destination=>Transition?(mode.SelectedIndex>0?"ag":null):mode.SelectedIndex switch{
        1=>OwnerClient.Suggested(draft.Text),2 or 3=>"qwen",4 or 5=>"ag",_=>null};
    static string ProviderName(JsonObject? state,string provider)=>provider=="qwen"?
        "硅基流动"+(state?["remote"]?["qwen"]==null?"":" · "+(state?["fast_model"]?.ToString()??"Qwen/Qwen2.5-7B-Instruct")):
        "AG Gemini"+(state?["deep_model"] is JsonNode model?" · "+model:"");
    bool CanSend()=>mode.SelectedIndex>=0&&(Destination==null||client!=null&&client.Allowed(Destination)&&
        (!Transition||!Continuous||client.Grant("ag")!=null)&&
        (Transition||mode.SelectedIndex!=1||client.Allowed("ag")&&client.Allowed("qwen")));
    static TextBlock Line(string label="")=>new(){Text=label,Margin=new Thickness(0,7,0,7),TextWrapping=TextWrapping.Wrap};
    public static string Usage(JsonNode? u)=>u==null?"暂无用量统计":
        $"{u["turns"]} 轮 · {u["calls"]} 次调用 · 已知费用 {u["known"]}（含 {u["estimated"]} 次估算），未定价 {u["unpriced"]} 次";

    public OwnerPanel()
    {
        Children.Add(Line("输入软件码即可聊天，无需机器人。设备操作需另用设备主人码。不会转交本机历史、桌面令牌、文件或审批。退出清空面板，软件码由维护者撤销。"));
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
        Children.Add(direction);Children.Add(automatic);BuildRemote();Children.Add(draft);Children.Add(once);
        draft.KeyDown+=async (_,e)=>{
            if(e.Key!=System.Windows.Input.Key.Enter)return;
            e.Handled=true;
            if(pending){chat.Text="仍在等待上一条回复，草稿未发送。";return;}
            if(buttons["chat"].IsEnabled)await Act("chat");
        };
        automatic.Click+=async (_,_)=>await TogglePreference();
        var row=new WrapPanel();Children.Add(row);
        foreach(var (op,title) in new[]{("chat","发送问题"),("speak","机器人播报"),("silence","中止播报"),
                                         ("volume","查音量"),("battery","查电量"),("stop","请求制动")}){
            var button=new Button{Content=title,Margin=new Thickness(3),Background=(Brush)Application.Current.FindResource("Well")};
            if(op=="stop")button.Foreground=Brushes.Firebrick;
            button.Click+=async (_,_)=>await Act(op);
            buttons.Add(op,button);row.Children.Add(button);
        }
        brake.Foreground=Brushes.Firebrick;
        Children.Add(interrupt);Children.Add(brake);Children.Add(result);Children.Add(chat);BuildTopics();
        Children.Add(recover);
        recover.Click+=(_,_)=>{
            if(draft.Text.Length>0){result.Text="请先处理当前草稿。";return;}
            draft.Text=failedDraft??"";RememberFailure(null);draft.Focus();
        };
        Children.Add(Line("停播不制动。回执不能证明实际静止，紧急时请现场停机。"));
        Children.Add(cost);
        Children.Add(Line("仅当前授权在网关本进程完成的普通请求，按配置单价估算，不含电脑和未知费用。"));
        Render(null);
    }

    void BuildRemote()
    {
        var tools=new StackPanel();
        tools.Children.Add(Line("自用资格由管理员开通和撤销，重登保留。逐页许可请仅提供申请串，等待自动核验，退出失效。勿发送软件码。"));
        tools.Children.Add(source);tools.Children.Add(check);tools.Children.Add(ticket);
        tools.Children.Add(permission);tools.Children.Add(release);
        remote.Children.Add(new Expander{Header="本面板远端许可",Content=tools});
        remote.Children.Add(mode);remote.Children.Add(routeHint);Children.Add(remote);
        source.SelectionChanged+=(_,_)=>{ticket.Clear();permission.Text="";PermissionButtons(snapshot);};
        check.Click+=async(_,_)=>await Permission(false);
        release.Click+=async(_,_)=>await Permission(true);
        interrupt.Click+=(_,_)=>StopWaiting();
        draft.TextChanged+=(_,_)=>Hint();
        mode.SelectionChanged+=(_,_)=>{
            if(mode.SelectedIndex>0)once.IsChecked=false;
            if(client!=null)_=End(client);
            Hint();
        };
        once.Checked+=(_,_)=>mode.SelectedIndex=0;
    }

    void PermissionButtons(JsonObject? next)
    {
        bool personal=client?.Grant(Selected)!=null;
        check.IsEnabled=!personal&&!changing&&!pending&&next?["remote"]?[Selected]?.GetValue<bool>()==true;
        release.IsEnabled=!personal&&!changing&&client?.Allowed(Selected)==true;
        if(personal){ticket.Clear();permission.Text="本人自用已开通，直接选择回答端。";}
    }

    static async Task End(OwnerClient active)
    {
        try{await active.EndRemote();}catch{/* Discarded locally. No retry. */}
    }

    void Hint()
    {
        routeHint.Text=client?.Automatic==true?
            (Transition?"电脑离线时由网关回环接续。":"电脑或其模型离线时，新问题会发送给"+ProviderName(snapshot,"qwen")+"，可能计费。"):
            mode.SelectedIndex<0?"对话已结束，请重新选择回答端。":
            Destination is string p?
            "当前 "+ProviderName(snapshot,p)+(CanSend()?(Continuous?" · 只外发本题和开启后该模型最近两轮普通问答，切换或闲置 15 分钟结束上下文":" · 只外发本题")+
                "。本地规则不消耗选择。可能计费，勿输入隐私。":Transition&&Continuous?" · 连续对话需管理员开通自用。":
                !Transition&&mode.SelectedIndex==1?" · 按需选择须两项均获准。":" · 尚未获准。"):
            Transition?"当前网关回环，不发往 Gemini。":"未选择外部推理。";
        if(buttons.TryGetValue("chat",out var button))
            button.IsEnabled=CanSend()&&!pending&&!changing&&snapshot?["actions"]?["chat"]?.ToString()==""&&
                (client?.Automatic!=true||snapshot?["route"]!=null);
    }

    void StopWaiting()
    {
        if(waiting==null)return;
        waiting.Cancel();
        if(lastProvider!=null)RememberFailure(pendingText);
        mode.SelectedIndex=lastProvider!=null&&client?.Automatic!=true?-1:0;
        chat.Text="已停止等待，未补发。上游可能已收到并计费。";
        if(client!=null)_=CancelSession(client);
    }

    static async Task CancelSession(OwnerClient active)
    {
        try{await active.Cancel();}catch{/* Locally invalid even if cancellation cannot be delivered. */}
    }

    void RememberFailure(string? text)
    {
        failedDraft=text;
        recover.Visibility=text==null?Visibility.Collapsed:Visibility.Visible;
    }

    void ClearRemote(string p,bool expired=true)
    {
        bool selected=(!Transition&&mode.SelectedIndex==1)||Destination==p;
        if(lastProvider==p){
            if(waiting!=null)StopWaiting();
            chat.Text="该提供方许可已失效或撤销，未补发。";lastProvider=null;
        }
        if(selected)mode.SelectedIndex=expired?-1:0;
        if(Selected==p){ticket.Clear();permission.Text="请重新申请。";}
    }

    async Task Permission(bool revoke)
    {
        var active=client;
        var state=snapshot;
        if(active==null||state==null||changing)return;
        string p=Selected;
        changing=true;poll++;Render(state);
        try{
            string message;
            if(revoke){
                ClearRemote(p,false);
                message=await active.Release(p)?"已撤销，软件码不变。":"服务端撤销未确认，请联系管理员。";
                if(p=="qwen"&&active.Automatic)await CancelSession(active);
            }else{
                var reply=await active.Access(state,p);
                if(active!=client)return;
                ticket.Text=active.Allowed(p)?"":reply["request"]!.ToString();
                message=active.Allowed(p)?"已获准至 "+DateTimeOffset.FromUnixTimeSeconds(reply["until"]!.GetValue<long>()).LocalDateTime+
                    "，请主动选择回答端。":"申请串 10 分钟内有效，等待自动核验。";
            }
            if(active==client)permission.Text=message;
        }catch(UnauthorizedAccessException){if(active==client)Logout("软件码已失效");}
        catch{if(active==client)permission.Text="许可变更未确认，请联系管理员。";}
        finally{if(active==client){changing=false;Render(snapshot);await Refresh();}}
    }

    readonly ComboBox choices=new(){MinHeight=32};
    readonly TextBox incoming=new(){MaxLength=16,Padding=new Thickness(6),ToolTip="另一端的 16 位接续码"};
    readonly TextBlock preview=Line(), guidance=Line();
    readonly StackPanel topics=new();
    readonly Button take=new(){Content="确认并新开对话"}, share=new(){Content="生成接续码"};
    readonly Button list=new(){Content="查看最近两轮"}, peek=new(){Content="预览接收"};
    readonly Button withdraw=new(){Content="清除预览并撤销未接收的码"};
    JsonObject? received;
    readonly System.Windows.Threading.DispatcherTimer expiry=new(){Interval=TimeSpan.FromSeconds(90)};

    static string Describe(JsonNode row)=>$"我 · {row["user"]}\n彼岸 · {row["reply"]}";

    void BuildTopics()
    {
        Children.Add(new Expander{Header="跨端续聊 · 仅限个人软件授权",Content=topics});
        topics.Children.Add(Line("两端分别登录同一份已开通接续的个人软件码。仅可选一轮网关中文普通问答，勿含隐私。不带记忆、任务或授权。自动模式和设备码不可用。"));
        foreach(var element in new UIElement[]{list,choices,preview,share,Line("接收另一端的 16 位接续码"),
                incoming,peek,guidance,take,withdraw})topics.Children.Add(element);
        choices.DisplayMemberPath="Key";
        choices.SelectionChanged+=(_,_)=>{
            if(choices.SelectedItem is KeyValuePair<string,JsonNode> pair)preview.Text=Describe(pair.Value);
            share.IsEnabled=choices.SelectedIndex>=0;
        };
        list.Click+=async (_,_)=>await Exchange("topics");
        share.Click+=async (_,_)=>await Exchange("share");
        peek.Click+=async (_,_)=>await Exchange("peek");
        take.Click+=async (_,_)=>await Exchange("take");
        withdraw.Click+=async (_,_)=>await Exchange("discard");
        expiry.Tick+=(_,_)=>{ClearTopics();guidance.Text="预览已关闭，过期后须重新生成。";};
        ClearTopics();
    }

    void ClearTopics()
    {
        expiry.Stop();received=null;incoming.Clear();choices.Items.Clear();
        guidance.Text=preview.Text="";
        take.IsEnabled=share.IsEnabled=false;
        choices.IsEnabled=list.IsEnabled=peek.IsEnabled=incoming.IsEnabled=true;
    }

    async Task Exchange(string op)
    {
        var active=client;
        var state=snapshot;
        if(active==null||state==null||changing||pending||active.Automatic)return;
        changing=true;poll++;Render(state);
        try{
            if(op=="topics"){
                ClearTopics();
                foreach(var item in await active.Topics(state)){
                    if(active!=client)return;
                    if(item!=null)choices.Items.Add(new KeyValuePair<string,JsonNode>(item["user"]!.ToString(),item));
                }
                if(active!=client)return;
                guidance.Text=choices.Items.Count>0?"请选择一轮并核对预览。":"暂无可选的简短中文问答。";
            }else if(op=="discard"){
                await active.Withdraw();
                if(active==client){ClearTopics();guidance.Text="已撤销未接收的接续码。";}
            }else if(op=="take"&&received!=null){
                mode.SelectedIndex=0;
                var pair=received;
                await active.Accept(state);
                if(active!=client)return;
                ClearTopics();once.IsChecked=false;draft.Clear();
                chat.Text="已接续一轮 · 网关旧回答\n"+Describe(pair);
            }else{
                if(op=="share"&&choices.SelectedItem is KeyValuePair<string,JsonNode> selection){
                    var transfer=await active.Share(state,selection.Value);
                    if(active!=client)return;
                    guidance.Text="本人另一端输入  "+transfer+"  · 90 秒内有效";
                }else if(op=="peek"){
                    var input=incoming.Text;ClearTopics();
                    var pair=await active.Preview(state,input);
                    if(active!=client)return;
                    received=pair;preview.Text=Describe(pair);take.IsEnabled=true;
                    guidance.Text="请核对预览。确认后替换当前软件对话，下一题由网关回答。";
                }else return;
                choices.IsEnabled=list.IsEnabled=share.IsEnabled=peek.IsEnabled=incoming.IsEnabled=false;
                expiry.Start();
            }
        }catch(UnauthorizedAccessException){if(active==client)Logout("主人码已失效或被撤销");}
        catch{
            if(active==client){
                ClearTopics();guidance.Text="接续未确认，请检查授权或有效期。未重试，接续码最多保留 90 秒。";
            }
        }finally{
            if(active==client){changing=false;Render(state);await Refresh();}
        }
    }

    async Task TogglePreference()
    {
        var active=client;
        var state=snapshot;
        if(active==null||changing)return;
        if(!active.Automatic){
            if(pending||state?["offer"]==null)return;
            if(state["remote"]!=null&&!Transition&&!active.Allowed("qwen"))return;
            var fallback=state["remote"]!=null&&!Transition?"电脑或其模型离线时把新问题发送给"+ProviderName(state,"qwen")+"，可能计费。两端各自保留最近两轮，不互传。":
                "电脑离线时网关本地模型接续，仅共享开启后最近两轮普通问答。";
            var disclosure=$"请在电脑设置核对标识 {state["auto_id"]}。新问题先到网关，优先用这台电脑。{fallback}同机复核后自动切回。\n不传本机历史、任务或私人记忆。请勿输入隐私。可随时关闭，闲置 15 分钟失效。";
            if(MessageBox.Show(disclosure,"本次会话允许自动切换？",MessageBoxButton.YesNo,MessageBoxImage.Question,MessageBoxResult.No)!=MessageBoxResult.Yes
                ||active!=client||snapshot?["offer"]?.ToString()!=state["offer"]?.ToString())return;
        }
        ClearTopics();changing=true;poll++;once.IsChecked=false;mode.SelectedIndex=0;Render(snapshot);
        try{
            if(active.Automatic)await active.Cancel();else await active.Prefer(state!);
            if(active==client)chat.Text=active.Automatic?"自动模式从新对话开始":"已关闭自动模式，回到逐题选择";
        }catch{
            if(active==client)chat.Text="授权变更未确认，已停止使用自动凭据，请重新核对。";
        }finally{
            if(active==client){changing=false;Render(null);await Refresh();}
        }
    }

    static async Task CloseSession(OwnerClient active)
    {
        try{await Task.WhenAll(active.Cancel(),active.Release("qwen"),active.Release("ag"));}catch{/* No retry. */}
        finally{active.Dispose();}
    }

    public void Logout(string reason)
    {
        RememberFailure(null);pendingText=null;
        waiting?.Cancel();waiting=null;lastProvider=null;interrupt.Visibility=Visibility.Collapsed;
        ticket.Clear();permission.Text="";mode.SelectedIndex=0;
        if(client!=null)_=CloseSession(client);
        changing=false;client=null;poll++;serial++;stopSerial++;pending=false;
        ClearTopics();code.Clear();code.Visibility=Visibility.Visible;login.Content="连接主人服务";
        draft.Clear();result.Text=brake.Text=chat.Text="";Render(null);status.Text=reason;
    }

    void Render(JsonObject? next)
    {
        if(next==null || snapshot?["windows"]?.ToString()!=next["windows"]?.ToString())once.IsChecked=false;
        bool auto=client?.Automatic==true;
        topics.IsEnabled=!auto&&!changing&&!pending&&next?["continuation"]?.GetValue<bool>()==true;
        if(next==null||auto||next["continuation"]?.GetValue<bool>()!=true)ClearTopics();
        once.IsEnabled=!auto&&!pending&&!changing&&next?["windows"]!=null;
        var external=next?["remote"]!=null;
        if(next!=null&&Transition!=(next["transition_local"]!=null)){
            bool ended=mode.SelectedIndex!=0;
            mode.ItemsSource=next["transition_local"]!=null?TransitionChoices:Choices;
            mode.SelectedIndex=ended?-1:0;
        }
        if(Transition&&source.SelectedIndex!=1){
            source.SelectedIndex=1;
        }
        remote.Visibility=external?Visibility.Visible:Visibility.Collapsed;
        mode.IsEnabled=!changing&&!pending&&!auto;
        source.IsEnabled=!changing&&!Transition;
        PermissionButtons(next);
        automatic.Content=auto?"关闭自动":"本次会话自动切换";
        automatic.IsEnabled=!changing&&(auto||(!pending&&next?["offer"]!=null&&(Transition||!external||client?.Allowed("qwen")==true)));
        direction.Text=external&&!Transition?(auto?next?["auto_mode"]?.ToString() switch{
            "pc"=>"电脑优先 · 已核对","offline" or "model_offline"=>"电脑或其模型离线 · 新问题使用"+ProviderName(next,"qwen"),
            "expired"=>"已失效，请关闭自动",_=>"正在复核，暂不派发问题"}:
            "网关不运行模型。"+string.Join("。",new[]{"qwen","ag"}.Select(p=>ProviderName(next,p)+
                (next?["remote"]?[p]?.GetValue<bool>()!=true?" 未启用":client?.Grant(p)!=null?" 已开通自用":client?.Allowed(p)==true?" 本页已获准":" 需申请")))):
            auto?next?["auto_mode"]?.ToString() switch{
            "pc"=>"自动 · 电脑优先，最近两轮共享","offline"=>"自动 · 电脑离线，网关接续",
            "model_offline"=>"自动 · 电脑模型未连接，网关接续",
            "expired"=>"自动授权已失效，请关闭后重新选择",_=>"正在复核，暂不派发问题"}:
            next?["offer"]!=null?"默认网关 · 可核对电脑后开启自动":"自动切换需同版网关模型和已授权的电脑，同时开启 automatic_chat。";
        if(Transition&&!auto)direction.Text="网关回环 "+next?["transition_local"]+"。"+ProviderName(next,"ag")+
            (next?["remote"]?["ag"]?.GetValue<bool>()!=true?" 未启用。":client?.Grant("ag")!=null?" 已开通自用。":
                client?.Allowed("ag")==true?" 已获准单题。":" 需申请许可。");
        if(snapshot!=null && snapshot["view"]?.ToString()!=next?["view"]?.ToString())
            result.Text="会话已变化，之前的读数失效，未补发。";
        snapshot=next;
        cost.Text=Usage(next?["usage"]);
        draft.IsEnabled=next!=null;
        var limits=new HashSet<string>();
        foreach(var (op,button) in buttons){
            var why=next?["actions"]?[op]?.GetValue<string>()??"请先连接兼容的网关";
            button.IsEnabled=why=="" && (!pending || op is "stop" or "silence")
                && (op!="chat"||(!changing&&(!auto||next?["route"]!=null)));
            if(why!="")limits.Add(why);
        }
        Hint();
        if(next==null){status.Text=client==null?"还未连接":"网关失联，不会补发。";return;}
        var pc=next["computer"]?.ToString() switch{
            "paired"=>"已配对","unpaired"=>"未配对","offline"=>"离线","disabled"=>"未启用",
            "ready"=>"本机模型可选","restricted"=>"未授权","no_device"=>"桥在线","incompatible"=>"需升级",_=>"未核实"};
        var model=external?"按本面板选择回答端":next["model"]?.GetValue<bool>()==true?"网关模型已配置，以实际回答为准":"网关模型未配置，仅基础问答";
        var robot=next["device"]?.GetValue<bool>()==true?"在线":"离线";
        var software=next["software"]?.GetValue<bool>()==true;
        if(software)robot="未授权";
        status.Text=(software&&!external?"软件会话 · 网关本地模型最多保留两轮，15 分钟闲置失效。":"")+$"{model} · 电脑{pc} · 机器人{robot}。"+string.Join("。",limits)
            +(once.IsEnabled?"":software?" 转交需电脑开启软件问答授权。":" 电脑转交需当前配对与模型授权。")
            +(next["playing"]?.GetValue<bool>()==true?" 正在播报。":"");
    }

    public async Task Refresh()
    {
        var active=client;
        if(active==null||changing)return;
        var stamp=++poll;
        try{
            var prior=new[]{"qwen","ag"}.Where(active.Allowed).ToDictionary(p=>p,active.Grant);
            var next=await active.State();
            foreach(string p in new[]{"qwen","ag"}){
                if(stamp!=poll)return;
                if(prior.TryGetValue(p,out var old)&&active.Grant(p)!=old)ClearRemote(p);
                if(!active.HasPage(p))continue;
                if(next["remote"]?[p]?.GetValue<bool>()!=true){
                    ClearRemote(p);await active.Release(p);
                }else{
                    var access=await active.Access(next,p);
                    if(stamp!=poll)return;
                    if(!active.HasPage(p))ClearRemote(p);
                    else if(p==Selected&&active.Allowed(p)){
                        ticket.Clear();
                        permission.Text="本页已获准至 "+DateTimeOffset.FromUnixTimeSeconds(access["until"]!.GetValue<long>()).LocalDateTime+"，请主动选择回答端。";
                    }
                }
            }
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
        var session=active.Session;
        var useComputer=op=="chat" && once.IsChecked==true;
        var provider=op=="chat"&&!active.Automatic&&!useComputer?Destination:null;
        if(op=="chat"&&!CanSend())return;
        var destination=provider??(active.Automatic&&state["remote"]!=null&&!Transition?"qwen":null);
        var continuous=provider!=null&&Continuous;
        var text=draft.Text;
        if(op=="chat"&&(active.Automatic||provider!=null)&&OwnerClient.Sensitive(text)){
            chat.Text="疑似私密内容，未发送。请在本机处理。";return;
        }
        using var cancel=new CancellationTokenSource();
        if(op=="chat"){
            once.IsChecked=false;draft.Clear();lastProvider=destination;
            pendingText=text;
            waiting=cancel;interrupt.Visibility=Visibility.Visible;
            RememberFailure(null);
        }
        var target=op=="stop"?brake:op=="chat"?chat:result;
        var stamp=op=="stop"?++stopSerial:op=="chat"?0:++serial;
        bool Current()=>active==client && !cancel.IsCancellationRequested && (op!="chat"||session==active.Session) && stamp==(op=="stop"?stopSerial:op=="chat"?0:serial);
        if(!urgent)pending=true;
        Render(state);
        target.Text=op=="stop"?"正在请求制动，请现场确认。":op=="chat"?"正在等待网关回复，无需重复发送。":"正在核验…";
        try{
            var answer=await active.Send(state,op,text,useComputer,provider,continuous,s=>{
                if(Current()&&destination!=null){
                    chat.Text=ProviderName(state,destination)+" · 生成中，尚未确认\n"+s;
                    chat.BringIntoView();
                }
            },cancel.Token);
            if(!Current())return;
            var remoteStatus=answer["remote_status"]?.ToString();
            if(provider!=null){
                if(remoteStatus=="ended"||continuous&&remoteStatus==null&&answer["online_ref"]==null)mode.SelectedIndex=-1;
                else if(!continuous&&remoteStatus!="local")mode.SelectedIndex=0;
                if(answer["outcome"]?.ToString()!="replied"){
                    if(remoteStatus=="local"&&draft.Text.Length==0)draft.Text=text;
                    else RememberFailure(text);
                    if(remoteStatus is "local" or "ended")lastProvider=null;
                }
            }
            var via=answer["via"]?.ToString();
            var route=via is "qwen_partial" or "gemini_partial"?ProviderName(state,destination!)+" · 未完，不计入历史":
                op=="chat"&&answer["outcome"]?.ToString()!="replied"?(provider==null?"":ProviderName(state,provider)+" · ")+"未确认，未补发":
                answer["source"]?.ToString()=="fact"?"会话事实 · 仅当前会话":answer["via"]?.ToString() switch{
                "qwen"=>ProviderName(state,"qwen"),"gemini"=>ProviderName(state,"ag"),
                "windows_model"=>"电脑模型 · 仅文字","gateway_model"=>Transition?"网关回环 · "+state["transition_local"]:"网关模型 · 仅文字",
                "gateway" when op=="chat"=>"网关 · 本地规则",_=>"网关"};
            target.Text=state["view"]?.ToString()!=snapshot?["view"]?.ToString()?
                "会话变化，结果未知。请现场核实。":route+" · "+(answer["message"]?.ToString()??"未获有效回执");
        }catch(UnauthorizedAccessException){if(active==client)Logout("授权失效，未确认执行结果");}
        catch(HttpRequestException e) when(provider!=null&&e.StatusCode==HttpStatusCode.Forbidden){
            if(Current()){
                mode.SelectedIndex=-1;lastProvider=null;
                if(draft.Text.Length==0)draft.Text=text;else RememberFailure(text);
                target.Text=ProviderName(state,provider)+" 许可失效，未派发。请重新核验。";
            }
        }
        catch{
            if(Current()){
                if(provider!=null){mode.SelectedIndex=-1;RememberFailure(text);lastProvider=null;}
                target.Text="结果未知，可能已计费，未补发。请核对连接和许可。";
            }
        }
        finally{
            if(active==client){
                if(op=="chat"){waiting=null;pendingText=null;interrupt.Visibility=Visibility.Collapsed;}
                if(!urgent)pending=false;
                if(op=="chat"&&active.Automatic)snapshot?.Remove("route");
                Render(snapshot);await Refresh();
            }
        }
    }
}
