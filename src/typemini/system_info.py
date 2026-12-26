"""Совместимость: модуль перенесён в typemini.core.system_info."""
import sys

from .core import system_info as _impl

sys.modules[__name__] = _impl
