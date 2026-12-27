# Захват аудио (микрофон/системный звук), запись и запись встречи, вставка текста, звуковые сигналы.
import os
import tempfile
import wave
import tkinter as tk  # noqa: F401  (оставлено для совместимости)

from tkinter import messagebox
from typing import Any

try:
    import winsound
except ImportError:  # не Windows — звуковые сигналы просто отключаются
    winsound = None

from ...audio import wasapi_audio
from ...core import i18n
from ...platform_win import win_utils
from ...storage import history_store as history


class RecordingMixin:
    """Запись с микрофона/системного звука и вставка распознанного текста."""

    PASTE_RESTORE_DELAY_MS = 300

    def start_audio_capture(self) -> None:
        """Запускает захват звука с выбранных источников (микрофон и/или система)."""
        self._mic_recorder = None
        self._sys_recorder = None
        if self.audio_source in ("mic", "all"):
            self._mic_recorder = win_utils.MicRecorder(device_id=self.mic_device)
            self._mic_recorder.start()
        if self.audio_source in ("system", "all"):
            try:
                self._sys_recorder = wasapi_audio.WasapiLoopbackRecorder(device_id=self.output_device_id or None)
                self._sys_recorder.start()
            except Exception:
                if self._mic_recorder:
                    try:
                        self._mic_recorder.stop()
                    except Exception:
                        pass
                    self._mic_recorder = None
                raise

    def stop_audio_capture(self) -> bytes:
        """Останавливает захват звука и возвращает записанные PCM-данные.

        Returns:
            PCM-данные 16-бит моно с частотой 16000 Гц.
        """
        mic_pcm = b""
        system_pcm = b""
        if self._mic_recorder is not None:
            try:
                mic_pcm = self._mic_recorder.stop()
            except Exception:
                pass
            self._mic_recorder = None
        if self._sys_recorder is not None:
            try:
                system_pcm = self._sys_recorder.stop()
            except Exception:
                pass
            self._sys_recorder = None
        if self.audio_source == "all":
            return wasapi_audio.mix_pcm16([mic_pcm, system_pcm])
        if self.audio_source == "system":
            return system_pcm
        return mic_pcm

    def _refresh_recording_buttons(self) -> None:
        """Обновляет подписи кнопок диктовки и встречи по состоянию записи."""
        btn = getattr(self, "btn_dictate", None)
        if btn is not None:
            text = "Остановить диктовку" if self.recording else "Начать диктовку"
            btn._ru_text = text
            btn.config(text=i18n.tr(text))
        btn_meeting = getattr(self, "btn_meeting", None)
        if btn_meeting is not None:
            text = "Остановить встречу" if self.meeting_recording else "Встреча"
            btn_meeting._ru_text = text
            btn_meeting.config(text=i18n.tr(text))

    def toggle_meeting(self) -> None:
        """Запускает или останавливает запись встречи с последующей расшифровкой."""
        if self.recording:
            return
        if not self.meeting_recording:
            self._cancel_open_unload()
            try:
                self.start_audio_capture()
            except Exception as error:
                messagebox.showerror("Запись встречи", str(error))
                return
            self.meeting_recording = True
            self._refresh_recording_buttons()
            self.play_cue()
            self.status.config(text="● Идёт запись встречи… нажмите «Встреча» ещё раз для остановки")
            self.root.update_idletasks()
            self._warmup_if_needed()
        else:
            self.meeting_recording = False
            self._refresh_recording_buttons()
            pcm = self.stop_audio_capture()
            self.play_cue()
            if len(pcm) < 1600:
                self.status.config(text="Слишком короткая запись встречи")
                return
            duration = len(pcm) / 32000.0
            path = ""
            saved = False
            try:
                if self.save_audio_var.get():
                    path = history.save_audio_pcm(pcm, self.audio_dir, prefix="Meeting")
                    saved = True
                else:
                    path = self.save_pcm_to_wav(pcm)
                self.transcribe(
                    path,
                    paste=False,
                    source="meeting",
                    audio_path=path if saved else "",
                    duration_sec=duration,
                    cleanup_path="" if saved else path,
                )
            except Exception as error:
                if path and not saved:
                    try:
                        os.remove(path)
                    except OSError:
                        pass
                self.status.config(text="Ошибка")
                messagebox.showerror("Ошибка", str(error))

    def _clipboard_get_text(self) -> str:
        """Возвращает текущий текст системного буфера обмена."""
        try:
            return str(self.root.clipboard_get())
        except Exception:
            return ""

    def _set_clipboard_text(self, text: str) -> None:
        """Записывает текст в системный буфер обмена через Tk.

        Args:
            text: Текст для записи; пустая строка очищает буфер.
        """
        self.root.clipboard_clear()
        if text:
            self.root.clipboard_append(text)
        self.root.update_idletasks()

    def _use_clipboard_paste(self, text: str) -> None:
        """Вставляет текст через буфер обмена и синтетический Ctrl+V.

        Args:
            text: Текст для вставки.
        """
        self._set_clipboard_text(text)
        win_utils.send_ctrl_v()

    def _ensure_paste_state(self) -> None:
        """Инициализирует поля очереди вставки, если миксин использован без init_app_state."""
        for name in (
            "_paste_restore_text",
            "_paste_restore_after_id",
            "_paste_session_mode",
            "_paste_last_text",
        ):
            if not hasattr(self, name):
                setattr(self, name, None)

    def paste_text(self, text: str) -> None:
        """Вставляет текст в активное окно, если включена автовставка.

        Args:
            text: Текст для вставки.
        """
        if not self.auto_paste_var.get():
            return
        self._ensure_paste_state()
        self._paste_pending.append(text)
        self._flush_paste_queue()

    def _retry_paste_queue(self) -> None:
        self._ensure_paste_state()
        self._paste_retry_id = None
        self._flush_paste_queue()

    def _cancel_clipboard_restore(self) -> None:
        """Отменяет отложенное восстановление буфера обмена, если оно запланировано."""
        self._ensure_paste_state()
        if self._paste_restore_after_id is not None:
            try:
                self.root.after_cancel(self._paste_restore_after_id)
            except Exception:
                pass
            self._paste_restore_after_id = None

    def _schedule_clipboard_restore(self) -> None:
        """Планирует восстановление сохранённого текста буфера после вставки."""
        self._ensure_paste_state()
        if self._paste_restore_text is None or self._paste_restore_after_id is not None:
            return
        self._paste_restore_after_id = self.root.after(
            self.PASTE_RESTORE_DELAY_MS, self._restore_clipboard_after_paste,
        )

    def _restore_clipboard_after_paste(self, _event: Any = None) -> None:
        """Восстанавливает прежний текст буфера, если его не изменил кто-то другой.

        Args:
            _event: Необязательное событие Tk (не используется).
        """
        self._cancel_clipboard_restore()
        saved = self._paste_restore_text
        if saved is None:
            self._paste_session_mode = None
            return
        if self._paste_pending:
            # В очереди ещё есть текст: восстановление запланирует _flush_paste_queue,
            # когда очередь опустеет.
            return
        self._paste_restore_text = None
        self._paste_session_mode = None
        current = self._clipboard_get_text()
        pasted = self._paste_last_text
        self._paste_last_text = None
        if pasted is not None and current != pasted:
            # Пользователь успел скопировать своё — не затираем буфер.
            return
        self._set_clipboard_text(saved)

    def _flush_paste_queue(self) -> None:
        """Выполняет следующую отложенную вставку из очереди."""
        self._ensure_paste_state()
        if not self._paste_pending or self._paste_retry_id is not None:
            return
        if win_utils.modifiers_currently_down():
            # Режим «Удерживать»: пока физически зажаты модификаторы, Ctrl+V придёт как Ctrl+Alt+V.
            self._paste_retry_id = self.root.after(60, self._retry_paste_queue)
            return
        self._cancel_clipboard_restore()
        text = self._paste_pending.pop(0)
        try:
            if self._paste_restore_text is not None:
                self._paste_session_mode = "restore"
                self._use_clipboard_paste(text)
                self._paste_last_text = text
            elif self._paste_session_mode == "sendinput":
                if win_utils.send_unicode_text(text):
                    self._paste_last_text = None
                else:
                    self._paste_session_mode = "overwrite"
                    self._use_clipboard_paste(text)
                    self._paste_last_text = text
            elif self._paste_session_mode == "overwrite":
                self._use_clipboard_paste(text)
                self._paste_last_text = text
            else:
                kind = win_utils.clipboard_kind()
                if kind == "other":
                    if win_utils.send_unicode_text(text):
                        self._paste_session_mode = "sendinput"
                        self._paste_last_text = None
                    else:
                        self._paste_session_mode = "overwrite"
                        self._use_clipboard_paste(text)
                        self._paste_last_text = text
                else:
                    self._paste_restore_text = self._clipboard_get_text() if kind == "text" else ""
                    self._paste_session_mode = "restore"
                    self._use_clipboard_paste(text)
                    self._paste_last_text = text
        except Exception:
            # Возвращаем текст в начало очереди и пробуем вставку ещё раз позже.
            self._paste_pending.insert(0, text)
            self._paste_retry_id = self.root.after(200, self._retry_paste_queue)
            return
        if self._paste_pending:
            self._paste_retry_id = self.root.after(120, self._retry_paste_queue)
        elif self._paste_restore_text is not None:
            self._schedule_clipboard_restore()
        else:
            # Сессия без восстановления (sendinput/overwrite): буфер наш,
            # сбрасываем состояние, чтобы отложенный restore не затёр пользовательский.
            self._paste_session_mode = None
            self._paste_last_text = None

    def save_pcm_to_wav(self, pcm: bytes) -> str:
        """Сохраняет PCM-данные во временный WAV-файл.

        Args:
            pcm: PCM-данные 16-бит моно с частотой 16000 Гц.

        Returns:
            Путь к созданному WAV-файлу.
        """
        fd, path = tempfile.mkstemp(prefix="type-mini-", suffix=".wav")
        os.close(fd)
        with wave.open(path, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(16000)
            wav.writeframes(pcm)
        return path

    def play_cue(self) -> None:
        """Проигрывает звуковой сигнал начала и окончания записи."""
        if self.sound_var.get() and winsound is not None:
            try:
                winsound.MessageBeep(winsound.MB_ICONASTERISK)
            except Exception:
                pass

    def toggle_recording(self) -> None:
        """Запускает или останавливает обычную запись с последующей расшифровкой."""
        if self.meeting_recording:
            return
        if not self.recording:
            self._cancel_open_unload()
            try:
                self.start_audio_capture()
            except Exception as error:
                messagebox.showerror("Запись", str(error))
                return
            self.recording = True
            self._refresh_recording_buttons()
            self.play_cue()
            self.status.config(text="● Идёт запись… нажмите горячую клавишу для остановки")
            self.root.update_idletasks()
            self._warmup_if_needed()
        else:
            self.recording = False
            self._refresh_recording_buttons()
            pcm = self.stop_audio_capture()
            self.play_cue()
            if len(pcm) < 1600:
                self.status.config(text="Слишком короткая запись")
                return
            duration = len(pcm) / 32000.0
            path = ""
            saved = False
            try:
                if self.save_audio_var.get():
                    path = history.save_audio_pcm(pcm, self.audio_dir)
                    saved = True
                else:
                    path = self.save_pcm_to_wav(pcm)
                self.transcribe(
                    path,
                    paste=True,
                    source=self.audio_source,
                    audio_path=path if saved else "",
                    duration_sec=duration,
                    cleanup_path="" if saved else path,
                )
            except Exception as error:
                if path and not saved:
                    try:
                        os.remove(path)
                    except OSError:
                        pass
                self.status.config(text="Ошибка")
                messagebox.showerror("Ошибка", str(error))
