"""Совместимость: модуль перенесён в typemini.audio.wasapi_audio."""
import sys

from .audio import wasapi_audio as _impl

sys.modules[__name__] = _impl
