using System;
using System.Net.Http;
using System.Reflection;
using System.Threading;
using Bian;

// Keep both clients on the test runner's ephemeral loopback servers.
var port = int.Parse(args[0]);
var rover = new Uri(Environment.GetEnvironmentVariable("BIAN_ROVER_URL")!);
if (!rover.IsLoopback || !DesktopClient.ScopedHub) throw new InvalidOperationException();
foreach (var key in new[] { "Client", "ChatClient" }) {
    var field = typeof(DesktopClient).GetField(key, BindingFlags.Static | BindingFlags.NonPublic)!;
    ((HttpClient)field.GetValue(null)!).BaseAddress = new Uri($"http://127.0.0.1:{port}/api/v4/");
}
var state = await DesktopClient.Get("state");
if (state?["local"]?.GetValue<bool>() != true) throw new InvalidOperationException();
Console.WriteLine(await DesktopClient.Chat("仅授权一次前进", true, "", "talk",
    Array.Empty<Turn>(), _ => {}, CancellationToken.None));
Console.WriteLine(await DesktopClient.Stop());
