using System;
using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Net.Http.Json;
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

    async Task<JsonObject> Call(JsonObject data,int seconds)
    {
        using var timeout=new CancellationTokenSource(TimeSpan.FromSeconds(seconds));
        using var body=new StringContent(data.ToJsonString(),Encoding.UTF8,"application/json");
        using var response=await http.PostAsync(endpoint,body,timeout.Token);
        if(response.StatusCode==HttpStatusCode.Unauthorized)throw new UnauthorizedAccessException();
        response.EnsureSuccessStatusCode();
        return await response.Content.ReadFromJsonAsync<JsonObject>(cancellationToken:timeout.Token)
            ??throw new FormatException();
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
        var scope=thread=Guid.NewGuid().ToString("N");
        var result=await Call(new JsonObject{["op"]="prefer",["id"]=Guid.NewGuid().ToString("N"),
            ["thread"]=scope,["offer"]=offer,["view"]=state["view"]!.ToString()},5);
        if(thread!=scope||result["permit"]?.ToString() is not {Length:32} grant)
            throw new InvalidOperationException();
        permit=grant;
    }

    public async Task Cancel()
    {
        await Withdraw();
        var old=permit;
        var scope=thread;
        thread=Guid.NewGuid().ToString("N");permit=null;
        if(old==null)return;
        await Call(new JsonObject{["op"]="cancel",["thread"]=scope,["permit"]=old},4);
    }

    public async Task<JsonObject> State()
    {
        var data=new JsonObject {["op"]="state"};
        if(Automatic){data["permit"]=permit;data["thread"]=thread;}
        var state=await Call(data,4);
        if(state["actions"] is not JsonObject || state["view"]?.ToString().Length!=64)
            throw new NotSupportedException();
        return state;
    }

    public static bool Sensitive(string text)=>Regex.IsMatch(Regex.Replace(text,@"\s",""),
        "密码|口令|令牌|验证码|密钥|私密|私人记忆|审批|文件|password|bearer|api[_-]?key|secret|token|[a-z0-9_-]{32,}",
        RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);

    public Task<JsonObject> Send(JsonObject state,string op,string text="",bool useComputer=false)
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
        return Call(body,op is "stop" or "silence"?5:70);
    }
    public void Dispose()=>http.Dispose();
}
