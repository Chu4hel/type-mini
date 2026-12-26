"""Совместимость: модуль перенесён в typemini.speech.open_asr."""
import sys

from .speech import open_asr as _impl

sys.modules[__name__] = _impl
