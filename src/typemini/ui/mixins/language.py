# Языковые настройки интерфейса, перевод виджетов и всплывающие подсказки.
from typing import Any

from ...core import i18n
from ...platform_win import win_utils
from ..ui_tooltip import TOOLTIPS, ToolTip


class LanguageMixin:
    """Перевод интерфейса, подсказки и размещение главного окна."""

    def hook_text(self, widget: Any) -> None:
        """Перехватывает изменение текста виджета для перевода через i18n.

        Args:
            widget: Виджет Tk, для которого нужно перехватить установку текста.
        """
        if widget is None or getattr(widget, "_text_hooked", False):
            return
        original_config = widget.config

        def config(**kwargs):
            if "text" in kwargs and isinstance(kwargs["text"], str):
                kwargs["text"] = i18n.tr(kwargs["text"])
            return original_config(**kwargs)

        widget.config = config
        widget._text_hooked = True

    def translate_widget_tree(self, container: Any) -> None:
        """Рекурсивно переводит заголовки и тексты виджетов в дереве.

        Args:
            container: Корневой виджет Tk, с которого начинается обход.
        """
        if container is None:
            return
        try:
            cls = container.winfo_class()
        except Exception:
            cls = ""
        if cls in ("Tk", "Toplevel"):
            try:
                title = container.title()
                if not hasattr(container, "_ru_title"):
                    container._ru_title = title
                translated = i18n.tr(container._ru_title)
                if translated != title:
                    container.title(translated)
            except Exception:
                pass
        try:
            children = container.winfo_children()
        except Exception:
            return
        for child in children:
            try:
                cls = child.winfo_class()
                if cls in ("Button", "TButton", "Checkbutton", "TCheckbutton", "Label", "TLabel", "Labelframe", "TLabelframe"):
                    current = str(child.cget("text"))
                    if not hasattr(child, "_ru_text"):
                        child._ru_text = current
                    translated = i18n.tr(child._ru_text)
                    if translated != current:
                        child.config(text=translated)
            except Exception:
                pass
            self.translate_widget_tree(child)

    def apply_language(self) -> None:
        """Применяет выбранный язык интерфейса ко всем элементам окна."""
        i18n.set_language(self.ui_language)
        self.translate_widget_tree(self.root)
        if hasattr(self, "main_menu"):
            self.translate_menu(self.main_menu)
        self._translate_settings_tabs()
        if hasattr(self, "source_combo"):
            labels = [i18n.tr(value) for value in self.source_labels.values()]
            self.source_combo["values"] = labels
            self.source_label_to_code = {label: code for code, label in self.source_labels.items()}
            self.source_label_to_code.update({i18n.tr(label): code for code, label in self.source_labels.items()})
            self.source_var.set(i18n.tr(self.source_labels[self.audio_source]))
        if hasattr(self, "activation_combo"):
            self.activation_combo["values"] = [i18n.tr("Переключатель"), i18n.tr("Удерживать")]
            self.activation_var.set(i18n.tr("Удерживать") if self.activation_mode == "hold" else i18n.tr("Переключатель"))
        if hasattr(self, "llm_model_combo"):
            self.llm_model_combo["values"] = [i18n.tr(value) for value in self.llm_model_labels.values()]
            self.llm_model_label_to_id = {label: model_id for model_id, label in self.llm_model_labels.items()}
            self.llm_model_label_to_id.update({i18n.tr(label): model_id for model_id, label in self.llm_model_labels.items()})
            self.llm_model_var.set(i18n.tr(self.llm_model_labels[self.llm_model]))
        if hasattr(self, "asr_provider_combo"):
            self.asr_provider_combo["values"] = [i18n.tr(value) for value in self.asr_provider_labels.values()]
            self.asr_provider_label_to_code = {label: code for code, label in self.asr_provider_labels.items()}
            self.asr_provider_label_to_code.update(
                {i18n.tr(label): code for code, label in self.asr_provider_labels.items()}
            )
            self.asr_provider_var.set(i18n.tr(self.asr_provider_labels[self.current_asr_provider()]))
        if hasattr(self, "mic_combo"):
            self.refresh_mics()
        if hasattr(self, "output_combo"):
            self.refresh_output_devices()
        for window in (
            self.history_window,
            self.model_dialog,
            self.calendar_window,
            self.vocab_window,
            self.first_run_dialog,
            getattr(self, "settings_window", None),
        ):
            if window is not None:
                try:
                    if window.winfo_exists():
                        self.translate_widget_tree(window)
                except Exception:
                    pass

    def translate_menu(self, menu: Any) -> None:
        """Переводит подписи пунктов меню Tk на текущий язык.

        Args:
            menu: Объект меню Tk для перевода.
        """
        if menu is None:
            return
        try:
            end = menu.index("end")
        except Exception:
            return
        if end is None:
            return
        ru_labels = getattr(menu, "_ru_labels", None)
        if not isinstance(ru_labels, dict):
            ru_labels = {}
            menu._ru_labels = ru_labels
        for index in range(end + 1):
            try:
                entry_type = menu.type(index)
                if entry_type in ("command", "cascade", "checkbutton", "radiobutton"):
                    current = str(menu.entrycget(index, "label"))
                    if index not in ru_labels:
                        ru_labels[index] = current
                    translated = i18n.tr(ru_labels[index])
                    if translated != current:
                        menu.entryconfigure(index, label=translated)
                    if entry_type == "cascade":
                        submenu_name = menu.entrycget(index, "menu")
                        if submenu_name:
                            self.translate_menu(menu.nametowidget(submenu_name))
            except Exception:
                pass

    def _translate_settings_tabs(self) -> None:
        """Переводит подписи вкладок окна настроек."""
        notebook = getattr(self, "settings_notebook", None)
        if notebook is None:
            return
        try:
            tabs = notebook.tabs()
        except Exception:
            return
        for tab_id, label in zip(tabs, ("Основные", "Аудио", "Модели", "LLM и облако")):
            try:
                notebook.tab(tab_id, text=i18n.tr(label))
            except Exception:
                pass

    def on_ui_language_changed(self, _event: Any = None) -> None:
        """Обрабатывает смену языка интерфейса пользователем.

        Args:
            _event: Событие виджета выбора языка (необязательно).
        """
        self.ui_language = "en" if self.ui_language_var.get() == "English" else "ru"
        i18n.set_language(self.ui_language)
        self.save_settings()
        self.apply_language()

    def add_tooltip(self, widget: Any, text: str) -> None:
        """Добавляет всплывающую подсказку к виджету.

        Args:
            widget: Виджет Tk, к которому добавляется подсказка.
            text: Текст подсказки.
        """
        if widget is not None and text:
            try:
                alive = []
                for tip in self.tooltips:
                    try:
                        if tip.widget.winfo_exists():
                            alive.append(tip)
                    except Exception:
                        pass
                self.tooltips = alive
                self.tooltips.append(ToolTip(widget, text))
            except Exception:
                pass

    def apply_tooltips(self, container: Any) -> None:
        """Рекурсивно добавляет подсказки виджетам с известными текстами.

        Args:
            container: Корневой виджет Tk, с которого начинается обход.
        """
        try:
            children = container.winfo_children()
        except Exception:
            return
        for child in children:
            try:
                cls = child.winfo_class()
                if cls in ("Button", "TButton", "Checkbutton", "TCheckbutton", "Label", "TLabel", "Labelframe", "TLabelframe"):
                    text = getattr(child, "_ru_text", str(child.cget("text")))
                    tooltip = TOOLTIPS.get(text)
                    if tooltip:
                        self.add_tooltip(child, tooltip)
            except Exception:
                pass
            self.apply_tooltips(child)

    def place_main_window(self, width: int, height: int) -> bool:
        """Размещает окно на дополнительном мониторе, если он подключён.

        Args:
            width: Ширина окна в пикселях.
            height: Высота окна в пикселях.

        Returns:
            True, если окно размещено на дополнительном мониторе, иначе False.
        """
        area = win_utils.get_secondary_work_area()
        if area is None:
            self.root.geometry(f"{width}x{height}")
            return False
        x, y, area_w, area_h = area
        pos_x = x + max(0, (area_w - width) // 2)
        pos_y = y + max(0, (area_h - height) // 2)
        self.root.geometry(f"{width}x{height}+{pos_x}+{pos_y}")
        return True
