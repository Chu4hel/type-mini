"""Совместимость: модуль перенесён в typemini.speech.semantic_search."""
import sys

from .speech import semantic_search as _impl

sys.modules[__name__] = _impl
