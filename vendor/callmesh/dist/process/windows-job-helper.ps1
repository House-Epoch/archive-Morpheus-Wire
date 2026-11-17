param([Parameter(Mandatory=$true)][string]$Pipe)
$ErrorActionPreference = 'Stop'
$source = @'
using System;
using System.IO;
using System.Text;
using System.Threading;
using System.Runtime.InteropServices;
public static class WindowsJobGuardian {
 [StructLayout(LayoutKind.Sequential)] struct BASIC_LIMIT { public long PerProcess,PerJob; public uint Flags; public UIntPtr Min,Max; public uint Active; public UIntPtr Affinity; public uint Priority,Scheduling; }
 [StructLayout(LayoutKind.Sequential)] struct IO_COUNTERS { public ulong a,b,c,d,e,f; }
 [StructLayout(LayoutKind.Sequential)] struct EXT_LIMIT { public BASIC_LIMIT Basic; public IO_COUNTERS Io; public UIntPtr ProcessMemory,JobMemory,PeakProcess,PeakJob; }
 [StructLayout(LayoutKind.Sequential, CharSet=CharSet.Unicode)] struct STARTUP { public uint cb; public string reserved,desktop,title; public uint x,y,xsize,ysize,xchars,ychars,fill,flags; public ushort show,reserved2; public IntPtr reservedptr,input,output,error; }
 [StructLayout(LayoutKind.Sequential)] struct STARTUP_EX { public STARTUP Startup; public IntPtr Attributes; }
 [StructLayout(LayoutKind.Sequential)] struct PROCESS_INFO { public IntPtr Process,Thread; public uint Pid,Tid; }
 [StructLayout(LayoutKind.Sequential)] struct ACCOUNTING { public long TotalUser,TotalKernel,PeriodUser,PeriodKernel; public uint PageFaults,TotalProcesses,ActiveProcesses,TerminatedProcesses; }
 [DllImport("kernel32.dll",SetLastError=true,CharSet=CharSet.Unicode)] static extern IntPtr CreateJobObject(IntPtr a,string name);
 [DllImport("kernel32.dll",SetLastError=true)] static extern bool SetInformationJobObject(IntPtr job,int cls,ref EXT_LIMIT info,uint size);
 [DllImport("kernel32.dll",SetLastError=true)] static extern bool QueryInformationJobObject(IntPtr job,int cls,out ACCOUNTING info,uint size,IntPtr result);
 [DllImport("kernel32.dll",SetLastError=true)] static extern bool TerminateJobObject(IntPtr job,uint code);
 [DllImport("kernel32.dll",SetLastError=true)] static extern bool InitializeProcThreadAttributeList(IntPtr list,int count,int flags,ref IntPtr size);
 [DllImport("kernel32.dll",SetLastError=true)] static extern bool UpdateProcThreadAttribute(IntPtr list,uint flags,IntPtr attr,IntPtr value,IntPtr size,IntPtr previous,IntPtr returned);
 [DllImport("kernel32.dll")] static extern void DeleteProcThreadAttributeList(IntPtr list);
 [DllImport("kernel32.dll",SetLastError=true,CharSet=CharSet.Unicode)] static extern bool CreateProcess(string app,StringBuilder command,IntPtr pa,IntPtr ta,bool inherit,uint flags,IntPtr env,string cwd,ref STARTUP_EX startup,out PROCESS_INFO info);
 [DllImport("kernel32.dll",SetLastError=true)] static extern bool GetExitCodeProcess(IntPtr process,out uint code);
 [DllImport("kernel32.dll",SetLastError=true)] static extern uint WaitForSingleObject(IntPtr handle,uint milliseconds);
 [DllImport("kernel32.dll")] static extern IntPtr GetStdHandle(int n);
 [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr h);
 static string Quote(string s) { var b=new StringBuilder("\""); int slash=0; foreach(char c in s) { if(c=='\\') { slash++; continue; } if(c=='\"') { b.Append('\\',slash*2+1); b.Append(c); slash=0; continue; } b.Append('\\',slash); slash=0; b.Append(c); } b.Append('\\',slash*2); return b.Append('\"').ToString(); }
 static void Write(StreamWriter w,string s) { w.WriteLine(s); w.Flush(); }
 static void Fail(string where) { throw new InvalidOperationException(where+":"+Marshal.GetLastWin32Error()); }
 public static void Run(StreamReader reader,StreamWriter writer,string exe,string[] args,string cwd,string id) {
  IntPtr job=IntPtr.Zero,list=IntPtr.Zero,value=IntPtr.Zero; PROCESS_INFO pi=new PROCESS_INFO(); bool initialized=false; bool started=false;
  try {
   job=CreateJobObject(IntPtr.Zero,null); if(job==IntPtr.Zero) Fail("CreateJobObject");
   var limits=new EXT_LIMIT(); limits.Basic.Flags=0x2000; if(!SetInformationJobObject(job,9,ref limits,(uint)Marshal.SizeOf(typeof(EXT_LIMIT)))) Fail("SetInformationJobObject");
   IntPtr size=IntPtr.Zero; InitializeProcThreadAttributeList(IntPtr.Zero,1,0,ref size); if(size==IntPtr.Zero) Fail("AttributeSize");
   list=Marshal.AllocHGlobal(size); if(!InitializeProcThreadAttributeList(list,1,0,ref size)) Fail("InitializeAttributes"); initialized=true;
   value=Marshal.AllocHGlobal(IntPtr.Size); Marshal.WriteIntPtr(value,job);
   if(!UpdateProcThreadAttribute(list,0,(IntPtr)0x0002000D,value,(IntPtr)IntPtr.Size,IntPtr.Zero,IntPtr.Zero)) Fail("JobList");
   var startup=new STARTUP_EX(); startup.Startup.cb=(uint)Marshal.SizeOf(typeof(STARTUP_EX)); startup.Startup.flags=0x100; startup.Startup.input=GetStdHandle(-10); startup.Startup.output=GetStdHandle(-11); startup.Startup.error=GetStdHandle(-12); startup.Attributes=list;
   var cmd=new StringBuilder(Quote(exe)); foreach(string a in args) cmd.Append(' ').Append(Quote(a));
   if(!CreateProcess(exe,cmd,IntPtr.Zero,IntPtr.Zero,true,0x00080000|0x08000000,IntPtr.Zero,String.IsNullOrEmpty(cwd)?null:cwd,ref startup,out pi)) Fail("CreateProcess"); started=true;
   Write(writer,"{\"event\":\"started\",\"id\":\""+id+"\",\"pid\":"+pi.Pid+"}");
   int cancel=0; var t=new Thread(()=>{ try { reader.ReadLine(); } catch {} Interlocked.Exchange(ref cancel,1); }); t.IsBackground=true; t.Start();
   bool cancelled=false; for(;;) {
    if(Interlocked.CompareExchange(ref cancel,0,0)!=0 && !cancelled) { if(!TerminateJobObject(job,1)) Fail("TerminateJobObject"); cancelled=true; }
    ACCOUNTING a; if(!QueryInformationJobObject(job,1,out a,(uint)Marshal.SizeOf(typeof(ACCOUNTING)),IntPtr.Zero)) Fail("QueryJob");
    // The root handle is held from CreateProcess, so this cannot target a reused PID.
    // Once the controller exits, terminate any ordinary descendants still in its job.
    uint rootWait=WaitForSingleObject(pi.Process,0); if(rootWait!=0 && rootWait!=258) Fail("WaitForRoot");
    if(rootWait==0 && a.ActiveProcesses>0 && !cancelled) { if(!TerminateJobObject(job,1)) Fail("TerminateJobObjectAfterRootExit"); cancelled=true; }
    if(a.ActiveProcesses==0 && a.TotalProcesses>0) { uint exit; if(!GetExitCodeProcess(pi.Process,out exit)) Fail("GetExitCodeProcess"); Write(writer,"{\"event\":\"empty\",\"id\":\""+id+"\",\"cancelled\":"+(cancelled?"true":"false")+",\"exitCode\":"+exit+"}"); break; }
    Thread.Sleep(100);
   }
  } catch(Exception) { try { Write(writer,"{\"event\":\"unknown\",\"id\":\""+id+"\",\"started\":"+(started?"true":"false")+"}"); } catch {} }
  finally { if(pi.Thread!=IntPtr.Zero) CloseHandle(pi.Thread); if(pi.Process!=IntPtr.Zero) CloseHandle(pi.Process); if(initialized) DeleteProcThreadAttributeList(list); if(list!=IntPtr.Zero) Marshal.FreeHGlobal(list); if(value!=IntPtr.Zero) Marshal.FreeHGlobal(value); if(job!=IntPtr.Zero) CloseHandle(job); }
 }
}
'@
try {
 Add-Type -TypeDefinition $source
 $secret = [Console]::In.ReadLine()
 if (-not $secret) { exit 1 }
 $client = [System.IO.Pipes.NamedPipeClientStream]::new('.', $Pipe, [System.IO.Pipes.PipeDirection]::InOut, [System.IO.Pipes.PipeOptions]::Asynchronous)
 $client.Connect(15000)
 $reader = [System.IO.StreamReader]::new($client, [System.Text.Encoding]::UTF8)
 $writer = [System.IO.StreamWriter]::new($client, [System.Text.UTF8Encoding]::new($false))
 $writer.WriteLine($secret); $writer.Flush(); $secret = $null
 $config = $reader.ReadLine() | ConvertFrom-Json
 [WindowsJobGuardian]::Run($reader,$writer,[string]$config.command,[string[]]$config.args,[string]$config.cwd,[string]$config.id)
} catch { exit 1 } finally { if ($client) { $client.Dispose() } }
