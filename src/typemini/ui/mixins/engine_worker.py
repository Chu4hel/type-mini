# Фоновый воркер и процесс движка GigaType: запуск, команды, остановка, очередь задач.
import json
import os
import subprocess
from typing import Any

from ...app_config import BASE_DIR, CREATE_NO_WINDOW, ENGINE, NODE
from ...speech import model_manager, open_asr
from ...storage import vocab_store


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
        answer = None
        while True:
            line = self.proc.stdout.readline()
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

    def _engine_stop_blocking(self) -> None:
        """Останавливает движок Type и выгружает открытую модель (без обращения к Tk)."""
        open_asr.unload()
        if not self.proc:
            return
        proc = self.proc
        self.proc = None
        self.llm_active = False
        self.llm_active_model = None
        try:
            if proc.poll() is None and proc.stdin:
                proc.stdin.write(json.dumps({"cmd": "close", "id": 0}) + "\n")
                proc.stdin.flush()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.terminate()
        except Exception:
            try:
                proc.terminate()
            except Exception:
                pass

    def _engine_command_blocking(self, command: dict[str, Any]) -> dict[str, Any]:
        """Отправляет команду движку и ждёт ответ (в фоновом потоке)."""
        request_id = self.next_id
        self.next_id += 1
        self.proc.stdin.write(json.dumps(dict(command, id=request_id)) + "\n")
        self.proc.stdin.flush()
        return self._read_result(request_id)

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
                        self._engine_stop_blocking()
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

    def _worker_transcribe(self, job: Any) -> None:
        provider = job["provider"]
        text = ""
        asr_text = ""
        error = None
        try:
            if provider == "cloud":
                text = self.transcribe_cloud(job["path"], config=job["config"])
            elif provider == "open":
                text = self._open_transcribe_blocking(job)
                asr_text = text
                config = job["config"]
                if config.get("llm_enabled") and config.get("llm_model"):
                    text = self._request_openai_improvement(
                        text, config.get("llm_url") or "", config.get("llm_model"), config.get("ui_language") or "ru"
                    )
            else:
                config = job["config"]
                self._engine_ensure_from_config(config)
                answer = self._engine_command_blocking({"cmd": "transcribe", "wav": job["path"]})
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
        self.events.put(("transcribe_done", job, text, asr_text, error))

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
                    answer = self._engine_command_blocking({"cmd": "process", "text": source_text})
                    if answer.get("ok"):
                        improved = vocab_store.apply_corrections(answer.get("text", ""), job["vocab"])
                    else:
                        kind = "error"
                        message = str(answer.get("error", "неизвестно"))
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

    def _read_result(self, request_id: int) -> dict[str, Any]:
        while True:
            line = self.proc.stdout.readline()
            if not line:
                raise RuntimeError("движок завершился")
            try:
                answer = json.loads(line)
            except ValueError:
                continue
            if answer.get("id") == request_id and answer.get("type") in ("result", "error"):
                return answer
