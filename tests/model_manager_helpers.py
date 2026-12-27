# Хелперы тестов model_manager: подмена описаний моделей и запись фейковой модели.

import os
import hashlib

from typemini import model_manager


def patch_models(monkeypatch, base_url, files):
    models = {}
    for model_id, data in files.items():
        models[model_id] = {
            "id": model_id,
            "label": "Test " + model_id,
            "hint": "test",
            "directory": model_id + "_dir",
            "version": "llm." + model_id + ".v1",
            "feature": None,
            "url": f"{base_url}/{model_id}.tar",
            "sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data),
        }
    monkeypatch.setattr(model_manager, "MODELS", models)
    return models


def write_model(root, model_id, payload):
    directory = model_manager.model_directory(str(root), model_id)
    os.makedirs(directory, exist_ok=True)
    with open(os.path.join(directory, "model.tar"), "wb") as file:
        file.write(payload)
    with open(os.path.join(directory, "meta.json"), "w", encoding="utf-8") as file:
        file.write("{}")
