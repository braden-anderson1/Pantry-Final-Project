"""Tests for the Pantry config loader (milestone 1).

All secrets used here are obviously fake; the real .env and
class-endpoints.txt are never read by these tests.
"""
import os

import pytest

from pantry.config import (
    ClassEndpoint,
    ClassEndpointsError,
    ClassEndpointsFile,
    load_class_endpoints,
    load_settings,
    redact,
)

FAKE_ENV = {
    "USDA_API_KEY": "usda_FAKE_KEY_abc123",
    "KROGER_CLIENT_ID": "kroger_fake_id_0000",
    "KROGER_CLIENT_SECRET": "kroger_fake_secret_xyz987",
    "KROGER_ZIP_CODE": "80202",
}

FAKE_ENDPOINTS = """Class Model API Endpoints

Hermes Auxiliary Vision Model / Classification LLM — 9001
Usage: Use for basic LLM/VLM tasks, classification, chat, vision.
Base URL: http://class.example.test:9001/v1
API Key: test-class-key-9001
Model: qwen-test-35b
Hugging Face: http://example.test/models/qwen

Text Embeddings — 9002
Base URL: http://class.example.test:9002
API Key: test-class-key-9002
Model: nemotron-test-1b
Hugging Face: http://example.test/models/nemotron
License: OpenMDW-1.1
"""


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    """Each test starts with no Pantry secrets in the environment, so
    load_dotenv writes from one test can't leak into the next."""
    for name in (*FAKE_ENV, "CLASS_ENDPOINTS_FILE"):
        monkeypatch.delenv(name, raising=False)


def write_fake_env(tmp_path, values=None):
    path = tmp_path / ".env"
    values = values or FAKE_ENV
    path.write_text("".join(f"{k}={v}\n" for k, v in values.items()), encoding="utf-8")
    return path


def write_fake_endpoints(tmp_path, text=FAKE_ENDPOINTS):
    path = tmp_path / "class-endpoints.txt"
    path.write_text(text, encoding="utf-8")
    return path


class TestLoadSettings:
    def test_reads_all_keys_from_env_file(self, tmp_path):
        env_file = write_fake_env(tmp_path)
        settings = load_settings(env_file=env_file)
        assert settings.usda_api_key == FAKE_ENV["USDA_API_KEY"]
        assert settings.kroger_client_id == FAKE_ENV["KROGER_CLIENT_ID"]
        assert settings.kroger_client_secret == FAKE_ENV["KROGER_CLIENT_SECRET"]
        assert settings.kroger_zip_code == "80202"

    def test_real_environment_wins_over_env_file(self, tmp_path, monkeypatch):
        env_file = write_fake_env(tmp_path)
        monkeypatch.setenv("USDA_API_KEY", "env-wins-key")
        settings = load_settings(env_file=env_file)
        assert settings.usda_api_key == "env-wins-key"

    def test_missing_env_file_yields_empty_keys(self, tmp_path, monkeypatch):
        for name in FAKE_ENV:
            monkeypatch.delenv(name, raising=False)
        settings = load_settings(env_file=tmp_path / "does-not-exist.env")
        assert settings.usda_api_key == ""
        assert settings.kroger_client_id == ""
        assert settings.kroger_client_secret == ""
        assert settings.kroger_zip_code is None

    def test_redacted_never_contains_secret_values(self, tmp_path):
        settings = load_settings(env_file=write_fake_env(tmp_path))
        out = settings.redacted()
        secrets = (FAKE_ENV["USDA_API_KEY"], FAKE_ENV["KROGER_CLIENT_ID"],
                   FAKE_ENV["KROGER_CLIENT_SECRET"])
        for secret in secrets:
            assert secret not in out
        assert "***" in out

    def test_dataclass_repr_masks_secrets(self, tmp_path):
        settings = load_settings(env_file=write_fake_env(tmp_path))
        for secret in (FAKE_ENV["USDA_API_KEY"], FAKE_ENV["KROGER_CLIENT_SECRET"]):
            assert secret not in repr(settings)

    def test_key_availability_flags(self, tmp_path):
        bare = load_settings(env_file=tmp_path / "nope.env")
        assert not bare.has_usda_key
        assert not bare.has_kroger_credentials
        full = load_settings(env_file=write_fake_env(tmp_path))
        assert full.has_usda_key
        assert full.has_kroger_credentials


class TestClassEndpoints:
    def test_parses_ports_with_urls_and_models(self, tmp_path):
        file = ClassEndpointsFile(write_fake_endpoints(tmp_path))
        assert set(file.ports) == {9001, 9002}
        qwen = file.get(9001)
        assert qwen.base_url == "http://class.example.test:9001/v1"
        assert qwen.model == "qwen-test-35b"
        assert qwen.api_key == "test-class-key-9001"
        assert "Vision" in qwen.name
        # Port 9002 does not share 9001's URL pattern — keep it verbatim.
        nemotron = file.get(9002)
        assert nemotron.base_url == "http://class.example.test:9002"
        assert nemotron.model == "nemotron-test-1b"

    def test_missing_port_raises_clear_error(self, tmp_path):
        file = ClassEndpointsFile(write_fake_endpoints(tmp_path))
        with pytest.raises(ClassEndpointsError, match="9011"):
            file.get(9011)

    def test_missing_file_raises_clear_error(self, tmp_path, monkeypatch):
        monkeypatch.delenv("CLASS_ENDPOINTS_FILE", raising=False)
        settings = load_settings(env_file=tmp_path / "nope.env")
        settings = settings.with_class_endpoints_file(tmp_path / "nope-endpoints.txt")
        with pytest.raises(ClassEndpointsError, match="class-endpoints.txt"):
            load_class_endpoints(settings)

    def test_redacted_never_contains_api_key(self, tmp_path):
        file = ClassEndpointsFile(write_fake_endpoints(tmp_path))
        for port in (9001, 9002):
            endpoint = file.get(port)
            assert endpoint.api_key not in repr(endpoint)
            assert endpoint.api_key not in endpoint.redacted()
            assert endpoint.api_key not in file.redacted()

    def test_load_class_endpoints_via_settings(self, tmp_path, monkeypatch):
        endpoints_file = write_fake_endpoints(tmp_path)
        monkeypatch.setenv("CLASS_ENDPOINTS_FILE", str(endpoints_file))
        settings = load_settings(env_file=tmp_path / "nope.env")
        file = load_class_endpoints(settings)
        assert file.get(9001).model == "qwen-test-35b"


class TestRedact:
    def test_masks_known_secrets_anywhere_in_text(self):
        text = "Request to http://class.example.test:9001 with key test-class-key-9001 failed: 429"
        out = redact(text, secrets=("test-class-key-9001",))
        assert "test-class-key-9001" not in out
        assert "***" in out

    def test_masks_common_key_shapes_without_known_secrets(self):
        text = "Authorization: Bearer sk-ABCDEF0123456789abcdef token=ghtoken123 client_secret=supersecret"
        out = redact(text)
        assert "sk-ABCDEF0123456789abcdef" not in out
        assert "supersecret" not in out
        assert "ghtoken123" not in out

    def test_leaves_ordinary_text_alone(self):
        out = redact("The milk expires in 3 days and costs 2.99")
        assert out == "The milk expires in 3 days and costs 2.99"

    def test_handles_empty(self):
        assert redact("") == ""
        assert redact(None) == ""
