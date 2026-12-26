"""Совместимость: модуль перенесён в typemini.storage.history_store."""
import sys

from .storage import history_store as _impl

sys.modules[__name__] = _impl
