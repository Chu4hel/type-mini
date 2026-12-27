# Сведения о памяти процесса Windows (private bytes) для индикатора в главном окне.
import ctypes
import ctypes.wintypes as wt


class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
    """Структура Windows с показателями памяти процесса (PROCESS_MEMORY_COUNTERS)."""

    _fields_ = [
        ("cb", wt.DWORD),
        ("PageFaultCount", wt.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


_kernel32 = ctypes.windll.kernel32
_psapi = ctypes.windll.psapi
_kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
_kernel32.OpenProcess.restype = wt.HANDLE
_psapi.GetProcessMemoryInfo.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESS_MEMORY_COUNTERS), wt.DWORD]
_psapi.GetProcessMemoryInfo.restype = wt.BOOL
_kernel32.CloseHandle.argtypes = [wt.HANDLE]
_kernel32.CloseHandle.restype = wt.BOOL


def private_mb(pid: int) -> float:
    """Возвращает объём приватной памяти процесса в мегабайтах.

    Args:
        pid: Идентификатор процесса Windows.

    Returns:
        Размер приватной памяти процесса в мегабайтах или 0.0 при ошибке.
    """
    if not pid:
        return 0.0
    handle = _kernel32.OpenProcess(0x1000, False, int(pid))
    if not handle:
        return 0.0
    try:
        counters = PROCESS_MEMORY_COUNTERS()
        counters.cb = ctypes.sizeof(counters)
        if not _psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
            return 0.0
        return counters.PagefileUsage / 1048576.0
    finally:
        _kernel32.CloseHandle(handle)
