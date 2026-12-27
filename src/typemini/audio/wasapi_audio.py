# Захват системного звука (WASAPI loopback) и перечисление устройств вывода Windows
# без внешних Python-зависимостей, кроме numpy (уже установлен).
import ctypes
import ctypes.wintypes as wt
import threading
import time
import uuid
from typing import Any, Dict, List, Optional

import numpy as np

ole32 = ctypes.windll.ole32
user32 = ctypes.windll.user32

HRESULT = ctypes.c_long
S_OK = 0
CLSCTX_ALL = 23
COINIT_MULTITHREADED = 0
AUDCLNT_SHAREMODE_SHARED = 0
AUDCLNT_STREAMFLAGS_LOOPBACK = 0x00020000
AUDCLNT_BUFFERFLAGS_SILENT = 0x00000002
eRender = 0
eConsole = 0
DEVICE_STATE_ACTIVE = 1


class GUID(ctypes.Structure):
    """Структура Win32 GUID."""

    _fields_ = [
        ("Data1", wt.DWORD),
        ("Data2", wt.WORD),
        ("Data3", wt.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    @classmethod
    def from_str(cls, value: str) -> "GUID":
        """Создаёт GUID из строкового представления.

        Args:
            value: Строка UUID, например "BCDE0395-E52F-467C-8E3D-C4579291692E".

        Returns:
            Экземпляр GUID с заполненными полями.
        """
        data = uuid.UUID(value).bytes_le
        guid = cls()
        ctypes.memmove(ctypes.byref(guid), data, 16)
        return guid


class PROPERTYKEY(ctypes.Structure):
    """Структура Win32 PROPERTYKEY (GUID формата и идентификатор свойства)."""

    _fields_ = [("fmtid", GUID), ("pid", wt.DWORD)]


CLSID_MMDeviceEnumerator = GUID.from_str("BCDE0395-E52F-467C-8E3D-C4579291692E")
IID_IMMDeviceEnumerator = GUID.from_str("A95664D2-9614-4F35-A746-DE8DB63617E6")
IID_IAudioClient = GUID.from_str("1CB9AD4C-DBFA-4c32-B178-C2F568A703B2")
IID_IAudioCaptureClient = GUID.from_str("C8ADBD64-E71E-48a0-A4DE-185C395CD317")
PKEY_Device_FriendlyName = PROPERTYKEY(
    GUID.from_str("A45C254E-DF1C-4EFD-8020-67D146A850E0"), 14
)

ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wt.DWORD]
ole32.CoInitializeEx.restype = HRESULT
ole32.CoUninitialize.argtypes = []
ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
ole32.CoTaskMemFree.restype = None
ole32.PropVariantClear.argtypes = [ctypes.c_void_p]
ole32.PropVariantClear.restype = HRESULT
ole32.CoCreateInstance.argtypes = [
    ctypes.POINTER(GUID), ctypes.c_void_p, wt.DWORD,
    ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p),
]
ole32.CoCreateInstance.restype = HRESULT


def _call(ptr: Any, index: int, restype: Any, argtypes: Any, *args: Any) -> Any:
    """Вызов метода COM по индексу в vtable."""
    vt = ctypes.cast(ptr, ctypes.POINTER(ctypes.c_void_p)).contents
    table = ctypes.cast(vt, ctypes.POINTER(ctypes.c_void_p))
    fn = ctypes.CFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(table[index])
    return fn(ptr, *args)


def _release(ptr: Any) -> None:
    if ptr:
        try:
            _call(ptr, 2, wt.ULONG, [])
        except Exception:
            pass


def _co_init() -> bool:
    hr = ole32.CoInitializeEx(None, COINIT_MULTITHREADED)
    return hr in (0, 1)


def _enumerator() -> Any:
    enumerator = ctypes.c_void_p()
    hr = ole32.CoCreateInstance(
        ctypes.byref(CLSID_MMDeviceEnumerator), None, CLSCTX_ALL,
        ctypes.byref(IID_IMMDeviceEnumerator), ctypes.byref(enumerator),
    )
    if hr != 0:
        raise OSError(f"CoCreateInstance(MMDeviceEnumerator) failed: 0x{hr & 0xffffffff:08x}")
    return enumerator


def _device_name(device: Any) -> str:
    store = ctypes.c_void_p()
    try:
        hr = _call(device, 4, HRESULT, [wt.DWORD, ctypes.POINTER(ctypes.c_void_p)], 0, ctypes.byref(store))
        if hr != 0 or not store:
            return ""
        pv = (ctypes.c_ubyte * 32)()
        hr = _call(store, 5, HRESULT, [ctypes.POINTER(PROPERTYKEY), ctypes.c_void_p],
                   ctypes.byref(PKEY_Device_FriendlyName), ctypes.cast(pv, ctypes.c_void_p))
        if hr != 0:
            return ""
        vt = ctypes.c_ushort.from_buffer(pv, 0).value
        name = ""
        if vt == 31:  # VT_LPWSTR
            ptr_value = ctypes.c_void_p.from_buffer(pv, 8).value
            if ptr_value:
                name = ctypes.wstring_at(ptr_value)
        try:
            ole32.PropVariantClear(ctypes.cast(pv, ctypes.c_void_p))
        except Exception:
            pass
        return name
    finally:
        _release(store)


def _device_id(device: Any) -> str:
    p_id = ctypes.c_void_p()
    hr = _call(device, 5, HRESULT, [ctypes.POINTER(ctypes.c_void_p)], ctypes.byref(p_id))
    if hr != 0 or not p_id.value:
        return ""
    try:
        return ctypes.wstring_at(p_id.value)
    finally:
        ole32.CoTaskMemFree(p_id)


def list_output_devices() -> List[Dict[str, str]]:
    """Список активных устройств вывода: [{'name': str, 'id': str}, ...].

    Returns:
        Список словарей с именем и идентификатором устройства вывода.
    """
    devices = []
    initialized = _co_init()
    enumerator = None
    collection = None
    try:
        enumerator = _enumerator()
        collection = ctypes.c_void_p()
        hr = _call(enumerator, 3, HRESULT, [wt.DWORD, wt.DWORD, ctypes.POINTER(ctypes.c_void_p)],
                   eRender, DEVICE_STATE_ACTIVE, ctypes.byref(collection))
        if hr != 0:
            return devices
        count = ctypes.c_uint()
        hr = _call(collection, 3, HRESULT, [ctypes.POINTER(ctypes.c_uint)], ctypes.byref(count))
        if hr != 0:
            return devices
        for index in range(count.value):
            device = ctypes.c_void_p()
            hr = _call(collection, 4, HRESULT, [wt.UINT, ctypes.POINTER(ctypes.c_void_p)],
                       index, ctypes.byref(device))
            if hr != 0 or not device:
                continue
            try:
                name = _device_name(device) or f"Аудиовыход {index + 1}"
                device_id = _device_id(device)
                devices.append({"name": name, "id": device_id})
            finally:
                _release(device)
    except Exception:
        pass
    finally:
        _release(collection)
        _release(enumerator)
        if initialized:
            ole32.CoUninitialize()
    return devices


class _StreamResampler:
    """Потоковый ресемплинг моно float32 -> PCM16 16 кГц."""

    def __init__(self, input_rate: int) -> None:
        self.step = float(input_rate) / 16000.0
        self.pos = 0.0
        self.pending = np.empty(0, dtype=np.float32)
        self.chunks = []

    def feed(self, mono: Any) -> None:
        """Добавляет порцию моно float32 и накапливает ресемплированный PCM16.

        Args:
            mono: Массив numpy с моно-сигналом float32.
        """
        if mono.size == 0:
            return
        data = np.concatenate((self.pending, mono.astype(np.float32))) if self.pending.size else mono.astype(np.float32)
        count = 0
        if data.size > 1 and self.pos < data.size - 1:
            count = int((data.size - 1 - self.pos) / self.step) + 1
        if count > 0:
            indices = self.pos + np.arange(count, dtype=np.float64) * self.step
            values = np.interp(indices, np.arange(data.size), data)
            self.pos += count * self.step
            drop = int(self.pos)
            if drop >= data.size:
                drop = data.size - 1
            self.pending = data[drop:].copy() if drop < data.size else np.empty(0, dtype=np.float32)
            self.pos -= drop
            pcm = np.clip(values * 32767.0, -32768, 32767).astype("<i2").tobytes()
            self.chunks.append(pcm)
        else:
            self.pending = data

    def result(self) -> bytes:
        """Возвращает накопленный PCM16-поток.

        Returns:
            Байты PCM16 моно 16 кГц.
        """
        return b"".join(self.chunks)


class WasapiLoopbackRecorder:
    """Запись системного звука с выбранного устройства вывода (loopback)."""

    def __init__(self, device_id: Optional[str] = None) -> None:
        self.device_id = device_id
        self._thread = None
        self._stop_event = threading.Event()
        self._ready = threading.Event()
        self._error = None
        self._started = False
        self._chunks = []

    def start(self) -> None:
        """Запускает захват системного звука в фоновом потоке."""
        if self._thread and self._thread.is_alive():
            raise RuntimeError("запись системного звука уже идёт")
        self._stop_event.clear()
        self._ready.clear()
        self._error = None
        self._started = False
        self._chunks = []
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        if not self._ready.wait(6):
            self._stop_event.set()
            raise OSError("таймаут запуска захвата системного звука")
        if self._error:
            raise OSError(self._error)
        if not self._started:
            raise OSError("не удалось запустить захват системного звука")

    def stop(self) -> bytes:
        """Останавливает захват и возвращает записанные PCM16-данные.

        Returns:
            Байты записанного PCM16 моно 16 кГц.
        """
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=5)
        return b"".join(self._chunks)

    def _run(self) -> None:
        initialized = _co_init()
        enumerator = None
        device = None
        client = None
        capture = None
        fmt_ptr = None
        try:
            enumerator = _enumerator()
            if self.device_id:
                hr = _call(enumerator, 5, HRESULT, [wt.LPCWSTR, ctypes.POINTER(ctypes.c_void_p)],
                           self.device_id, ctypes.byref(device))
            else:
                device = ctypes.c_void_p()
                hr = _call(enumerator, 4, HRESULT, [wt.DWORD, wt.DWORD, ctypes.POINTER(ctypes.c_void_p)],
                           eRender, eConsole, ctypes.byref(device))
            if hr != 0 or not device:
                self._error = f"не удалось получить устройство вывода (0x{hr & 0xffffffff:08x})"
                return

            client = ctypes.c_void_p()
            hr = _call(device, 3, HRESULT, [ctypes.POINTER(GUID), wt.DWORD, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)],
                       ctypes.byref(IID_IAudioClient), CLSCTX_ALL, None, ctypes.byref(client))
            if hr != 0 or not client:
                self._error = f"не удалось создать IAudioClient (0x{hr & 0xffffffff:08x})"
                return

            fmt_ptr = ctypes.c_void_p()
            hr = _call(client, 8, HRESULT, [ctypes.POINTER(ctypes.c_void_p)], ctypes.byref(fmt_ptr))
            if hr != 0 or not fmt_ptr:
                self._error = "не удалось получить формат микшера"
                return

            # WAVEFORMATEX: wFormatTag(2), nChannels(2), nSamplesPerSec(4), nAvgBytesPerSec(4),
            # nBlockAlign(2), wBitsPerSample(2), cbSize(2)
            fmt = ctypes.string_at(fmt_ptr, 18)
            format_tag = int.from_bytes(fmt[0:2], "little")
            channels = int.from_bytes(fmt[2:4], "little")
            sample_rate = int.from_bytes(fmt[4:8], "little")
            block_align = int.from_bytes(fmt[12:14], "little")
            bits = int.from_bytes(fmt[14:16], "little")
            if format_tag == 0xFFFE:
                # WAVE_FORMAT_EXTENSIBLE: SubFormat GUID начинается со смещения 24.
                extended = ctypes.string_at(fmt_ptr, 40)
                sub_format = int.from_bytes(extended[24:28], "little")
                if sub_format in (1, 3):
                    format_tag = sub_format
            if channels <= 0 or sample_rate <= 0 or block_align <= 0:
                self._error = "некорректный формат микшера"
                return
            if format_tag == 3:
                is_float = True
                if bits != 32:
                    self._error = f"неподдерживаемый формат микшера (float, {bits} бит)"
                    return
            elif format_tag == 1:
                is_float = False
                if bits not in (16, 24, 32):
                    self._error = f"неподдерживаемый формат микшера (PCM, {bits} бит)"
                    return
            else:
                self._error = f"неподдерживаемый формат микшера (wFormatTag=0x{format_tag:04x})"
                return
            hr = _call(client, 3, HRESULT,
                       [wt.DWORD, wt.DWORD, ctypes.c_longlong, ctypes.c_longlong, ctypes.c_void_p, ctypes.c_void_p],
                       AUDCLNT_SHAREMODE_SHARED, AUDCLNT_STREAMFLAGS_LOOPBACK,
                       10000000, 0, fmt_ptr, None)
            if hr != 0:
                self._error = f"IAudioClient::Initialize(loopback) failed: 0x{hr & 0xffffffff:08x}"
                return

            capture = ctypes.c_void_p()
            hr = _call(client, 14, HRESULT, [ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)],
                       ctypes.byref(IID_IAudioCaptureClient), ctypes.byref(capture))
            if hr != 0 or not capture:
                self._error = f"GetService(IAudioCaptureClient) failed: 0x{hr & 0xffffffff:08x}"
                return

            hr = _call(client, 10, HRESULT, [])
            if hr != 0:
                self._error = f"IAudioClient::Start failed: 0x{hr & 0xffffffff:08x}"
                return

            resampler = _StreamResampler(sample_rate)
            self._started = True
            self._ready.set()

            while not self._stop_event.is_set():
                packet = ctypes.c_uint()
                hr = _call(capture, 5, HRESULT, [ctypes.POINTER(ctypes.c_uint)], ctypes.byref(packet))
                if hr != 0:
                    time.sleep(0.01)
                    continue
                if packet.value == 0:
                    time.sleep(0.01)
                    continue
                while packet.value > 0 and not self._stop_event.is_set():
                    data_ptr = ctypes.c_void_p()
                    frames = ctypes.c_uint()
                    flags = ctypes.c_uint()
                    dev_pos = ctypes.c_ulonglong()
                    qpc_pos = ctypes.c_ulonglong()
                    hr = _call(
                        capture, 3, HRESULT,
                        [ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_uint),
                         ctypes.POINTER(ctypes.c_uint), ctypes.POINTER(ctypes.c_ulonglong),
                         ctypes.POINTER(ctypes.c_ulonglong)],
                        ctypes.byref(data_ptr), ctypes.byref(frames), ctypes.byref(flags),
                        ctypes.byref(dev_pos), ctypes.byref(qpc_pos),
                    )
                    if hr != 0:
                        break
                    count = frames.value
                    if count > 0:
                        if flags.value & AUDCLNT_BUFFERFLAGS_SILENT or not data_ptr.value:
                            raw = b"\x00" * (count * block_align)
                        else:
                            raw = ctypes.string_at(data_ptr.value, count * block_align)
                        if is_float:
                            array = np.frombuffer(raw, dtype="<f4").astype(np.float32)
                        elif bits == 16:
                            array = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
                        elif bits == 32:
                            array = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648.0
                        else:
                            packed = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
                            values = packed[:, 0] | (packed[:, 1] << 8) | (packed[:, 2] << 16)
                            values = np.where(values >= 0x800000, values - 0x1000000, values)
                            array = values.astype(np.float32) / 8388608.0
                        if channels > 1 and array.size >= channels:
                            array = array[: (array.size // channels) * channels].reshape(-1, channels).mean(axis=1)
                        resampler.feed(array)
                        _call(capture, 4, HRESULT, [ctypes.c_uint], count)
                    next_packet = ctypes.c_uint()
                    hr = _call(capture, 5, HRESULT, [ctypes.POINTER(ctypes.c_uint)], ctypes.byref(next_packet))
                    if hr != 0:
                        break
                    packet.value = next_packet.value
            self._chunks = resampler.chunks
        except Exception as error:
            self._error = self._error or str(error)
        finally:
            try:
                if client:
                    _call(client, 11, HRESULT, [])
            except Exception:
                pass
            _release(capture)
            _release(client)
            _release(device)
            _release(enumerator)
            if fmt_ptr:
                ole32.CoTaskMemFree(fmt_ptr)
            if initialized:
                ole32.CoUninitialize()
            if not self._ready.is_set():
                self._ready.set()


def mix_pcm16(streams: List[bytes]) -> bytes:
    """Смешивает несколько потоков PCM16 моно 16 кГц в один.

    Args:
        streams: Список байтовых PCM16-потоков.

    Returns:
        Смешанный PCM16-поток.
    """
    packed = [np.frombuffer(pcm, dtype="<i2").astype(np.int32) for pcm in streams if pcm]
    if not packed:
        return b""
    if len(packed) == 1:
        return packed[0].astype("<i2").tobytes()
    max_len = max(item.size for item in packed)
    total = np.zeros(max_len, dtype=np.int32)
    for item in packed:
        total[: item.size] += item
    return np.clip(total, -32768, 32767).astype("<i2").tobytes()
