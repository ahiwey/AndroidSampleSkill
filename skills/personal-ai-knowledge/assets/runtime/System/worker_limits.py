"""Constrain just the local model process tree and release it if the owner exits."""
import ctypes as ct
from ctypes import wintypes as wt
import os

class Limits(ct.Structure):
    _fields_=[('process_time',ct.c_longlong),('job_time',ct.c_longlong),('flags',wt.DWORD),
              ('min_ws',ct.c_size_t),('max_ws',ct.c_size_t),('active',wt.DWORD),('affinity',ct.c_size_t),
              ('priority',wt.DWORD),('scheduling',wt.DWORD)]
class Extended(ct.Structure):
    _fields_=[('basic',Limits),('io',ct.c_ulonglong*6),('memory',ct.c_size_t*4)]

def constrain(process):
    if os.name!='nt':return None
    win=ct.WinDLL('kernel32',use_last_error=True)
    win.CreateJobObjectW.restype=wt.HANDLE
    job=wt.HANDLE(win.CreateJobObjectW(None,None))
    if not job:raise ct.WinError(ct.get_last_error())
    info=Extended()
    info.basic.flags=0x2000 | 0x20
    info.basic.priority=0x4000
    try:
        if not win.SetInformationJobObject(job,9,ct.byref(info),ct.sizeof(info)):
            raise ct.WinError(ct.get_last_error())
        if not win.AssignProcessToJobObject(job,wt.HANDLE(int(process._handle))):
            raise ct.WinError(ct.get_last_error())
    except BaseException:
        win.CloseHandle(job)
        raise
    return lambda:win.CloseHandle(job)
