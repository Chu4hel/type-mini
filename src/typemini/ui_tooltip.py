"""Совместимость: модуль перенесён в typemini.ui.ui_tooltip."""
import sys

from .ui import ui_tooltip as _impl

sys.modules[__name__] = _impl
