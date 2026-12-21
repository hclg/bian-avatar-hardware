using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Net.Http;
using System.Net.Http.Json;
using System.Reflection;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Threading;
using System.Threading.Tasks;

namespace Bian;
public record Turn(string user,string reply);

public static class DesktopClient
{
    static readonly HttpClient Client=new(new HttpClientHandler{UseProxy=false,AllowAutoRedirect=false}){
        BaseAddress=new Uri("http://127.0.0.1:8010/api/v4/"),Timeout=TimeSpan.FromSeconds(3)};
    static readonly HttpClient ChatClient=new(new HttpClientHandler{UseProxy=false,AllowAutoRedirect=false}){
        BaseAddress=Client.BaseAddress,Timeout=TimeSpan.FromSeconds(38)};
    public static bool ScopedHub=>!string.IsNullOrEmpty(Environment.GetEnvironmentVariable("BIAN_DESKTOP_TOKEN"));
    static string RobotBase => Environment.GetEnvironmentVariable("BIAN_ROVER_URL") is {Length:>0} addr
        ? addr.TrimEnd('/')+"/api/" : !ScopedHub
        ? Robot : throw new InvalidOperationException("请配置小车地址");
    const string Robot="http://192.168.1.144/api/";
    // A scoped desktop credential must never accompany a direct request to the rover.
    static HttpRequestMessage Request(HttpMethod method,string name)
    {
        var req=new HttpRequestMessage(method,name);
        var token=Environment.GetEnvironmentVariable("BIAN_DESKTOP_TOKEN");
        if(!string.IsNullOrEmpty(token) && !name.Contains('/') && !name.Contains(':'))
            req.Headers.Authorization=new System.Net.Http.Headers.AuthenticationHeaderValue("Bearer",token);
        return req;
    }
    public static async Task<JsonObject?> Get(string name)
    {
        using var req=Request(HttpMethod.Get,name);
        using var response=await Client.SendAsync(req);
        response.EnsureSuccessStatusCode();
        return await response.Content.ReadFromJsonAsync<JsonObject>();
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
                return "刹车已受理，左右轮输出均为零，请现场确认静止。";
        }catch{}
        return "刹车已受理，轮输出未确认，请现场停机检查。";
    }
    public static async Task<string> Stop()
    {
        // Never queue the direct brake behind the Hub or a conversation.
        var brake=DirectBrake();
        var revoke=NotifyRevoke();
        var answer=await brake;
        return answer+(await revoke ? "" : "中枢撤权未确认。");
    }
    static async Task<bool> NotifyRevoke()
    {
        if(!ScopedHub)return false;
        try {
            using var req=Request(HttpMethod.Post,"revoke");
            req.Content=Body(new{});
            using var deadline=new CancellationTokenSource(500);
            using var response=await Client.SendAsync(req,deadline.Token);
            return response.IsSuccessStatusCode;
        }catch{return false;}
    }
    static async Task<string> Read(StreamReader reader,Action<string> change,CancellationToken ct,bool needResult)
    {
        var output=new StringBuilder();
        while(await reader.ReadLineAsync(ct) is string line){
            if(string.IsNullOrWhiteSpace(line))continue;
            var obj=JsonNode.Parse(line)!;
            if(obj["delta"] is JsonNode piece){
                output.Append(piece.ToString());change(output.ToString());
            }
            if(obj["reply"] is JsonNode reply)return reply.ToString();
        }
        if(needResult||output.Length==0)throw new IOException();
        return output.ToString();
    }
    public static async Task<string> Chat(string text,bool hub,string alias,string mode,IEnumerable<Turn> history,Action<string> change,CancellationToken ct)
    {
        if(hub){
            using var req=Request(HttpMethod.Post,"stream");
            req.Content=Body(new{message=text});
            using var response=await ChatClient.SendAsync(req,HttpCompletionOption.ResponseHeadersRead,ct);
            response.EnsureSuccessStatusCode();
            using var reader=new StreamReader(await response.Content.ReadAsStreamAsync(ct),Encoding.UTF8);
            return await Read(reader,change,ct,true);
        }
        if(ScopedHub)
            return "本机中枢离线，未调用旧版服务。";
        // No web page or local server is required. Supply only the private user's text over stdin.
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
            var result=await Read(process.StandardOutput,change,ct,false);
            await process.WaitForExitAsync(ct);
            if(process.ExitCode!=0)throw new IOException();
            return result;
        }finally{if(!process.HasExited)process.Kill(true);}
    }
}
