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
if(args.Length==4 && args[1] is "preference" or "topic"){
    var source=$"https://localhost:{port}";
    using var certificate=System.Security.Cryptography.X509Certificates.X509Certificate2.CreateFromPem(
        System.IO.File.ReadAllText("cert.pem"));
    using var client=new OwnerClient(source,Console.ReadLine()!,new System.Net.Http.HttpClientHandler{
        UseProxy=false,UseCookies=false,AllowAutoRedirect=false,
        ServerCertificateCustomValidationCallback=(req,cert,_,_)=>req.RequestUri!.IsLoopback&&
            cert!=null&&certificate.RawData.AsSpan().SequenceEqual(cert.RawData)
    });
    if(client.Automatic)throw new Exception();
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
