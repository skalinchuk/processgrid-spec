"""The vendor adapters, the retry of transient errors and the HTTP transport. Nothing leaves
the machine: a stub transport answers, or a local server for the real transport."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from authoring_runner.config import ConfigError, ModelConfig, Price, RetryConfig, parse_config
from authoring_runner.jsonvalue import JsonObject, JsonValue, as_object
from authoring_runner.model import CallContext, Message, ModelError
from authoring_runner.providers import (
    ERROR_BODY_LIMIT,
    AnthropicModel,
    GoogleModel,
    HttpClient,
    HttpResponse,
    OpenAIModel,
    Secrets,
    UrllibTransport,
)
from authoring_runner.registry import build_model

KEY = "test-key-0123456789"
CONTEXT = CallContext("t", "cel", 0)
MESSAGES = (Message("user", "write it"), Message("assistant", "a"), Message("user", "again"))


@dataclass
class StubTransport:
    """Answers each POST with the next of its responses and keeps what was sent."""

    responses: list[HttpResponse | OSError]
    sent: list[tuple[str, dict[str, str], JsonObject]] = field(
        default_factory=list[tuple[str, dict[str, str], JsonObject]]
    )

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> HttpResponse:
        del timeout
        self.sent.append((url, dict(headers), as_object(json.loads(body), "body")))
        answer = self.responses.pop(0)
        if isinstance(answer, OSError):
            raise answer
        return answer


def ok(body: JsonValue) -> HttpResponse:
    return HttpResponse(200, {}, json.dumps(body).encode())


def model_config(provider: str, **changes: object) -> ModelConfig:
    values: dict[str, object] = {
        "name": "m",
        "provider": provider,
        "model": "model-id",
        "tier": "frontier",
        "key_env": "KEY",
        "price": Price(1.0, 2.0),
        "max_output_tokens": 500,
        **changes,
    }
    return ModelConfig(**values)  # type: ignore[arg-type]


def client(transport: StubTransport, attempts: int = 3) -> tuple[HttpClient, list[float]]:
    slept: list[float] = []
    secrets = Secrets()
    secrets.add(KEY)
    return (
        HttpClient(transport, RetryConfig(attempts, 1.0, 5.0), 10.0, secrets, slept.append),
        slept,
    )


def test_anthropic_request_and_response() -> None:
    transport = StubTransport(
        [
            ok(
                {
                    "content": [
                        {"type": "thinking", "thinking": "..."},
                        {"type": "text", "text": "hello "},
                        {"type": "text", "text": "world"},
                    ],
                    "usage": {"input_tokens": 10, "output_tokens": 4, "cache_read_input_tokens": 2},
                    "stop_reason": "end_turn",
                }
            )
        ]
    )
    http, _ = client(transport)
    model = AnthropicModel(model_config("anthropic", params={"temperature": 0}), KEY, http)
    response = model.complete(MESSAGES, CONTEXT)
    assert (response.text, response.input_tokens, response.output_tokens) == ("hello world", 12, 4)
    assert response.stop_reason == "end_turn"
    url, headers, body = transport.sent[0]
    assert url == "https://api.anthropic.com/v1/messages"
    assert headers["x-api-key"] == KEY
    assert body["max_tokens"] == 500
    assert body["temperature"] == 0
    assert body["messages"] == [m.to_json() for m in MESSAGES]
    assert KEY not in json.dumps(response.request) + json.dumps(response.raw)


def test_openai_request_and_response() -> None:
    transport = StubTransport(
        [
            ok(
                {
                    "choices": [{"message": {"content": "x"}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 7, "completion_tokens": 3},
                }
            ),
            ok({"choices": [{"message": {"content": None}}], "usage": {}}),
        ]
    )
    http, _ = client(transport)
    model = OpenAIModel(model_config("openai", base_url="http://local"), KEY, http)
    response = model.complete(MESSAGES, CONTEXT)
    assert (response.text, response.input_tokens, response.output_tokens) == ("x", 7, 3)
    url, headers, body = transport.sent[0]
    assert url == "http://local/v1/chat/completions"
    assert headers["authorization"] == f"Bearer {KEY}"
    assert body["max_completion_tokens"] == 500
    empty = model.complete(MESSAGES, CONTEXT)
    assert (empty.text, empty.stop_reason, empty.output_tokens) == ("", None, 0)


def test_google_request_and_response() -> None:
    transport = StubTransport(
        [
            ok(
                {
                    "candidates": [
                        {
                            "content": {
                                "parts": [{"text": "plan", "thought": True}, {"text": "answer"}]
                            },
                            "finishReason": "STOP",
                        }
                    ],
                    "usageMetadata": {
                        "promptTokenCount": 9,
                        "candidatesTokenCount": 2,
                        "thoughtsTokenCount": 5,
                    },
                }
            ),
            ok({"usageMetadata": {"promptTokenCount": 9}}),
        ]
    )
    http, _ = client(transport)
    config = model_config("google", params={"generationConfig": {"temperature": 0}})
    model = GoogleModel(config, KEY, http)
    response = model.complete(MESSAGES, CONTEXT)
    assert (response.text, response.input_tokens, response.output_tokens) == ("answer", 9, 7)
    assert response.stop_reason == "STOP"
    url, headers, body = transport.sent[0]
    assert url.endswith("/v1beta/models/model-id:generateContent")
    assert KEY not in url
    assert headers["x-goog-api-key"] == KEY
    assert body["generationConfig"] == {"temperature": 0, "maxOutputTokens": 500}
    assert body["contents"] == [
        {"role": "user", "parts": [{"text": "write it"}]},
        {"role": "model", "parts": [{"text": "a"}]},
        {"role": "user", "parts": [{"text": "again"}]},
    ]
    blocked = model.complete(MESSAGES, CONTEXT)
    assert (blocked.text, blocked.output_tokens) == ("", 0)


@pytest.mark.parametrize(
    ("adapter", "provider"),
    [(AnthropicModel, "anthropic"), (OpenAIModel, "openai"), (GoogleModel, "google")],
)
def test_unexpected_responses_are_errors(
    adapter: type[AnthropicModel | OpenAIModel | GoogleModel], provider: str
) -> None:
    transport = StubTransport([ok({"content": 1, "choices": 1, "candidates": 1})])
    http, _ = client(transport)
    with pytest.raises(ModelError, match="unexpected response"):
        adapter(model_config(provider), KEY, http).complete(MESSAGES, CONTEXT)


def test_transient_errors_are_retried_with_back_off() -> None:
    transport = StubTransport(
        [
            HttpResponse(429, {"Retry-After": "3"}, b"slow down"),
            OSError("connection reset"),
            HttpResponse(529, {"retry-after": "soon"}, b"overloaded"),
            ok({"ok": True}),
        ]
    )
    http, slept = client(transport, attempts=4)
    body, attempts = http.post_json("http://x", {}, {})
    assert (body, attempts) == ({"ok": True}, 4)
    assert slept == [3.0, 2.0, 4.0]


def test_retries_give_up_and_errors_hold_no_key() -> None:
    transport = StubTransport([HttpResponse(503, {}, f"echo {KEY}".encode())] * 2)
    http, slept = client(transport, attempts=2)
    with pytest.raises(ModelError) as caught:
        http.post_json("http://x", {}, {})
    assert caught.value.transient
    assert KEY not in str(caught.value)
    assert "[redacted]" in str(caught.value)
    assert slept == [1.0]


def test_rejected_and_unreadable_responses_fail_at_once() -> None:
    transport = StubTransport(
        [HttpResponse(401, {}, f"bad key {KEY}".encode()), HttpResponse(200, {}, b"[1]")]
    )
    http, slept = client(transport)
    with pytest.raises(ModelError) as caught:
        http.post_json("http://x", {}, {})
    assert caught.value.status == 401
    assert not caught.value.transient
    assert KEY not in str(caught.value)
    with pytest.raises(ModelError, match="not a JSON object"):
        http.post_json("http://x", {}, {})
    assert slept == []


class _Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        length = int(self.headers["content-length"])
        body = json.loads(self.rfile.read(length))
        status = 200 if self.path == "/ok" else 500
        payload = json.dumps({"echo": body, "key": self.headers.get("x-api-key")}).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format: str, *args: object) -> None:
        del format, args


@pytest.fixture
def server() -> Iterator[str]:
    httpd = HTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def test_urllib_transport(server: str) -> None:
    transport = UrllibTransport()
    response = transport.post(f"{server}/ok", {"x-api-key": "k"}, b'{"a": 1}', 5)
    assert response.status == 200
    assert json.loads(response.body) == {"echo": {"a": 1}, "key": "k"}
    failed = transport.post(f"{server}/fail", {}, b"{}", 5)
    assert failed.status == 500
    with pytest.raises(OSError, match="not an HTTP URL"):
        transport.post("file:///etc/passwd", {}, b"", 5)


def test_build_model_reads_the_named_variable(tmp_path: Path) -> None:
    config = parse_config(
        {
            "spend_cap_usd": 1,
            "models": [
                {
                    "name": "a",
                    "provider": "anthropic",
                    "model": "id",
                    "tier": "frontier",
                    "key_env": "MY_KEY",
                    "price": {"input_per_million": 1, "output_per_million": 1},
                },
                {
                    "name": "f",
                    "provider": "fake",
                    "model": "id",
                    "tier": "small",
                    "script": "missing.yaml",
                },
            ],
        },
        tmp_path,
    )
    secrets = Secrets()
    model = build_model(
        config, config.models[0], env={"MY_KEY": KEY}, secrets=secrets, bench=tmp_path
    )
    assert isinstance(model, AnthropicModel)
    assert secrets.redact(f"x{KEY}x") == "x[redacted]x"
    with pytest.raises(ConfigError, match="MY_KEY is not set"):
        build_model(config, config.models[0], env={}, secrets=secrets, bench=tmp_path)
    with pytest.raises(ConfigError, match="model f"):
        build_model(config, config.models[1], env={}, secrets=secrets, bench=tmp_path)


AWKWARD = [
    'sk-test"quote-0123456789',
    "sk-test\\back-0123456789",
    "sk-test\x01ctl-0123456789",
    "sk-tést-ключ-0123456789",
    "sk-test-\U0001d11e-0123456789",
]


@pytest.mark.parametrize("key", AWKWARD)
def test_error_messages_hold_no_escaped_or_truncated_key(key: str) -> None:
    secrets = Secrets()
    secrets.add(key)
    padding = "x" * (ERROR_BODY_LIMIT - 20)
    transport = StubTransport(
        [
            HttpResponse(401, {}, json.dumps({"error": f"invalid key {key}"}).encode()),
            HttpResponse(503, {}, json.dumps({"error": f"{padding}{key}"}).encode()),
        ]
    )
    http = HttpClient(transport, RetryConfig(1, 0.0, 0.0), 10.0, secrets, lambda _: None)
    forms = (key, json.dumps(key)[1:-1], json.dumps(key, ensure_ascii=False)[1:-1])
    for _ in range(2):
        with pytest.raises(ModelError) as caught:
            http.post_json("http://x", {}, {})
        message = str(caught.value)
        assert all(form not in message for form in forms)
        assert all(form[:10] not in message for form in forms)
        assert "[redact" in message  # the cut of a long body may fall inside the marker


def test_secrets_redact_values_and_keys_recursively() -> None:
    secrets = Secrets()
    secrets.add('a"b-secret')
    secrets.add("")
    value: JsonValue = {'a"b-secret': ['x a"b-secret y', 1, None, {"k": 'a"b-secret'}]}
    assert secrets.redact_value(value) == {
        "[redacted]": ["x [redacted] y", 1, None, {"k": "[redacted]"}]
    }
    assert secrets.leaks('{"v": "a\\"b-secret"}')
    assert not secrets.leaks("nothing here")
