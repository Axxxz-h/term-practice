using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
[assembly: AssemblyTitle("期末练场")]
[assembly: AssemblyVersion("0.2.0.0")]

class Launcher {
    static int Main() {
        Console.Title = "期末练场 · Term Practice";
        string root = AppDomain.CurrentDomain.BaseDirectory;
        try {
            string python = Path.Combine(root, @"runtime\python.exe");
            var info = new ProcessStartInfo(python, "-B -u -X utf8 -m app.local_server");
            info.WorkingDirectory = Path.Combine(root, @"services\api");
            info.UseShellExecute = false;
            using (Process server = Process.Start(info)) {
                server.WaitForExit();
                if (server.ExitCode == 0) return 0;
            }
        } catch (Exception e) {
            Console.Error.WriteLine(e.Message);
        }
        Console.Error.WriteLine("启动失败。请确认已完整解压至可写目录，查看上方提示。按回车退出。");
        Console.ReadLine();
        return 1;
    }
}
