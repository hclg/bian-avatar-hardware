using Bian;
using System;
using System.Text.Json.Nodes;
using System.Threading;
using static Bian.DesktopClient;

// Process-local test environment. OwnerChecks uses an in-memory HTTP handler.
Environment.SetEnvironmentVariable("BIAN_HUB_PORT",null);
Environment.SetEnvironmentVariable("BIAN_DESKTOP_TOKEN",null);
await OwnerChecks.Run();
var legacy=JsonNode.Parse("""{"local":true,"prefs":{"paired":"saved"},"candidate":"123456abcdef"}""")!.AsObject();
if(!LocalV4 || Paired(legacy) || CanDiscover(legacy) || PairingOffer(legacy)!="123456abcdef")
    throw new Exception("Legacy pairing evidence must stay separate from scoped grants");
if(!PairingStatus(legacy).Contains("等待") || !CanUnpair(legacy))throw new Exception("Standby");
legacy["voiceActive"]=true;
if(!PairingStatus(legacy).Contains("心跳"))throw new Exception("Recent voice bridge");
legacy["candidate"]="not-verified";
if(PairingOffer(legacy)!=null)throw new Exception("Bad pairing value");
foreach(var text in new[]{"前进", "嘿，彼岸，左转！", "后退。", "彼岸右转"}){
    // A cancelled test token plus an uninitialized Hub forbids any outbound request.
    var result=await Chat(text,true,"","",Array.Empty<Turn>(),_=>{},new CancellationToken(true),localOnly:true);
    if(!result.Contains("未开放"))throw new Exception("Direction reached Hub");
}
Environment.SetEnvironmentVariable("BIAN_HUB_PORT","8010");
if(LocalV4)throw new Exception("No automatic fallback on explicit port");
Console.WriteLine("Offline desktop checks passed");
