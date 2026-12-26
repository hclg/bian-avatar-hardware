using System;
using System.Collections.Generic;
using System.IO;
using System.Diagnostics;
using System.Reflection;
using System.Net;
using System.Net.Http;
using System.Net.Http.Json;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Threading;
using System.Threading.Tasks;

namespace Bian;
public record Turn(string user,string reply);

public static class DesktopClient
{
    static Uri HubAddress() {
        var raw=Environment.GetEnvironmentVariable("BIAN_HUB_PORT")??"8010";
        if(!int.TryParse(raw,out var port)||port<1||port>65535) throw new InvalidOperationException("中枢端口错误");
        return new Uri($"http://127.0.0.1:{port}/api/v4/");
    }
    static readonly HttpClient Client=new(new HttpClientHandler{UseProxy=false,AllowAutoRedirect=false}){
        BaseAddress=HubAddress(),Timeout=TimeSpan.FromSeconds(3)};
    static readonly HttpClient ChatClient=new(new HttpClientHandler{UseProxy=false,AllowAutoRedirect=false}){
        BaseAddress=Client.BaseAddress,Timeout=TimeSpan.FromSeconds(38)};
    public static bool ScopedHub=>!string.IsNullOrEmpty(Environment.GetEnvironmentVariable("BIAN_DESKTOP_TOKEN"));
    public static bool LocalV4 {
        get {
#if BIAN_V4_BRIDGE
            return Environment.GetEnvironmentVariable("BIAN_DESKTOP_TOKEN")==null &&
                   Environment.GetEnvironmentVariable("BIAN_HUB_PORT")==null;
#else
            return false;
#endif
        }
    }
    static volatile bool localReady;
    static async Task CheckLocalHub()
    {
        localReady=false;
        using var response=await Client.GetAsync("/health");
        response.EnsureSuccessStatusCode();
        var info=await response.Content.ReadFromJsonAsync<JsonObject>();
        if(info?["ok"]?.GetValue<bool>()!=true || info["agent"]?.ToString()!="Bian-Hub-V4"
            || info["port"]?.GetValue<int>()!=8010)
            throw new InvalidOperationException("本机中枢版本不匹配");
    }
    static string RobotBase {
        get {
            var value=Environment.GetEnvironmentVariable("BIAN_ROVER_URL")??(LocalV4?"http://192.168.1.144/":null);
            if(!Uri.TryCreate(value,UriKind.Absolute,out var uri) || uri.Scheme is not ("https" or "http")
                || uri.UserInfo!="" || uri.PathAndQuery!="/" || uri.Fragment!="")
                throw new InvalidOperationException("请配置小车基地址");
            return uri.AbsoluteUri+"api/";
        }
    }
    // A scoped desktop credential must never accompany a direct request to the rover.
    static HttpRequestMessage Request(HttpMethod method,string name)
    {
        if(!ScopedHub && !name.Contains('/')){
            bool allow=LocalV4 && (method==HttpMethod.Get && name=="state" ||
                localReady && method==HttpMethod.Post && name is ("update" or "claim" or "stream"));
            if(!allow)throw new InvalidOperationException("未确认本机中枢");
        }
        var req=new HttpRequestMessage(method,name);
        var token=Environment.GetEnvironmentVariable("BIAN_DESKTOP_TOKEN");
        if(!string.IsNullOrEmpty(token) && !name.Contains('/') && !name.Contains(':'))
            req.Headers.Authorization=new System.Net.Http.Headers.AuthenticationHeaderValue("Bearer",token);
        return req;
    }
    public static async Task<JsonObject?> Get(string name)
    {
        bool legacy=LocalV4 && name=="state";
        if(legacy)await CheckLocalHub();
        using var req=Request(HttpMethod.Get,name);
        using var response=await Client.SendAsync(req);
        response.EnsureSuccessStatusCode();
        var state=await response.Content.ReadFromJsonAsync<JsonObject>();
        if(legacy){
            if(state?["local"]?.GetValue<bool>()!=true || state["ok"]?.GetValue<bool>()!=true ||
               state["prefs"] is not JsonObject || state["pairing"]!=null || state["epoch"]==null)
                throw new InvalidOperationException("无法确认 V4 本机协议");
            localReady=true;
        }
        return state;
    }
    public static async Task<JsonObject?> Rover()=>await Get(RobotBase+"status");
    // Both the Hub and ESP32 read a fixed Content-Length. JsonContent streams
    // chunked JSON and can appear as an empty request on these endpoints.
    static StringContent Body(object value)=>new(JsonSerializer.Serialize(value),Encoding.UTF8,"application/json");
    public static async Task<JsonObject> Post(string name,object body)
    {
        using var payload=Body(body);
        using var req=Request(HttpMethod.Post,name);
        req.Content=payload;
        using var response=await Client.SendAsync(req);
        response.EnsureSuccessStatusCode();
        return (await response.Content.ReadFromJsonAsync<JsonObject>())!;
    }
    // A legacy settings value (or merely a live bridge) is never proof of pairing.
    public static string PairingStatus(JsonObject? state) {
        if(LocalV4 && state?["local"]?.GetValue<bool>()==true && state["pairing"]==null){
            if(!CanUnpair(state))return "V4 尚未保存语音设备";
            return state["voiceActive"]?.GetValue<bool>()==true?
                "V4 已保存语音设备，最近 10 秒收到语音桥心跳":"V4 已保存语音设备，等待下次唤醒";
        }
        var info=state?["pairing"];
        if(info==null || info["status"]?.ToString()=="upgrade_required")
            return "语音桥协议不兼容，请成套升级网关、Hub 和桌面后重新配对";
        if(info["status"]?.ToString()=="paired" && !Paired(state))
            return "当前语音配对未确认，请刷新连接";
        return info["message"]?.ToString()??"语音状态未知，请刷新连接";
    }
    public static bool Paired(JsonObject? state)=>
        state?["pairing"]?["status"]?.ToString()=="paired" &&
        state["pairing"]?["authorized"]?.GetValue<bool>()==true &&
        state["pairing"]?["online"]?.GetValue<bool>()==true;
    static bool Pending(JsonObject? state,string status)=>
        state?["pairing"]?["status"]?.ToString()==status &&
        state["pairing"]?["online"]?.GetValue<bool>()==true &&
        state["pairing"]?["authorized"]?.GetValue<bool>()==false;
    public static bool CanDiscover(JsonObject? state)=>Pending(state,"unpaired");
    public static string? PairingOffer(JsonObject? state)=>
        LocalV4 && state?["local"]?.GetValue<bool>()==true && state["pairing"]==null &&
        state["candidate"]?.ToString() is string id &&
        System.Text.RegularExpressions.Regex.IsMatch(id,@"\A[a-f0-9]{12}\z") ? id :
        Pending(state,"candidate") && state?["candidate"]?.ToString() is {Length:32} token?token:null;
    public static bool CanUnpair(JsonObject? state)=>
        state?["pairing"]?["stored"]?.ToString() is "saved" or "legacy" ||
        !string.IsNullOrEmpty(state?["prefs"]?["paired"]?.ToString());
    public static Task<JsonObject> Discover()=>Post("update",new {op="discover"});
    public static Task<JsonObject> CloseMirror()=>
        Post("chat",new {message="关闭记忆对照",event_id=Guid.NewGuid().ToString("N")});
    public static Task<JsonObject> CancelTask()=>
        Post("chat",new {message="取消任务",event_id=Guid.NewGuid().ToString("N")});
    public static bool IsStop(string text)
    {
        var cmd=System.Text.RegularExpressions.Regex.Replace(text, @"[\s，,。！!、：:~～]", "");
        cmd=System.Text.RegularExpressions.Regex.Replace(cmd, @"^(?:你好|嘿|嗨)?(?:小彼岸|彼岸|阿岸)", "");
        cmd=System.Text.RegularExpressions.Regex.Replace(cmd, @"^(?:(?:请|帮我|给我|麻烦你|马上|赶紧))+", "");
        return cmd is "急停" or "停车" or "停下" or "刹车" or "停止移动" or "别动" or "立定"
            or "立刻停车" or "别往前了" or "不要动" or "快停" or "快停下" or "先停一下"
            or "停一下" or "立刻停下" or "停止" or "停";
    }
    static async Task<string> DirectBrake()
    {
        const string unknown="刹车未确认，请立即现场停机。";
        try {
            var r=await Post(RobotBase+"move",new {action="brake",duration_ms=200,speed=0});
            if(r["ok"]?.GetValue<bool>()!=true)return unknown;
        }catch{return unknown;}
        try {
            var c=(await Rover())?["chassis"];
            if(c?["moving"]?.GetValue<bool>()==false && c["cur_left_pct"]?.GetValue<int>()==0 && c["cur_right_pct"]?.GetValue<int>()==0)
                return "刹车已受理，旧车软件报告左右轮输出均为零，请现场确认静止。";
        }catch{}
        return "刹车已受理，轮输出未确认，请现场停机检查。";
    }
    static string? ticket;
    static int revision;
    public static async Task<string> Manual(string action)
    {
        var current=Interlocked.Increment(ref revision);
        var key=Interlocked.Exchange(ref ticket,null);
        try {
            if(action=="prepare"){
                var result=await Post("manual",new {op="prepare"});
                if(result["mode"]?.ToString()=="sim-v1" && result["ok"]?.GetValue<bool>()==true
                    && current==revision && result["ticket"]?.ToString() is string value){
                    ticket=value;
                    return "仅模拟，三秒内点选一次方向。";
                }
            }else if(key!=null && action is ("forward" or "backward" or "turn_left" or "turn_right")){
                var result=await Post("manual",new {op="pulse",ticket=key,action});
                if(current==revision && result["mode"]?.ToString()=="sim-v1" && result["ok"]?.GetValue<bool>()==true)
                    return "已核对一次模拟输出，未驱动电机。";
                if(result["outcome"]?.ToString()=="refused")
                    return "手控未确认，本次模拟点动被拒绝，请检查许可和连接。";
                return "手控未确认，点动结果未知，请现场确认静止，勿重发。";
            }
        }catch {
            await NotifyRevoke();
            return "手控未确认，结果未知，请现场确认静止，勿重发。";
        }
        return "手控未确认，请检查模拟配置、配对与连接，重新准备。";
    }
    public static async Task<string> Stop()
    {
        // Never queue the direct brake behind the Hub or a conversation.
        Interlocked.Increment(ref revision);
        Interlocked.Exchange(ref ticket,null);
        var brake=DirectBrake();
        if(LocalV4)return await brake;
        var revoke=NotifyRevoke();
        var answer=await brake;
        var status=await revoke;
        if(status=="confirmed" && string.IsNullOrEmpty(Environment.GetEnvironmentVariable("BIAN_ROVER_URL")))
            return "新板撤权已受理，请现场确认静止。";
        return answer+(status=="confirmed"?"新板撤权已受理。":status=="offline"?"中枢撤权未确认。":"新板未回执。");
    }
    static async Task<string> NotifyRevoke()
    {
        if(!ScopedHub)return "offline";
        try {
            using var req=Request(HttpMethod.Post,"revoke");
            req.Content=Body(new{});
            using var deadline=new CancellationTokenSource(500);
            using var response=await Client.SendAsync(req,deadline.Token);
            response.EnsureSuccessStatusCode();
            var result=await response.Content.ReadFromJsonAsync<JsonObject>(cancellationToken:deadline.Token);
            return result?["revoked"]?.GetValue<bool>()==true?"confirmed":"unknown";
        }catch{return "offline";}
    }
    static async Task<string> Read(StreamReader reader,Action<string> change,CancellationToken ct,bool needResult,Action? markPrivate)
    {
        var output=new StringBuilder();
        while(await reader.ReadLineAsync(ct) is string line){
            if(string.IsNullOrWhiteSpace(line))continue;
            var obj=JsonNode.Parse(line)!;
            if(obj["private"]?.GetValue<bool>()==true)markPrivate?.Invoke();
            if(obj["delta"] is JsonNode piece){
                output.Append(piece.ToString());change(output.ToString());
            }
            if(obj["reply"] is JsonNode reply)return reply.ToString();
        }
        if(needResult||output.Length==0)throw new IOException();
        return output.ToString();
    }
    public static async Task<string> Chat(string text,bool hub,string alias,string mode,IEnumerable<Turn> history,Action<string> change,CancellationToken ct,Action? markPrivate=null,bool localOnly=false)
    {
        if(LocalV4){
            // The current Hub recognizes these exact forms as real drive commands.
            var cmd=System.Text.RegularExpressions.Regex.Replace(text.Trim(),@"^(?:嘿[，, ]*)?彼岸[，, ]*|[。！!]+$", "").Trim();
            if(cmd is "前进" or "后退" or "左转" or "右转")return "本次桌面升级未开放行驶。";
        }
        if(hub){
            using var req=Request(HttpMethod.Post,localOnly && !LocalV4?"local":"stream");
            req.Content=Body(new{message=text,event_id=Guid.NewGuid().ToString("N")});
            using var response=await ChatClient.SendAsync(req,HttpCompletionOption.ResponseHeadersRead,ct);
            if(response.StatusCode==HttpStatusCode.Conflict){
                markPrivate?.Invoke();
                return "本次请求已接收过，请在本机核实结果。";
            }
            response.EnsureSuccessStatusCode();
            using var reader=new StreamReader(await response.Content.ReadAsStreamAsync(ct),Encoding.UTF8);
            return await Read(reader,change,ct,true,markPrivate);
        }
        if(!LocalV4)return ScopedHub ? "本机中枢离线。" : "未配置桌面令牌。";
        // Only used after explicit consent before submitting, never after a failed request.
        var folder=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),"Projects","xiaozhi-server");
        var psi=new ProcessStartInfo(Path.Combine(folder,".venv","Scripts","python.exe")){
            CreateNoWindow=true,UseShellExecute=false,WorkingDirectory=folder,
            RedirectStandardInput=true,RedirectStandardOutput=true,RedirectStandardError=true,
            StandardInputEncoding=new UTF8Encoding(false),StandardOutputEncoding=Encoding.UTF8};
        using var resource=Assembly.GetExecutingAssembly().GetManifestResourceStream("Bian.companion")!;
        psi.ArgumentList.Add("-c");psi.ArgumentList.Add(new StreamReader(resource).ReadToEnd());
        using var process=Process.Start(psi)!;
        try{
            var errors=process.StandardError.ReadToEndAsync(ct);
            await process.StandardInput.WriteLineAsync(JsonSerializer.Serialize(new{text,history,prefs=new{alias,mode}}));
            process.StandardInput.Close();
            var result=await Read(process.StandardOutput,change,ct,false,markPrivate);
            await process.WaitForExitAsync(ct);
            if(process.ExitCode!=0)throw new IOException();
            return result;
        }finally{if(!process.HasExited)process.Kill(true);}
    }
}
