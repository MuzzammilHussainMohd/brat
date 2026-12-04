"""TOML configuration loading and defaults.

Configuration is loaded from $XDG_CONFIG_HOME/brat/config.toml (created on first write).
Precedence: CLI flag > env var (BRAT_*) > config file > default.

Sections:
- [adapters.<alias>]: stable_id, role, address
- [scope]: allowed targets for MODIFY actions
- [output]: default format, plain mode
- [llm]: model-assisted learning settings
- [safety]: notice accepted timestamp
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

try:
    import tomllib
except ImportError:
    import tomli as tomllib  # type: ignore[import-not-found, no-redef]

import tomli_w

from .safety import Scope


def _config_dir() -> Path:
    """XDG config directory for BRAT."""
    base = os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config")
    return Path(base) / "brat"


def _default_config_path() -> Path:
    return _config_dir() / "config.toml"


@dataclass
class AdapterConfig:
    """Configuration for one adapter."""

    stable_id: str
    role: str | None = None  # "central", "peripheral", or None (auto)
    address: str | None = None  # Saved static random address


@dataclass
class OutputConfig:
    """Output formatting configuration."""

    default_format: str = "text"  # text, json, jsonl
    plain: bool = False  # No colors, no banner, no attitude


@dataclass
class LLMConfig:
    """LLM configuration for model-assisted learning."""

    provider: str | None = None  # anthropic, openai_compatible, file
    model: str | None = None
    base_url: str | None = None
    api_key_env: str | None = None  # Environment variable name
    cache_dir: str | None = None


@dataclass
class BratConfig:
    """Complete BRAT configuration."""

    adapters: dict[str, AdapterConfig] = field(default_factory=dict)
    scope: Scope = field(default_factory=Scope)
    output: OutputConfig = field(default_factory=OutputConfig)
    llm: LLMConfig = field(default_factory=LLMConfig)
    notice_accepted: str | None = None

    # Track where values came from for `brat config show`
    _sources: dict[str, str] = field(default_factory=dict, repr=False)

    @classmethod
    def load(cls, path: Path | None = None) -> BratConfig:
        """Load configuration from file, with environment variable overrides."""
        config = cls()
        config_path = path or _default_config_path()

        # Load from file if it exists
        if config_path.exists():
            try:
                data = tomllib.loads(config_path.read_text())
                config = cls._from_dict(data)
                config._sources["_file"] = str(config_path)
            except Exception as e:
                # Invalid config - use defaults but record the error
                config._sources["_error"] = str(e)

        # Apply environment variable overrides
        config._apply_env_overrides()

        return config

    @classmethod
    def _from_dict(cls, data: dict[str, Any]) -> BratConfig:
        """Create config from a parsed TOML dict."""
        config = cls()

        # Parse adapters
        adapters_data = data.get("adapters", {})
        for alias, adapter_data in adapters_data.items():
            if isinstance(adapter_data, dict):
                config.adapters[alias] = AdapterConfig(
                    stable_id=adapter_data.get("stable_id", ""),
                    role=adapter_data.get("role"),
                    address=adapter_data.get("address"),
                )

        # Parse scope
        scope_data = data.get("scope", {})
        config.scope = Scope(
            addresses=scope_data.get("addresses", []),
            names=scope_data.get("names", []),
            profiles=scope_data.get("profiles", []),
        )

        # Parse output
        output_data = data.get("output", {})
        config.output = OutputConfig(
            default_format=output_data.get("default_format", "text"),
            plain=output_data.get("plain", False),
        )

        # Parse llm
        llm_data = data.get("llm", {})
        config.llm = LLMConfig(
            provider=llm_data.get("provider"),
            model=llm_data.get("model"),
            base_url=llm_data.get("base_url"),
            api_key_env=llm_data.get("api_key_env"),
            cache_dir=llm_data.get("cache_dir"),
        )

        # Parse safety
        safety_data = data.get("safety", {})
        config.notice_accepted = safety_data.get("notice_accepted")

        return config

    def _apply_env_overrides(self) -> None:
        """Apply BRAT_* environment variable overrides."""
        # BRAT_PLAIN
        if os.environ.get("BRAT_PLAIN", "").lower() in ("1", "true", "yes"):
            self.output.plain = True
            self._sources["output.plain"] = "env:BRAT_PLAIN"

        # BRAT_FORMAT
        if fmt := os.environ.get("BRAT_FORMAT"):
            if fmt in ("text", "json", "jsonl"):
                self.output.default_format = fmt
                self._sources["output.default_format"] = "env:BRAT_FORMAT"

        # BRAT_LLM_PROVIDER
        if provider := os.environ.get("BRAT_LLM_PROVIDER"):
            self.llm.provider = provider
            self._sources["llm.provider"] = "env:BRAT_LLM_PROVIDER"

        # BRAT_LLM_MODEL
        if model := os.environ.get("BRAT_LLM_MODEL"):
            self.llm.model = model
            self._sources["llm.model"] = "env:BRAT_LLM_MODEL"

    def to_dict(self) -> dict[str, Any]:
        """Convert config to a dict suitable for TOML serialization."""
        data: dict[str, Any] = {}

        if self.adapters:
            data["adapters"] = {}
            for alias, adapter in self.adapters.items():
                data["adapters"][alias] = {
                    "stable_id": adapter.stable_id,
                }
                if adapter.role:
                    data["adapters"][alias]["role"] = adapter.role
                if adapter.address:
                    data["adapters"][alias]["address"] = adapter.address

        if not self.scope.is_empty():
            data["scope"] = {}
            if self.scope.addresses:
                data["scope"]["addresses"] = self.scope.addresses
            if self.scope.names:
                data["scope"]["names"] = self.scope.names
            if self.scope.profiles:
                data["scope"]["profiles"] = self.scope.profiles

        if self.output.default_format != "text" or self.output.plain:
            data["output"] = {}
            if self.output.default_format != "text":
                data["output"]["default_format"] = self.output.default_format
            if self.output.plain:
                data["output"]["plain"] = True

        if any([self.llm.provider, self.llm.model, self.llm.base_url]):
            data["llm"] = {}
            for attr in ["provider", "model", "base_url", "api_key_env", "cache_dir"]:
                val = getattr(self.llm, attr)
                if val is not None:
                    data["llm"][attr] = val

        if self.notice_accepted:
            data["safety"] = {"notice_accepted": self.notice_accepted}

        return data

    def save(self, path: Path | None = None) -> None:
        """Save configuration to file."""
        config_path = path or _default_config_path()
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text(tomli_w.dumps(self.to_dict()))

    def get_adapter_by_alias(self, alias: str) -> AdapterConfig | None:
        """Get adapter config by alias."""
        return self.adapters.get(alias)

    def get_adapter_by_stable_id(self, stable_id: str) -> tuple[str, AdapterConfig] | None:
        """Find adapter config by stable_id, returning (alias, config)."""
        for alias, adapter in self.adapters.items():
            if adapter.stable_id == stable_id:
                return (alias, adapter)
        return None

    def set_adapter_address(self, stable_id: str, address: str, alias: str | None = None) -> None:
        """Save a static random address for an adapter."""
        existing = self.get_adapter_by_stable_id(stable_id)
        if existing:
            alias, adapter = existing
            self.adapters[alias] = AdapterConfig(
                stable_id=stable_id,
                role=adapter.role,
                address=address,
            )
        else:
            # Create new entry
            use_alias = alias or stable_id.replace(":", "_").replace("/", "_")
            self.adapters[use_alias] = AdapterConfig(
                stable_id=stable_id,
                address=address,
            )
