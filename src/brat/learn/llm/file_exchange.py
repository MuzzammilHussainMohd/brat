"""A model backend that exchanges files instead of calling an API.

Each request is written to `<exchange_dir>/<task>-<hash>.prompt.json`. If
`<task>-<hash>.response.json` already exists next to it, its contents are the
model's answer; otherwise the call raises `LLMPending` and the pipeline stops
cleanly, listing what is waiting. Whoever answers - an agent, a person, or a
recorded answer set used as a replay fixture - writes the response file, and
the next run picks it up.

Answers produced this way are for building and debugging the pipeline. They
come from no pinned model, so they are never valid experiment results; run
records mark them with provider "file".
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .client import BackendResponse, LLMConfig, LLMError, canonical


class LLMPending(LLMError):
    """No answer yet for a prompt; it has been written out to be answered."""

    def __init__(self, prompt_path: Path) -> None:
        super().__init__(f"awaiting a response for {prompt_path}")
        self.prompt_path = prompt_path


def exchange_key(system: str, user: str, schema: dict) -> str:
    return hashlib.sha256(
        canonical({"system": system, "user": user, "schema": schema}).encode()
    ).hexdigest()[:16]


class FileExchangeBackend:
    def __init__(self, config: LLMConfig) -> None:
        if not config.exchange_dir:
            raise LLMError("the file provider needs exchange_dir")
        self.directory = Path(config.exchange_dir).expanduser()
        self.config = config

    def paths(self, system: str, user: str, schema: dict, schema_name: str) -> tuple[Path, Path]:
        stem = f"{schema_name}-{exchange_key(system, user, schema)}"
        return self.directory / f"{stem}.prompt.json", self.directory / f"{stem}.response.json"

    def call(self, system: str, user: str, schema: dict, schema_name: str) -> BackendResponse:
        prompt_path, response_path = self.paths(system, user, schema, schema_name)
        if not response_path.exists():
            self.directory.mkdir(parents=True, exist_ok=True)
            prompt_path.write_text(
                json.dumps(
                    {
                        "task": schema_name,
                        "instructions": (
                            "Answer with a single JSON document that validates against `schema`, "
                            f"written to {response_path.name} in this directory. No prose."
                        ),
                        "system": system,
                        "user": user,
                        "schema": schema,
                    },
                    indent=1,
                )
            )
            raise LLMPending(prompt_path)
        return BackendResponse(
            text=response_path.read_text(),
            stop_reason="end_turn",
            model_served=self.config.model,
            usage={"input_tokens": 0, "output_tokens": 0},
            determinism={
                "seed_supported": False,
                "note": "file exchange: answered outside the pipeline; not a pinned model",
            },
            request_id=response_path.name,
        )
