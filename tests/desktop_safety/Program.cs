using System;
using System.Threading;
using Bian;

// Keep both clients on the test runner's ephemeral loopback servers.
var port = int.Parse(args[0]);
var rover = new Uri(Environment.GetEnvironmentVariable("BIAN_ROVER_URL")!);
if (!rover.IsLoopback || !DesktopClient.ScopedHub) throw new InvalidOperationException();
if (port.ToString() != Environment.GetEnvironmentVariable("BIAN_HUB_PORT")) throw new Exception();
var state = await DesktopClient.Get("state");
if (state?["local"]?.GetValue<bool>() != true) throw new InvalidOperationException();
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
