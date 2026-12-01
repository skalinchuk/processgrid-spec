"""The provider-neutral interface of a model."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol

from .jsonvalue import JsonObject, JsonValue

type Role = Literal["user", "assistant"]


@dataclass(frozen=True)
class Message:
    """One turn of a conversation."""

    role: Role
    content: str

    def to_json(self) -> JsonObject:
        """The message as JSON data."""
        return {"role": self.role, "content": self.content}


class AttemptMeter(Protocol):
    """Accounts for the spend of one call, attempt by attempt."""

    def before_attempt(self, body: bytes) -> None:
        """Called before every attempt that a vendor could bill, with the request body; raises
        to refuse the attempt."""
        ...

    def after_status(self, status: int) -> None:
        """Called when an attempt got a response that is not a success."""
        ...

    def lost(self, reason: str) -> None:
        """Called when an attempt got no response."""
        ...


@dataclass(frozen=True)
class CallContext:
    """What a call is about. Never sent to a vendor; a scripted model answers by it.

    ``meter`` is told of every attempt, so that the spend cap covers retries as well.
    """

    task_id: str
    language: str
    round: int
    meter: AttemptMeter | None = None


@dataclass(frozen=True)
class ModelResponse:
    """What a model answered, with the tokens it was billed for.

    ``request`` is the body that was sent, ``raw`` the body that came back: both without any
    header, so neither holds a key.
    """

    text: str
    input_tokens: int
    output_tokens: int
    stop_reason: str | None
    request: JsonValue = None
    raw: JsonValue = None
    attempts: int = 1


class ModelError(Exception):
    """A call that failed for good: a rejected request, or a transient error retried in vain."""

    def __init__(self, message: str, *, status: int | None = None, transient: bool = False) -> None:
        super().__init__(message)
        self.status = status
        self.transient = transient


class Model(Protocol):
    """A model that answers a conversation that ends with a user message."""

    def complete(self, messages: tuple[Message, ...], context: CallContext) -> ModelResponse:
        """Send the conversation and return the answer."""
        ...


def worst_case_input_tokens(messages: tuple[Message, ...]) -> int:
    """An upper bound on the input tokens of a conversation.

    The tokenisers of the vendors encode text as bytes at worst, so no text takes more tokens
    than it has UTF-8 bytes; each message is given 16 more for its framing, and 64 for the
    request.
    """
    return 64 + sum(16 + len(m.content.encode("utf-8")) for m in messages)
