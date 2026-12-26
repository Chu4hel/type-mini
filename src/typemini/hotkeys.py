"""Совместимость: модуль перенесён в typemini.platform_win.hotkeys."""
import sys

from .platform_win import hotkeys as _impl

sys.modules[__name__] = _impl
