using System;
using System.Collections.Generic;
using System.Net;
using System.Net.Http;
using System.Net.Http.Json;
using System.Text.Json.Nodes;
using System.Threading;
using System.Threading.Tasks;
using Bian;

// In-memory transport. Never opens a socket, even for a misconfigured origin.
sealed class OwnerChecks : HttpMessageHandler
{
    const string Origin="https://owner.invalid";
    static readonly string Code=new('x',43);
    static readonly string Proof=new('f',64);
    readonly HashSet<string> ids=new();
    int calls;
    protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage req,CancellationToken ct)
    {
        if(req.RequestUri?.AbsoluteUri!=Origin+"/companion/api" || req.Method!=HttpMethod.Post ||
           req.Headers.Authorization?.ToString()!="Bearer "+Code ||
           string.Join("",req.Headers.GetValues("Origin"))!=Origin)throw new Exception();
        var body=(await req.Content!.ReadFromJsonAsync<JsonObject>(cancellationToken:ct))!;
        var op=body["op"]!.ToString();
        calls++;
        if(op=="state"){
            if(calls==8)return new(HttpStatusCode.Unauthorized);
            return new(HttpStatusCode.OK){Content=JsonContent.Create(new{
                view=new string('1',64),windows=Proof,actions=new{chat="",speak="",silence="",volume="",battery="",stop=""}})};
        }
        if(body["view"]?.ToString()!=new string('1',64) || !ids.Add(body["id"]!.ToString()))throw new Exception();
        if(op=="chat" && (body.Count!=5 || body["windows"]?.ToString()!=Proof || body["text"]?.ToString()!="问题"))
            throw new Exception();
        if(op!="chat" && (body.Count!=(op=="speak"?4:3) || body["windows"]!=null))throw new Exception();
        if(op=="stop")throw new TaskCanceledException();
        return new(HttpStatusCode.OK){Content=JsonContent.Create(new{message=op,outcome="unknown"})};
    }
    public static async Task Run()
    {
        foreach(var bad in new[]{"http://owner.invalid","https://a@owner.invalid",Origin+"/x",Origin+"?token=x"}){
            try{OwnerClient.ValidateOrigin(bad);throw new Exception();}catch(ArgumentException){}
        }
        var fake=new OwnerChecks();
        using var owner=new OwnerClient(Origin,Code,fake);
        var state=await owner.State();
        foreach(var op in new[]{"chat","volume","battery","speak","silence"}){
            var result=await owner.Send(state,op,"问题",op=="chat");
            if(result["message"]?.ToString()!=op)throw new Exception();
        }
        try{await owner.Send(state,"stop");throw new Exception();}catch(TaskCanceledException){}
        try{await owner.Send(state,"move");throw new Exception();}catch(InvalidOperationException){}
        state["windows"]=null;
        try{await owner.Send(state,"chat","旧问题",true);throw new Exception();}catch(InvalidOperationException){}
        state["actions"]!["speak"]="离线";
        try{await owner.Send(state,"speak","旧消息");throw new Exception();}catch(InvalidOperationException){}
        try{await owner.State();throw new Exception();}catch(UnauthorizedAccessException){}
        if(fake.calls!=8 || fake.ids.Count!=6)throw new Exception();
    }
}
