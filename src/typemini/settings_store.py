"""Совместимость: модуль перенесён в typemini.core.settings_store."""
import sys

from .core import settings_store as _impl

sys.modules[__name__] = _impl
