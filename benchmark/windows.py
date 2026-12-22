"""Windows system CPU counters and per-process working sets."""

import ctypes
import os
from contextlib import closing, contextmanager
from ctypes import wintypes


class MemoryCounters(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD),
        ("page_faults", wintypes.DWORD),
        ("peak_working_set", ctypes.c_size_t),
        ("working_set", ctypes.c_size_t),
        ("quota_peak_paged_pool", ctypes.c_size_t),
        ("quota_paged_pool", ctypes.c_size_t),
        ("quota_peak_nonpaged_pool", ctypes.c_size_t),
        ("quota_nonpaged_pool", ctypes.c_size_t),
        ("pagefile", ctypes.c_size_t),
        ("peak_pagefile", ctypes.c_size_t),
    ]


class WindowsCounters:
    def __init__(self, extra_pids):
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.memory_info = ctypes.WinDLL("psapi", use_last_error=True).GetProcessMemoryInfo
        self.memory_info.argtypes = [
            wintypes.HANDLE, ctypes.POINTER(MemoryCounters), wintypes.DWORD
        ]
        self.memory_info.restype = wintypes.BOOL
        self.kernel.GetSystemTimes.argtypes = [ctypes.POINTER(wintypes.FILETIME)] * 3
        self.kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        self.kernel.OpenProcess.restype = wintypes.HANDLE
        self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        self.pids = sorted({os.getpid(), *extra_pids})
        self.handles = {}
        for pid in self.pids:
            handle = self.kernel.OpenProcess(0x1000, False, pid)  # Query limited information
            if not handle:
                self.close()
                raise OSError(f"Cannot read process {pid}: {ctypes.WinError(ctypes.get_last_error())}")
            self.handles[pid] = handle

    def close(self):
        for handle in self.handles.values():
            self.kernel.CloseHandle(handle)
        self.handles.clear()

    def cpu_ticks(self):
        counters = [wintypes.FILETIME() for _ in range(3)]
        if not self.kernel.GetSystemTimes(*(ctypes.byref(counter) for counter in counters)):
            raise ctypes.WinError(ctypes.get_last_error())
        return tuple((counter.dwHighDateTime << 32) | counter.dwLowDateTime for counter in counters)

    def working_sets(self):
        result = {}
        for pid, handle in self.handles.items():
            counters = MemoryCounters()
            counters.size = ctypes.sizeof(counters)
            if self.memory_info(handle, ctypes.byref(counters), counters.size):
                result[pid] = counters.working_set
        return result


@contextmanager
def memory():
    """Sample controller memory and system-wide page input and free RAM."""
    import win32pdh as pdh

    query = pdh.OpenQuery()
    try:
        counters = [pdh.AddEnglishCounter(query, path) for path in
                    (r"\Memory\Pages Input/sec", r"\Memory\Available MBytes")]
        pdh.CollectQueryData(query)
        with closing(WindowsCounters([])) as process:
            def sample():
                pdh.CollectQueryData(query)
                rate, free = [pdh.GetFormattedCounterValue(c, pdh.PDH_FMT_DOUBLE)[1] for c in counters]
                return round(process.working_sets()[os.getpid()] / 2**20, 1), round(rate, 1), free
            yield sample
    finally:
        pdh.CloseQuery(query)
