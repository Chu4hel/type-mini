# Низкоуровневые Win32-помощники для лёгкой оболочки: микрофон (winmm),
# глобальная горячая клавиша (RegisterHotKey) и вставка текста (Ctrl+V).
import ctypes
import ctypes.wintypes as wt
import os
import threading
import time
import winreg
from typing import Any, Callable, List, Optional, Tuple

user32 = ctypes.windll.user32
winmm = ctypes.windll.winmm
shell32 = ctypes.windll.shell32
kernel32 = ctypes.windll.kernel32

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
WM_APP = 0x8000
WM_QUIT_MSG = WM_APP + 1
WAVE_MAPPER = -1 & 0xFFFFFFFF
CALLBACK_FUNCTION = 0x00030000
WIM_DATA = 0x03C0
WHDR_DONE = 0x00000001


class WAVEFORMATEX(ctypes.Structure):
    """Структура Win32 WAVEFORMATEX с параметрами аудиоформата."""

    _fields_ = [
        ("wFormatTag", wt.WORD),
        ("nChannels", wt.WORD),
        ("nSamplesPerSec", wt.DWORD),
        ("nAvgBytesPerSec", wt.DWORD),
        ("nBlockAlign", wt.WORD),
        ("wBitsPerSample", wt.WORD),
        ("cbSize", wt.WORD),
    ]


class WAVEHDR(ctypes.Structure):
    """Структура Win32 WAVEHDR — заголовок буфера записи winmm."""

    _fields_ = [
        ("lpData", ctypes.c_void_p),
        ("dwBufferLength", wt.DWORD),
        ("dwBytesRecorded", wt.DWORD),
        ("dwUser", ctypes.c_size_t),
        ("dwFlags", wt.DWORD),
        ("dwLoops", wt.DWORD),
        ("lpNext", ctypes.c_void_p),
        ("reserved", ctypes.c_size_t),
    ]


WAVEINPROC = ctypes.WINFUNCTYPE(None, ctypes.c_void_p, wt.UINT, ctypes.c_size_t, ctypes.c_size_t, ctypes.c_size_t)
winmm.waveInOpen.argtypes = [ctypes.POINTER(ctypes.c_void_p), wt.UINT, ctypes.POINTER(WAVEFORMATEX), WAVEINPROC, ctypes.c_size_t, wt.DWORD]
winmm.waveInOpen.restype = wt.UINT
winmm.waveInPrepareHeader.argtypes = [ctypes.c_void_p, ctypes.POINTER(WAVEHDR), wt.UINT]
winmm.waveInPrepareHeader.restype = wt.UINT
winmm.waveInUnprepareHeader.argtypes = [ctypes.c_void_p, ctypes.POINTER(WAVEHDR), wt.UINT]
winmm.waveInUnprepareHeader.restype = wt.UINT
winmm.waveInAddBuffer.argtypes = [ctypes.c_void_p, ctypes.POINTER(WAVEHDR), wt.UINT]
winmm.waveInAddBuffer.restype = wt.UINT
winmm.waveInStart.argtypes = [ctypes.c_void_p]
winmm.waveInStart.restype = wt.UINT
winmm.waveInStop.argtypes = [ctypes.c_void_p]
winmm.waveInStop.restype = wt.UINT
winmm.waveInReset.argtypes = [ctypes.c_void_p]
winmm.waveInReset.restype = wt.UINT
winmm.waveInClose.argtypes = [ctypes.c_void_p]
winmm.waveInClose.restype = wt.UINT


class WAVEINCAPSW(ctypes.Structure):
    """Структура Win32 WAVEINCAPSW с возможностями устройства ввода."""

    _fields_ = [
        ("wMid", wt.WORD),
        ("wPid", wt.WORD),
        ("vDriverVersion", wt.UINT),
        ("szPname", wt.WCHAR * 32),
        ("dwFormats", wt.DWORD),
        ("wChannels", wt.WORD),
        ("wReserved1", wt.WORD),
    ]


winmm.waveInGetNumDevs.argtypes = []
winmm.waveInGetNumDevs.restype = wt.UINT
winmm.waveInGetDevCapsW.argtypes = [ctypes.c_size_t, ctypes.POINTER(WAVEINCAPSW), wt.UINT]
winmm.waveInGetDevCapsW.restype = wt.UINT


def list_input_devices() -> List[Tuple[int, str]]:
    """Перечисляет устройства ввода звука Windows.

    Returns:
        Список пар (индекс устройства, имя устройства).
    """
    devices = []
    try:
        count = winmm.waveInGetNumDevs()
        for index in range(count):
            caps = WAVEINCAPSW()
            if winmm.waveInGetDevCapsW(index, ctypes.byref(caps), ctypes.sizeof(WAVEINCAPSW)) == 0:
                devices.append((index, caps.szPname))
    except Exception:
        pass
    return devices


class MONITORINFO(ctypes.Structure):
    """Структура Win32 MONITORINFO с геометрией монитора."""

    _fields_ = [
        ("cbSize", wt.DWORD),
        ("rcMonitor", wt.RECT),
        ("rcWork", wt.RECT),
        ("dwFlags", wt.DWORD),
    ]


MONITORENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, ctypes.c_void_p, wt.HDC, ctypes.POINTER(wt.RECT), ctypes.c_size_t)
user32.EnumDisplayMonitors.argtypes = [wt.HDC, ctypes.c_void_p, MONITORENUMPROC, ctypes.c_size_t]
user32.EnumDisplayMonitors.restype = wt.BOOL
user32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.POINTER(MONITORINFO)]
user32.GetMonitorInfoW.restype = wt.BOOL


def get_monitor_work_areas() -> List[Tuple[int, int, int, int, bool]]:
    """Список рабочих областей мониторов: [(x, y, w, h, is_primary), ...].

    Returns:
        Список кортежей с координатами, размерами и признаком основного монитора.
    """
    monitors = []

    def callback(hmonitor, _hdc, _rect, _lparam):
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        if user32.GetMonitorInfoW(hmonitor, ctypes.byref(info)):
            work = info.rcWork
            monitors.append((
                work.left, work.top, work.right - work.left, work.bottom - work.top,
                bool(info.dwFlags & 1),
            ))
        return True

    try:
        callback_proc = MONITORENUMPROC(callback)
        user32.EnumDisplayMonitors(None, None, callback_proc, 0)
    except Exception:
        pass
    return monitors


def get_secondary_work_area() -> Optional[Tuple[int, int, int, int]]:
    """Рабочая область дополнительного монитора (если он есть), иначе None.

    Returns:
        Кортеж (x, y, w, h) дополнительного монитора или None.
    """
    monitors = get_monitor_work_areas()
    secondary = [item for item in monitors if not item[4]]
    if secondary:
        return secondary[0][:4]
    return None


def set_autostart(enabled: bool, command: str, name: str = "TypeMini") -> None:
    """Включает или отключает автозапуск приложения через ключ реестра Run.

    Args:
        enabled: True для включения автозапуска, False для отключения.
        command: Командная строка автозапуска.
        name: Имя значения в реестре.
    """
    reg_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, reg_path, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(key, name)
            except FileNotFoundError:
                pass


def is_autostart_enabled(name: str = "TypeMini") -> bool:
    """Проверяет, включён ли автозапуск приложения.

    Args:
        name: Имя значения в реестре.

    Returns:
        True, если автозапуск включён, иначе False.
    """
    reg_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, reg_path, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, name)
            return bool(value)
    except OSError:
        return False

user32.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
user32.CreateWindowExW.restype = wt.HWND
user32.RegisterHotKey.argtypes = [wt.HWND, ctypes.c_int, wt.UINT, wt.UINT]
user32.RegisterHotKey.restype = wt.BOOL
user32.UnregisterHotKey.argtypes = [wt.HWND, ctypes.c_int]
user32.UnregisterHotKey.restype = wt.BOOL
user32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.PostMessageW.restype = wt.BOOL
user32.DestroyWindow.argtypes = [wt.HWND]
user32.DestroyWindow.restype = wt.BOOL
user32.GetMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT]
user32.GetMessageW.restype = ctypes.c_int
user32.keybd_event.argtypes = [wt.BYTE, wt.BYTE, wt.DWORD, ctypes.c_size_t]
user32.keybd_event.restype = None


class MicRecorder:
    """Запись с микрофона в PCM 16 кГц, 16 бит, моно через winmm.waveIn."""

    def __init__(self, device_id: Optional[int] = None) -> None:
        self.device_id = WAVE_MAPPER if device_id is None else int(device_id)
        self._handle = None
        self._callback = None
        self._buffers = []
        self._headers = []
        self._chunks = []
        self._active = False
        self._lock = threading.Lock()

    def _on_data(self, hwi: Any, u_msg: int, _instance: Any, param1: int, _param2: int) -> int:
        if u_msg == WIM_DATA and self._active:
            header = ctypes.cast(param1, ctypes.POINTER(WAVEHDR)).contents
            if header.dwBytesRecorded:
                data = ctypes.string_at(header.lpData, header.dwBytesRecorded)
                with self._lock:
                    self._chunks.append(data)
            header.dwBytesRecorded = 0
            header.dwFlags &= ~WHDR_DONE
            winmm.waveInAddBuffer(hwi, ctypes.cast(param1, ctypes.POINTER(WAVEHDR)), ctypes.sizeof(WAVEHDR))
        return 0

    def start(self) -> None:
        """Запускает запись с микрофона."""
        if self._handle:
            raise RuntimeError("запись уже идёт")
        fmt = WAVEFORMATEX()
        fmt.wFormatTag = 1
        fmt.nChannels = 1
        fmt.nSamplesPerSec = 16000
        fmt.wBitsPerSample = 16
        fmt.nBlockAlign = 2
        fmt.nAvgBytesPerSec = 32000
        fmt.cbSize = 0
        self._handle = ctypes.c_void_p()
        self._callback = WAVEINPROC(self._on_data)
        self._chunks = []
        self._active = True
        result = winmm.waveInOpen(ctypes.byref(self._handle), self.device_id, ctypes.byref(fmt), self._callback, 0, CALLBACK_FUNCTION)
        if result != 0:
            self._handle = None
            self._active = False
            raise OSError(f"не удалось открыть микрофон (код {result})")
        self._buffers = []
        self._headers = []
        for _ in range(4):
            buffer = ctypes.create_string_buffer(16000)  # 0,5 с
            header = WAVEHDR()
            header.lpData = ctypes.cast(buffer, ctypes.c_void_p)
            header.dwBufferLength = 16000
            self._buffers.append(buffer)
            self._headers.append(header)
            if winmm.waveInPrepareHeader(self._handle, ctypes.byref(header), ctypes.sizeof(WAVEHDR)) != 0:
                self.stop()
                raise OSError("waveInPrepareHeader failed")
            if winmm.waveInAddBuffer(self._handle, ctypes.byref(header), ctypes.sizeof(WAVEHDR)) != 0:
                self.stop()
                raise OSError("waveInAddBuffer failed")
        if winmm.waveInStart(self._handle) != 0:
            self.stop()
            raise OSError("waveInStart failed")

    def stop(self) -> bytes:
        """Останавливает запись и возвращает записанные PCM-данные.

        Returns:
            Байты записанного PCM-потока (пустые, если запись не шла).
        """
        if not self._handle:
            return b""
        self._active = False
        handle = self._handle
        self._handle = None
        winmm.waveInStop(handle)
        winmm.waveInReset(handle)
        with self._lock:
            data = b"".join(self._chunks)
            self._chunks = []
        for header in self._headers:
            try:
                winmm.waveInUnprepareHeader(handle, ctypes.byref(header), ctypes.sizeof(WAVEHDR))
            except Exception:
                pass
        winmm.waveInClose(handle)
        self._buffers = []
        self._headers = []
        return data


class GlobalHotkey(threading.Thread):
    """Глобальная горячая клавиша через RegisterHotKey в отдельном потоке."""

    def __init__(
        self,
        callback: Callable[[], Any],
        modifiers: int = MOD_CONTROL | MOD_ALT | MOD_NOREPEAT,
        vk: int = 0x20,
    ) -> None:
        super().__init__(daemon=True)
        self.callback = callback
        self.modifiers = modifiers
        self.vk = vk
        self.ready = threading.Event()
        self.failed = threading.Event()
        self._stop_event = threading.Event()
        self.hwnd = None

    def run(self) -> None:
        """Потоковая функция: регистрирует горячую клавишу и обслуживает цикл сообщений."""
        self.hwnd = user32.CreateWindowExW(0, "STATIC", "type-mini-hotkey", 0, 0, 0, 0, 0, None, None, None, None)
        if not self.hwnd:
            self.failed.set()
            self.ready.set()
            return
        if not user32.RegisterHotKey(self.hwnd, 1, self.modifiers, self.vk):
            self.failed.set()
            self.ready.set()
            user32.DestroyWindow(self.hwnd)
            self.hwnd = None
            return
        self.ready.set()
        msg = wt.MSG()
        while not self._stop_event.is_set() and user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY:
                self.callback()
            elif msg.message == WM_QUIT_MSG:
                break
        user32.UnregisterHotKey(self.hwnd, 1)
        user32.DestroyWindow(self.hwnd)
        self.hwnd = None

    def simulate(self) -> None:
        """Имитирует срабатывание зарегистрированной горячей клавиши."""
        if self.hwnd:
            user32.PostMessageW(self.hwnd, WM_HOTKEY, 1, 0)

    def stop(self) -> None:
        """Останавливает поток и снимает регистрацию горячей клавиши."""
        self._stop_event.set()
        if self.hwnd:
            user32.PostMessageW(self.hwnd, WM_QUIT_MSG, 0, 0)


def send_ctrl_v() -> None:
    """Отправляет синтетическое нажатие Ctrl+V в активное окно."""
    user32.keybd_event(0x11, 0, 0, 0)
    user32.keybd_event(0x56, 0, 0, 0)
    user32.keybd_event(0x56, 0, 2, 0)
    user32.keybd_event(0x11, 0, 2, 0)


PLAIN_TEXT_CLIPBOARD_FORMATS = {1, 7, 13, 16}  # CF_TEXT, CF_OEMTEXT, CF_UNICODETEXT, CF_LOCALE
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
INPUT_KEYBOARD = 1
ULONG_PTR = ctypes.c_size_t


class KEYBDINPUT(ctypes.Structure):
    """Структура Win32 KEYBDINPUT для SendInput."""

    _fields_ = [
        ("wVk", wt.WORD),
        ("wScan", wt.WORD),
        ("dwFlags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class MOUSEINPUT(ctypes.Structure):
    """Структура Win32 MOUSEINPUT для SendInput."""

    _fields_ = [
        ("dx", wt.LONG),
        ("dy", wt.LONG),
        ("mouseData", wt.DWORD),
        ("dwFlags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    """Структура Win32 HARDWAREINPUT для SendInput."""

    _fields_ = [("uMsg", wt.DWORD), ("wParamL", wt.WORD), ("wParamH", wt.WORD)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    """Структура Win32 INPUT для SendInput."""

    _fields_ = [("type", wt.DWORD), ("u", _INPUTUNION)]


user32.SendInput.argtypes = [wt.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wt.UINT


def clipboard_kind() -> str:
    """Определяет тип содержимого системного буфера обмена.

    Returns:
        "empty" — буфер пуст, "text" — в буфере только простой текст,
        "other" — есть нетекстовые или составные форматы (картинки, файлы, HTML и т.п.).
    """
    opened = False
    formats = []
    try:
        for _ in range(5):
            try:
                if user32.OpenClipboard(None):
                    opened = True
                    break
            except Exception:
                break
            time.sleep(0.01)
        if not opened:
            return "other"
        try:
            current = 0
            while True:
                current = user32.EnumClipboardFormats(current)
                if not current:
                    break
                formats.append(current)
        except Exception:
            return "other"
    finally:
        if opened:
            try:
                user32.CloseClipboard()
            except Exception:
                pass
    if not formats:
        return "empty"
    if all(fmt in PLAIN_TEXT_CLIPBOARD_FORMATS for fmt in formats):
        return "text"
    return "other"


def send_unicode_text(text: str) -> bool:
    """Вводит текст в активное окно через SendInput с KEYEVENTF_UNICODE.

    Переводы строк передаются как символ возврата каретки.

    Args:
        text: Текст для ввода.

    Returns:
        True, если все события ввода приняты системой, иначе False.
    """
    if not text:
        return True
    try:
        normalized = text.replace("\r\n", "\n").replace("\r", "\n")
        scans = []
        for char in normalized:
            if char == "\n":
                scans.append(0x000D)
                continue
            raw = char.encode("utf-16-le")
            # Символы вне BMP занимают в UTF-16LE два 16-битных слова (суррогатную пару).
            # wScan имеет размер 16 бит, поэтому пара передаётся двумя отдельными событиями:
            # склеить её в одно событие SendInput невозможно, а смешение событий
            # разных источников между half-парами — редкий, но возможный сбой.
            for index in range(0, len(raw), 2):
                scans.append(int.from_bytes(raw[index:index + 2], "little"))
        events = []
        for scan in scans:
            down = INPUT(type=INPUT_KEYBOARD)
            down.u.ki = KEYBDINPUT(0, scan, KEYEVENTF_UNICODE, 0, 0)
            up = INPUT(type=INPUT_KEYBOARD)
            up.u.ki = KEYBDINPUT(0, scan, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0, 0)
            events.append(down)
            events.append(up)
        array = (INPUT * len(events))(*events)
        sent = int(user32.SendInput(len(events), array, ctypes.sizeof(INPUT)))
        if sent >= len(events):
            return True
        if sent < 0:
            return False
        remaining = events[sent:]
        if not remaining:
            return False
        rest = (INPUT * len(remaining))(*remaining)
        sent_rest = int(user32.SendInput(len(remaining), rest, ctypes.sizeof(INPUT)))
        return sent + sent_rest >= len(events)
    except Exception:
        return False


def modifiers_currently_down() -> bool:
    """True, если физически зажаты Ctrl, Alt, Shift или Win.

    Нужно перед синтетическим Ctrl+V: если пользователь ещё удерживает
    горячую клавишу (режим «Удерживать»), Ctrl+V придёт как Ctrl+Alt+V.

    Returns:
        True, если зажат хотя бы один из модификаторов, иначе False.
    """
    try:
        for vk in (0x11, 0x12, 0x10, 0x5B, 0x5C):
            if user32.GetAsyncKeyState(vk) & 0x8000:
                return True
    except Exception:
        return False
    return False


# --- Глобальная горячая клавиша с отслеживанием нажатия/отпускания (режим «удерживать») ---

WH_KEYBOARD_LL = 13
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
WM_QUIT = 0x0012


class KBDLLHOOKSTRUCT(ctypes.Structure):
    """Структура Win32 KBDLLHOOKSTRUCT с данными события клавиатуры."""

    _fields_ = [
        ("vkCode", wt.DWORD), ("scanCode", wt.DWORD), ("flags", wt.DWORD),
        ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t),
    ]


HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wt.WPARAM, wt.LPARAM)
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wt.HINSTANCE, wt.DWORD]
user32.SetWindowsHookExW.restype = ctypes.c_void_p
user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, wt.WPARAM, wt.LPARAM]
user32.CallNextHookEx.restype = ctypes.c_ssize_t
user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
user32.UnhookWindowsHookEx.restype = wt.BOOL
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.PostThreadMessageW.argtypes = [wt.DWORD, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.PostThreadMessageW.restype = wt.BOOL
kernel32.GetCurrentThreadId.argtypes = []
kernel32.GetCurrentThreadId.restype = wt.DWORD


class GlobalKeyHook(threading.Thread):
    """Низкоуровневый хук клавиатуры: callback('down') при нажатии и callback('up') при отпускании."""

    def __init__(self, callback: Callable[[str], Any], modifiers: int = 0, vk: int = 0x20) -> None:
        super().__init__(daemon=True)
        self.callback = callback
        self.modifiers = modifiers
        self.vk = vk
        self.ready = threading.Event()
        self.failed = threading.Event()
        self._stop_event = threading.Event()
        self._hook = None
        self._proc = None
        self._thread_id = None
        self._down = False

    def _mods_match(self) -> bool:
        checks = (
            (MOD_CONTROL, 0x11),
            (MOD_ALT, 0x12),
            (MOD_SHIFT, 0x10),
            (MOD_WIN, 0x5B),
        )
        for flag, vk_mod in checks:
            if self.modifiers & flag and not (user32.GetAsyncKeyState(vk_mod) & 0x8000):
                return False
        return True

    def _hook_cb(self, n_code: int, w_param: int, l_param: int) -> int:
        if n_code == 0:
            try:
                info = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                if info.vkCode == self.vk:
                    if w_param in (WM_KEYDOWN, WM_SYSKEYDOWN):
                        if not self._down and self._mods_match():
                            self._down = True
                            self.callback("down")
                            return 1
                    elif w_param in (WM_KEYUP, WM_SYSKEYUP):
                        if self._down:
                            self._down = False
                            self.callback("up")
                            return 1
            except Exception:
                pass
        return user32.CallNextHookEx(None, n_code, w_param, l_param)

    def run(self) -> None:
        """Потоковая функция: ставит низкоуровневый хук клавиатуры и обслуживает сообщения."""
        self._thread_id = kernel32.GetCurrentThreadId()
        self._proc = HOOKPROC(self._hook_cb)
        self._hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._proc, kernel32.GetModuleHandleW(None), 0)
        if not self._hook:
            self.failed.set()
            self.ready.set()
            return
        self.ready.set()
        if self._stop_event.is_set():
            user32.UnhookWindowsHookEx(self._hook)
            self._hook = None
            return
        message = wt.MSG()
        while not self._stop_event.is_set() and user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(message))
            user32.DispatchMessageW(ctypes.byref(message))
        user32.UnhookWindowsHookEx(self._hook)
        self._hook = None

    def stop(self) -> None:
        """Останавливает поток хука клавиатуры."""
        self._stop_event.set()
        if self._thread_id:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)


# --- Системный трей (Shell_NotifyIconW + скрытое окно в отдельном потоке) ---

NIM_ADD = 0
NIM_DELETE = 2
NIF_MESSAGE = 1
NIF_ICON = 2
NIF_TIP = 4
WM_TRAY_CALLBACK = WM_APP + 10
WM_COMMAND = 0x0111
WM_LBUTTONUP = 0x0202
WM_RBUTTONUP = 0x0205
MF_STRING = 0
TPM_RIGHTBUTTON = 2


class GUID(ctypes.Structure):
    """Структура Win32 GUID."""

    _fields_ = [("Data1", wt.DWORD), ("Data2", wt.WORD), ("Data3", wt.WORD), ("Data4", ctypes.c_ubyte * 8)]


class NOTIFYICONDATAW(ctypes.Structure):
    """Структура Win32 NOTIFYICONDATAW для иконки в системном трее."""

    _fields_ = [
        ("cbSize", wt.DWORD), ("hWnd", wt.HWND), ("uID", wt.UINT), ("uFlags", wt.UINT),
        ("uCallbackMessage", wt.UINT), ("hIcon", wt.HICON), ("szTip", wt.WCHAR * 128),
        ("dwState", wt.DWORD), ("dwStateMask", wt.DWORD), ("szInfo", wt.WCHAR * 256),
        ("uVersion", wt.UINT), ("szInfoTitle", wt.WCHAR * 64), ("dwInfoFlags", wt.DWORD),
        ("guidItem", GUID), ("hBalloonIcon", wt.HICON),
    ]


WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)


class WNDCLASSW(ctypes.Structure):
    """Структура Win32 WNDCLASSW с описанием класса окна."""

    _fields_ = [
        ("style", wt.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int), ("hInstance", wt.HINSTANCE), ("hIcon", ctypes.c_void_p),
        ("hCursor", ctypes.c_void_p), ("hbrBackground", ctypes.c_void_p), ("lpszMenuName", wt.LPCWSTR),
        ("lpszClassName", wt.LPCWSTR),
    ]


user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.DefWindowProcW.restype = ctypes.c_ssize_t
user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
user32.RegisterClassW.restype = wt.WORD
user32.UnregisterClassW.argtypes = [wt.LPCWSTR, wt.HINSTANCE]
user32.UnregisterClassW.restype = wt.BOOL
user32.DispatchMessageW.argtypes = [ctypes.POINTER(wt.MSG)]
user32.DispatchMessageW.restype = ctypes.c_ssize_t
user32.TranslateMessage.argtypes = [ctypes.POINTER(wt.MSG)]
user32.LoadIconW.argtypes = [wt.HINSTANCE, ctypes.c_void_p]
user32.LoadIconW.restype = wt.HICON
user32.CreatePopupMenu.restype = wt.HMENU
user32.AppendMenuW.argtypes = [wt.HMENU, wt.UINT, ctypes.c_size_t, wt.LPCWSTR]
user32.AppendMenuW.restype = wt.BOOL
user32.TrackPopupMenu.argtypes = [wt.HMENU, wt.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.HWND, ctypes.c_void_p]
user32.TrackPopupMenu.restype = wt.BOOL
user32.GetCursorPos.argtypes = [ctypes.POINTER(wt.POINT)]
user32.GetCursorPos.restype = wt.BOOL
user32.SetForegroundWindow.argtypes = [wt.HWND]
user32.SetForegroundWindow.restype = wt.BOOL
user32.DestroyMenu.argtypes = [wt.HMENU]
user32.DestroyMenu.restype = wt.BOOL
kernel32.GetModuleHandleW.argtypes = [wt.LPCWSTR]
kernel32.GetModuleHandleW.restype = wt.HINSTANCE
shell32.Shell_NotifyIconW.argtypes = [wt.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
shell32.Shell_NotifyIconW.restype = wt.BOOL


class TrayIcon(threading.Thread):
    """Иконка в системном трее; left-click — «show», меню — «show»/«exit»."""

    def __init__(self, callback: Callable[[str], Any], tip: str = "Type mini") -> None:
        super().__init__(daemon=True)
        self.callback = callback
        self.tip = tip
        self.ready = threading.Event()
        self.failed = threading.Event()
        self._stop_event = threading.Event()
        self.hwnd = None
        self._wndproc = None
        self._hicon = None

    def _wnd_proc(self, hwnd: Any, msg: int, wparam: int, lparam: int) -> int:
        if msg == WM_TRAY_CALLBACK:
            event = lparam & 0xFFFF
            if event in (WM_LBUTTONUP, 0x0203):
                self.callback("show")
            elif event == WM_RBUTTONUP:
                menu = user32.CreatePopupMenu()
                user32.AppendMenuW(menu, MF_STRING, 1, "Открыть")
                user32.AppendMenuW(menu, MF_STRING, 2, "Выход")
                point = wt.POINT()
                user32.GetCursorPos(ctypes.byref(point))
                user32.SetForegroundWindow(hwnd)
                user32.TrackPopupMenu(menu, TPM_RIGHTBUTTON, point.x, point.y, 0, hwnd, None)
                user32.PostMessageW(hwnd, 0, 0, 0)
                user32.DestroyMenu(menu)
            return 0
        if msg == WM_COMMAND:
            command = wparam & 0xFFFF
            if command == 1:
                self.callback("show")
            elif command == 2:
                self.callback("exit")
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def run(self) -> None:
        """Потоковая функция: создаёт скрытое окно и иконку в системном трее."""
        instance = kernel32.GetModuleHandleW(None)
        class_name = f"TypeMiniTray{os.getpid()}"
        self._wndproc = WNDPROC(self._wnd_proc)
        window_class = WNDCLASSW()
        window_class.style = 0
        window_class.lpfnWndProc = self._wndproc
        window_class.cbClsExtra = 0
        window_class.cbWndExtra = 0
        window_class.hInstance = instance
        window_class.lpszClassName = class_name
        if not user32.RegisterClassW(ctypes.byref(window_class)):
            self.failed.set()
            self.ready.set()
            return
        hwnd = user32.CreateWindowExW(0, class_name, "TypeMiniTray", 0, 0, 0, 0, 0, None, None, instance, None)
        if not hwnd:
            user32.UnregisterClassW(class_name, instance)
            self.failed.set()
            self.ready.set()
            return
        self.hwnd = hwnd
        self._hicon = user32.LoadIconW(None, 32512)
        data = NOTIFYICONDATAW()
        data.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        data.hWnd = hwnd
        data.uID = 1
        data.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        data.uCallbackMessage = WM_TRAY_CALLBACK
        data.hIcon = self._hicon
        data.szTip = self.tip[:127]
        if not shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(data)):
            self.failed.set()
            self.ready.set()
            user32.DestroyWindow(hwnd)
            user32.UnregisterClassW(class_name, instance)
            self.hwnd = None
            return
        self.ready.set()
        message = wt.MSG()
        while not self._stop_event.is_set() and user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == WM_QUIT_MSG:
                break
            user32.TranslateMessage(ctypes.byref(message))
            user32.DispatchMessageW(ctypes.byref(message))
        shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(data))
        user32.DestroyWindow(hwnd)
        user32.UnregisterClassW(class_name, instance)
        self.hwnd = None

    def stop(self) -> None:
        """Останавливает поток трея и удаляет иконку."""
        self._stop_event.set()
        if self.hwnd:
            user32.PostMessageW(self.hwnd, WM_QUIT_MSG, 0, 0)
