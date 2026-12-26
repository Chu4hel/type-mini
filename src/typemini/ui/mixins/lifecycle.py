# Жизненный цикл окна: обработка очереди событий, трей, выход, обновление памяти и закрытие.
import os
import queue
from tkinter import messagebox

from ...core.system_info import private_mb
from ...speech import open_asr


class LifecycleMixin:
    """События главного цикла Tk, трей, выход и индикатор памяти."""

    def hide_to_tray(self) -> None:
        """Сворачивает окно приложения в системный трей."""
        if self.tray is not None:
            self.root.withdraw()
        else:
            self.root.iconify()

    def show_window(self) -> None:
        """Показывает и фокусирует главное окно приложения."""
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def exit_app(self) -> None:
        """Завершает работу приложения, останавливая запись, движок и воркер."""
        if self.recording or self.meeting_recording:
            self.recording = False
            self.meeting_recording = False
            try:
                self.stop_audio_capture()
            except Exception:
                pass
        if self.hotkey:
            self.hotkey.stop()
        if self.tray:
            self.tray.stop()
        self.stop_engine()
        open_asr.unload()
        self._shutdown_worker()
        self.root.destroy()

    def _poll_events(self) -> None:
        while True:
            try:
                event = self.events.get_nowait()
            except queue.Empty:
                break
            if event == "hotkey":
                self.toggle_recording()
            elif isinstance(event, tuple) and event[0] == "hold":
                if event[1] == "down":
                    if not self.recording and not self.meeting_recording:
                        self.toggle_recording()
                elif event[1] == "up":
                    if self.recording:
                        self.toggle_recording()
            elif isinstance(event, tuple) and event[0] == "tray":
                if event[1] == "show":
                    self.show_window()
                elif event[1] == "exit":
                    self.exit_app()
                    return
            elif isinstance(event, tuple) and event[0] in ("model_progress", "model_done"):
                self._handle_model_event(event)
            elif isinstance(event, tuple) and event[0] in ("move_progress", "move_done"):
                self._handle_move_event(event)
            elif isinstance(event, tuple) and event[0] == "transcribe_done":
                self._handle_transcribe_done(event)
            elif isinstance(event, tuple) and event[0] == "llm_done":
                self._handle_llm_done(event)
            elif isinstance(event, tuple) and event[0] == "engine_ready":
                self._handle_engine_ready()
            elif isinstance(event, tuple) and event[0] == "engine_failed":
                self._handle_engine_failed(event[1])
            elif isinstance(event, tuple) and event[0] == "engine_stopped":
                self._handle_engine_stopped()
            elif isinstance(event, tuple) and event[0] == "download_progress":
                self._handle_download_progress(event)
            elif isinstance(event, tuple) and event[0] == "worker_error":
                self.status.config(text="Ошибка")
                messagebox.showerror("Ошибка", str(event[1]))
            elif isinstance(event, tuple):
                self._handle_update_event(event)
        self.root.after(80, self._poll_events)

    def update_memory(self) -> None:
        """Обновляет индикатор потребления памяти и контролирует автовыгрузку движка."""
        if self.proc is not None and self.proc.poll() is not None:
            proc = self.proc
            self.proc = None
            self.llm_active = False
            for stream in (proc.stdin, proc.stdout, proc.stderr):
                try:
                    if stream:
                        stream.close()
                except Exception:
                    pass
            if not self.recording:
                self.status.config(text="Движок выгружен автоматически (простой)")
            self.btn_unload.config(state="disabled")
        shell_mb = private_mb(os.getpid())
        engine_mb = private_mb(self.proc.pid if self.proc and self.proc.poll() is None else 0)
        self.mem.config(text=f"Оболочка: {shell_mb:.1f} МБ private · Движок: {engine_mb:.1f} МБ private")
        self.root.after(1000, self.update_memory)

    def on_close(self) -> None:
        """Обрабатывает закрытие главного окна: сворачивает в трей или завершает работу."""
        # Закрытие окна сворачивает в системный трей; полный выход — через меню трея или кнопку «Выход».
        if self.tray is not None:
            self.hide_to_tray()
        else:
            self.exit_app()
