"""Совместимость: модуль перенесён в typemini.core.dialogs."""
import sys

from .core import dialogs as _impl

sys.modules[__name__] = _impl
