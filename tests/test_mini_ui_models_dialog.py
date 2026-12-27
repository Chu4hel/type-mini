from typemini import open_asr
from mini_ui_helpers import settings


def test_models_dialog_statuses_and_refresh(app_factory, tmp_path, monkeypatch):
    model_dir = tmp_path / "models"
    app, root, messages = app_factory(settings(asr_provider="open", open_model_dir=str(model_dir)))
    app.open_models_dialog()
    root.update()
    assert app.model_dialog.title() == "Модели GigaType и GigaAM"
    assert list(app.model_status_vars) == ["giga600m", "giga3b", "gigaam_v4"]
    assert app.model_status_vars["giga600m"].get() == "не скачана"
    assert app.model_status_vars["gigaam_v4"].get() == "не скачана"

    part = model_dir / "model" / "model.weights.part"
    part.parent.mkdir(parents=True, exist_ok=True)
    with open(part, "wb") as file:
        file.truncate(1048576)
    app.refresh_models_dialog()
    assert app.model_status_vars["gigaam_v4"].get().startswith("не скачана (1/237")

    for spec in open_asr.FILES:
        target = model_dir.joinpath(*spec["name"].split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "wb") as file:
            file.truncate(spec["bytes"])
    app.refresh_models_dialog()
    assert app.model_status_vars["gigaam_v4"].get() == "скачана · выбрана"
    assert str(app._model_buttons["gigaam_v4"].cget("state")) == "disabled"

    app._model_downloading.add("giga600m")
    app.refresh_models_dialog()
    assert app.model_status_vars["giga600m"].get() == "загрузка…"
    assert str(app._model_buttons["giga600m"].cget("state")) == "disabled"
    app._model_downloading.discard("giga600m")

    app._handle_model_event(("model_progress", "gigaam_v4", 50, 100))
    assert app.model_status_vars["gigaam_v4"].get().startswith("50% (")
    app._handle_model_event(("model_progress", "unknown", 50, 100))
    app._handle_model_event(("model_done", "gigaam_v4", True, ""))
    assert "скачана" in app.status.cget("text")
    app._model_downloading.add("gigaam_v4")
    app._handle_model_event(("model_done", "gigaam_v4", False, "boom"))
    assert "Ошибка загрузки модели" in app.status.cget("text")
    assert any("boom" in message[2] for message in messages)

    app.open_models_dialog()
    assert app.model_dialog is not None
    app.close_models_dialog()
    assert app.model_dialog is None
    app.refresh_models_dialog()
    app._handle_model_event(("model_progress", "gigaam_v4", 1, 2))


def test_model_spec_helpers(app_factory):
    app, root, messages = app_factory(settings())
    assert app._model_spec("gigaam_v4") == open_asr.MODEL_SPEC
    assert app._model_spec("giga600m")["id"] == "giga600m"
    assert app._model_spec("unknown") is None
    assert app._all_model_ids() == ["giga600m", "giga3b", "gigaam_v4"]
    assert app._model_status("gigaam_v4")["id"] == "gigaam_v4"
    assert app._model_status("giga600m")["id"] == "giga600m"


def test_start_model_download_runs_thread(app_factory, root_update, monkeypatch):
    app, root, messages = app_factory(settings())
    downloaded = []

    def fake_download(dest, progress=None, cancel_event=None):
        downloaded.append(dest)
        if progress:
            progress(50, 100)
            progress(100, 100)

    monkeypatch.setattr(open_asr, "download_gigaam", fake_download)
    app.start_model_download(open_asr.MODEL_ID)
    root_update(root, lambda: open_asr.MODEL_ID not in app._model_downloading)
    assert downloaded == [app.open_model_dir]
    assert open_asr.MODEL_ID not in app._model_downloading
    assert "скачана" in app.status.cget("text")
    app.start_model_download("unknown")
    app._model_downloading.add(open_asr.MODEL_ID)
    app.start_model_download(open_asr.MODEL_ID)
    app._model_downloading.discard(open_asr.MODEL_ID)


def test_start_model_download_error_event(app_factory, root_update, monkeypatch):
    app, root, messages = app_factory(settings())
    app.open_models_dialog()
    root.update()

    def broken(dest, progress=None, cancel_event=None):
        if progress:
            progress(10, 100)
        raise RuntimeError("network down")

    monkeypatch.setattr(open_asr, "download_gigaam", broken)
    app.start_model_download(open_asr.MODEL_ID)
    root_update(root, lambda: open_asr.MODEL_ID not in app._model_downloading)
    assert "Ошибка загрузки модели" in app.status.cget("text")
    assert any("network down" in message[2] for message in messages)
    app.close_models_dialog()


def test_download_progress_handler(app_factory):
    app, root, messages = app_factory(settings())
    app.open_models_dialog()
    root.update()
    app._handle_download_progress(("download_progress", "open", 50))
    assert "50%" in app.status.cget("text")
    app._handle_download_progress(("download_progress", "open", 100))
    assert "скачана" in app.status.cget("text")
    app._handle_download_progress(("download_progress", ("llm", "giga600m"), 25))
    assert "25%" in app.status.cget("text")
    app._handle_download_progress(("download_progress", ("llm", "giga600m"), 100))
    assert "скачана" in app.status.cget("text")
    app._handle_download_progress(("download_progress", "other", 10))
    assert "10%" in app.status.cget("text")
    app.close_models_dialog()
