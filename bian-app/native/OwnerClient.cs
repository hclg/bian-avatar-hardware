using System;
using System.Collections.Generic;
using System.IO;
using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;

namespace Bian;

// Separate from the loopback desktop client. No desktop headers, cookies,
// proxy credentials, redirects, shared conversation history or retry policy.
internal sealed class OwnerClient : IDisposable
{
    readonly HttpClient http;
    readonly Uri endpoint;
    string thread=Guid.NewGuid().ToString("N");
    string? permit;
    public bool Automatic=>permit!=null;
    public string Session=>thread;

    public static Uri ValidateOrigin(string? origin)
    {
        if(!Uri.TryCreate(origin,UriKind.Absolute,out var uri) || uri.Scheme!="https" ||
           uri.UserInfo!="" || uri.GetLeftPart(UriPartial.Authority)!=origin)
            throw new ArgumentException("需要独立可信的 HTTPS 源");
        return uri;
    }

    public OwnerClient(string origin,string code,HttpMessageHandler? testHandler=null)
    {
        endpoint=new Uri(ValidateOrigin(origin),"/companion/api");
        if(!Regex.IsMatch(code,@"\A[A-Za-z0-9_-]{43}\z"))throw new ArgumentException();
        http=new HttpClient(testHandler??new HttpClientHandler{
            UseProxy=false,UseCookies=false,AllowAutoRedirect=false
        }) {MaxResponseContentBufferSize=32768};
        http.DefaultRequestHeaders.Authorization=new AuthenticationHeaderValue("Bearer",code);
        http.DefaultRequestHeaders.Add("Origin",origin);
    }

    const string Framing="application/x-ndjson";
    async Task<JsonObject> Call(JsonObject data,int seconds,string? destination=null,
        Action<string>? progress=null,CancellationToken cancel=default)
    {
        using var timeout=CancellationTokenSource.CreateLinkedTokenSource(cancel);
        timeout.CancelAfter(TimeSpan.FromSeconds(seconds));
        using var request=new HttpRequestMessage(HttpMethod.Post,endpoint){
            Content=new StringContent(data.ToJsonString(),Encoding.UTF8,"application/json")};
        if(destination!=null)request.Headers.Accept.Add(new MediaTypeWithQualityHeaderValue(Framing));
        using var response=await http.SendAsync(request,HttpCompletionOption.ResponseHeadersRead,timeout.Token);
        if(response.StatusCode==HttpStatusCode.Unauthorized)throw new UnauthorizedAccessException();
        response.EnsureSuccessStatusCode();
        bool streaming=destination!=null && response.Content.Headers.ContentType?.MediaType==Framing;
        using var input=await response.Content.ReadAsStreamAsync(timeout.Token);
        using var line=new MemoryStream();
        var block=new byte[4096];
        var visible=new StringBuilder();
        JsonObject? result=null;
        int count,total=0;
        while((count=await input.ReadAsync(block,timeout.Token))>0){
            if((total+=count)>(streaming?512000:131072))throw new FormatException();
            if(!streaming){line.Write(block,0,count);continue;}
            for(int i=0;i<count;i++){
                if(block[i]!=10){line.WriteByte(block[i]);continue;}
                timeout.Token.ThrowIfCancellationRequested();
                var frame=JsonNode.Parse(line.ToArray())!.AsObject();
                line.SetLength(0);
                if(result!=null)throw new FormatException();
                if(frame["result"] is JsonObject last){result=last;continue;}
                if(frame["provider"]?.ToString()!=destination||frame["delta"]?.GetValue<string>() is not string part||
                    visible.Append(part).Length>16384)throw new FormatException();
                progress?.Invoke(visible.ToString());
            }
        }
        timeout.Token.ThrowIfCancellationRequested();
        if(!streaming)return JsonNode.Parse(line.ToArray())!.AsObject();
        if(result==null||line.Length!=0)throw new FormatException();
        return result;
    }

    // Per-panel proof only. Never export the proof to the administrator or
    // copy the local desktop chat, approval context or history to this client.
    readonly Dictionary<string,string> pages=new();
    readonly Dictionary<string,string> grants=new();
    readonly HashSet<string> approved=new();
    string? onlineRef,onlineProvider;
    public bool HasPage(string provider)=>pages.ContainsKey(provider);
    public string? Grant(string provider)=>grants.GetValueOrDefault(provider);
    public bool Allowed(string provider)=>Grant(provider)!=null||approved.Contains(provider);
    public static string Suggested(string text)=>text.Trim().Length>60||
        Regex.IsMatch(text,"深入|深度|仔细|推理|推导|证明|分析|比较|对比|权衡|利弊|规划|方案|多角度|分步骤|详细")?"ag":"qwen";

    public async Task<JsonObject> Access(JsonObject state,string provider)
    {
        if(provider is not ("qwen" or "ag")||Grant(provider)!=null||state["remote"]?[provider]?.GetValue<bool>()!=true)
            throw new InvalidOperationException();
        if(!pages.TryGetValue(provider,out var proof))
            pages[provider]=proof=Convert.ToHexString(RandomNumberGenerator.GetBytes(32)).ToLowerInvariant();
        var data=new JsonObject{["op"]="access",["provider"]=provider,["proof"]=proof};
        if(provider=="qwen"&&state["fast_model"]!=null)data["fast_model"]=state["fast_model"]!.ToString();
        var answer=await Call(data,5);
        if(pages.GetValueOrDefault(provider)!=proof)throw new InvalidOperationException();
        if(answer["until"]!.GetValue<long>()>0)approved.Add(provider);
        else if(approved.Remove(provider)){
            pages.Remove(provider);
            if(onlineProvider==provider)ForgetRemote();
        }
        return answer;
    }

    public async Task<bool> Release(string provider)
    {
        if(!pages.Remove(provider,out var proof))return false;
        approved.Remove(provider);
        if(onlineProvider==provider)ForgetRemote();
        var answer=await Call(new JsonObject{["op"]="release",["provider"]=provider,["proof"]=proof},5);
        return answer["released"]?.GetValue<bool>()==true;
    }

    void ForgetRemote(){onlineRef=null;onlineProvider=null;}
    public async Task EndRemote()
    {
        var previous=onlineRef;
        ForgetRemote();
        if(previous!=null)await Call(new JsonObject{["op"]="end_online",["thread"]=thread,["ref"]=previous},4);
    }

    void Attach(JsonObject state,JsonObject data,string provider)
    {
        if(!Allowed(provider)||state["remote"]?[provider]?.GetValue<bool>()!=true)throw new InvalidOperationException();
        data["provider"]=provider;
        if(Grant(provider) is string grant){
            if(state["remote_owner"]?[provider]?.ToString()!=grant)throw new InvalidOperationException();
            data["owner_grant"]=grant;
        }else data["proof"]=pages[provider];
    }

    string? topicView, topicCode, previewProof;
    public bool HasTopic=>topicView!=null;

    async Task<JsonObject> Exchange(JsonObject state,string op,JsonObject? body=null)
    {
        if(Automatic||state["continuation"]?.GetValue<bool>()!=true||
            state["view"]?.ToString() is not {Length:64} view)
            throw new InvalidOperationException();
        var scope=thread;
        body??=new JsonObject();
        body["op"]=op;body["view"]=view;body["thread"]=scope;body["id"]=Guid.NewGuid().ToString("N");
        if(op is "share" or "peek")topicView=view;
        var result=await Call(body,5);
        if(thread!=scope||Automatic)throw new InvalidOperationException();
        return result;
    }

    public async Task<JsonArray> Topics(JsonObject state)=>
        (await Exchange(state,"topics"))["items"]!.AsArray();

    public async Task<string> Share(JsonObject state,JsonNode selection)
    {
        var response=await Exchange(state,"share",new JsonObject{["ref"]=selection["ref"]!.ToString()});
        return response["code"]!.ToString();
    }

    public async Task<JsonObject> Preview(JsonObject state,string input)
    {
        var code=input.Trim().ToLowerInvariant();
        if(!Regex.IsMatch(code,@"\A[0-9a-f]{16}\z"))throw new ArgumentException();
        var response=await Exchange(state,"peek",new JsonObject{["code"]=code});
        previewProof=response["proof"]!.ToString();topicCode=code;
        return response["pair"]!.AsObject();
    }

    public async Task Accept(JsonObject state)
    {
        if(previewProof==null||topicCode==null||topicView!=state["view"]?.ToString())
            throw new InvalidOperationException();
        var body=new JsonObject{["proof"]=previewProof,["code"]=topicCode};
        previewProof=topicCode=null;
        var result=await Exchange(state,"take",body);
        if(result["thread"]?.ToString() is not {Length:32} next)throw new FormatException();
        thread=next;topicView=null;
    }

    public async Task Withdraw()
    {
        var view=topicView;
        previewProof=topicCode=topicView=null;
        if(view!=null)await Call(new JsonObject{["op"]="discard",["view"]=view,["thread"]=thread,
            ["id"]=Guid.NewGuid().ToString("N")},5);
    }

    public async Task Prefer(JsonObject state)
    {
        if(Automatic||state["offer"]?.ToString() is not {Length:64} offer)
            throw new InvalidOperationException();
        await Withdraw();
        await EndRemote();
        var scope=thread=Guid.NewGuid().ToString("N");
        var body=new JsonObject{["op"]="prefer",["id"]=Guid.NewGuid().ToString("N"),
            ["thread"]=scope,["offer"]=offer,["view"]=state["view"]!.ToString()};
        if(state["remote"]!=null&&state["transition_local"]==null)Attach(state,body,"qwen");
        var result=await Call(body,5);
        if(thread!=scope||result["permit"]?.ToString() is not {Length:32} grant)
            throw new InvalidOperationException();
        permit=grant;
    }

    public async Task Cancel()
    {
        var old=permit;
        var scope=thread;
        var withdrawn=Withdraw();
        var ended=EndRemote();
        thread=Guid.NewGuid().ToString("N");permit=null;
        var stop=old==null?Task.CompletedTask:Call(new JsonObject{["op"]="cancel",["thread"]=scope,["permit"]=old},4);
        await Task.WhenAll(withdrawn,ended,stop);
    }

    int stateRequest;
    public async Task<JsonObject> State()
    {
        var stamp=++stateRequest;
        var data=new JsonObject {["op"]="state"};
        if(Automatic){data["permit"]=permit;data["thread"]=thread;}
        var state=await Call(data,4);
        if(state["actions"] is not JsonObject || state["view"]?.ToString().Length!=64)
            throw new NotSupportedException();
        if(stamp!=stateRequest)throw new OperationCanceledException();
        foreach(string p in new[]{"ag","qwen"}){
            var grant=state["software"]?.GetValue<bool>()==true&&state["remote"]?[p]?.GetValue<bool>()==true?
                state["remote_owner"]?[p]?.GetValue<string>():null;
            if(grant!=null&&!Regex.IsMatch(grant,@"\A[0-9a-f]{32}\z"))throw new FormatException();
            if(Grant(p)==grant)continue;
            if(onlineProvider==p)ForgetRemote();
            pages.Remove(p);approved.Remove(p);
            if(grant==null)grants.Remove(p);
            else grants[p]=grant;
        }
        return state;
    }

    public static bool Sensitive(string text)=>Regex.IsMatch(Regex.Replace(text,@"\s",""),
        "密码|口令|令牌|验证码|密钥|私密|私人记忆|审批|文件|password|bearer|api[_-]?key|secret|token|[a-z0-9_-]{32,}",
        RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);

    public async Task<JsonObject> Send(JsonObject state,string op,string text="",bool useComputer=false,
        string? provider=null,bool continuous=false,Action<string>? progress=null,CancellationToken cancel=default)
    {
        if(op is not ("chat" or "volume" or "battery" or "speak" or "silence" or "stop") ||
           state["actions"]?[op]?.GetValue<string>()!="" || state["view"]?.ToString().Length!=64)
            throw new InvalidOperationException();
        var body=new JsonObject {["op"]=op,["id"]=Guid.NewGuid().ToString("N"),["view"]=state["view"]!.ToString()};
        if(op is "chat" or "speak"){
            if(text.Trim().Length is <1 or >180)throw new ArgumentException();
            body["text"]=text.Trim();
        }
        if(op=="chat" && Automatic){
            if(useComputer||Sensitive(text)||state["route"]?.ToString() is not {Length:64} proof)
                throw new InvalidOperationException();
            body["permit"]=permit;body["thread"]=thread;body["route"]=proof;
        }else if(op=="chat" && state["software"]?.GetValue<bool>()==true)body["thread"]=thread;
        if(useComputer){
            if(op!="chat" || state["windows"]?.ToString() is not {Length:64} proof)
                throw new InvalidOperationException();
            body["windows"]=proof;
        }
        var dest=provider??(op=="chat"&&Automatic&&state["remote"]!=null&&state["transition_local"]==null?"qwen":null);
        var scope=thread;
        if(provider!=null){
            if(op!="chat"||Automatic||useComputer||Sensitive(text)||state["software"]?.GetValue<bool>()!=true||
                state["transition_local"]!=null&&(provider!="ag"||continuous&&Grant("ag")==null))
                throw new InvalidOperationException();
            Attach(state,body,provider);
            var follow=continuous&&provider==onlineProvider&&onlineRef!=null;
            body["remote"]=follow?"follow":continuous?"start":"once";
            if(follow)body["ref"]=onlineRef;
        }
        if(op=="chat")ForgetRemote();
        var grant=dest==null?null:Grant(dest);
        bool Current()=>thread==scope&&!cancel.IsCancellationRequested&&(dest==null||Allowed(dest)&&Grant(dest)==grant);
        var result=await Call(body,op is "stop" or "silence"?5:70,dest,
            s=>{if(Current())progress?.Invoke(s);},cancel);
        if(op=="chat"&&!Current())throw new OperationCanceledException();
        bool resumed=body["ref"]!=null&&result["remote_status"]!=null;
        if(provider!=null&&continuous&&result["remote_status"]?.ToString()!="ended"&&
           (resumed||result["outcome"]?.ToString()=="replied"&&result["via"]?.ToString()==(provider=="qwen"?"qwen":"gemini"))&&
           result["online_ref"]?.ToString() is string reference&&Regex.IsMatch(reference,@"\A[0-9a-f]{32}\z")){
            onlineRef=reference;onlineProvider=provider;
        }
        if(body["ref"]!=null&&onlineRef==null)result["remote_status"]="ended";
        return result;
    }
    public void Dispose()=>http.Dispose();
}
