"""Any server speaking the OpenAI chat-completions API, over plain HTTP.

That covers OpenAI, OpenRouter, Together, and local open-weight servers (vLLM,
Ollama, LM Studio). No SDK, so a local model needs nothing beyond the standard
library.

A seed is sent when configured, but nothing in the response proves it was
honoured: OpenAI-style servers may return a `system_fingerprint`, which is
recorded, and repeat runs with the cache off are the actual test.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

from .client import BackendResponse, LLMConfig, LLMError

_RETRYABLE = {408, 409, 429, 500, 502, 503, 504}


class OpenAICompatibleBackend:
    def __init__(self, config: LLMConfig, opener=urllib.request.urlopen) -> None:
        self.config = config
        self.url = config.base_url.rstrip("/") + "/chat/completions"
        self.key = config.api_key()
        self._open = opener

    def call(self, system: str, user: str, schema: dict, schema_name: str) -> BackendResponse:
        c = self.config
        body: dict = {
            "model": c.model,
            "max_tokens": c.max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        if c.json_mode == "schema":
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": schema_name, "schema": schema, "strict": True},
            }
        else:
            body["response_format"] = {"type": "json_object"}
        if c.temperature is not None:
            body["temperature"] = c.temperature
        if c.seed is not None:
            body["seed"] = c.seed

        doc = self._post(body)
        try:
            choice = doc["choices"][0]
            text = choice["message"].get("content") or ""
        except (KeyError, IndexError, TypeError):
            raise LLMError(f"unexpected response shape from {self.url}: {str(doc)[:300]}") from None
        usage = doc.get("usage") or {}
        finish = choice.get("finish_reason")
        return BackendResponse(
            text=text,
            stop_reason="refusal" if choice["message"].get("refusal") else finish,
            model_served=doc.get("model"),
            usage={
                "input_tokens": usage.get("prompt_tokens", 0),
                "output_tokens": usage.get("completion_tokens", 0),
            },
            determinism={
                "temperature_sent": c.temperature,
                "seed_sent": c.seed,
                "seed_supported": None,
                "system_fingerprint": doc.get("system_fingerprint"),
                "note": "seed honouring is not reported by the API; verify with uncached repeat runs",
            },
            request_id=doc.get("id"),
        )

    def _post(self, body: dict) -> dict:
        data = json.dumps(body).encode()
        headers = {"Content-Type": "application/json"}
        if self.key:
            headers["Authorization"] = f"Bearer {self.key}"
        for attempt in range(3):
            request = urllib.request.Request(self.url, data=data, headers=headers, method="POST")
            try:
                with self._open(request, timeout=self.config.timeout) as response:
                    return json.loads(response.read())
            except urllib.error.HTTPError as exc:
                detail = exc.read()[:500].decode(errors="replace")
                if exc.code in _RETRYABLE and attempt < 2:
                    time.sleep(2 ** attempt)
                    continue
                raise LLMError(f"{self.url} returned HTTP {exc.code}: {detail}") from None
            except urllib.error.URLError as exc:
                if attempt < 2:
                    time.sleep(2 ** attempt)
                    continue
                raise LLMError(f"could not reach {self.url}: {exc.reason}") from None
        raise LLMError(f"{self.url}: retries exhausted")
