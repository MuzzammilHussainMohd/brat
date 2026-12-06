"""Coverage tests for brat/core/config.py.

Target: ≥85% coverage on config module.
Uses tmp_path for file operations.
"""

from __future__ import annotations

from pathlib import Path

from brat.core.config import (
    AdapterConfig,
    BratConfig,
    LLMConfig,
    OutputConfig,
)


class TestBratConfigLoad:
    """Tests for BratConfig.load()."""

    def test_load_missing_file_uses_defaults(self, tmp_path: Path) -> None:
        """Missing config file uses defaults."""
        config_path = tmp_path / "nonexistent.toml"
        config = BratConfig.load(config_path)

        assert config.output.default_format == "text"
        assert config.output.plain is False
        assert config.adapters == {}

    def test_load_valid_config(self, tmp_path: Path) -> None:
        """Valid config file is loaded."""
        config_path = tmp_path / "config.toml"
        config_path.write_text("""
[adapters.central]
stable_id = "usb:1234:5678:ABC"
role = "central"
address = "AA:BB:CC:DD:EE:FF"

[scope]
addresses = ["AA:BB:CC:DD:EE:FF"]
names = ["GlucoSense"]
profiles = ["glucosense"]

[output]
default_format = "json"
plain = true

[llm]
provider = "anthropic"
model = "claude-3-sonnet-20240229"
base_url = "https://api.anthropic.com"
api_key_env = "ANTHROPIC_API_KEY"
cache_dir = "/tmp/llm-cache"

[safety]
notice_accepted = "2024-01-01"
""")
        config = BratConfig.load(config_path)

        assert "central" in config.adapters
        assert config.adapters["central"].stable_id == "usb:1234:5678:ABC"
        assert config.adapters["central"].role == "central"
        assert config.adapters["central"].address == "AA:BB:CC:DD:EE:FF"

        assert config.scope.addresses == ["AA:BB:CC:DD:EE:FF"]
        assert config.scope.names == ["GlucoSense"]
        assert config.scope.profiles == ["glucosense"]

        assert config.output.default_format == "json"
        assert config.output.plain is True

        assert config.llm.provider == "anthropic"
        assert config.llm.model == "claude-3-sonnet-20240229"
        assert config.llm.base_url == "https://api.anthropic.com"
        assert config.llm.api_key_env == "ANTHROPIC_API_KEY"
        assert config.llm.cache_dir == "/tmp/llm-cache"

        assert config.notice_accepted == "2024-01-01"

    def test_load_invalid_toml_uses_defaults(self, tmp_path: Path) -> None:
        """Invalid TOML falls back to defaults."""
        config_path = tmp_path / "config.toml"
        config_path.write_text("this is not valid toml {{{{")

        config = BratConfig.load(config_path)
        assert config.output.default_format == "text"
        assert "_error" in config._sources

    def test_load_partial_config(self, tmp_path: Path) -> None:
        """Partial config is merged with defaults."""
        config_path = tmp_path / "config.toml"
        config_path.write_text("""
[output]
plain = true
""")
        config = BratConfig.load(config_path)

        assert config.output.plain is True
        assert config.output.default_format == "text"  # Default


class TestBratConfigEnvOverrides:
    """Tests for environment variable overrides."""

    def test_brat_plain_env(self, tmp_path: Path, monkeypatch) -> None:
        """BRAT_PLAIN=1 sets plain mode."""
        monkeypatch.setenv("BRAT_PLAIN", "1")
        config = BratConfig.load(tmp_path / "nonexistent.toml")
        assert config.output.plain is True
        assert config._sources["output.plain"] == "env:BRAT_PLAIN"

    def test_brat_plain_true(self, tmp_path: Path, monkeypatch) -> None:
        """BRAT_PLAIN=true sets plain mode."""
        monkeypatch.setenv("BRAT_PLAIN", "true")
        config = BratConfig.load(tmp_path / "nonexistent.toml")
        assert config.output.plain is True

    def test_brat_plain_yes(self, tmp_path: Path, monkeypatch) -> None:
        """BRAT_PLAIN=yes sets plain mode."""
        monkeypatch.setenv("BRAT_PLAIN", "yes")
        config = BratConfig.load(tmp_path / "nonexistent.toml")
        assert config.output.plain is True

    def test_brat_format_json(self, tmp_path: Path, monkeypatch) -> None:
        """BRAT_FORMAT=json overrides default format."""
        monkeypatch.setenv("BRAT_FORMAT", "json")
        config = BratConfig.load(tmp_path / "nonexistent.toml")
        assert config.output.default_format == "json"
        assert config._sources["output.default_format"] == "env:BRAT_FORMAT"

    def test_brat_format_jsonl(self, tmp_path: Path, monkeypatch) -> None:
        """BRAT_FORMAT=jsonl overrides default format."""
        monkeypatch.setenv("BRAT_FORMAT", "jsonl")
        config = BratConfig.load(tmp_path / "nonexistent.toml")
        assert config.output.default_format == "jsonl"

    def test_brat_format_invalid_ignored(self, tmp_path: Path, monkeypatch) -> None:
        """Invalid BRAT_FORMAT is ignored."""
        monkeypatch.setenv("BRAT_FORMAT", "invalid")
        config = BratConfig.load(tmp_path / "nonexistent.toml")
        assert config.output.default_format == "text"

    def test_brat_llm_provider(self, tmp_path: Path, monkeypatch) -> None:
        """BRAT_LLM_PROVIDER overrides LLM provider."""
        monkeypatch.setenv("BRAT_LLM_PROVIDER", "openai")
        config = BratConfig.load(tmp_path / "nonexistent.toml")
        assert config.llm.provider == "openai"
        assert config._sources["llm.provider"] == "env:BRAT_LLM_PROVIDER"

    def test_brat_llm_model(self, tmp_path: Path, monkeypatch) -> None:
        """BRAT_LLM_MODEL overrides LLM model."""
        monkeypatch.setenv("BRAT_LLM_MODEL", "gpt-4")
        config = BratConfig.load(tmp_path / "nonexistent.toml")
        assert config.llm.model == "gpt-4"
        assert config._sources["llm.model"] == "env:BRAT_LLM_MODEL"


class TestBratConfigToDict:
    """Tests for BratConfig.to_dict()."""

    def test_empty_config_to_dict(self) -> None:
        """Empty config produces empty dict."""
        config = BratConfig()
        result = config.to_dict()
        assert result == {}

    def test_adapters_to_dict(self) -> None:
        """Adapters are serialized correctly."""
        config = BratConfig()
        config.adapters["central"] = AdapterConfig(
            stable_id="usb:1234:5678:ABC",
            role="central",
            address="AA:BB:CC:DD:EE:FF",
        )

        result = config.to_dict()
        assert "adapters" in result
        assert result["adapters"]["central"]["stable_id"] == "usb:1234:5678:ABC"
        assert result["adapters"]["central"]["role"] == "central"
        assert result["adapters"]["central"]["address"] == "AA:BB:CC:DD:EE:FF"

    def test_adapters_minimal_to_dict(self) -> None:
        """Adapter without optional fields."""
        config = BratConfig()
        config.adapters["test"] = AdapterConfig(stable_id="usb:1111:2222:XYZ")

        result = config.to_dict()
        assert "role" not in result["adapters"]["test"]
        assert "address" not in result["adapters"]["test"]

    def test_scope_to_dict(self) -> None:
        """Scope is serialized correctly."""
        from brat.core.safety import Scope

        config = BratConfig()
        config.scope = Scope(
            addresses=["AA:BB:CC:DD:EE:FF"],
            names=["Device"],
            profiles=["test"],
        )

        result = config.to_dict()
        assert "scope" in result
        assert result["scope"]["addresses"] == ["AA:BB:CC:DD:EE:FF"]

    def test_output_to_dict(self) -> None:
        """Output settings are serialized correctly."""
        config = BratConfig()
        config.output = OutputConfig(default_format="json", plain=True)

        result = config.to_dict()
        assert "output" in result
        assert result["output"]["default_format"] == "json"
        assert result["output"]["plain"] is True

    def test_llm_to_dict(self) -> None:
        """LLM settings are serialized correctly."""
        config = BratConfig()
        config.llm = LLMConfig(
            provider="anthropic",
            model="claude-3-sonnet",
            base_url="https://api.anthropic.com",
        )

        result = config.to_dict()
        assert "llm" in result
        assert result["llm"]["provider"] == "anthropic"

    def test_safety_to_dict(self) -> None:
        """Safety settings are serialized correctly."""
        config = BratConfig()
        config.notice_accepted = "2024-01-01"

        result = config.to_dict()
        assert "safety" in result
        assert result["safety"]["notice_accepted"] == "2024-01-01"


class TestBratConfigSave:
    """Tests for BratConfig.save()."""

    def test_save_creates_file(self, tmp_path: Path) -> None:
        """Save creates config file."""
        config = BratConfig()
        config.adapters["test"] = AdapterConfig(stable_id="usb:test")

        config_path = tmp_path / "config.toml"
        config.save(config_path)

        assert config_path.exists()
        content = config_path.read_text()
        assert "[adapters.test]" in content

    def test_save_creates_parent_dirs(self, tmp_path: Path) -> None:
        """Save creates parent directories."""
        config = BratConfig()
        config_path = tmp_path / "nested" / "dir" / "config.toml"
        config.save(config_path)

        assert config_path.exists()


class TestBratConfigAdapterLookup:
    """Tests for adapter lookup methods."""

    def test_get_adapter_by_alias(self) -> None:
        """Get adapter by alias."""
        config = BratConfig()
        config.adapters["central"] = AdapterConfig(stable_id="usb:1234")

        result = config.get_adapter_by_alias("central")
        assert result is not None
        assert result.stable_id == "usb:1234"

    def test_get_adapter_by_alias_not_found(self) -> None:
        """Get nonexistent adapter returns None."""
        config = BratConfig()
        result = config.get_adapter_by_alias("nonexistent")
        assert result is None

    def test_get_adapter_by_stable_id(self) -> None:
        """Get adapter by stable_id."""
        config = BratConfig()
        config.adapters["central"] = AdapterConfig(stable_id="usb:1234")

        result = config.get_adapter_by_stable_id("usb:1234")
        assert result is not None
        alias, adapter = result
        assert alias == "central"
        assert adapter.stable_id == "usb:1234"

    def test_get_adapter_by_stable_id_not_found(self) -> None:
        """Get nonexistent stable_id returns None."""
        config = BratConfig()
        result = config.get_adapter_by_stable_id("nonexistent")
        assert result is None


class TestAdapterConfig:
    """Tests for AdapterConfig dataclass."""

    def test_adapter_config_defaults(self) -> None:
        """AdapterConfig has sensible defaults."""
        adapter = AdapterConfig(stable_id="usb:test")
        assert adapter.role is None
        assert adapter.address is None

    def test_adapter_config_all_fields(self) -> None:
        """AdapterConfig with all fields."""
        adapter = AdapterConfig(
            stable_id="usb:test",
            role="peripheral",
            address="AA:BB:CC:DD:EE:FF",
        )
        assert adapter.stable_id == "usb:test"
        assert adapter.role == "peripheral"
        assert adapter.address == "AA:BB:CC:DD:EE:FF"


class TestOutputConfig:
    """Tests for OutputConfig dataclass."""

    def test_output_config_defaults(self) -> None:
        """OutputConfig has sensible defaults."""
        output = OutputConfig()
        assert output.default_format == "text"
        assert output.plain is False


class TestLLMConfig:
    """Tests for LLMConfig dataclass."""

    def test_llm_config_defaults(self) -> None:
        """LLMConfig has sensible defaults."""
        llm = LLMConfig()
        assert llm.provider is None
        assert llm.model is None
        assert llm.base_url is None
        assert llm.api_key_env is None
        assert llm.cache_dir is None
