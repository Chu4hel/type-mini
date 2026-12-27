import json
import os
import threading

import pytest

from typemini import history_store
from typemini import mini_ui
from typemini import win_utils
from mini_ui_helpers import FakeProc, settings


def test_audio_capture_paths(app_factory, monkeypatch):
    app, root, messages = app_factory(settings())

    class FakeMic:
        def __init__(self, device_id=None):
            self.device_id = device_id
            self.started = False
            self.stopped = False

        def start(self):
            self.started = True

        def stop(self):
            self.stopped = True
            return b"\x01\x00" * 800

    class FakeSys:
        def __init__(self, device_id=None):
            self.device_id = device_id
            self.started = False

        def start(self):
            self.started = True

        def stop(self):
            return b"\x02\x00" * 800

    monkeypatch.setattr(win_utils, "MicRecorder", FakeMic)
    monkeypatch.setattr(mini_ui.wasapi_audio, "WasapiLoopbackRecorder", FakeSys)

    app.audio_source = "mic"
    app.start_audio_capture()
    assert app._mic_recorder.started and app._sys_recorder is None
    assert app.stop_audio_capture() == b"\x01\x00" * 800
    assert app._mic_recorder is None

    app.audio_source = "system"
    app.start_audio_capture()
    assert app._sys_recorder.started and app._mic_recorder is None
    assert app.stop_audio_capture() == b"\x02\x00" * 800

    app.audio_source = "all"
    app.start_audio_capture()
    assert app._mic_recorder is not None and app._sys_recorder is not None
    mixed = app.stop_audio_capture()
    assert len(mixed) == 1600

    class BrokenSys:
        def __init__(self, device_id=None):
            pass

        def start(self):
            raise OSError("no loopback")

    monkeypatch.setattr(mini_ui.wasapi_audio, "WasapiLoopbackRecorder", BrokenSys)
    app.audio_source = "all"
    with pytest.raises(OSError, match="no loopback"):
        app.start_audio_capture()
    assert app._mic_recorder is None

    class FailingRecorder:
        def stop(self):
            raise RuntimeError("stop failed")

    app.audio_source = "mic"
    app._mic_recorder = FailingRecorder()
    assert app.stop_audio_capture() == b""


def test_toggle_recording_flow(app_factory, monkeypatch, root_update):
    app, root, messages = app_factory(settings(asr_provider="open", save_audio=False))
    app.start_audio_capture = lambda: None
    app.stop_audio_capture = lambda: b"\x01\x00" * 1600
    transcribed = []
    monkeypatch.setattr(app, "transcribe", lambda path, **kwargs: transcribed.append((path, kwargs)))
    app.toggle_recording()
    assert app.recording is True
    assert "Идёт запись" in app.status.cget("text")
    app.toggle_recording()
    assert app.recording is False
    assert transcribed and transcribed[0][1]["paste"] is True

    app.stop_audio_capture = lambda: b"\x00" * 100
    app.toggle_recording()
    app.toggle_recording()
    assert app.status.cget("text") == "Слишком короткая запись"

    def bad():
        raise OSError("mic busy")

    app.start_audio_capture = bad
    app.toggle_recording()
    assert app.recording is False
    assert any("mic busy" in message[2] for message in messages)

    app.asr_provider = "type"
    app.start_audio_capture = lambda: None
    app.stop_audio_capture = lambda: b""

    def broken_engine(config, progress=None):
        raise RuntimeError("engine down")

    monkeypatch.setattr(app, "_engine_start_blocking", broken_engine)
    app.toggle_recording()
    assert app.recording is True
    root_update(root, lambda: any("engine down" in message[2] for message in messages))
    assert app.recording is False


def test_toggle_meeting_flow(app_factory, monkeypatch, tmp_path, root_update):
    app, root, messages = app_factory(settings(asr_provider="open", save_audio=True, audio_dir=str(tmp_path / "audio")))
    app.start_audio_capture = lambda: None
    app.stop_audio_capture = lambda: b"\x02\x00" * 1600
    transcribed = []
    monkeypatch.setattr(app, "transcribe", lambda path, **kwargs: transcribed.append((path, kwargs)))
    app.toggle_meeting()
    assert app.meeting_recording is True
    assert "Идёт запись встречи" in app.status.cget("text")
    app.toggle_meeting()
    assert app.meeting_recording is False
    assert transcribed and transcribed[-1][1]["paste"] is False
    assert transcribed[-1][1]["source"] == "meeting"
    assert transcribed[-1][1]["audio_path"].endswith(".wav")
    assert os.path.isfile(transcribed[-1][1]["audio_path"])

    app.stop_audio_capture = lambda: b""
    app.toggle_meeting()
    app.toggle_meeting()
    assert app.status.cget("text") == "Слишком короткая запись встречи"

    def bad():
        raise OSError("capture busy")

    app.start_audio_capture = bad
    app.toggle_meeting()
    assert app.meeting_recording is False
    assert any("capture busy" in message[2] for message in messages)

    app.asr_provider = "type"
    app.start_audio_capture = lambda: None
    app.stop_audio_capture = lambda: b""

    def broken_engine(config, progress=None):
        raise RuntimeError("engine down")

    monkeypatch.setattr(app, "_engine_start_blocking", broken_engine)
    app.toggle_meeting()
    assert app.meeting_recording is True
    root_update(root, lambda: any("engine down" in message[2] for message in messages))
    assert app.meeting_recording is False

    app.recording = True
    app.toggle_meeting()
    assert app.meeting_recording is False
    app.recording = False


def test_second_recording_starts_immediately_while_first_transcription_runs(app_factory, monkeypatch, root_update):
    app, root, messages = app_factory(settings(asr_provider="type", save_audio=False))
    gate = threading.Event()
    engine_started = []

    class SlowProc(FakeProc):
        def __init__(self):
            super().__init__(pid=900)
            self.stdout = self
            self.stderr = None

        def readline(self):
            commands = [json.loads(line) for line in self.stdin.getvalue().splitlines() if line.strip()]
            command = commands[-1] if commands else {}
            return json.dumps({
                "type": "result", "id": command.get("id"), "ok": True,
                "text": "текст " + os.path.basename(str(command.get("wav", ""))), "asrText": "",
            }) + "\n"

    def slow_start(config, progress=None):
        engine_started.append(True)
        gate.wait(5)
        app.proc = SlowProc()
        app.llm_active = False
        app.llm_error = None
        return app._engine_info()

    monkeypatch.setattr(app, "_engine_start_blocking", slow_start)

    capture_events = []
    app.start_audio_capture = lambda: capture_events.append("start")
    app.stop_audio_capture = lambda: capture_events.append("stop") or (b"\x01\x00" * 1600)

    # Пользователь: старт записи 1 -> стоп до пробуждения модели -> сразу старт записи 2.
    app.events.put("hotkey")
    app.events.put("hotkey")
    app.events.put("hotkey")
    root_update(root, lambda: app.recording and capture_events == ["start", "stop", "start"])
    # Запись 2 уже реально идёт, хотя движок ещё не проснулся и первый текст ещё не готов.
    assert app.recording is True
    assert len(engine_started) == 1
    assert app.text.get("1.0", "end").strip() == ""

    gate.set()
    root_update(root, lambda: len(history_store.load_history()) == 1)
    # Первый текст применён и вставлен, пока запись 2 ещё продолжается.
    assert app.recording is True
    first_text = app.text.get("1.0", "end").strip()
    assert first_text.startswith("текст ")
    assert app._pending_transcripts == 0

    # Останавливаем запись 2 и получаем второй текст.
    app.events.put("hotkey")
    root_update(root, lambda: not app.recording)
    root_update(root, lambda: len(history_store.load_history()) == 2)
    entries = history_store.load_history()
    assert entries[1]["text"] == first_text
    assert entries[0]["text"].startswith("текст ")
    assert entries[0]["text"] != entries[1]["text"]
    root_update(root, lambda: "Движок готов (PID 900)" in app.status.cget("text"))
    app.proc = None
