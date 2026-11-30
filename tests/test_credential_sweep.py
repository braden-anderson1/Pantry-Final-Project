"""scripts/credential_sweep.py must catch real keys and ignore non-secrets.

Bug bash 2026-11-30: it collected 0 secrets from class-endpoints.txt
("API Key: ..." has a space) and flagged every file mentioning the ZIP code.
"""
import importlib.util
import pathlib

import pytest

SCRIPT = pathlib.Path(__file__).resolve().parent.parent / "scripts" / "credential_sweep.py"


@pytest.fixture
def sweep():
    spec = importlib.util.spec_from_file_location("credential_sweep", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def project(tmp_path, monkeypatch):
    (tmp_path / "class-endpoints.txt").write_text(
        "Text Embeddings — 9002\nBase URL: http://h.example.test:9002\n"
        "API Key: cls-9002-test\nModel: m\n")
    (tmp_path / ".env").write_text(
        "USDA_API_KEY=usda-test-value\nKROGER_CLIENT_ID=kroger-id-test\n"
        "KROGER_CLIENT_SECRET=your_kroger_client_secret_here\n"
        "KROGER_ZIP_CODE=80202\n")
    (tmp_path / "README.md").write_text("Try ZIP 80202. Base URL: http://h.example.test:9002\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["credential_sweep.py"])
    return tmp_path


def test_collects_class_keys_and_env_keys_but_not_settings(sweep, project):
    secrets = sweep.collect_secrets([project / ".env", project / "class-endpoints.txt"])
    assert sorted(secrets) == ["cls-9002-test", "kroger-id-test", "usda-test-value"]


def test_clean_project_passes_despite_zip_and_urls(sweep, project, capsys):
    assert sweep.main() == 0
    assert "OK" in capsys.readouterr().out


@pytest.mark.parametrize("leak", ["cls-9002-test", "usda-test-value"])
def test_leaked_key_is_reported(sweep, project, capsys, leak):
    (project / "notes.md").write_text(f"oops {leak}\n")
    assert sweep.main() == 1
    out = capsys.readouterr().out
    assert "notes.md" in out and leak not in out  # never prints the value
