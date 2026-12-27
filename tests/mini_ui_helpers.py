# Общие хелперы тестов mini_ui: настройки по умолчанию, обход виджетов и фейковые процессы.
import io
import json


BASE = {"asr_provider": "type", "auto_paste": False, "ui_language": "ru"}


def settings(**overrides):
    data = dict(BASE)
    data.update(overrides)
    return data


def buttons(widget):
    result = {}
    for child in widget.winfo_children():
        try:
            if child.winfo_class() in ("Button", "TButton"):
                result[str(child.cget("text"))] = str(child.cget("state"))
        except Exception:
            pass
        result.update(buttons(child))
    return result


def tree_texts(widget):
    texts = []
    for child in widget.winfo_children():
        try:
            cls = child.winfo_class()
            if cls in ("Button", "TButton", "Checkbutton", "TCheckbutton", "Label", "TLabel", "Labelframe", "TLabelframe"):
                texts.append(str(child.cget("text")))
        except Exception:
            pass
        texts.extend(tree_texts(child))
    return texts


class FakeProc:
    """Фейковый sidecar-процесс для тестов Type-режима."""

    def __init__(self, ok=True, text="ответ", asr="сырой", error="", pid=4242, stdout_lines=None):
        self.pid = pid
        self.returncode = None
        self.stdin = io.StringIO()
        self.stderr = None
        self._ok = ok
        self._text = text
        self._asr = asr
        self._error = error
        self._stdout_lines = list(stdout_lines or [])
        self.terminated = False
        self.waited = False
        self.stdout = self

    def poll(self):
        return None

    def wait(self, timeout=None):
        self.waited = True
        return 0

    def terminate(self):
        self.terminated = True

    def readline(self):
        if self._stdout_lines:
            return self._stdout_lines.pop(0)
        commands = [json.loads(line) for line in self.stdin.getvalue().splitlines() if line.strip()]
        command = commands[-1] if commands else {}
        return json.dumps({
            "type": "result", "id": command.get("id"), "ok": self._ok,
            "text": self._text, "asrText": self._asr, "error": self._error,
        }) + "\n"


class EngineProc(FakeProc):
    def __init__(self, stdout_lines):
        super().__init__(stdout_lines=stdout_lines)
        self.stdout = self
        self.stderr = None

    def readline(self):
        return self._stdout_lines.pop(0) if self._stdout_lines else ""
