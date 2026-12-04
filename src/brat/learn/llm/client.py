"""Provider-neutral LLM client: one call shape, a cache, and a full call log.

Every pipeline stage asks for the same thing - JSON matching a schema - so the
interface is a single method:

    result = client.complete(task, system, user, schema, run_index=0)

What sits behind it is chosen by config, never by code:

    provider: anthropic | openai_compatible

`openai_compatible` covers OpenAI itself and every server that speaks its chat
completions API: OpenRouter, Together, vLLM, Ollama, LM Studio.

Reproducibility comes from the cache, not from sampling settings. Providers
differ on whether they accept a temperature or a seed at all, and the ones that
accept a seed do not promise to honour it; each call record says what was sent
and what the provider reported back, so that can be checked rather than
assumed. A cached response is replayed byte for byte. `run_index` is part of
the cache key, so N repeats of an experiment are N real calls, not one call
and N-1 copies.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

import yaml

CACHE_FORMAT = 1
PROVIDERS = ("anthropic", "openai_compatible", "file")


class LLMError(RuntimeError):
    pass


class LLMRefusal(LLMError):
    pass


class LLMOutputError(LLMError):
    """The model never produced JSON that satisfied the schema."""


@dataclass
class LLMConfig:
    provider: str
    model: str
    base_url: str | None = None
    api_key_env: str | None = None
    max_tokens: int = 16000
    timeout: float = 600.0
    max_attempts: int = 3
    # anthropic only
    effort: str | None = "high"
    fallbacks: str | None = "default"
    # openai_compatible only; sent only when set
    temperature: float | None = None
    seed: int | None = None
    json_mode: str = "schema"  # schema | object
    # file only: where prompts are written and answers are read from
    exchange_dir: str | None = None
    # optional, for cost logging; USD per million tokens
    price_input_per_mtok: float | None = None
    price_output_per_mtok: float | None = None

    def __post_init__(self) -> None:
        if self.provider not in PROVIDERS:
            raise LLMError(f"provider {self.provider!r} not in {PROVIDERS}")
        if self.json_mode not in ("schema", "object"):
            raise LLMError("json_mode must be 'schema' or 'object'")
        if self.provider == "openai_compatible" and not self.base_url:
            raise LLMError("openai_compatible needs base_url (e.g. http://localhost:8000/v1)")
        if self.provider == "file" and not self.exchange_dir:
            raise LLMError("the file provider needs exchange_dir")

    @classmethod
    def from_dict(cls, d: dict) -> LLMConfig:
        known = set(cls.__dataclass_fields__)
        unknown = set(d) - known
        if unknown:
            raise LLMError(f"unknown llm config keys: {sorted(unknown)}")
        return cls(**d)

    @classmethod
    def load(cls, path: str | Path) -> LLMConfig:
        doc = yaml.safe_load(Path(path).expanduser().read_text()) or {}
        return cls.from_dict(doc.get("llm", doc))

    def identity(self) -> dict:
        """Everything that can change a response - and therefore the cache key."""
        out = asdict(self)
        for key in (
            "api_key_env",
            "timeout",
            "max_attempts",
            "price_input_per_mtok",
            "price_output_per_mtok",
            "exchange_dir",
        ):
            out.pop(key)
        return out

    def api_key(self) -> str | None:
        if not self.api_key_env:
            return None
        key = os.environ.get(self.api_key_env)
        if not key:
            raise LLMError(f"environment variable {self.api_key_env} is not set")
        return key


@dataclass
class BackendResponse:
    text: str
    stop_reason: str | None
    model_served: str | None
    usage: dict[str, int]
    determinism: dict[str, Any]
    fallback_used: bool = False
    request_id: str | None = None


class Backend(Protocol):
    def call(self, system: str, user: str, schema: dict, schema_name: str) -> BackendResponse: ...


@dataclass
class CallRecord:
    task: str
    request_hash: str
    run_index: int
    attempt: int
    provider: str
    model_requested: str
    model_served: str | None
    cached: bool
    started: str
    latency_s: float
    stop_reason: str | None
    usage: dict[str, int]
    cost_usd: float | None
    determinism: dict[str, Any]
    fallback_used: bool
    system: str
    user: str
    schema_name: str
    raw_text: str
    valid: bool
    error: str | None = None
    request_id: str | None = None


@dataclass
class LLMResult:
    data: Any
    calls: list[CallRecord] = field(default_factory=list)

    @property
    def final(self) -> CallRecord:
        return self.calls[-1]


def canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def request_hash(config: LLMConfig, system: str, user: str, schema: dict, run_index: int) -> str:
    material = canonical(
        {
            "v": CACHE_FORMAT,
            "llm": config.identity(),
            "system": system,
            "user": user,
            "schema": schema,
            "run_index": run_index,
        }
    )
    return hashlib.sha256(material.encode()).hexdigest()


class ResponseCache:
    """One JSON file per request hash. Safe to copy between machines."""

    def __init__(self, directory: str | Path) -> None:
        self.directory = Path(directory).expanduser()

    def _path(self, key: str) -> Path:
        return self.directory / key[:2] / f"{key}.json"

    def get(self, key: str) -> dict | None:
        path = self._path(key)
        return json.loads(path.read_text()) if path.exists() else None

    def put(self, key: str, record: CallRecord) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(record), indent=1))
        tmp.replace(path)


def _validator(schema: dict):
    try:
        import jsonschema
    except ImportError as exc:
        raise LLMError("schema validation needs jsonschema: pip install 'brat-ble[llm]'") from exc
    jsonschema.Draft202012Validator.check_schema(schema)
    return jsonschema.Draft202012Validator(schema)


def make_backend(config: LLMConfig) -> Backend:
    if config.provider == "anthropic":
        from .anthropic_backend import AnthropicBackend

        return AnthropicBackend(config)
    if config.provider == "file":
        from .file_exchange import FileExchangeBackend

        return FileExchangeBackend(config)
    from .openai_compat import OpenAICompatibleBackend

    return OpenAICompatibleBackend(config)


class LLMClient:
    def __init__(
        self,
        config: LLMConfig,
        cache: ResponseCache | None = None,
        log: Callable[[CallRecord], None] | None = None,
        backend: Backend | None = None,
    ) -> None:
        self.config = config
        self.cache = cache
        self.log = log or (lambda record: None)
        self._backend = backend

    @property
    def backend(self) -> Backend:
        if self._backend is None:
            self._backend = make_backend(self.config)
        return self._backend

    def _cost(self, usage: dict[str, int]) -> float | None:
        c = self.config
        if c.price_input_per_mtok is None or c.price_output_per_mtok is None:
            return None
        return (
            usage.get("input_tokens", 0) * c.price_input_per_mtok
            + usage.get("output_tokens", 0) * c.price_output_per_mtok
        ) / 1_000_000

    def complete(
        self,
        task: str,
        system: str,
        user: str,
        schema: dict,
        schema_name: str = "result",
        run_index: int = 0,
    ) -> LLMResult:
        validator = _validator(schema)
        key = request_hash(self.config, system, user, schema, run_index)
        result = LLMResult(data=None)

        if self.cache is not None:
            hit = self.cache.get(key)
            if hit is not None:
                record = CallRecord(**{**hit, "cached": True, "started": _now(), "latency_s": 0.0})
                self.log(record)
                result.calls.append(record)
                result.data = json.loads(record.raw_text)
                return result

        prompt = user
        for attempt in range(1, self.config.max_attempts + 1):
            started, t0 = _now(), time.monotonic()
            response = self.backend.call(system, prompt, schema, schema_name)
            record = CallRecord(
                task=task,
                request_hash=key,
                run_index=run_index,
                attempt=attempt,
                provider=self.config.provider,
                model_requested=self.config.model,
                model_served=response.model_served,
                cached=False,
                started=started,
                latency_s=round(time.monotonic() - t0, 3),
                stop_reason=response.stop_reason,
                usage=response.usage,
                cost_usd=self._cost(response.usage),
                determinism=response.determinism,
                fallback_used=response.fallback_used,
                system=system,
                user=prompt,
                schema_name=schema_name,
                raw_text=response.text,
                valid=False,
                request_id=response.request_id,
            )
            result.calls.append(record)

            if response.stop_reason == "refusal":
                record.error = "refusal"
                self.log(record)
                raise LLMRefusal(f"{task}: the model declined the request (attempt {attempt})")

            problem = None
            try:
                data = json.loads(response.text)
                errors = sorted(validator.iter_errors(data), key=lambda e: list(e.path))
                if errors:
                    problem = "; ".join(
                        f"{'/'.join(map(str, e.path)) or '<root>'}: {e.message}" for e in errors[:5]
                    )
            except json.JSONDecodeError as exc:
                problem = f"not valid JSON: {exc}"
            if response.stop_reason in ("max_tokens", "length"):
                problem = f"output was cut off at max_tokens ({problem or 'truncated'})"

            if problem is None:
                record.valid = True
                self.log(record)
                if self.cache is not None:
                    self.cache.put(key, record)
                result.data = data
                return result

            record.error = problem
            self.log(record)
            prompt = (
                f"{user}\n\nYour previous answer was rejected: {problem}\n"
                "Answer again with JSON that satisfies the schema exactly."
            )

        raise LLMOutputError(
            f"{task}: no schema-valid output after {self.config.max_attempts} attempt(s); "
            f"last problem: {result.final.error}"
        )


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")
