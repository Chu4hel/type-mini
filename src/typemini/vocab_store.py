"""Совместимость: модуль перенесён в typemini.storage.vocab_store."""
import sys

from .storage import vocab_store as _impl

sys.modules[__name__] = _impl
