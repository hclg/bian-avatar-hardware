using System;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows;

namespace Bian;
public partial class App : Application
{
    [DllImport("shell32.dll", CharSet = CharSet.Unicode)]
    static extern int SetCurrentProcessExplicitAppUserModelID(string appId);

    Mutex? instance;
    EventWaitHandle? show;
    RegisteredWaitHandle? listener;
    protected override void OnStartup(StartupEventArgs e)
    {
        try { SetCurrentProcessExplicitAppUserModelID("Bian.Desktop.V5"); } catch { }
        base.OnStartup(e);
        if (e.Args is ["--verify", var dir])
        {
            _ = Bian.MainWindow.Verify(dir);
            return;
        }
        instance = new Mutex(true, @"Local\BianNativeDesktopV5", out var first);
        show = new EventWaitHandle(false, EventResetMode.AutoReset, @"Local\BianNativeOpenV5");
        if (!first) { show.Set(); Shutdown(); return; }
        var window = new MainWindow();
        MainWindow = window;
        listener = ThreadPool.RegisterWaitForSingleObject(show, (_,_)=>Dispatcher.InvokeAsync(window.RestoreMain), null, -1, false);
        window.Show();
    }

    protected override void OnExit(ExitEventArgs e)
    {
        listener?.Unregister(null);
        show?.Dispose();
        instance?.Dispose();
        base.OnExit(e);
    }
}
