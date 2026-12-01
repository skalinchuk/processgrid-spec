"""Adapters to the HTTP APIs of the vendors, and the transport they share.

Each adapter turns a conversation into the vendor's request body, sends it, and reads the text
and the billed tokens from the response. The key travels only in a header; neither the headers
nor the key are ever part of what an adapter returns, so nothing recorded can hold them.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from typing import Protocol

from .config import ModelConfig, RetryConfig
from .jsonvalue import DataError, JsonObject, JsonValue, as_int, as_list, as_object, as_str
from .model import AttemptMeter, CallContext, Message, ModelError, ModelResponse

TRANSIENT = frozenset({408, 409, 425, 429, 500, 502, 503, 504, 529})
ERROR_BODY_LIMIT = 2000


@dataclass(frozen=True)
class HttpResponse:
    """A response as the transport received it."""

    status: int
    headers: Mapping[str, str]
    body: bytes


class Transport(Protocol):
    """Sends a POST request. Raises ``OSError`` when no response arrives."""

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> HttpResponse:
        """Send ``body`` to ``url`` and return the response, whatever its status."""
        ...


class UrllibTransport:
    """The transport of a real run, on the standard library."""

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> HttpResponse:
        """Send ``body`` to ``url`` and return the response, whatever its status."""
        if not url.startswith(("https://", "http://")):
            raise OSError(f"not an HTTP URL: {url}")
        request = urllib.request.Request(url, data=body, headers=dict(headers), method="POST")  # noqa: S310
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
                return HttpResponse(response.status, dict(response.headers), response.read())
        except urllib.error.HTTPError as error:
            return HttpResponse(error.code, dict(error.headers), error.read())


REDACTED = "[redacted]"


def _written_forms(value: str) -> set[str]:
    """The forms a secret takes in text: as it is, JSON-escaped (with and without non-ASCII
    escapes, as vendors send error bodies) and percent-encoded."""
    forms = {
        value,
        json.dumps(value)[1:-1],
        json.dumps(value, ensure_ascii=False)[1:-1],
        urllib.parse.quote(value, safe=""),
        urllib.parse.quote_plus(value, safe=""),
    }
    return {form for form in forms if form}


class Secrets:
    """Values that must never be written anywhere, and their removal from text and data."""

    def __init__(self) -> None:
        self._forms: set[str] = set()

    def add(self, value: str) -> None:
        """Remember a secret value."""
        if value:
            self._forms |= _written_forms(value)

    def redact(self, text: str) -> str:
        """``text`` with every form of every secret value replaced, the longest first."""
        for form in sorted(self._forms, key=len, reverse=True):
            text = text.replace(form, REDACTED)
        return text

    def redact_value(self, value: JsonValue) -> JsonValue:
        """JSON data with every string redacted, object keys included, at any depth.

        This works on the decoded strings, before serialisation, so the escaping of JSON
        cannot hide a secret from it.
        """
        if isinstance(value, str):
            return self.redact(value)
        if isinstance(value, list):
            return [self.redact_value(item) for item in value]
        if isinstance(value, dict):
            return {self.redact(key): self.redact_value(item) for key, item in value.items()}
        return value

    def leaks(self, text: str) -> bool:
        """Whether ``text`` holds any form of any secret value."""
        return any(form in text for form in self._forms)


def _retry_after(headers: Mapping[str, str]) -> float | None:
    for name, value in headers.items():
        if name.lower() == "retry-after":
            try:
                return max(0.0, float(value))
            except ValueError:
                return None
    return None


@dataclass
class HttpClient:
    """Posts JSON and retries transient failures with exponential back-off."""

    transport: Transport
    retry: RetryConfig
    timeout_s: float
    secrets: Secrets
    sleep: Callable[[float], None] = time.sleep

    def post_json(
        self,
        url: str,
        headers: Mapping[str, str],
        body: JsonObject,
        meter: AttemptMeter | None = None,
    ) -> tuple[JsonObject, int]:
        """The parsed response body and the number of attempts it took.

        ``meter`` is called before every attempt, retries included, and told how it ended.
        """
        data = json.dumps(body).encode("utf-8")
        all_headers = {"content-type": "application/json", **headers}
        failure = ""
        for attempt in range(1, self.retry.attempts + 1):
            delay = min(self.retry.max_delay_s, self.retry.initial_delay_s * 2 ** (attempt - 1))
            if meter is not None:
                meter.before_attempt(data)
            try:
                response = self.transport.post(url, all_headers, data, self.timeout_s)
            except OSError as error:
                failure = f"no response: {type(error).__name__}: {error}"
                if meter is not None:
                    meter.lost(self.secrets.redact(failure))
            else:
                if meter is not None and not 200 <= response.status < 300:
                    meter.after_status(response.status)
                if 200 <= response.status < 300:
                    try:
                        parsed = as_object(json.loads(response.body), "response")
                    except (ValueError, DataError) as error:
                        raise ModelError(
                            f"the response is not a JSON object: {error}",
                            status=response.status,
                        ) from error
                    return parsed, attempt
                # Redacted before it is cut, so that the cut cannot leave part of a key.
                text = self.secrets.redact(response.body.decode("utf-8", "replace"))
                failure = f"HTTP {response.status}: {text[:ERROR_BODY_LIMIT]}"
                if response.status not in TRANSIENT:
                    raise ModelError(self.secrets.redact(failure), status=response.status)
                waited = _retry_after(response.headers)
                if waited is not None:
                    delay = min(self.retry.max_delay_s, waited)
            if attempt < self.retry.attempts:
                self.sleep(delay)
        raise ModelError(
            self.secrets.redact(f"gave up after {self.retry.attempts} attempts: {failure}"),
            transient=True,
        )


def _usage_int(data: JsonObject, key: str, where: str) -> int:
    value = data.get(key)
    return 0 if value is None else as_int(value, f"{where}.{key}")


def _answer(raw: JsonObject, text: str, tokens: tuple[int, int], stop: JsonValue) -> ModelResponse:
    return ModelResponse(
        text=text,
        input_tokens=tokens[0],
        output_tokens=tokens[1],
        stop_reason=stop if isinstance(stop, str) else None,
        raw=raw,
    )


def read_anthropic(raw: JsonObject) -> ModelResponse:
    """The answer and the billed tokens of a response body of the Messages API."""
    try:
        blocks = as_list(raw.get("content"), "content")
        text = "".join(
            as_str(block.get("text"), "content[].text")
            for block in (as_object(b, "content[]") for b in blocks)
            if block.get("type") == "text"
        )
        usage = as_object(raw.get("usage"), "usage")
        input_tokens = (
            _usage_int(usage, "input_tokens", "usage")
            + _usage_int(usage, "cache_creation_input_tokens", "usage")
            + _usage_int(usage, "cache_read_input_tokens", "usage")
        )
        output_tokens = _usage_int(usage, "output_tokens", "usage")
    except DataError as error:
        raise ModelError(f"unexpected response: {error}") from error
    return _answer(raw, text, (input_tokens, output_tokens), raw.get("stop_reason"))


def read_openai(raw: JsonObject) -> ModelResponse:
    """The answer and the billed tokens of a response body of the Chat Completions API."""
    try:
        choices = as_list(raw.get("choices"), "choices")
        choice = as_object(choices[0], "choices[0]") if choices else {}
        message = as_object(choice.get("message", {}), "choices[0].message")
        content = message.get("content")
        text = "" if content is None else as_str(content, "choices[0].message.content")
        usage = as_object(raw.get("usage"), "usage")
        input_tokens = _usage_int(usage, "prompt_tokens", "usage")
        output_tokens = _usage_int(usage, "completion_tokens", "usage")
    except DataError as error:
        raise ModelError(f"unexpected response: {error}") from error
    return _answer(raw, text, (input_tokens, output_tokens), choice.get("finish_reason"))


def read_google(raw: JsonObject) -> ModelResponse:
    """The answer and the billed tokens of a response body of ``generateContent``."""
    try:
        candidates = as_list(raw.get("candidates", []), "candidates")
        text = ""
        stop: JsonValue = None
        if candidates:
            candidate = as_object(candidates[0], "candidates[0]")
            stop = candidate.get("finishReason")
            content = as_object(candidate.get("content", {}), "candidates[0].content")
            for part in as_list(content.get("parts", []), "parts"):
                item = as_object(part, "parts[]")
                if not item.get("thought") and "text" in item:
                    text += as_str(item.get("text"), "parts[].text")
        usage = as_object(raw.get("usageMetadata"), "usageMetadata")
        input_tokens = _usage_int(usage, "promptTokenCount", "usageMetadata")
        output_tokens = _usage_int(usage, "candidatesTokenCount", "usageMetadata") + _usage_int(
            usage, "thoughtsTokenCount", "usageMetadata"
        )
    except DataError as error:
        raise ModelError(f"unexpected response: {error}") from error
    return _answer(raw, text, (input_tokens, output_tokens), stop)


class AnthropicModel:
    """The Messages API of Anthropic."""

    def __init__(self, config: ModelConfig, key: str, client: HttpClient) -> None:
        self.config = config
        self._key = key
        self.client = client
        self.url = (config.base_url or "https://api.anthropic.com") + "/v1/messages"

    def complete(self, messages: tuple[Message, ...], context: CallContext) -> ModelResponse:
        """Send the conversation and return the answer."""
        body: JsonObject = {
            **self.config.params,
            "model": self.config.model,
            "max_tokens": self.config.max_output_tokens,
            "messages": [m.to_json() for m in messages],
        }
        headers = {"x-api-key": self._key, "anthropic-version": "2023-06-01"}
        raw, attempts = self.client.post_json(self.url, headers, body, context.meter)
        return replace(read_anthropic(raw), request=body, attempts=attempts)


class OpenAIModel:
    """The Chat Completions API of OpenAI."""

    def __init__(self, config: ModelConfig, key: str, client: HttpClient) -> None:
        self.config = config
        self._key = key
        self.client = client
        self.url = (config.base_url or "https://api.openai.com") + "/v1/chat/completions"

    def complete(self, messages: tuple[Message, ...], context: CallContext) -> ModelResponse:
        """Send the conversation and return the answer."""
        body: JsonObject = {
            **self.config.params,
            "model": self.config.model,
            "max_completion_tokens": self.config.max_output_tokens,
            "messages": [m.to_json() for m in messages],
        }
        headers = {"authorization": f"Bearer {self._key}"}
        raw, attempts = self.client.post_json(self.url, headers, body, context.meter)
        return replace(read_openai(raw), request=body, attempts=attempts)


class GoogleModel:
    """The ``generateContent`` method of the Gemini API."""

    def __init__(self, config: ModelConfig, key: str, client: HttpClient) -> None:
        self.config = config
        self._key = key
        self.client = client
        base = config.base_url or "https://generativelanguage.googleapis.com"
        self.url = f"{base}/v1beta/models/{config.model}:generateContent"

    def complete(self, messages: tuple[Message, ...], context: CallContext) -> ModelResponse:
        """Send the conversation and return the answer."""
        generation: JsonValue = self.config.params.get("generationConfig", {})
        generation_config: JsonObject = {
            **(generation if isinstance(generation, dict) else {}),
            "maxOutputTokens": self.config.max_output_tokens,
        }
        body: JsonObject = {
            **self.config.params,
            "contents": [
                {
                    "role": "model" if m.role == "assistant" else "user",
                    "parts": [{"text": m.content}],
                }
                for m in messages
            ],
            "generationConfig": generation_config,
        }
        headers = {"x-goog-api-key": self._key}
        raw, attempts = self.client.post_json(self.url, headers, body, context.meter)
        return replace(read_google(raw), request=body, attempts=attempts)


READERS: dict[str, Callable[[JsonObject], ModelResponse]] = {
    "anthropic": read_anthropic,
    "openai": read_openai,
    "google": read_google,
}
"""How the answer of each provider is read from a response body: by a run and by re-scoring."""

ADAPTERS: dict[str, type[AnthropicModel | OpenAIModel | GoogleModel]] = {
    "anthropic": AnthropicModel,
    "openai": OpenAIModel,
    "google": GoogleModel,
}
