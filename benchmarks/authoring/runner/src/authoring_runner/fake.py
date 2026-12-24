"""A scripted model for tests and dry runs. It calls nothing.

A script is a YAML file::

    default:                      # optional: the answers of every task without its own
      - solution: true
    answers:
      <task-id>:
        <language> | "*":         # the answers of one language, or of every language
          - wrong: misspelt-field # round 0: a wrong solution of the task
          - solution: true        # round 1: the reference solution
          - text: "..."           # a literal answer
          - files: {path: text}   # an answer made of these files
          - error: "..."          # the call fails

The answer of round ``n`` is entry ``n``; later rounds repeat the last entry. Without any entry
the model answers with the reference solution. Tokens are counted as one per four bytes.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from pathlib import Path

import yaml

from .jsonvalue import DataError, JsonObject, JsonValue, as_list, as_object, as_str, to_json
from .model import CallContext, Message, ModelError, ModelResponse
from .tasks import FIRST_REVISION, TaskError, file_block, read_tree, task_directories


class ScriptError(ValueError):
    """A script of the fake model that cannot be used."""


@dataclass(frozen=True)
class FakeScript:
    """The answers of a scripted model."""

    default: tuple[JsonObject, ...]
    answers: dict[str, dict[str, tuple[JsonObject, ...]]]

    @staticmethod
    def parse(value: object) -> FakeScript:
        """Build a script from parsed YAML data."""
        try:
            data = as_object(to_json(value if value is not None else {}), "script")
            default = tuple(
                as_object(a, "default[]") for a in as_list(data.get("default", []), "default")
            )
            answers: dict[str, dict[str, tuple[JsonObject, ...]]] = {}
            for task_id, per_language in as_object(data.get("answers", {}), "answers").items():
                answers[task_id] = {
                    language: tuple(
                        as_object(a, f"answers.{task_id}.{language}[]")
                        for a in as_list(entries, f"answers.{task_id}.{language}")
                    )
                    for language, entries in as_object(per_language, f"answers.{task_id}").items()
                }
        except DataError as error:
            raise ScriptError(str(error)) from error
        return FakeScript(default, answers)

    @staticmethod
    def load(path: Path) -> FakeScript:
        """Read a script file."""
        try:
            return FakeScript.parse(yaml.safe_load(path.read_text(encoding="utf-8")))
        except (OSError, yaml.YAMLError) as error:
            raise ScriptError(f"{path.name}: {error}") from error

    def entry(self, context: CallContext) -> JsonObject:
        """The answer of one call."""
        per_language = self.answers.get(context.task_id, {})
        entries = per_language.get(context.language) or per_language.get("*") or self.default
        if not entries:
            return {"solution": True}
        return entries[min(context.round, len(entries) - 1)]


def _files_text(files: dict[str, str]) -> str:
    return "Here are the files.\n\n" + "\n\n".join(
        file_block(path, text) for path, text in files.items()
    )


class FakeModel:
    """Answers from a script, with the files of the tasks of a revision of the task set."""

    def __init__(self, script: FakeScript, bench: Path, revision: int = FIRST_REVISION) -> None:
        self.script = script
        self.bench = bench
        self.revision = revision
        self.calls: list[CallContext] = []

    def _task_dir(self, task_id: str) -> Path:
        try:
            directory = task_directories(self.bench, self.revision).get(task_id)
        except TaskError as error:
            raise ModelError(f"fake model: {error}") from error
        if directory is None:
            raise ModelError(f"fake model: no task {task_id!r}")
        return directory

    def _answer(self, entry: JsonObject, context: CallContext) -> str:
        if "error" in entry:
            raise ModelError(f"fake model: {entry['error']}")
        if "text" in entry:
            return as_str(entry["text"], "text")
        if "files" in entry:
            files = as_object(entry["files"], "files")
            return _files_text({p: as_str(t, f"files.{p}") for p, t in files.items()})
        task_dir = self._task_dir(context.task_id)
        if "wrong" in entry:
            name = as_str(entry["wrong"], "wrong")
            return _files_text(read_tree(task_dir / "wrong" / name / context.language))
        return _files_text(read_tree(task_dir / "solutions" / context.language))

    def complete(self, messages: tuple[Message, ...], context: CallContext) -> ModelResponse:
        """Answer from the script."""
        self.calls.append(context)
        request: JsonValue = {"messages": [m.to_json() for m in messages]}
        if context.meter is not None:
            # A stand-in for a billable call: it is metered like one attempt.
            context.meter.before_attempt(json.dumps(request).encode("utf-8"))
        try:
            text = self._answer(self.script.entry(context), context)
        except DataError as error:
            raise ModelError(f"fake model: {error}") from error
        return replace(read_fake(request, {"text": text}), request=request)


def read_fake(request: JsonValue, raw: JsonValue) -> ModelResponse:
    """The answer and the tokens of a scripted call, from what was sent and what came back."""
    try:
        messages = as_list(as_object(request, "request").get("messages"), "request.messages")
        sent = sum(
            len(as_str(as_object(m, "messages[]").get("content"), "content").encode("utf-8"))
            for m in messages
        )
        text = as_str(as_object(raw, "response").get("text"), "response.text")
    except DataError as error:
        raise ModelError(f"unexpected response: {error}") from error
    return ModelResponse(
        text=text,
        input_tokens=sent // 4 + 1,
        output_tokens=len(text.encode("utf-8")) // 4 + 1,
        stop_reason="end",
        raw=raw,
    )
