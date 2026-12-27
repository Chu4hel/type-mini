# Точка входа pytest: настройка окружения и подключение общих фикстур.
# Фикстуры разнесены по модулям fixtures_*.py, хелперы — по helpers-модулям.
from env_setup import BASE_TMP  # noqa: F401
from fixtures_onnx import make_fake_onnxruntime, sparse_file  # noqa: F401
from fixtures_state import isolated_state, isolated_tk_clipboard, make_http_server  # noqa: F401
from fixtures_tk import _FakeEventThread, app_factory, root_update, tk_session  # noqa: F401

__all__ = [
    "BASE_TMP",
    "make_fake_onnxruntime",
    "sparse_file",
    "isolated_state",
    "isolated_tk_clipboard",
    "make_http_server",
    "_FakeEventThread",
    "app_factory",
    "root_update",
    "tk_session",
]
