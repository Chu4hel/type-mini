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


def private_mb(pid: int) -> float:
    """Возвращает объём приватной памяти процесса в мегабайтах.

    Args:
        pid: Идентификатор процесса Windows.

    Returns:
        Размер приватной памяти процесса в мегабайтах или 0.0 при ошибке.
    """
    if not pid:
        return 0.0
    k32 = ctypes.windll.kernel32
    psapi = ctypes.windll.psapi
    handle = k32.OpenProcess(0x1000, False, int(pid))
    if not handle:
        return 0.0
    try:
        counters = PROCESS_MEMORY_COUNTERS()
        counters.cb = ctypes.sizeof(counters)
        if not psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
            return 0.0
        return counters.PagefileUsage / 1048576.0
    finally:
        k32.CloseHandle(handle)
