"""Совместимость: модуль перенесён в typemini.speech.model_manager."""
import sys

from .speech import model_manager as _impl

sys.modules[__name__] = _impl
