# Действия главного окна с текстом и аудиофайлами: WAV, копирование, экспорт, очистка аудио.
import os
import wave
from tkinter import filedialog, messagebox


class TextActionsMixin:
    """Простые действия с полем текста и папкой аудио."""

    def pick_wav(self) -> None:
        """Открывает диалог выбора WAV-файла и запускает его распознавание."""
        path = filedialog.askopenfilename(
            title="Выберите WAV для распознавания",
            filetypes=[("WAV-файлы", "*.wav"), ("Все файлы", "*.*")],
            initialdir=self.audio_dir if os.path.isdir(self.audio_dir) else os.path.expanduser("~"),
        )
        if path:
            try:
                with wave.open(path, "rb") as wav:
                    duration = wav.getnframes() / float(wav.getframerate() or 16000)
            except Exception:
                duration = 0
            self.transcribe(path, paste=False, source="wav", audio_path=path, duration_sec=duration)

    def copy_text(self) -> None:
        """Копирует текущий текст из поля ввода в буфер обмена."""
        text = self.text.get("1.0", "end").strip()
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.root.update()
        self.status.config(text="Текст скопирован в буфер обмена")

    def export_current_text(self) -> None:
        """Сохраняет текущий текст из поля ввода в текстовый файл."""
        text = self.text.get("1.0", "end").strip()
        if not text:
            messagebox.showinfo("Экспорт текста", "Текст пока пуст.")
            return
        path = filedialog.asksaveasfilename(
            title="Экспорт текста",
            defaultextension=".txt",
            filetypes=[("Текстовые файлы", "*.txt"), ("Все файлы", "*.*")],
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as file:
                file.write(text + "\n")
            self.status.config(text="Текст экспортирован: " + path)
        except OSError as error:
            messagebox.showerror("Экспорт текста", str(error))

    def clear_audio_files(self) -> None:
        """Удаляет WAV-файлы из папки аудио после подтверждения пользователя."""
        directory = self.audio_var.get().strip() or self.audio_dir
        if not os.path.isdir(directory):
            return
        try:
            files = [name for name in os.listdir(directory) if name.lower().endswith(".wav")]
        except OSError as error:
            messagebox.showerror("Аудио", str(error))
            return
        if not files:
            messagebox.showinfo("Аудио", "В папке аудио нет WAV-файлов.")
            return
        if not messagebox.askyesno("Удалить аудио", f"Удалить {len(files)} WAV-файлов из {directory}?"):
            return
        removed = 0
        for name in files:
            try:
                os.remove(os.path.join(directory, name))
                removed += 1
            except OSError:
                pass
        self.status.config(text=f"Удалено аудиофайлов: {removed}")
