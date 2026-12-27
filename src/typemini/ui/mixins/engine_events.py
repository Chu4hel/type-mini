# Обработка событий фонового воркера: результаты распознавания, LLM, движка и прогресс загрузок.
from tkinter import messagebox
from typing import Any

from ...speech import model_manager, open_asr


class EngineEventsMixin:
    """UI-реакции на события воркера движка."""

    def _handle_transcribe_done(self, event: Any) -> None:
        _, job, text, asr_text, error = event[:5]
        warning = event[5] if len(event) > 5 else None
        self._pending_transcripts = max(0, self._pending_transcripts - 1)
        provider = job.get("provider")
        if error:
            if provider == "open":
                self.btn_unload.config(state="normal")
                self._schedule_open_unload()
            if not (self.recording or self.meeting_recording):
                self.status.config(text="Ошибка распознавания")
            messagebox.showerror("Ошибка распознавания", error)
            return
        self._apply_transcription(
            text, asr_text, job.get("paste"), job.get("source", "wav"),
            job.get("audio_path", ""), job.get("duration_sec", 0),
        )
        if provider == "open":
            self.btn_unload.config(state="normal")
            self._schedule_open_unload()
        elif provider == "type" and self.proc and self.proc.poll() is None:
            self.btn_unload.config(state="normal")
        if warning:
            messagebox.showwarning("LLM", warning)
        if self.recording or self.meeting_recording:
            return
        if provider == "cloud":
            self.status.config(text="Готово (облачный API)")
        elif provider == "open":
            self.status.config(text="Готово (GigaAM-v4)")
        elif self._pending_transcripts == 0 and self.proc and self.proc.poll() is None:
            self.set_ready_status()
        elif self._pending_transcripts == 0:
            self.status.config(text="Движок выгружен")
        else:
            self.status.config(text="Распознаю…")

    def _handle_llm_done(self, event: Any) -> None:
        self._processing_text = False
        _, job, improved, kind, message = event
        if kind == "warning":
            if not (self.recording or self.meeting_recording) and self.proc and self.proc.poll() is None:
                self.set_ready_status()
            messagebox.showwarning("Локальная LLM", message)
            return
        if kind == "error":
            self.status.config(text="Ошибка LLM")
            messagebox.showerror("Ошибка LLM", message)
            return
        if improved is None or not str(improved).strip():
            messagebox.showwarning("Локальная LLM", "LLM вернула пустой ответ — текст не изменён.")
            return
        self._save_improved_text(improved, job["source_text"])
        if self.recording or self.meeting_recording:
            return
        if job.get("provider") == "open":
            self.status.config(text="Готово (GigaAM-v4)")
        elif self.proc and self.proc.poll() is None:
            self.set_ready_status()

    def _handle_engine_ready(self) -> None:
        self.btn_unload.config(state="normal")
        if self.recording and self.proc:
            self.status.config(
                text=f"● Запись… движок готов (PID {self.proc.pid}) · нажмите горячую клавишу для остановки"
            )
        elif self.meeting_recording and self.proc:
            self.status.config(
                text=f"● Запись встречи… движок готов (PID {self.proc.pid}) · нажмите «Встреча» для остановки"
            )
        elif self.proc and self.proc.poll() is None and self._pending_transcripts == 0:
            self.set_ready_status()

    def _handle_engine_failed(self, message: Any) -> None:
        if self.recording or self.meeting_recording:
            self.recording = False
            self.meeting_recording = False
            self._refresh_recording_buttons()
            try:
                self.stop_audio_capture()
            except Exception:
                pass
        self.status.config(text="Ошибка")
        messagebox.showerror("Движок", message)

    def _handle_engine_stopped(self) -> None:
        self.btn_unload.config(state="disabled")
        if not (self.recording or self.meeting_recording):
            self.status.config(text="Движок выгружен")

    def _handle_download_progress(self, event: Any) -> None:
        _, context, percent = event
        if context == "open":
            label = open_asr.MODEL_SPEC["label"]
        elif isinstance(context, tuple) and len(context) == 2 and context[0] == "llm":
            model_id = context[1]
            label = model_manager.MODELS.get(model_id, {}).get("label", model_id)
        else:
            label = str(context)
        self.status.config(text=f"Скачиваю модель {label}… {percent}%")
        if percent >= 100:
            self.status.config(text=f"Модель {label} скачана")
            if self.model_dialog is not None and self.model_dialog.winfo_exists():
                self.refresh_models_dialog()
