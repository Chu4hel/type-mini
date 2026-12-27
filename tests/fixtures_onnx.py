# Хелперы и заглушки ONNX-движка для автотестов TypeMini.
import os
import sys
from types import SimpleNamespace


def sparse_file(path, size):
    """Создаёт файл нужного размера без реальной записи данных."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as file:
        file.truncate(size)
    return path


def make_fake_onnxruntime(monkeypatch, logits_provider):
    """Подменяет модуль onnxruntime на минимальную заглушку для тестов open_asr."""

    class FakeInput:
        def __init__(self, name):
            self.name = name

    class FakeSessionOptions:
        log_severity_level = 0

    class FakeSession:
        def __init__(self, path, sess_options=None, providers=None):
            self.path = path
            self.feeds = None

        def get_inputs(self):
            return [FakeInput("input_ids"), FakeInput("attention_mask")]

        def run(self, _outputs, feeds):
            self.feeds = feeds
            return logits_provider(feeds)

    fake = SimpleNamespace(
        SessionOptions=FakeSessionOptions,
        InferenceSession=FakeSession,
        sessions=[],
    )

    def make_session(path, sess_options=None, providers=None):
        session = FakeSession(path, sess_options=sess_options, providers=providers)
        fake.sessions.append(session)
        return session

    fake.InferenceSession = make_session
    monkeypatch.setitem(sys.modules, "onnxruntime", fake)
    return fake
