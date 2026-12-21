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
    static string RobotBase => Environment.GetEnvironmentVariable("BIAN_ROVER_URL") is {Length:>0} addr
        ? addr.TrimEnd('/')+"/api/" : string.IsNullOrEmpty(Environment.GetEnvironmentVariable("BIAN_DESKTOP_TOKEN"))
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
    public static async Task<string> Stop()
    {
        var r=await Post(RobotBase+"move",new {action="brake",duration_ms=200,speed=0});
        if(r["ok"]?.GetValue<bool>()!=true)return "未收到有效刹车回执，请现场检查。";
        var c=(await Rover())?["chassis"];
        return c?["moving"]?.GetValue<bool>()==false && c["cur_left_pct"]?.ToString()=="0" && c["cur_right_pct"]?.ToString()=="0"
            ?"底盘回报已停，左右轮输出均为零。":"刹车已受理，停车状态待确认。";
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
        if(!string.IsNullOrEmpty(Environment.GetEnvironmentVariable("BIAN_DESKTOP_TOKEN")))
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
