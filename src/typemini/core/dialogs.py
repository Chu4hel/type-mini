# Локализация стандартных диалогов Tk (messagebox/filedialog) через i18n.
from tkinter import filedialog, messagebox

from . import i18n


def install_dialog_translation() -> None:
    """Устанавливает локализованные обёртки для стандартных диалогов Tk."""
    original_error = messagebox.showerror
    original_info = messagebox.showinfo
    original_warning = messagebox.showwarning
    original_yesno = messagebox.askyesno
    messagebox.showerror = lambda title, message, **kw: original_error(i18n.tr(title), i18n.tr(str(message)), **kw)
    messagebox.showinfo = lambda title, message, **kw: original_info(i18n.tr(title), i18n.tr(str(message)), **kw)
    messagebox.showwarning = lambda title, message, **kw: original_warning(i18n.tr(title), i18n.tr(str(message)), **kw)
    messagebox.askyesno = lambda title, message, **kw: original_yesno(i18n.tr(title), i18n.tr(str(message)), **kw)
    for name in ("askopenfilename", "asksaveasfilename", "askdirectory"):
        original = getattr(filedialog, name)

        def wrapped(*args, _orig=original, **kw):
            if "title" in kw and isinstance(kw["title"], str):
                kw["title"] = i18n.tr(kw["title"])
            return _orig(*args, **kw)

        setattr(filedialog, name, wrapped)
