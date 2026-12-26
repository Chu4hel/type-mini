"""Совместимость: модуль перенесён в typemini.storage.calendar_store."""
import sys

from .storage import calendar_store as _impl

sys.modules[__name__] = _impl
