"""Совместимость: модуль перенесён в typemini.ui.updates."""
import sys

from .ui import updates as _impl

sys.modules[__name__] = _impl
