"""Dossier des modèles ML : droits restreints avant tout chargement de pickle."""
from core import anomaly_ml


def test_too_open_detects_group_or_other_access():
    assert anomaly_ml.too_open(0o777) and anomaly_ml.too_open(0o750) and anomaly_ml.too_open(0o705)
    assert not anomaly_ml.too_open(0o700)


def test_model_path_is_created_inside_the_models_directory(tmp_path, monkeypatch):
    monkeypatch.setattr(anomaly_ml.settings.__class__, "models_dir", property(lambda self: tmp_path / "models"), raising=False)
    path = anomaly_ml._model_path("iforest_kribi")
    assert path.parent == tmp_path / "models" and path.parent.is_dir() and path.name == "iforest_kribi.joblib"


def test_invalid_model_names_are_refused(tmp_path, monkeypatch):
    import pytest
    monkeypatch.setattr(anomaly_ml.settings.__class__, "models_dir", property(lambda self: tmp_path / "models"), raising=False)
    for name in ("../secret", "a/b", "x" * 81):
        with pytest.raises(ValueError):
            anomaly_ml._model_path(name)
