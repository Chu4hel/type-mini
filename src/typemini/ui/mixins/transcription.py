# Распознавание: диспетчер провайдеров, облачный API, приём текста и LLM-постобработка.
import copy
import json
import os
import urllib.error
import urllib.request
from tkinter import messagebox
from typing import Any

from ...speech import open_asr
from ...storage import history_store as history
from ...storage import vocab_store


class TranscriptionMixin:
    """Запуск распознавания и применение текста, облачный API и OpenAI-совместимая LLM."""

    def transcribe_cloud(self, path: str, config: dict[str, Any] | None = None) -> str:
        """Распознаёт аудиофайл через облачный OpenAI-совместимый API.

        Args:
            path: Путь к аудиофайлу для отправки.
            config: Настройки облачного API (base_url, model, language, api_key).

        Returns:
            Распознанный текст.
        """
        if config is None:
            config = {
                "base_url": self.cloud_url_var.get().strip() or "https://api.openai.com/v1",
                "model": self.cloud_model_var.get().strip() or "whisper-1",
                "language": self.language_var.get().strip(),
                "api_key": self.cloud_key_var.get().strip(),
            }
        base_url = config.get("base_url") or "https://api.openai.com/v1"
        url = base_url.rstrip("/") + "/audio/transcriptions"
        boundary = "----TypeMini" + os.urandom(12).hex()
        body = bytearray()

        def add_field(name, value):
            body.extend(
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n".encode("utf-8")
            )

        add_field("model", config.get("model") or "whisper-1")
        language = config.get("language") or ""
        if language and language != "auto":
            add_field("language", language)
        add_field("response_format", "json")
        filename = os.path.basename(path) or "audio.wav"
        body.extend(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\n"
            "Content-Type: audio/wav\r\n\r\n".encode("utf-8")
        )
        with open(path, "rb") as file:
            body.extend(file.read())
        body.extend(f"\r\n--{boundary}--\r\n".encode("utf-8"))
        headers = {
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Accept": "application/json",
        }
        api_key = (config.get("api_key") or "").strip()
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        request = urllib.request.Request(url, data=bytes(body), headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")[:300]
            raise RuntimeError(f"облачный API вернул HTTP {error.code}: {detail}")
        except urllib.error.URLError as error:
            raise RuntimeError("не удалось связаться с облачным API: " + str(error.reason))
        text = data.get("text")
        if not isinstance(text, str):
            raise RuntimeError("в ответе облачного API нет поля text")
        return text

    def apply_vocab(self, text: str) -> str:
        """Применяет пользовательский словарь и автозамены к тексту.

        Args:
            text: Исходный текст.

        Returns:
            Текст после применения словаря.
        """
        return vocab_store.apply_corrections(text, self.vocab)

    def _apply_transcription(self, text: str, asr_text: str, paste: bool, source: str, audio_path: str, duration_sec: float) -> None:
        text = self.apply_vocab(text)
        self.text.delete("1.0", "end")
        self.text.insert("1.0", text)
        if text.strip():
            entry = history.add_entry(text, asr_text, source, audio_path, duration_sec)
            if self.note_files_var.get():
                try:
                    history.save_note_file(entry, self.notes_dir)
                except OSError:
                    pass
            self.refresh_history_if_open()
        if paste and text:
            self.paste_text(text)

    def transcribe(self, path: str, paste: bool = False, source: str = "wav", audio_path: str = "", duration_sec: float = 0, cleanup_path: str = "") -> None:
        """Ставит распознавание в очередь фонового воркера и сразу возвращает управление.

        Args:
            path: Путь к аудиофайлу для распознавания.
            paste: Вставлять ли распознанный текст в активное окно.
            source: Источник записи (wav, meeting и т.п.).
            audio_path: Путь к сохранённой записи аудио для истории.
            duration_sec: Длительность записи в секундах.
            cleanup_path: Путь к временному файлу, удаляемому после распознавания.
        """
        self._cancel_open_unload()
        if self.cloud_var.get():
            provider = "cloud"
            config = {
                "base_url": self.cloud_url_var.get().strip() or "https://api.openai.com/v1",
                "model": self.cloud_model_var.get().strip() or "whisper-1",
                "language": self.language_var.get().strip(),
                "api_key": self.cloud_key_var.get().strip(),
            }
            status_text = "Распознаю через облачный API…"
        elif self.current_asr_provider() == "open":
            provider = "open"
            config = {
                "model_dir": self.open_model_dir,
                "auto_download": bool(self.auto_download_var.get()),
                "llm_enabled": bool(self.llm_var.get()),
                "llm_model": self.open_llm_model_var.get().strip(),
                "llm_url": self.open_llm_url_var.get().strip() or "http://127.0.0.1:11434/v1",
                "ui_language": self.ui_language,
            }
            status_text = "Распознаю (GigaAM-v4)…"
        else:
            provider = "type"
            config = self._type_engine_config()
            status_text = "Распознаю…"
        job = {
            "path": path,
            "paste": paste,
            "source": source,
            "audio_path": audio_path,
            "duration_sec": duration_sec,
            "provider": provider,
            "config": config,
            "cleanup_path": cleanup_path,
        }
        self._pending_transcripts += 1
        if not (self.recording or self.meeting_recording):
            self.status.config(text=status_text)
            self.root.update_idletasks()
        self._submit_job(("transcribe", job))

    def _schedule_open_unload(self) -> None:
        self._cancel_open_unload()
        delay_ms = max(5, int(self.idle_unload_sec)) * 1000
        self._open_unload_after_id = self.root.after(delay_ms, self._idle_unload_open)

    def _cancel_open_unload(self) -> None:
        if self._open_unload_after_id is not None:
            try:
                self.root.after_cancel(self._open_unload_after_id)
            except Exception:
                pass
            self._open_unload_after_id = None

    def _idle_unload_open(self) -> None:
        self._open_unload_after_id = None
        if self.current_asr_provider() != "open":
            return
        busy = (
            self.recording
            or self.meeting_recording
            or self._pending_transcripts > 0
            or self._worker_busy
        )
        acquired = (not busy) and self._engine_lock.acquire(blocking=False)
        if not acquired:
            self._schedule_open_unload()
            return
        try:
            open_asr.unload()
        finally:
            self._engine_lock.release()
        self.btn_unload.config(state="disabled")
        self.status.config(text="Движок выгружен автоматически (простой)")

    def _unload_open_safely(self) -> None:
        """Выгружает открытую модель сразу, если воркер свободен, иначе — через очередь."""
        if self._worker_busy or not self._engine_lock.acquire(blocking=False):
            self._submit_job(("unload_open",))
            return
        try:
            open_asr.unload()
        finally:
            self._engine_lock.release()

    def improve_text_openai(self, text: str) -> str:
        """Улучшает текст через локальную OpenAI-совместимую LLM.

        Args:
            text: Исходный текст для улучшения.

        Returns:
            Улучшенный текст.
        """
        base_url = self.open_llm_url_var.get().strip() or "http://127.0.0.1:11434/v1"
        model = self.open_llm_model_var.get().strip()
        return self._request_openai_improvement(text, base_url, model, self.ui_language)

    def _request_openai_improvement(self, text: str, base_url: str, model: str, language: str) -> str:
        if not model:
            raise RuntimeError("не указана модель LLM для OpenAI-совместимого сервера")
        if language == "en":
            system_prompt = (
                "You are an editor of dictated speech. Fix punctuation, capitalization, and obvious recognition "
                "errors. Do not add new information or paraphrase; return only the corrected text."
            )
        else:
            system_prompt = (
                "Ты — редактор надиктованной речи. Исправь пунктуацию, регистр и явные ошибки распознавания. "
                "Не добавляй новую информацию, не пересказывай, верни только исправленный текст."
            )
        base_url = base_url or "http://127.0.0.1:11434/v1"
        url = base_url.rstrip("/") + "/chat/completions"
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": text},
            ],
            "temperature": 0.2,
            "stream": False,
        }
        request = urllib.request.Request(
            url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=300) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")[:300]
            raise RuntimeError(f"LLM-сервер вернул HTTP {error.code}: {detail}")
        except urllib.error.URLError as error:
            raise RuntimeError("не удалось связаться с LLM-сервером: " + str(error.reason))
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise RuntimeError("в ответе LLM-сервера нет choices[0].message.content")
        return str(content).strip()

    def _save_improved_text(self, improved: str, source_text: str) -> None:
        self.text.delete("1.0", "end")
        self.text.insert("1.0", improved)
        if improved.strip():
            entry = history.add_entry(improved, source_text, "llm", "", 0)
            if self.note_files_var.get():
                try:
                    history.save_note_file(entry, self.notes_dir)
                except OSError:
                    pass
            self.refresh_history_if_open()

    def process_current_text(self) -> None:
        """Ставит улучшение текущего текста выбранной LLM в очередь воркера."""
        if getattr(self, "_processing_text", False):
            return
        source_text = self.text.get("1.0", "end").strip()
        if not source_text:
            messagebox.showinfo("Улучшение текста", "Сначала распознайте или введите текст.")
            return
        provider = "open" if self.current_asr_provider() == "open" else "type"
        if provider == "open":
            if not self.llm_var.get() or not self.open_llm_model_var.get().strip():
                messagebox.showwarning(
                    "Локальная LLM",
                    "LLM-улучшение выключено. Включите галочку «Улучшать локальной LLM» и укажите модель OpenAI-совместимого сервера в настройках.",
                )
                return
            config = {
                "llm_url": self.open_llm_url_var.get().strip() or "http://127.0.0.1:11434/v1",
                "llm_model": self.open_llm_model_var.get().strip(),
                "ui_language": self.ui_language,
            }
        else:
            if not self.llm_var.get():
                messagebox.showwarning(
                    "Локальная LLM",
                    "LLM-улучшение выключено. Включите галочку «Улучшать локальной LLM» и перезапустите движок.",
                )
                return
            config = self._type_engine_config()
        job = {
            "provider": provider,
            "source_text": source_text,
            "config": config,
            "vocab": copy.deepcopy(self.vocab),
        }
        self._processing_text = True
        self.status.config(text="Улучшаю текст локальной LLM…")
        self.root.update_idletasks()
        self._submit_job(("process_text", job))
