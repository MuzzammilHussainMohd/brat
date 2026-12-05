"""LLM layer: cache semantics, validation retries, both backends, run folders.

No network and no API key: backends are exercised against a fake SDK client
and a real local HTTP server.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace

import pytest

from brat.learn.llm import (
    LLMClient,
    LLMConfig,
    LLMError,
    LLMOutputError,
    LLMRefusal,
    ResponseCache,
    request_hash,
)
from brat.learn.llm.client import BackendResponse
from brat.learn.runs import Run

SCHEMA = {
    "type": "object",
    "properties": {"cmd": {"type": "integer"}, "name": {"type": "string"}},
    "required": ["cmd", "name"],
    "additionalProperties": False,
}


class FakeBackend:
    def __init__(self, *texts, stop="end_turn"):
        self.texts = list(texts)
        self.stop = stop
        self.prompts = []

    def call(self, system, user, schema, schema_name):
        self.prompts.append(user)
        return BackendResponse(
            text=self.texts.pop(0),
            stop_reason=self.stop,
            model_served="fake-1",
            usage={"input_tokens": 100, "output_tokens": 20},
            determinism={"seed_supported": False},
        )


@pytest.fixture
def config():
    return LLMConfig(
        provider="anthropic",
        model="claude-opus-5-5",
        price_input_per_mtok=4.0,
        price_output_per_mtok=20.0,
    )


def test_valid_output_is_returned_cached_and_replayed(config, tmp_path):
    cache = ResponseCache(tmp_path)
    first = LLMClient(config, cache=cache, backend=FakeBackend('{"cmd": 48, "name": "STATUS"}'))
    result = first.complete("t", "sys", "user", SCHEMA)
    assert result.data == {"cmd": 48, "name": "STATUS"}
    assert result.final.cost_usd == pytest.approx((100 * 4 + 20 * 20) / 1e6)

    replay = LLMClient(config, cache=cache, backend=FakeBackend())  # would fail if called
    again = replay.complete("t", "sys", "user", SCHEMA)
    assert again.data == result.data and again.final.cached


def test_run_index_makes_repeats_real_calls(config, tmp_path):
    cache = ResponseCache(tmp_path)
    backend = FakeBackend('{"cmd": 1, "name": "a"}', '{"cmd": 1, "name": "b"}')
    client = LLMClient(config, cache=cache, backend=backend)
    a = client.complete("t", "s", "u", SCHEMA, run_index=0)
    b = client.complete("t", "s", "u", SCHEMA, run_index=1)
    assert (a.data["name"], b.data["name"]) == ("a", "b")
    assert request_hash(config, "s", "u", SCHEMA, 0) != request_hash(config, "s", "u", SCHEMA, 1)


def test_no_cache_means_every_call_is_fresh(config):
    backend = FakeBackend('{"cmd": 1, "name": "a"}', '{"cmd": 1, "name": "b"}')
    client = LLMClient(config, cache=None, backend=backend)
    assert client.complete("t", "s", "u", SCHEMA).data["name"] == "a"
    assert client.complete("t", "s", "u", SCHEMA).data["name"] == "b"


def test_cache_key_tracks_everything_that_changes_the_answer(config):
    base = request_hash(config, "s", "u", SCHEMA, 0)
    other_model = LLMConfig(provider="anthropic", model="claude-sonnet-5-5")
    assert request_hash(other_model, "s", "u", SCHEMA, 0) != base
    assert request_hash(config, "s", "u2", SCHEMA, 0) != base
    cheaper = LLMConfig(provider="anthropic", model="claude-opus-5-5", price_input_per_mtok=1.0)
    assert request_hash(cheaper, "s", "u", SCHEMA, 0) == base  # price cannot change output


def test_invalid_output_is_retried_with_the_reason(config):
    backend = FakeBackend("not json", '{"cmd": "x", "name": "a"}', '{"cmd": 3, "name": "ok"}')
    logged = []
    result = LLMClient(config, backend=backend, log=logged.append).complete("t", "s", "u", SCHEMA)
    assert result.data["cmd"] == 3
    assert [r.valid for r in logged] == [False, False, True]
    assert "not valid JSON" in backend.prompts[1]
    assert "cmd" in backend.prompts[2] and "rejected" in backend.prompts[2]


def test_gives_up_after_max_attempts(config):
    config.max_attempts = 2
    with pytest.raises(LLMOutputError, match="2 attempt"):
        LLMClient(config, backend=FakeBackend("{}", "{}")).complete("t", "s", "u", SCHEMA)


def test_truncated_output_is_not_accepted(config):
    config.max_attempts = 1
    backend = FakeBackend('{"cmd": 1, "name": "a"}', stop="max_tokens")
    with pytest.raises(LLMOutputError, match="max_tokens"):
        LLMClient(config, backend=backend).complete("t", "s", "u", SCHEMA)


def test_refusal_is_logged_and_raised_not_retried(config):
    logged = []
    backend = FakeBackend("", stop="refusal")
    with pytest.raises(LLMRefusal):
        LLMClient(config, backend=backend, log=logged.append).complete("t", "s", "u", SCHEMA)
    assert len(logged) == 1 and logged[0].error == "refusal"


def test_config_validation(tmp_path):
    with pytest.raises(LLMError, match="provider"):
        LLMConfig(provider="carrier-pigeon", model="x")
    with pytest.raises(LLMError, match="base_url"):
        LLMConfig(provider="openai_compatible", model="x")
    path = tmp_path / "c.yaml"
    path.write_text("llm:\n  provider: anthropic\n  model: claude-opus-5-5\n  effort: high\n")
    assert LLMConfig.load(path).effort == "high"
    path.write_text("llm:\n  provider: anthropic\n  model: m\n  temprature: 0\n")
    with pytest.raises(LLMError, match="unknown"):
        LLMConfig.load(path)


# -- anthropic backend ---------------------------------------------------------


def _fake_anthropic(monkeypatch, stop="end_turn", fell_back=False):
    calls = {}

    def create(**kwargs):
        calls.update(kwargs)
        iterations = [SimpleNamespace(type="fallback_message")] if fell_back else []
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text='{"cmd": 1, "name": "a"}')],
            stop_reason=stop,
            model="claude-opus-4-8" if fell_back else "claude-opus-5-5",
            usage=SimpleNamespace(
                input_tokens=10,
                output_tokens=5,
                cache_read_input_tokens=0,
                cache_creation_input_tokens=0,
                iterations=iterations,
            ),
            _request_id="req_1",
        )

    fake_client = SimpleNamespace(
        messages=SimpleNamespace(create=create),
        beta=SimpleNamespace(messages=SimpleNamespace(create=create)),
    )
    import anthropic

    monkeypatch.setattr(anthropic, "Anthropic", lambda **kw: fake_client)
    return calls


def test_anthropic_request_shape(monkeypatch, config):
    from brat.learn.llm.anthropic_backend import AnthropicBackend

    calls = _fake_anthropic(monkeypatch)
    response = AnthropicBackend(config).call("sys", "user", SCHEMA, "result")
    assert calls["output_config"] == {
        "format": {"type": "json_schema", "schema": SCHEMA},
        "effort": "high",
    }
    assert calls["fallbacks"] == "default" and calls["betas"] == ["server-side-fallback-2026-07-01"]
    assert "temperature" not in calls and "seed" not in calls
    assert response.determinism["seed_supported"] is False
    assert response.model_served == "claude-opus-5-5" and not response.fallback_used


def test_anthropic_records_when_a_fallback_model_answered(monkeypatch, config):
    from brat.learn.llm.anthropic_backend import AnthropicBackend

    _fake_anthropic(monkeypatch, fell_back=True)
    response = AnthropicBackend(config).call("s", "u", SCHEMA, "r")
    assert response.fallback_used and response.model_served == "claude-opus-4-8"


def test_anthropic_without_fallbacks_uses_the_plain_endpoint(monkeypatch, config):
    from brat.learn.llm.anthropic_backend import AnthropicBackend

    config.fallbacks = None
    calls = _fake_anthropic(monkeypatch)
    AnthropicBackend(config).call("s", "u", SCHEMA, "r")
    assert "fallbacks" not in calls and "betas" not in calls


# -- openai-compatible backend (real HTTP, local server) ----------------------


class _Handler(BaseHTTPRequestHandler):
    requests: list = []
    failures_left = 0

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).requests.append(
            {"path": self.path, "auth": self.headers.get("Authorization"), "body": body}
        )
        if type(self).failures_left:
            type(self).failures_left -= 1
            self.send_response(503)
            self.end_headers()
            self.wfile.write(b"busy")
            return
        payload = {
            "id": "cmpl-1",
            "model": body["model"],
            "system_fingerprint": "fp_abc",
            "choices": [
                {"message": {"content": '{"cmd": 2, "name": "b"}'}, "finish_reason": "stop"}
            ],
            "usage": {"prompt_tokens": 7, "completion_tokens": 3},
        }
        data = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


@pytest.fixture
def server():
    _Handler.requests = []
    _Handler.failures_left = 0
    httpd = HTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_port}/v1"
    httpd.shutdown()


def test_openai_compatible_round_trip(server, monkeypatch):
    monkeypatch.setenv("LOCAL_KEY", "sk-test")
    config = LLMConfig(
        provider="openai_compatible",
        model="open-model",
        base_url=server,
        api_key_env="LOCAL_KEY",
        temperature=0.0,
        seed=42,
    )
    result = LLMClient(config).complete("t", "sys", "user", SCHEMA, schema_name="msg")
    sent = _Handler.requests[0]
    assert sent["path"] == "/v1/chat/completions" and sent["auth"] == "Bearer sk-test"
    assert sent["body"]["seed"] == 42 and sent["body"]["temperature"] == 0.0
    assert sent["body"]["response_format"]["json_schema"]["name"] == "msg"
    assert result.data == {"cmd": 2, "name": "b"}
    assert result.final.determinism["system_fingerprint"] == "fp_abc"
    assert result.final.usage == {"input_tokens": 7, "output_tokens": 3}


def test_openai_compatible_omits_unset_sampling_and_retries_503(server, monkeypatch):
    monkeypatch.setattr("brat.learn.llm.openai_compat.time.sleep", lambda s: None)
    _Handler.failures_left = 1
    config = LLMConfig(provider="openai_compatible", model="m", base_url=server, json_mode="object")
    LLMClient(config).complete("t", "s", "u", SCHEMA)
    body = _Handler.requests[-1]["body"]
    assert len(_Handler.requests) == 2
    assert "seed" not in body and "temperature" not in body
    assert body["response_format"] == {"type": "json_object"}


def test_openai_compatible_reports_http_errors(server, monkeypatch):
    monkeypatch.setattr("brat.learn.llm.openai_compat.time.sleep", lambda s: None)
    _Handler.failures_left = 5
    config = LLMConfig(provider="openai_compatible", model="m", base_url=server)
    with pytest.raises(LLMError, match="HTTP 503"):
        LLMClient(config).complete("t", "s", "u", SCHEMA)


# -- run folders -----------------------------------------------------------------


def test_run_folder_records_inputs_calls_and_totals(tmp_path, config):
    evidence = tmp_path / "trace.jsonl"
    evidence.write_text("{}\n")
    run = Run(
        tmp_path / "runs",
        "glucosense",
        {"llm": config.identity()},
        {"trace": evidence},
        run_index=2,
    )
    client = LLMClient(
        config,
        cache=ResponseCache(tmp_path / "cache"),
        backend=FakeBackend('{"cmd": 1, "name": "a"}'),
        log=run.log_call,
    )
    client.complete("t", "s", "u", SCHEMA)
    client.complete("t", "s", "u", SCHEMA)  # cache hit: logged, not billed
    run.finish()

    manifest = json.loads((run.dir / "manifest.json").read_text())
    assert run.dir.name.endswith("-r2")
    assert manifest["inputs"]["trace"]["sha256"] and manifest["status"] == "ok"
    assert manifest["totals"]["calls"] == 2 and manifest["totals"]["cached_calls"] == 1
    assert manifest["totals"]["input_tokens"] == 100
    assert manifest["totals"]["cost_usd"] == pytest.approx(0.0008)
    lines = (run.dir / "llm_calls.jsonl").read_text().splitlines()
    assert [json.loads(line)["cached"] for line in lines] == [False, True]


def test_unknown_price_makes_total_cost_unknown(tmp_path):
    config = LLMConfig(provider="anthropic", model="m")
    run = Run(tmp_path, "x", {})
    LLMClient(config, backend=FakeBackend('{"cmd": 1, "name": "a"}'), log=run.log_call).complete(
        "t", "s", "u", SCHEMA
    )
    run.finish()
    assert json.loads((run.dir / "manifest.json").read_text())["totals"]["cost_usd"] is None
