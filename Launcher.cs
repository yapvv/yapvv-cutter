using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

[assembly: AssemblyTitle("yapvv - cutter")]
[assembly: AssemblyVersion("2.0.0.0")]
static class Launcher {
    static string Digest(Stream stream) {
        using (var sha = SHA256.Create()) return BitConverter.ToString(sha.ComputeHash(stream));
    }
    static void Extract(string folder) {
        Directory.CreateDirectory(folder);
        var assembly = Assembly.GetExecutingAssembly();
        foreach (string name in assembly.GetManifestResourceNames()) {
            string path = Path.Combine(folder, name);
            using (var input = assembly.GetManifestResourceStream(name)) {
                if (File.Exists(path)) using (var existing = File.OpenRead(path)) {
                    if (Digest(input) == Digest(existing)) continue;
                    input.Position = 0;
                }
                string temp = path + "." + Guid.NewGuid().ToString("N");
                try {
                    using (var output = File.Create(temp)) input.CopyTo(output);
                    if (File.Exists(path)) File.Replace(temp, path, null);
                    else File.Move(temp, path);
                } finally { if (File.Exists(temp)) File.Delete(temp); }
            }
        }
    }
    static void RunCheck(ProcessStartInfo start, string log) {
        using (var proc = new Process { StartInfo = start })
        using (var writer = new StreamWriter(log, false, Encoding.UTF8)) {
            DataReceivedEventHandler receive = (sender, e) => {
                if (e.Data == null) return;
                lock (writer) { writer.WriteLine(e.Data); writer.Flush(); }
            };
            proc.OutputDataReceived += receive;
            proc.ErrorDataReceived += receive;
            proc.Start();
            proc.BeginOutputReadLine();
            proc.BeginErrorReadLine();
            proc.WaitForExit();
            Environment.ExitCode = proc.ExitCode;
        }
    }

    [STAThread]
    static void Main(string[] args) {
        bool checkOnly = Array.IndexOf(args, "--check-only") >= 0;
        if (!checkOnly) Application.EnableVisualStyles();
        string home = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"yapvv-cutter");
        string folder = Path.Combine(home, Assembly.GetExecutingAssembly().ManifestModule.ModuleVersionId.ToString("N"));
        bool owner;
        using (var gate = new Mutex(true, @"Local\yapvv-cutter-setup", out owner)) {
            if (!owner) {
                Environment.ExitCode = 1;
                if (!checkOnly) MessageBox.Show("Подготовка уже выполняется.", "yapvv - cutter");
                return;
            }
            try {
                Extract(folder);
                var start = new ProcessStartInfo(Path.Combine(Environment.SystemDirectory,@"WindowsPowerShell\v1.0\powershell.exe"),
                    "-NoProfile -ExecutionPolicy Bypass -File bootstrap.ps1" + (checkOnly ? " -CheckOnly" : ""));
                start.WorkingDirectory = folder;
                start.EnvironmentVariables["CUTTER_INSTALL_HOME"] = home;
                start.EnvironmentVariables["CUTTER_EXE_DIR"] = AppDomain.CurrentDomain.BaseDirectory;
                start.UseShellExecute = false; start.CreateNoWindow = true;
                start.RedirectStandardError = start.RedirectStandardOutput = true;
                start.StandardOutputEncoding = start.StandardErrorEncoding = Encoding.UTF8;
                string log = Path.Combine(home, "startup.log");
                if (checkOnly) {
                    RunCheck(start, log);
                    return;
                }
                using (var form = new Form()) using (var proc = new Process()) {
                    form.Text="yapvv - cutter"; form.Width=560; form.Height=172; form.StartPosition=FormStartPosition.CenterScreen;
                    form.FormBorderStyle=FormBorderStyle.FixedDialog; form.ControlBox=false;
                    form.BackColor=Color.FromArgb(20,20,23); form.ForeColor=Color.White;
                    var label=new Label { Dock=DockStyle.Fill, Padding=new Padding(18), Text="Проверяем компоненты…", AutoEllipsis=true, Font=new Font("Segoe UI",11) };
                    form.Controls.Add(label); form.Controls.Add(new ProgressBar { Dock=DockStyle.Bottom,Style=ProgressBarStyle.Marquee, Height=5 });
                    proc.StartInfo=start;
                    using (var writer=new StreamWriter(log,false,Encoding.UTF8)) {
                        DataReceivedEventHandler receive=(o,e)=>{
                            if(String.IsNullOrWhiteSpace(e.Data)) return;
                            lock(writer) { writer.WriteLine(e.Data); writer.Flush(); }
                            if(e.Data.StartsWith(">> ")) form.BeginInvoke((Action)(()=>label.Text=e.Data.Substring(3)));
                        };
                        proc.OutputDataReceived+=receive; proc.ErrorDataReceived+=receive;
                        form.Shown+=async (o,e)=>{
                            try {
                                proc.Start(); proc.BeginOutputReadLine(); proc.BeginErrorReadLine();
                                await Task.Run((Action)proc.WaitForExit);
                                if(proc.ExitCode!=0) {
                                    writer.Flush();
                                    MessageBox.Show("Подготовка прервана. Подробности в журнале:\n"+log+"\n\n"+label.Text,"yapvv - cutter");
                                }
                                Environment.ExitCode=proc.ExitCode;
                            } catch(Exception ex){Environment.ExitCode=1;MessageBox.Show(ex.Message);}
                            finally {form.Close();}
                        };
                        Application.Run(form);
                    }
                }
            } catch (Exception e) {
                Environment.ExitCode = 1;
                if (checkOnly) File.AppendAllText(Path.Combine(home, "startup.log"), e + Environment.NewLine);
                else MessageBox.Show(e.Message, "yapvv - cutter");
            }
        }
    }
}
