# Фоновый воркер и процесс движка GigaType: запуск, команды, остановка, очередь задач.
import json
import os
import queue
import subprocess
import threading
import time
from typing import Any

from ...app_config import BASE_DIR, CREATE_NO_WINDOW, ENGINE, NODE
from ...speech import model_manager, open_asr
from ...storage import vocab_store

# Настоящий класс процесса: тесты могут подменять subprocess.Popen на функцию.

_REAL_POPEN = subprocess.Popen


class EngineWorkerMixin:
    """Фоновая очередь задач и управление процессом движка."""

    def _submit_job(self, job: Any) -> None:
        self._jobs.put(job)

    def _shutdown_worker(self) -> None:
        try:
            self._jobs.put(("shutdown",))
        except Exception:
            pass

    def _type_engine_config(self) -> dict[str, Any]:
        return {
            "model_root": self.model_root,
            "llm_enabled": bool(self.llm_var.get()),
            "llm_model": self.llm_model,
            "auto_download": bool(self.auto_download_var.get()),
            "idle_unload_sec": self.idle_unload_sec,
        }

    def _warmup_if_needed(self) -> None:
        if self.cloud_var.get():
            return
        if self.current_asr_provider() == "type":
            self._submit_job(("warmup", self._type_engine_config()))

    def _engine_info(self) -> dict[str, Any]:
        return {
            "pid": self.proc.pid if self.proc else None,
            "llm": bool(self.llm_active),
            "llm_model": self.llm_active_model,
            "llm_error": self.llm_error,
        }

    def _start_engine_reader(self, proc: Any) -> None:
        """Читает stdout движка в отдельном потоке, чтобы ожидание ответа имело таймаут."""
        lines: queue.Queue = queue.Queue()
        self._engine_queue = lines

        def reader() -> None:
            try:
                while True:
                    line = proc.stdout.readline()
                    if not line:
                        break
                    lines.put(line)
            except Exception:
                pass
            finally:
                lines.put(None)

        self._engine_reader = threading.Thread(target=reader, daemon=True)
        self._engine_reader.start()

    def _next_engine_line(self, proc: Any, timeout: float) -> str:
        """Возвращает следующую строку stdout движка или пустую строку при EOF."""
        lines = getattr(self, "_engine_queue", None)
        if lines is not None and proc is self.proc:
            try:
                line = lines.get(timeout=max(0.05, timeout))
            except queue.Empty:
                raise RuntimeError("таймаут ожидания ответа движка")
            return "" if line is None else line
        if proc is None or proc.stdout is None:
            return ""
        return proc.stdout.readline()

    @staticmethod
    def _close_proc_streams(proc: Any) -> None:
        """Закрывает потоки реального процесса, не трогая тестовые заглушки."""
        if not isinstance(proc, _REAL_POPEN):
            return
        for stream in (proc.stdin, proc.stdout, proc.stderr):
            try:
                if stream:
                    stream.close()
            except Exception:
                pass

    def _kill_engine_process(self) -> None:
        """Принудительно завершает процесс движка, если он ещё жив."""
        proc = self.proc
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
            except Exception:
                pass

    def _send_set_idle(self, seconds: int) -> None:
        """Передаёт движку новый таймаут простоя; при занятом воркере — через очередь."""
        if self._worker_busy or not self._engine_lock.acquire(blocking=False):
            self._submit_job(("set_idle", seconds))
            return
        try:
            if self.proc and self.proc.poll() is None and self.proc.stdin:
                try:
                    self.proc.stdin.write(json.dumps({"cmd": "set_idle", "id": 0, "seconds": seconds}) + "\n")
                    self.proc.stdin.flush()
                except Exception:
                    pass
        finally:
            self._engine_lock.release()

    def _engine_start_blocking(self, config: dict[str, Any], progress: Any = None) -> dict[str, Any]:
        """Запускает движок Type; вызывается только из фонового потока."""
        if self.proc and self.proc.poll() is None:
            return self._engine_info()
        model_root = config["model_root"]
        llm_enabled = bool(config.get("llm_enabled"))
        llm_model = config.get("llm_model") or "giga600m"
        try:
            model_manager.ensure_layout(model_root)
        except Exception as error:
            raise RuntimeError("папка моделей: " + str(error))
        if llm_enabled and not model_manager.is_model_downloaded(model_root, llm_model):
            if config.get("auto_download"):
                model_manager.download_model(llm_model, model_root, progress)
            else:
                spec = model_manager.MODELS.get(llm_model, {})
                name = f"{spec.get('label', '')} ({llm_model})".strip()
                raise RuntimeError(
                    f"Модель GigaEdit {name} не скачана. Нажмите «Модели…» или включите автоскачивание."
                )
        engine_env = os.environ.copy()
        engine_env["TYPE_IDLE_UNLOAD_SEC"] = str(config.get("idle_unload_sec") or self.idle_unload_sec)
        engine_env["GIGATYPE_MODEL_ROOT"] = model_root
        engine_env["TYPE_LLM_ENABLED"] = "1" if llm_enabled else "0"
        engine_env["TYPE_LLM_MODEL"] = llm_model
        self.proc = subprocess.Popen(
            [NODE, ENGINE],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            cwd=BASE_DIR,
            env=engine_env,
            creationflags=CREATE_NO_WINDOW,
        )
        self._start_engine_reader(self.proc)
        answer = None
        deadline = time.monotonic() + 90.0
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                self._engine_stop_blocking()
                raise RuntimeError("движок не запустился: таймаут ожидания ready")
            try:
                line = self._next_engine_line(self.proc, remaining)
            except RuntimeError as error:
                self._engine_stop_blocking()
                raise RuntimeError("движок не запустился: " + str(error)) from error
            if not line:
                self._engine_stop_blocking()
                raise RuntimeError("движок не запустился")
            try:
                candidate = json.loads(line)
            except ValueError:
                # Нативный LLM-движок может печатать свои timing-строки в stdout.
                continue
            if candidate.get("type") == "ready":
                answer = candidate
                break
            if candidate.get("type") in ("error", "auto_unloaded"):
                self._engine_stop_blocking()
                raise RuntimeError("движок ответил: " + str(candidate))
        if answer is None:
            self._engine_stop_blocking()
            raise RuntimeError("движок не прислал ready")
        self.llm_active = bool(answer.get("llm"))
        self.llm_active_model = answer.get("llm_model")
        self.llm_error = answer.get("llm_error")
        return self._engine_info()

    def _engine_ensure_from_config(self, config: dict[str, Any]) -> dict[str, Any]:
        if self.proc and self.proc.poll() is None:
            return self._engine_info()
        return self._engine_start_blocking(config)

    def _engine_stop_blocking(self, unload_open: bool = True) -> None:
        """Останавливает движок Type и выгружает открытую модель (без обращения к Tk)."""
        if unload_open:
            open_asr.unload()
        proc = self.proc
        self.proc = None
        self.llm_active = False
        self.llm_active_model = None
        self._engine_queue = None
        if not proc:
            return
        try:
            if proc.poll() is None and proc.stdin:
                proc.stdin.write(json.dumps({"cmd": "close", "id": 0}) + "\n")
                proc.stdin.flush()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.terminate()
                    try:
                        proc.wait(timeout=2)
                    except Exception:
                        try:
                            proc.kill()
                        except Exception:
                            pass
        except Exception:
            try:
                proc.terminate()
            except Exception:
                pass
        finally:
            self._close_proc_streams(proc)

    def _engine_command_blocking(self, command: dict[str, Any], timeout: float = 660.0) -> dict[str, Any]:
        """Отправляет команду движку и ждёт ответ (в фоновом потоке)."""
        request_id = self.next_id
        self.next_id += 1
        self.proc.stdin.write(json.dumps(dict(command, id=request_id)) + "\n")
        self.proc.stdin.flush()
        return self._read_result(request_id, timeout=timeout)

    def _make_download_progress(self, context: Any) -> Any:
        last = [-1]

        def progress(done: int, total: int) -> None:
            percent = int(done * 100 / total) if total else 100
            if percent != last[0] and (percent >= 100 or percent // 5 != last[0] // 5 or last[0] < 0):
                last[0] = percent
                self.events.put(("download_progress", context, percent))

        return progress

    def _worker_loop(self) -> None:
        while True:
            job = self._jobs.get()
            if job[0] == "shutdown":
                try:
                    with self._engine_lock:
                        # Выход из приложения сам выгружает открытую модель после остановки воркера.
                        self._engine_stop_blocking(unload_open=False)
                except Exception:
                    pass
                self.events.put(("engine_stopped",))
                return
            self._worker_busy = True
            try:
                with self._engine_lock:
                    self._run_worker_job(job)
            except Exception as error:
                self.events.put(("worker_error", str(error)))
            finally:
                self._worker_busy = False

    def _run_worker_job(self, job: Any) -> None:
        kind = job[0]
        if kind == "stop":
            self._engine_stop_blocking()
            self.events.put(("engine_stopped",))
        elif kind == "warmup":
            config = job[1]
            try:
                self._engine_start_blocking(
                    config, progress=self._make_download_progress(("llm", config.get("llm_model")))
                )
                self.events.put(("engine_ready",))
            except Exception as error:
                self.events.put(("engine_failed", str(error)))
        elif kind == "transcribe":
            self._worker_transcribe(job[1])
        elif kind == "process_text":
            self._worker_process_text(job[1])
        elif kind == "unload_open":
            open_asr.unload()
        elif kind == "set_idle":
            seconds = job[1]
            if self.proc and self.proc.poll() is None and self.proc.stdin:
                try:
                    self.proc.stdin.write(json.dumps({"cmd": "set_idle", "id": 0, "seconds": seconds}) + "\n")
                    self.proc.stdin.flush()
                except Exception:
                    pass

    def _worker_transcribe(self, job: Any) -> None:
        provider = job["provider"]
        text = ""
        asr_text = ""
        error = None
        warning = None
        try:
            if provider == "cloud":
                text = self.transcribe_cloud(job["path"], config=job["config"])
            elif provider == "open":
                text = self._open_transcribe_blocking(job)
                asr_text = text
                config = job["config"]
                if config.get("llm_enabled") and config.get("llm_model"):
                    try:
                        text = self._request_openai_improvement(
                            text, config.get("llm_url") or "", config.get("llm_model"), config.get("ui_language") or "ru"
                        )
                    except Exception as llm_error:
                        # Сбой LLM не должен уничтожать уже полученный текст распознавания.
                        text = asr_text
                        warning = "LLM-постобработка не удалась — сохранён исходный текст распознавания: " + str(llm_error)
            else:
                config = job["config"]
                duration = float(job.get("duration_sec") or 0)
                timeout = max(660.0, 4.0 * duration + 180.0)
                self._engine_ensure_from_config(config)
                answer = self._engine_command_blocking({"cmd": "transcribe", "wav": job["path"]}, timeout=timeout)
                if answer.get("ok"):
                    text = answer.get("text", "")
                    asr_text = answer.get("asrText", "")
                else:
                    error = str(answer.get("error", "неизвестно"))
        except Exception as exc:
            error = str(exc)
        finally:
            cleanup = job.get("cleanup_path")
            if cleanup:
                try:
                    os.remove(cleanup)
                except OSError:
                    pass
        self.events.put(("transcribe_done", job, text, asr_text, error, warning))

    def _open_transcribe_blocking(self, job: Any) -> str:
        config = job["config"]
        model_dir = config.get("model_dir") or self.open_model_dir
        if not open_asr.is_downloaded(model_dir):
            if not config.get("auto_download"):
                raise RuntimeError("Модель GigaAM-v4 не скачана. Нажмите «Модели…» или включите автоскачивание.")
            open_asr.download_gigaam(model_dir, progress=self._make_download_progress("open"))
        return open_asr.transcribe_wav(model_dir, job["path"])

    def _worker_process_text(self, job: Any) -> None:
        provider = job["provider"]
        config = job["config"]
        source_text = job["source_text"]
        improved = None
        kind = None
        message = None
        try:
            if provider == "open":
                improved = self._request_openai_improvement(
                    source_text, config.get("llm_url") or "", config.get("llm_model"), config.get("ui_language") or "ru"
                )
            else:
                self._engine_ensure_from_config(config)
                if not self.llm_active:
                    kind = "warning"
                    message = "LLM-улучшение выключено. Включите галочку «Улучшать локальной LLM» и перезапустите движок."
                else:
                    answer = self._engine_command_blocking({"cmd": "process", "text": source_text}, timeout=660.0)
                    if answer.get("ok"):
                        improved = answer.get("text", "")
                    else:
                        kind = "error"
                        message = str(answer.get("error", "неизвестно"))
            if improved is not None:
                improved = vocab_store.apply_corrections(improved, job.get("vocab", {}))
                if not str(improved).strip():
                    kind = "warning"
                    message = "LLM вернула пустой ответ — текст не изменён."
                    improved = None
        except Exception as exc:
            kind = "error"
            message = str(exc)
        self.events.put(("llm_done", job, improved, kind, message))

    def set_ready_status(self) -> None:
        """Обновляет строку состояния после готовности движка."""
        if self.llm_active:
            llm_text = f"LLM вкл ({self.llm_active_model or self.llm_model})"
        else:
            llm_text = "LLM выкл"
        if self.llm_var.get() and not self.llm_active and self.llm_error:
            llm_text = "LLM ошибка"
        self.status.config(
            text=f"Движок готов (PID {self.proc.pid}) · автовыгрузка через {self.idle_unload_sec} с · {llm_text}"
        )

    def stop_engine(self) -> bool:
        """Останавливает движок. Если воркер занят, остановка выполнится после текущей задачи.

        Returns:
            True, если движок остановлен сразу, иначе False (задача поставлена в очередь).
        """
        self._cancel_open_unload()
        if self._worker_busy or not self._engine_lock.acquire(blocking=False):
            self._submit_job(("stop",))
            return False
        try:
            self._engine_stop_blocking()
        finally:
            self._engine_lock.release()
        self.status.config(text="Движок выгружен")
        self.btn_unload.config(state="disabled")
        return True

    def _read_result(self, request_id: int, timeout: float = 660.0) -> dict[str, Any]:
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise RuntimeError("таймаут ожидания ответа движка")
            line = self._next_engine_line(self.proc, remaining)
            if not line:
                raise RuntimeError("движок завершился")
            try:
                answer = json.loads(line)
            except ValueError:
                continue
            if answer.get("id") == request_id and answer.get("type") in ("result", "error"):
                return answer
