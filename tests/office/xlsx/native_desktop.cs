using System;
using System.ComponentModel;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;

// Private, opt-in Excel fixture runner. Never switch desktops or bind a running instance.
public static class ExcelDesktop {
    const uint ReadCreateEnumerateWrite = 0x00c7;
    const uint KillOnCloseAndLimitAffinity = 0x2010;
    const uint SuspendedLowPriorityNoConsole = 0x08004004;
    [StructLayout(LayoutKind.Sequential, CharSet=CharSet.Unicode)]
    struct Startup {
        public int cb;
        public string reserved, desktop, title;
        public int x,y,cx,cy,columns,rows,fill,flags;
        public short show, bytes;
        public IntPtr rest, read, write, error;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct ProcessInfo { public IntPtr process, thread; public int id, tid; }
    [StructLayout(LayoutKind.Sequential)]
    struct JobLimits {
        public long perProcess, perJob; public uint flags;
        public UIntPtr minSet, maxSet; public uint count; public UIntPtr affinity;
        public uint priority, scheduling;
        public ulong reads, writes, others, readBytes, writeBytes, otherBytes;
        public UIntPtr process, job, peakProcess, peakJob;
    }
    [DllImport("user32.dll", CharSet=CharSet.Unicode,SetLastError=true)]
    static extern IntPtr CreateDesktopW(string name,IntPtr device,IntPtr mode,uint flags,uint access,IntPtr security);
    [DllImport("user32.dll",SetLastError=true)] static extern bool CloseDesktop(IntPtr desk);
    [DllImport("user32.dll")] static extern IntPtr GetThreadDesktop(int id);
    [DllImport("user32.dll")] static extern IntPtr GetProcessWindowStation();
    [DllImport("user32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
    static extern bool GetUserObjectInformationW(IntPtr h,int which,StringBuilder value,int size,out int used);
    [DllImport("kernel32.dll")] static extern int GetCurrentThreadId();
    [DllImport("kernel32.dll", SetLastError=true,CharSet=CharSet.Unicode)]
    static extern bool CreateProcessW(string path, StringBuilder command, IntPtr p, IntPtr t, bool inherit, uint flags,
        IntPtr env, string cwd, ref Startup si, out ProcessInfo info);
    [DllImport("kernel32.dll",SetLastError=true)] static extern IntPtr CreateJobObjectW(IntPtr sec, IntPtr name);
    [DllImport("kernel32.dll",SetLastError=true)] static extern bool SetInformationJobObject(IntPtr job,int info,ref JobLimits data,int size);
    [DllImport("kernel32.dll",SetLastError=true)] static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);
    [DllImport("kernel32.dll",SetLastError=true)] static extern uint ResumeThread(IntPtr t);
    [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr h);
    [DllImport("kernel32.dll")] static extern bool TerminateProcess(IntPtr h,int code);
    [DllImport("kernel32.dll")] static extern uint WaitForSingleObject(IntPtr h, uint ms);
    [DllImport("kernel32.dll")] static extern bool GetExitCodeProcess(IntPtr h,out int exit);
    static void Check(bool ok) { if(!ok) throw new Win32Exception(Marshal.GetLastWin32Error()); }
    static string Name(IntPtr h) {
        var v = new StringBuilder(512);
        int used;
        Check(GetUserObjectInformationW(h,2,v,v.Capacity*2,out used));
        return v.ToString();
    }
    public static string Current() { return Name(GetThreadDesktop(GetCurrentThreadId())); }
    static string Station() { return Name(GetProcessWindowStation()); }
    static ProcessInfo Start(string path,string arguments,string name,string cwd,IntPtr job) {
        Startup si=new Startup{cb=Marshal.SizeOf(typeof(Startup)), desktop=Station()+"\\"+name};
        var line=new StringBuilder("\""+path+"\" "+arguments);
        ProcessInfo child;
        Check(CreateProcessW(path,line,IntPtr.Zero,IntPtr.Zero,false,SuspendedLowPriorityNoConsole,
                             IntPtr.Zero,cwd,ref si,out child));
        try {
            if(job != IntPtr.Zero) Check(AssignProcessToJobObject(job,child.process));
            Check(ResumeThread(child.thread)!=0xffffffff);
            return child;
        } catch {
            TerminateProcess(child.process,1);
            CloseHandle(child.process);
            throw;
        } finally {CloseHandle(child.thread);}
    }
    public static int Run(string shell,string script,string folder,string digest,string scenario) {
        if (scenario!="calibration" && scenario!="table" && scenario!="spill")
            throw new ArgumentException("Unknown Excel test case");
        string id="XlsxProbe"+Guid.NewGuid().ToString("N");
        var desk=CreateDesktopW(id,IntPtr.Zero,IntPtr.Zero,0,ReadCreateEnumerateWrite,IntPtr.Zero);
        Check(desk!=IntPtr.Zero);
        IntPtr job=IntPtr.Zero, worker=IntPtr.Zero;
        try {
            if(Name(desk)!=id) throw new Exception("Bad desktop");
            job=CreateJobObjectW(IntPtr.Zero,IntPtr.Zero);
            Check(job!=IntPtr.Zero);
            var mask=Process.GetCurrentProcess().ProcessorAffinity.ToInt64();
            var limits=new JobLimits{flags=KillOnCloseAndLimitAffinity, affinity=(UIntPtr)(mask & -mask)};
            Check(SetInformationJobObject(job,9,ref limits,Marshal.SizeOf(typeof(JobLimits))));
            string args="-NoProfile -NonInteractive -STA -File \""+script+"\" -Digest "+digest+
                        " -Case "+scenario+" -Desktop "+id;
            worker=Start(shell,args,id,folder,job).process;
            if(WaitForSingleObject(worker,70000)!=0) throw new TimeoutException("Test worker timeout");
            int result;
            Check(GetExitCodeProcess(worker,out result));
            return result;
        } finally {
            if(job!=IntPtr.Zero) CloseHandle(job);
            if(worker!=IntPtr.Zero) CloseHandle(worker);
            CloseDesktop(desk);
        }
    }
    public static int Excel(string exe,string folder,string desk) {
        if(desk!=Current() || !desk.StartsWith("XlsxProbe") || !exe.EndsWith("\\EXCEL.EXE",StringComparison.OrdinalIgnoreCase))
            throw new Exception("Not the probe desktop or Excel");
        var info=Start(exe,"/safe",desk,folder,IntPtr.Zero);
        CloseHandle(info.process);
        return info.id;
    }
    delegate bool Visit(IntPtr w,IntPtr p);
    [DllImport("user32.dll")] static extern bool EnumDesktopWindows(IntPtr h, Visit visit, IntPtr p);
    [DllImport("user32.dll")] static extern bool EnumChildWindows(IntPtr h, Visit visit, IntPtr p);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetClassNameW(IntPtr w,StringBuilder name,int length);
    [DllImport("user32.dll")] static extern int GetWindowThreadProcessId(IntPtr w,out int process);
    [DllImport("oleacc.dll")] static extern int AccessibleObjectFromWindow(IntPtr hwnd,uint obj,ref Guid iid,
         [MarshalAs(UnmanagedType.IDispatch)] out object native);
    public static bool Own(IntPtr h,int pid) {
        int owner;
        int t=GetWindowThreadProcessId(h,out owner);
        return pid==owner && t!=0 && Name(GetThreadDesktop(t))==Current();
    }
    static string ClassName(IntPtr h) { var b=new StringBuilder(128);GetClassNameW(h,b,128);return b.ToString(); }
    static IntPtr Sheet(int pid) {
        IntPtr result=IntPtr.Zero;
        EnumDesktopWindows(GetThreadDesktop(GetCurrentThreadId()),(h,p)=>{
            if(Own(h,pid) && ClassName(h)=="XLMAIN") {
                EnumChildWindows(h,(c,x)=>{
                    if(Own(c,pid) && ClassName(c)=="EXCEL7") result=c;
                    return result==IntPtr.Zero;
                },IntPtr.Zero);
            }
            return result==IntPtr.Zero;
        },IntPtr.Zero);
        return result;
    }
    public static object Window(int pid) {
        IntPtr h=Sheet(pid);
        if(h==IntPtr.Zero) return null;
        if(!Own(h,pid) || ClassName(h)!="EXCEL7") throw new Exception("Not the owned Excel window");
        Guid iid=new Guid("00020400-0000-0000-C000-000000000046");
        object native;
        int hr=AccessibleObjectFromWindow(h,0xfffffff0,ref iid,out native);
        if(hr!=0) Marshal.ThrowExceptionForHR(hr);
        return native;
    }
}
