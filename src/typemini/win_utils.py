"""Совместимость: модуль перенесён в typemini.platform_win.win_utils."""
import sys

from .platform_win import win_utils as _impl

sys.modules[__name__] = _impl
