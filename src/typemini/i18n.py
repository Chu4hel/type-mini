"""Совместимость: модуль перенесён в typemini.core.i18n."""
import sys

from .core import i18n as _impl

sys.modules[__name__] = _impl
