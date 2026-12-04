"""Claude via the official Anthropic SDK.

Current Claude models reject `temperature`, `top_p`, `top_k` and have no seed,
so none are sent; the determinism record says so explicitly. Depth is set with
`effort` instead.

Refusal fallback is on by default (`fallbacks: default`): if the requested
model declines, the API re-runs the request on a fallback model inside the same
call. That changes which model answered, so `model_served` and `fallback_used`
are recorded per call - an experiment that must attribute every answer to one
model should set `fallbacks: null` in its config and treat refusals as results.
"""

from __future__ import annotations

from .client import BackendResponse, LLMConfig, LLMError

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicBackend:
    def __init__(self, config: LLMConfig) -> None:
        try:
            import anthropic
        except ImportError as exc:
            raise LLMError(
                "the anthropic provider needs the SDK: pip install 'brat-ble[llm]'"
            ) from exc
        kwargs = {"timeout": config.timeout, "max_retries": 2}
        key = config.api_key()
        if key:
            kwargs["api_key"] = key
        if config.base_url:
            kwargs["base_url"] = config.base_url
        self.client = anthropic.Anthropic(**kwargs)
        self.config = config

    def call(self, system: str, user: str, schema: dict, schema_name: str) -> BackendResponse:
        c = self.config
        output_config: dict = {"format": {"type": "json_schema", "schema": schema}}
        if c.effort:
            output_config["effort"] = c.effort
        request = dict(
            model=c.model,
            max_tokens=c.max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_config=output_config,
        )
        if c.fallbacks:
            response = self.client.beta.messages.create(
                betas=[FALLBACK_BETA], fallbacks=c.fallbacks, **request
            )
        else:
            response = self.client.messages.create(**request)

        text = next((b.text for b in response.content if b.type == "text"), "")
        usage = response.usage
        iterations = getattr(usage, "iterations", None) or []
        return BackendResponse(
            text=text,
            stop_reason=response.stop_reason,
            model_served=response.model,
            usage={
                "input_tokens": usage.input_tokens or 0,
                "output_tokens": usage.output_tokens or 0,
                "cache_read_input_tokens": getattr(usage, "cache_read_input_tokens", None) or 0,
                "cache_creation_input_tokens": getattr(usage, "cache_creation_input_tokens", None)
                or 0,
            },
            determinism={
                "temperature_sent": None,
                "seed_sent": None,
                "seed_supported": False,
                "note": "Claude accepts no sampling parameters or seed; the cache is the only replay mechanism",
            },
            fallback_used=any(getattr(i, "type", None) == "fallback_message" for i in iterations),
            request_id=getattr(response, "_request_id", None),
        )
