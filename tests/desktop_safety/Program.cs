using System;
using System.Threading;
using Bian;

// Keep both clients on the test runner's ephemeral loopback servers.
var port = int.Parse(args[0]);
if (args.Length==4 && args[1]=="brain") {
    if (!DesktopClient.ScopedHub || port.ToString()!=Environment.GetEnvironmentVariable("BIAN_HUB_PORT")
        || Environment.GetEnvironmentVariable("BIAN_ROVER_URL")!=null)throw new Exception();
    foreach(var question in args[2..])
        Console.WriteLine(await DesktopClient.Chat(question,true,"","talk",Array.Empty<Turn>(),
            _=>{},CancellationToken.None,localOnly:true));
    return;
}
if(args.Length==4 && args[1] is "preference" or "topic" or "fast" or "transition" or "personal"){
    var source=$"https://localhost:{port}";
    using var certificate=System.Security.Cryptography.X509Certificates.X509Certificate2.CreateFromPem(
        System.IO.File.ReadAllText("cert.pem"));
    using var client=new OwnerClient(source,Console.ReadLine()!,new System.Net.Http.HttpClientHandler{
        UseProxy=false,UseCookies=false,AllowAutoRedirect=false,
        ServerCertificateCustomValidationCallback=(req,cert,_,_)=>req.RequestUri!.IsLoopback&&
            cert!=null&&certificate.RawData.AsSpan().SequenceEqual(cert.RawData)
    });
    if(client.Automatic)throw new Exception();
    if(args[1]=="personal"){
        await OwnerChecks.Run();
        var personalState=await client.State();
        bool transition=args[2]=="transition_ag";
        if(!client.Allowed("ag")||client.HasPage("ag")||client.Allowed("qwen")==transition||
            personalState["model"]!.GetValue<bool>()!=transition||personalState["deep_model"]?.ToString()!="gemini-test")
            throw new Exception();
        bool visible=false;
        var first=await client.Send(personalState,"chat","怎样规划一个花园",provider:"ag",continuous:true,
            progress:s=>visible=s.Contains("模拟回答"));
        if(!visible||first["via"]?.ToString()!="gemini"||first["online_ref"]==null)throw new Exception();
        var rule=await client.Send(await client.State(),"chat","你能做什么",provider:"ag",continuous:true);
        if(rule["remote_status"]?.ToString()!="local"||rule["online_ref"]==null)throw new Exception();
        var error=await client.Send(personalState,"chat","限流测试",provider:"ag",continuous:true);
        if(error["outcome"]?.ToString()!="unknown"||error["online_ref"]==null)throw new Exception();
        var follow=await client.Send(personalState,"chat","再补充两点",provider:"ag",continuous:true);
        if(follow["via"]?.ToString()!="gemini"||follow["online_ref"]==null)throw new Exception();
        await client.EndRemote();
        if(!transition){
            var fast=await client.Send(personalState,"chat","讲个故事",provider:"qwen",continuous:true);
            var more=await client.Send(personalState,"chat","故事的结尾呢",provider:"qwen",continuous:true);
            if(fast["via"]?.ToString()!="qwen"||more["online_ref"]==null)throw new Exception();
        }
        Console.WriteLine("revoke");
        if(Console.ReadLine()!="revoked")throw new Exception();
        try{await client.Send(personalState,"chat","不应派发",provider:"ag",continuous:true);throw new Exception();}
        catch(System.Net.Http.HttpRequestException e) when(e.StatusCode==System.Net.HttpStatusCode.Forbidden){}
        await client.State();
        if(client.Allowed("ag")||client.Allowed("qwen")==transition)throw new Exception();
        Console.WriteLine("verified");
        return;
    }
    if(args[1] is "fast" or "transition"){
        var current=await client.State();
        bool transition=args[1]=="transition";
        if(transition){
            if(current["fast_model"]!=null||current["transition_local"]?.ToString()!=args[2]||
               current["remote"]?["qwen"]!=null)throw new Exception();
            if((await client.Send(current,"chat","附近怎么找树荫"))["via"]!.ToString()!="gateway_model")throw new Exception();
        }else if(current["fast_model"]?.ToString()!=args[2]||current["model"]!.GetValue<bool>())throw new Exception();
        foreach(var provider in transition?new[]{"ag"}:new[]{"qwen","ag"}){
            try{await client.Send(current,"chat","问候",provider:provider);throw new Exception();}
            catch(InvalidOperationException){}
            var access=await client.Access(current,provider);
            if(access.Count!=2||client.Allowed(provider)||access["until"]!.GetValue<long>()!=0)throw new Exception();
            System.IO.File.WriteAllText("panel.request",access["request"]!.ToString());
            Console.WriteLine("approve "+provider);
            if(Console.ReadLine()!="approved")throw new Exception();
            await client.Access(current,provider);
            if(!client.Allowed(provider))throw new Exception();
        }
        if(transition){
            try{await client.Send(current,"chat","不应继续",provider:"ag",continuous:true);throw new Exception();}
            catch(InvalidOperationException){}
            var one=await client.Send(current,"chat","分析植物蒸腾的过程",provider:"ag");
            if(one["via"]!.ToString()!="gemini"||one["online_ref"]!=null)throw new Exception();
            if(!await client.Release("ag")||client.Allowed("ag"))throw new Exception();
            if((await client.Send(current,"chat","再说一个办法"))["via"]!.ToString()!="gateway_model")throw new Exception();
            await client.Prefer(current);
            if((await client.Send(await client.State(),"chat","散步要穿什么鞋"))["via"]!.ToString()!="windows_model")
                throw new Exception();
            await client.Cancel();
            Console.WriteLine("verified");
            return;
        }
        bool preview=false;
        var watch=System.Diagnostics.Stopwatch.StartNew();
        var first=await client.Send(current,"chat","公园里散步有什么乐趣",provider:OwnerClient.Suggested("公园里散步有什么乐趣"),
            continuous:true,progress:part=>{
                if(preview||part!="合成回复qwen")throw new Exception();
                preview=true;
                Console.WriteLine("preview "+watch.ElapsedMilliseconds);
            });
        if(!preview||first["via"]!.ToString()!="qwen"||first["online_ref"]==null)throw new Exception();
        var follow=await client.Send(current,"chat","接着呢",provider:"qwen",continuous:true);
        if(follow["online_ref"]==null)throw new Exception();
        await client.EndRemote();
        string deep="比较城市和乡村生活的利弊";
        if((await client.Send(current,"chat",deep,provider:OwnerClient.Suggested(deep)))["via"]!.ToString()!="gemini")
            throw new Exception();
        if((await client.Send(current,"chat",deep,provider:"qwen"))["via"]!.ToString()!="qwen")throw new Exception();
        await client.Prefer(current);
        var pc=await client.Send(await client.State(),"chat","怎样给阳台花草浇水");
        if(pc["via"]!.ToString()!="windows_model")throw new Exception();
        await client.Cancel();
        using var stop=new CancellationTokenSource();
        try{
            await client.Send(current,"chat","面板中止",provider:"qwen",continuous:true,
                progress:_=>stop.Cancel(),cancel:stop.Token);
            throw new Exception();
        }catch(OperationCanceledException) when(stop.IsCancellationRequested){}
        await client.Cancel();
        if(!await client.Release("qwen")||client.Allowed("qwen")||!client.Allowed("ag"))throw new Exception();
        try{await client.Send(current,"chat","不应继续",provider:"qwen");throw new Exception();}
        catch(InvalidOperationException){}
        if(!await client.Release("ag"))throw new Exception();
        Console.WriteLine("verified");
        return;
    }
    if(args[1]=="topic"){
        var current=await client.State();
        if(args[2]=="send"){
            await client.Send(current,"chat",args[3]);
            var pairs=await client.Topics(current);
            if(pairs.Count!=1)throw new Exception("Expected one eligible ordinary turn");
            Console.WriteLine(await client.Share(current,pairs[0]!));
            if(Console.ReadLine()!="done")throw new Exception();
            await client.Withdraw();
        }else{
            var initial=client.Session;
            var pair=await client.Preview(current,Console.ReadLine()!);
            Console.WriteLine(pair["user"]);
            if(Console.ReadLine()!="confirm")throw new Exception();
            await client.Accept(current);
            if(client.Session==initial||client.Automatic)throw new Exception();
            var answer=await client.Send(await client.State(),"chat",args[3]);
            Console.WriteLine(answer["message"]);
        }
        return;
    }
    await client.Prefer(await client.State());
    foreach(var question in args[2..]){
        var activeState=await client.State();
        if(!client.Automatic||activeState["auto_mode"]?.ToString()!="pc")throw new Exception();
        var result=await client.Send(activeState,"chat",question);
        if(result["via"]?.ToString()!="windows_model"||result["outcome"]?.ToString()!="replied")
            throw new Exception();
        Console.WriteLine(result["message"]);
    }
    await client.Cancel();
    if(client.Automatic||(await client.State())["route"]!=null)throw new Exception();
    return;
}
var rover = new Uri(Environment.GetEnvironmentVariable("BIAN_ROVER_URL")!);
if (!rover.IsLoopback || !DesktopClient.ScopedHub) throw new InvalidOperationException();
if (port.ToString() != Environment.GetEnvironmentVariable("BIAN_HUB_PORT")) throw new Exception();
var state = await DesktopClient.Get("state");
if (state?["local"]?.GetValue<bool>() != true) throw new InvalidOperationException();
if (args.Length == 2 && args[1] is "pair-state" or "rediscover" or "confirm") {
    if (args[1] == "rediscover") {
        if (!DesktopClient.CanDiscover(state)) throw new InvalidOperationException();
        await DesktopClient.Discover();
        state = await DesktopClient.Get("state");
        if (DesktopClient.PairingOffer(state) == null || DesktopClient.CanUnpair(state))
            throw new InvalidOperationException();
    } else if (args[1] == "confirm") {
        var token = DesktopClient.PairingOffer(state) ?? throw new InvalidOperationException();
        await DesktopClient.Post("update", new { op="pair", value=token });
        state = await DesktopClient.Get("state");
        if (!DesktopClient.CanUnpair(state) || !DesktopClient.Paired(state)) throw new InvalidOperationException();
    } else if (DesktopClient.PairingOffer(state) != null || DesktopClient.CanDiscover(state)) {
        throw new InvalidOperationException();
    }
    Console.WriteLine(DesktopClient.PairingStatus(state));
    return;
}
if (args.Length == 2 && args[1] == "companion") {
    await OwnerChecks.Run();
    Console.WriteLine(await DesktopClient.Chat("描述星空", true, "", "talk",
        Array.Empty<Turn>(), _ => {}, CancellationToken.None, localOnly:true));
    return;
}
if (args.Length == 2 && args[1] == "meter") {
    foreach (var question in new[] {"算一下二加三", "再算一次", "你好"}) {
        Console.WriteLine(await DesktopClient.Chat(question, true, "", "talk",
            Array.Empty<Turn>(), _ => {}, CancellationToken.None));
    }
    return;
}
if (args.Length == 2 && args[1] == "routing") {
    var sensitive = false;
    var offer = await DesktopClient.Chat("若音量低于38且电量不超过六十才查称呼", true, "", "talk",
        Array.Empty<Turn>(), _ => {}, CancellationToken.None, () => sensitive = true);
    if (!sensitive || !offer.Contains("待确认")) throw new InvalidOperationException();
    Console.WriteLine((await DesktopClient.CancelTask())["reply"]!.ToString());
    Console.WriteLine((await DesktopClient.CloseMirror())["reply"]!.ToString());
    return;
}
if (args.Length == 2 && args[1] == "simulation") {
    Environment.SetEnvironmentVariable("BIAN_ROVER_URL", null);
    Console.WriteLine(await DesktopClient.Manual("prepare"));
    Console.WriteLine(await DesktopClient.Manual("turn_left"));
    Console.WriteLine(await DesktopClient.Manual("prepare"));
    Console.WriteLine(await DesktopClient.Stop());
    Console.WriteLine(await DesktopClient.Manual("forward"));
    return;
}
Console.WriteLine(await DesktopClient.Chat("仅授权一次前进", true, "", "talk",
    Array.Empty<Turn>(), _ => {}, CancellationToken.None));
Console.WriteLine(await DesktopClient.Stop());
