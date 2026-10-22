"""Headless subprocess lifetime bound to its parent (Windows Job Object)."""
import os
import subprocess


def run_owned(args, *, input, timeout, env):
    """Kill every descendant on return, timeout, or abrupt Python owner death.

    Windows starts suspended, attaches to a kill-on-close Job, then resumes: no
    child can escape in the interval between spawn and job assignment.
    """
    if os.name != 'nt':
        raise RuntimeError('PREGRAPH process ownership is currently verified on Windows only')
    import ctypes as c
    from ctypes import wintypes as w
    k=c.WinDLL('kernel32',use_last_error=True)
    class Basic(c.Structure):
        _fields_=[('perProcess',c.c_int64),('perJob',c.c_int64),('flags',w.DWORD),('min',c.c_size_t),('max',c.c_size_t),('active',w.DWORD),('affinity',c.c_size_t),('priority',w.DWORD),('scheduling',w.DWORD)]
    class IO(c.Structure):
        _fields_=[(n,c.c_uint64) for n in ('readOps','writeOps','otherOps','readBytes','writeBytes','otherBytes')]
    class Extended(c.Structure):
        _fields_=[('basic',Basic),('io',IO),('processMem',c.c_size_t),('jobMem',c.c_size_t),('peakProcess',c.c_size_t),('peakJob',c.c_size_t)]
    k.CreateJobObjectW.argtypes=[c.c_void_p,w.LPCWSTR];k.CreateJobObjectW.restype=w.HANDLE
    k.SetInformationJobObject.argtypes=[w.HANDLE,c.c_int,c.c_void_p,w.DWORD];k.SetInformationJobObject.restype=w.BOOL
    k.AssignProcessToJobObject.argtypes=[w.HANDLE,w.HANDLE];k.AssignProcessToJobObject.restype=w.BOOL
    k.CloseHandle.argtypes=[w.HANDLE];k.CloseHandle.restype=w.BOOL
    job=k.CreateJobObjectW(None,None)
    if not job:
        raise c.WinError(c.get_last_error())
    proc=None
    try:
        info=Extended();info.basic.flags=0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not k.SetInformationJobObject(job,9,c.byref(info),c.sizeof(info)):
            raise c.WinError(c.get_last_error())
        proc=subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
            text=True,encoding='utf-8',errors='replace',env=env,
            creationflags=subprocess.CREATE_NO_WINDOW|0x4)  # CREATE_SUSPENDED
        if not k.AssignProcessToJobObject(job,w.HANDLE(int(proc._handle))):
            raise c.WinError(c.get_last_error())
        nt=c.WinDLL('ntdll');nt.NtResumeProcess.argtypes=[w.HANDLE];nt.NtResumeProcess.restype=c.c_long
        if nt.NtResumeProcess(w.HANDLE(int(proc._handle)))!=0:
            raise RuntimeError('could not resume owned subprocess')
        stdout,stderr=proc.communicate(input,timeout=timeout)
        return subprocess.CompletedProcess(args,proc.returncode,stdout,stderr)
    finally:
        k.CloseHandle(job)
        if proc is not None:
            if proc.poll() is None:
                proc.kill()
            proc.communicate()
