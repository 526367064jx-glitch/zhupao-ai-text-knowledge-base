using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

namespace ZhuPaoAI
{
    static class Program
    {
        internal const string APP_TITLE = "助跑AI 文本知识库";
        internal const string APP_VER = "1.13.0";
        const string MAGIC = "ZPAIZIP1";
        internal const string URL = "http://127.0.0.1:8765";
        const string MUTEX_NAME = "ZhuPaoAI_TextDB_Single";
        const string SHOW_EVENT = "ZhuPaoAI_ShowWindow";

        internal static string ExeDir { get { return Path.GetDirectoryName(Application.ExecutablePath); } }
        internal static string CacheDir
        {
            get
            {
                return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                    "ZhuPaoAI", APP_VER);
            }
        }
        internal static string DataRoot { get { return Path.Combine(ExeDir, "助跑AI_数据"); } }

        static Process server;
        static Mutex mutex;
        static EventWaitHandle showEvent;

        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        static extern IntPtr LoadLibrary(string path);

        // WebView2 托管程序集在首次运行时随载荷释放到 CacheDir\wv2，从那里按需加载
        static Assembly ResolveWebView2(object sender, ResolveEventArgs e)
        {
            try
            {
                string simple = new AssemblyName(e.Name).Name + ".dll";
                string p = Path.Combine(CacheDir, "wv2", simple);
                if (File.Exists(p))
                {
                    return Assembly.LoadFrom(p);
                }
            }
            catch { }
            return null;
        }

        [STAThread]
        static void Main(string[] args)
        {
            bool created;
            mutex = new Mutex(true, MUTEX_NAME, out created);
            if (!created)
            {
                // 已有实例：把它唤到前台
                try
                {
                    using (EventWaitHandle ev = EventWaitHandle.OpenExisting(SHOW_EVENT))
                    {
                        ev.Set();
                    }
                }
                catch { }
                return;
            }
            showEvent = new EventWaitHandle(false, EventResetMode.AutoReset, SHOW_EVENT);
            AppDomain.CurrentDomain.AssemblyResolve += ResolveWebView2;
            try { Run(); }
            catch (Exception ex)
            {
                MessageBox.Show("启动失败：" + ex.Message, APP_TITLE, MessageBoxButtons.OK, MessageBoxIcon.Error);
            }
        }

        static void Run()
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);

            // 缓存指纹 = 载荷在 exe 内的偏移与长度：载荷一变就重解包，
            // 只判断 .ready 是否存在会让升级后的旧缓存永远被沿用。
            string marker = Path.Combine(CacheDir, ".ready");
            string sig = PayloadSig();
            string have = "";
            try { if (File.Exists(marker)) have = File.ReadAllText(marker).Trim(); }
            catch { }
            if (sig.Length == 0 || have != sig)
            {
                if (!ExtractWithSplash(marker, sig))
                {
                    return;
                }
            }

            Directory.CreateDirectory(DataRoot);
            Directory.CreateDirectory(Path.Combine(DataRoot, "data"));
            Directory.CreateDirectory(Path.Combine(DataRoot, "文件库"));
            SeedData();

            if (!Healthy())
            {
                StartServer();
                if (!WaitHealthy(90))
                {
                    MessageBox.Show("服务启动超时，请查看数据文件夹内的日志。", APP_TITLE);
                    return;
                }
            }

            // 预加载原生 WebView2Loader.dll，避免 P/Invoke 时找不到
            string loader = Path.Combine(CacheDir, "wv2", "WebView2Loader.dll");
            if (File.Exists(loader)) LoadLibrary(loader);

            AppWindow win = new AppWindow();
            Thread watcher = new Thread(delegate()
            {
                while (true)
                {
                    try
                    {
                        showEvent.WaitOne();
                        if (win.IsDisposed) break;
                        win.BeginInvoke((Action)delegate { win.ShowFromTray(); });
                    }
                    catch { break; }
                }
            });
            watcher.IsBackground = true;
            watcher.Start();

            Application.Run(win);
            StopServer();
        }

        static bool Healthy()
        {
            try
            {
                WebRequest r = WebRequest.Create(URL + "/api/health");
                r.Timeout = 1200;
                using (WebResponse resp = r.GetResponse())
                using (StreamReader sr = new StreamReader(resp.GetResponseStream()))
                {
                    string s = sr.ReadToEnd();
                    return s != null && s.Contains("\"ok\"");
                }
            }
            catch { return false; }
        }

        static bool WaitHealthy(int seconds)
        {
            for (int i = 0; i < seconds * 2; i++)
            {
                Thread.Sleep(500);
                if (Healthy()) return true;
                if (server != null && server.HasExited) return false;
            }
            return false;
        }

        static void StartServer()
        {
            string py = Path.Combine(CacheDir, @"engines\python\python.exe");
            string script = Path.Combine(CacheDir, @"app\server.py");
            if (!File.Exists(py) || !File.Exists(script))
            {
                MessageBox.Show("运行环境不完整：" + CacheDir, APP_TITLE);
                return;
            }
            // 不能直接写 ProcessStartInfo.EnvironmentVariables：它内部是大小写不敏感的
            // StringDictionary，系统环境里只要同时存在 NO_PROXY 与 no_proxy（代理/VPN
            // 工具很常见），取该属性就会抛「已添加项。字典中的关键字…」，后端根本起不来。
            // 改用 .cmd 传环境变量，顺便把后端标准输出落到日志里便于排障。
            string logDir = Path.Combine(DataRoot, "logs");
            Directory.CreateDirectory(logDir);
            string log = Path.Combine(logDir, "server.log");
            try { if (File.Exists(log)) File.Delete(log); } catch { }
            string runner = Path.Combine(CacheDir, "_run_server.cmd");
            StringBuilder cmd = new StringBuilder();
            cmd.AppendLine("@echo off");
            cmd.AppendLine("set \"ZP_DATA_DIR=" + Path.Combine(DataRoot, "data") + "\"");
            cmd.AppendLine("set \"ZP_LIB_DIR=" + Path.Combine(DataRoot, "文件库") + "\"");
            cmd.AppendLine("set \"ZP_OUT_DIR=" + Path.Combine(ExeDir, "助跑AI_产出") + "\"");
            cmd.AppendLine("set \"TEXTDB_NO_UI=1\"");
            cmd.AppendLine("set \"PYTHONIOENCODING=utf-8\"");
            cmd.AppendLine("\"" + py + "\" \"" + script + "\" >> \"" + log + "\" 2>&1");
            File.WriteAllText(runner, cmd.ToString(), Encoding.Default);

            ProcessStartInfo psi = new ProcessStartInfo("cmd.exe", "/c \"" + runner + "\"");
            psi.WorkingDirectory = Path.Combine(CacheDir, "app");
            psi.UseShellExecute = false;
            psi.CreateNoWindow = true;
            server = Process.Start(psi);
        }

        static void StopServer()
        {
            try
            {
                // server 是 cmd.exe 外壳，真正的 python 是它的子进程：
                // 只 Kill 外壳会留下孤儿进程继续占用 8765，必须整棵进程树结束。
                if (server != null && !server.HasExited)
                {
                    ProcessStartInfo kill = new ProcessStartInfo("taskkill",
                        "/PID " + server.Id + " /T /F");
                    kill.UseShellExecute = false;
                    kill.CreateNoWindow = true;
                    Process.Start(kill);
                }
            }
            catch { }
        }

        // 载荷指纹：尾部 16 字节给出 ZIP 起始偏移，长度由文件总长推出
        static string PayloadSig()
        {
            try
            {
                using (FileStream src = new FileStream(Application.ExecutablePath, FileMode.Open, FileAccess.Read, FileShare.Read))
                {
                    if (src.Length < 16) return "";
                    src.Seek(-16, SeekOrigin.End);
                    byte[] tail = new byte[16];
                    int got = 0;
                    while (got < 16)
                    {
                        int k = src.Read(tail, got, 16 - got);
                        if (k <= 0) return "";
                        got += k;
                    }
                    long start = BitConverter.ToInt64(tail, 0);
                    string magic = System.Text.Encoding.ASCII.GetString(tail, 8, 8);
                    if (magic != MAGIC || start <= 0) return "";
                    long len = src.Length - 16 - start;
                    if (len <= 0) return "";
                    return start.ToString() + ":" + len.ToString();
                }
            }
            catch { return ""; }
        }

        static bool ExtractWithSplash(string marker, string sig)
        {
            Form f = new Form();
            f.Text = APP_TITLE;
            f.FormBorderStyle = FormBorderStyle.FixedDialog;
            f.StartPosition = FormStartPosition.CenterScreen;
            f.ClientSize = new Size(460, 130);
            f.MaximizeBox = false;
            f.MinimizeBox = false;
            f.ControlBox = false;
            try { f.Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch { }
            Label lb = new Label();
            lb.Text = "首次启动：正在释放内置运行环境（约 3 GB，只需一次）…";
            lb.AutoSize = false;
            lb.Dock = DockStyle.Top;
            lb.Height = 46;
            lb.TextAlign = ContentAlignment.MiddleCenter;
            ProgressBar pb = new ProgressBar();
            pb.Style = ProgressBarStyle.Marquee;
            pb.Dock = DockStyle.Bottom;
            pb.Height = 26;
            f.Controls.Add(lb);
            f.Controls.Add(pb);

            bool ok = false;
            string err = null;
            Thread t = new Thread(delegate()
            {
                try
                {
                    // 升级时旧缓存必须先清空：.NET Framework 的 ExtractToDirectory
                    // 遇到同名文件会抛 IOException，覆盖不了升级包。
                    if (Directory.Exists(CacheDir))
                    {
                        Directory.Delete(CacheDir, true);
                    }
                    Directory.CreateDirectory(CacheDir);
                    string tmpZip = Path.Combine(CacheDir, "_payload.zip");
                    CopyAppendedPayload(tmpZip);
                    ZipFile.ExtractToDirectory(tmpZip, CacheDir);
                    File.Delete(tmpZip);
                    File.WriteAllText(marker, sig);
                    ok = true;
                }
                catch (Exception ex) { err = ex.Message; }
                finally
                {
                    try { f.BeginInvoke((Action)delegate { f.Close(); }); }
                    catch { }
                }
            });
            t.IsBackground = true;
            t.Start();
            Application.Run(f);
            if (!ok && err != null)
            {
                MessageBox.Show("释放运行环境失败：" + err, APP_TITLE);
            }
            return ok;
        }

        // 首次运行把随包附带的初始知识库放进数据文件夹（用户已有则不动）
        static void SeedData()
        {
            try
            {
                string seed = Path.Combine(CacheDir, @"seed\knowledge.sqlite");
                string tgt = Path.Combine(DataRoot, @"data\knowledge.sqlite");
                if (File.Exists(seed) && !File.Exists(tgt))
                {
                    File.Copy(seed, tgt, false);
                }
            }
            catch { }
        }

        // 追加在 exe 尾部的 zip：最后 16 字节 = [Int64 起始偏移][8 字节 MAGIC]
        static void CopyAppendedPayload(string dest)
        {
            using (FileStream src = new FileStream(Application.ExecutablePath, FileMode.Open, FileAccess.Read, FileShare.Read))
            {
                if (src.Length < 16) throw new Exception("安装包不完整");
                src.Seek(-16, SeekOrigin.End);
                byte[] tail = new byte[16];
                int got = 0;
                while (got < 16)
                {
                    int k = src.Read(tail, got, 16 - got);
                    if (k <= 0) throw new Exception("读取安装包失败");
                    got += k;
                }
                long start = BitConverter.ToInt64(tail, 0);
                string magic = System.Text.Encoding.ASCII.GetString(tail, 8, 8);
                if (magic != MAGIC) throw new Exception("安装包标记错误：" + magic);
                long len = src.Length - 16 - start;
                if (start <= 0 || len <= 0) throw new Exception("安装包长度错误");
                src.Seek(start, SeekOrigin.Begin);
                using (FileStream fs = new FileStream(dest, FileMode.Create, FileAccess.Write))
                {
                    byte[] buf = new byte[1 << 20];
                    long left = len;
                    while (left > 0)
                    {
                        int k = src.Read(buf, 0, (int)Math.Min(buf.Length, left));
                        if (k <= 0) break;
                        fs.Write(buf, 0, k);
                        left -= k;
                    }
                }
            }
        }
    }

    class AppWindow : Form
    {
        WebView2 web;
        Label splash;
        NotifyIcon tray;
        bool pageReady;
        string boundsFile;

        public AppWindow()
        {
            Text = Program.APP_TITLE;
            try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch { }
            MinimumSize = new Size(1000, 640);
            StartPosition = FormStartPosition.CenterScreen;
            Size = new Size(1440, 900);
            RestoreBoundsFromDisk();
            boundsFile = Path.Combine(Program.DataRoot, "window.txt");

            BackColor = Color.FromArgb(15, 17, 22);
            splash = new Label();
            splash.Dock = DockStyle.Fill;
            splash.TextAlign = ContentAlignment.MiddleCenter;
            splash.ForeColor = Color.FromArgb(235, 238, 245);
            splash.Font = new Font("Microsoft YaHei UI", 12F);
            splash.Text = Program.APP_TITLE + "\r\n正在启动内置界面 …";
            Controls.Add(splash);

            web = new WebView2();
            web.Dock = DockStyle.Fill;
            web.DefaultBackgroundColor = Color.White;
            Controls.Add(web);
            splash.BringToFront();

            Shown += delegate { InitWeb(); };
            FormClosing += delegate { SaveBoundsToDisk(); };
            FormClosed += delegate
            {
                if (tray != null)
                {
                    tray.Visible = false;
                    tray.Dispose();
                }
            };
            BuildTray();
        }

        async void InitWeb()
        {
            try
            {
                string udf = Path.Combine(Program.DataRoot, "webview2");
                Directory.CreateDirectory(udf);
                CoreWebView2Environment env = await CoreWebView2Environment.CreateAsync(null, udf);
                await web.EnsureCoreWebView2Async(env);
                CoreWebView2 core = web.CoreWebView2;
                core.Settings.IsStatusBarEnabled = false;
                core.Settings.AreDefaultContextMenusEnabled = true;
                core.Settings.IsZoomControlEnabled = true;
                core.Settings.AreBrowserAcceleratorKeysEnabled = true;
                core.NewWindowRequested += OnNewWindow;
                core.NavigationCompleted += OnNavDone;
                core.Navigate(Program.URL + "/?theme=light");
            }
            catch (Exception ex)
            {
                MessageBox.Show(
                    "内置界面初始化失败：" + ex.Message +
                    "\r\n\r\n需要系统自带（或已安装）的 Microsoft Edge WebView2 Runtime。",
                    Program.APP_TITLE, MessageBoxButtons.OK, MessageBoxIcon.Error);
                Close();
            }
        }

        void OnNewWindow(object sender, CoreWebView2NewWindowRequestedEventArgs e)
        {
            e.Handled = true;
            try
            {
                if (e.Uri.StartsWith(Program.URL, StringComparison.OrdinalIgnoreCase))
                {
                    web.CoreWebView2.Navigate(e.Uri);
                }
                else
                {
                    Process.Start(e.Uri);
                }
            }
            catch { }
        }

        void OnNavDone(object sender, CoreWebView2NavigationCompletedEventArgs e)
        {
            if (e.IsSuccess && !pageReady)
            {
                pageReady = true;
                splash.Visible = false;
                web.BringToFront();
            }
        }

        public void ShowFromTray()
        {
            if (WindowState == FormWindowState.Minimized) WindowState = FormWindowState.Normal;
            Show();
            Activate();
            BringToFront();
        }

        void BuildTray()
        {
            tray = new NotifyIcon();
            try { tray.Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); }
            catch { tray.Icon = SystemIcons.Application; }
            tray.Text = Program.APP_TITLE;
            ContextMenuStrip m = new ContextMenuStrip();
            m.Items.Add("打开主界面", null, delegate { ShowFromTray(); });
            m.Items.Add("打开数据文件夹", null, delegate { Process.Start("explorer.exe", Program.DataRoot); });
            m.Items.Add("打开文件库", null, delegate { Process.Start("explorer.exe", Path.Combine(Program.DataRoot, "文件库")); });
            m.Items.Add(new ToolStripSeparator());
            m.Items.Add("退出", null, delegate { Close(); });
            tray.ContextMenuStrip = m;
            tray.DoubleClick += delegate { ShowFromTray(); };
            tray.Visible = true;
        }

        void SaveBoundsToDisk()
        {
            try
            {
                Rectangle b = WindowState == FormWindowState.Normal ? Bounds : RestoreBounds;
                int max = WindowState == FormWindowState.Maximized ? 1 : 0;
                File.WriteAllText(boundsFile, b.X + "," + b.Y + "," + b.Width + "," + b.Height + "," + max);
            }
            catch { }
        }

        void RestoreBoundsFromDisk()
        {
            try
            {
                string p = Path.Combine(Program.DataRoot, "window.txt");
                if (!File.Exists(p)) return;
                string[] a = File.ReadAllText(p).Split(',');
                if (a.Length < 4) return;
                Rectangle r = new Rectangle(int.Parse(a[0]), int.Parse(a[1]), int.Parse(a[2]), int.Parse(a[3]));
                if (r.Width < MinimumSize.Width || r.Height < MinimumSize.Height) return;
                bool visible = false;
                foreach (Screen s in Screen.AllScreens)
                {
                    if (s.WorkingArea.IntersectsWith(r)) { visible = true; break; }
                }
                if (!visible) return;
                StartPosition = FormStartPosition.Manual;
                Bounds = r;
                if (a.Length > 4 && a[4].Trim() == "1") WindowState = FormWindowState.Maximized;
            }
            catch { }
        }
    }
}
