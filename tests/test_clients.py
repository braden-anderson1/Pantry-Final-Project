"""build_clients factory: wires settings -> clients + shared SQLite cache."""
import pytest

from pantry.clients import build_clients
from pantry.config import ClassEndpointsError


class TestBuildClients:
    def test_wires_clients_from_settings(self, fake_settings):
        settings, tmp_path = fake_settings
        clients = build_clients(settings, cache_path=tmp_path / "data" / "cache.db")
        assert clients.qwen.base_url == "http://class.example.test:9001/v1"
        assert clients.qwen.model == "qwen-test-35b"
        assert clients.embeddings.base_url == "http://class.example.test:9002"
        assert clients.embeddings.model == "nemotron-test-1b"
        assert clients.usda.api_key == "usda_FAKE_KEY_abc123"
        assert clients.kroger.client_id == "kroger_fake_id_0000"
        assert (tmp_path / "data" / "cache.db").exists()
        # Shared cache is actually usable by USDA
        clients.cache.set("probe", "k", "v", 60)
        assert clients.cache.get("probe", "k") == "v"

    def test_missing_endpoints_file_raises_clear_error(self, tmp_path, monkeypatch):
        from pantry.config import load_settings
        for name in ("USDA_API_KEY", "KROGER_CLIENT_ID", "KROGER_CLIENT_SECRET",
                     "KROGER_ZIP_CODE", "CLASS_ENDPOINTS_FILE"):
            monkeypatch.delenv(name, raising=False)
        settings = load_settings(env_file=tmp_path / "nope.env")
        settings = settings.with_class_endpoints_file(tmp_path / "missing.txt")
        with pytest.raises(ClassEndpointsError, match="missing.txt"):
            build_clients(settings, cache_path=tmp_path / "c.db")
