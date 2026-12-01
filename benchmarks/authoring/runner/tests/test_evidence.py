"""Re-scoring reads every answer and token count from the recorded response bodies."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from authoring_runner.evidence import read_answer
from authoring_runner.jsonvalue import JsonObject, JsonValue, as_list, as_object, read_json
from authoring_runner.model import ModelError
from authoring_runner.tasks import file_block, read_tree

from .conftest import FIXTURE_BENCH, StubChecker, write_config
from .test_providers import StubTransport, ok
from .test_run import run_cli, setup_run

SOLUTION = FIXTURE_BENCH / "tasks" / "create" / "route-sample" / "solutions" / "cel"
ANSWER = "\n\n".join(file_block(p, t) for p, t in read_tree(SOLUTION).items())
PRICE = {"input_per_million": 1.0, "output_per_million": 1.0}
KEYS = {"KEY_A": "sk-a", "KEY_B": "sk-b", "KEY_C": "sk-c"}
RESPONSES: dict[str, JsonObject] = {
    "anthropic": {
        "content": [{"type": "text", "text": ANSWER}],
        "usage": {"input_tokens": 100, "output_tokens": 20},
        "stop_reason": "end_turn",
    },
    "openai": {
        "choices": [{"message": {"content": ANSWER}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 100, "completion_tokens": 20},
    },
    "google": {
        "candidates": [{"content": {"parts": [{"text": ANSWER}]}, "finishReason": "STOP"}],
        "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 20},
    },
}
# Where each provider keeps the answer and the output tokens in its response body.
RAW_ANSWER: dict[str, Callable[[JsonObject, str], None]] = {
    "anthropic": lambda r, t: as_object(as_list(r["content"], "c")[0], "b").update(text=t),
    "openai": lambda r, t: as_object(
        as_object(as_list(r["choices"], "c")[0], "c")["message"], "m"
    ).update(content=t),
    "google": lambda r, t: as_object(
        as_list(
            as_object(as_object(as_list(r["candidates"], "c")[0], "c")["content"], "c")["parts"],
            "p",
        )[0],
        "p",
    ).update(text=t),
}
RAW_OUTPUT: dict[str, Callable[[JsonObject], None]] = {
    "anthropic": lambda r: as_object(r["usage"], "u").update(output_tokens=21),
    "openai": lambda r: as_object(r["usage"], "u").update(completion_tokens=21),
    "google": lambda r: as_object(r["usageMetadata"], "u").update(candidatesTokenCount=21),
}


def vendor_run(tmp_path: Path, bench: Path) -> Path:
    """A recorded run of one task with a model of each vendor, every answer solving it."""
    models: list[dict[str, object]] = [
        {
            "name": p,
            "provider": p,
            "model": f"{p}-id",
            "tier": "frontier",
            "key_env": k,
            "price": PRICE,
        }
        for p, k in (("anthropic", "KEY_A"), ("openai", "KEY_B"), ("google", "KEY_C"))
    ]
    config = write_config(tmp_path / "conf", models, languages=["cel"], correction_rounds=1)
    transport = StubTransport([ok(RESPONSES[p]) for p in ("anthropic", "openai", "google")])
    results = tmp_path / "results"
    code, _, err = run_cli(
        "run", "--config", str(config), "--bench", str(bench), "--results", str(results),
        "--task", "route-sample", check=StubChecker(), env=KEYS, transport=transport,
    )  # fmt: skip
    assert code == 0, err
    return results


def round_file(results: Path, model: str) -> Path:
    return results / "recordings" / "route-sample" / model / "cel" / "round-0.json"


def edit(path: Path, change: Callable[[JsonObject], None]) -> None:
    record = as_object(read_json(path), "round")
    change(record)
    path.write_text(json.dumps(record), encoding="utf-8")


def recheck(results: Path, bench: Path) -> tuple[int, str]:
    code, out, _ = run_cli(
        "rescore", "--check", "--results", str(results), "--bench", str(bench),
        check=StubChecker(),
    )  # fmt: skip
    return code, out


def test_untouched_recordings_rescore(tmp_path: Path, bench: Path) -> None:
    results = vendor_run(tmp_path, bench)
    assert recheck(results, bench) == (
        0,
        f"{results / 'scores.json'}: the recordings give the same numbers\n",
    )


@pytest.mark.parametrize("provider", ["anthropic", "openai", "google"])
def test_changed_answer_in_the_response_alone_fails(
    tmp_path: Path, bench: Path, provider: str
) -> None:
    results = vendor_run(tmp_path, bench)
    edit(
        round_file(results, provider),
        lambda r: RAW_ANSWER[provider](
            as_object(r["response"], "response"), "No manifest returned."
        ),
    )
    code, out = recheck(results, bench)
    assert code == 1
    assert f"{provider}/cel/round-0.json: text is not the answer of the recorded response" in out
    assert "1 recorded rounds disagree with their responses" in out


@pytest.mark.parametrize("provider", ["anthropic", "openai", "google"])
def test_changed_usage_in_the_response_alone_fails(
    tmp_path: Path, bench: Path, provider: str
) -> None:
    results = vendor_run(tmp_path, bench)
    edit(
        round_file(results, provider), lambda r: RAW_OUTPUT[provider](as_object(r["response"], "r"))
    )
    code, out = recheck(results, bench)
    assert code == 1
    assert "the recorded response gives {'input_tokens': 100, 'output_tokens': 21}" in out


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("text", "No manifest returned.", "text is not the answer"),
        (
            "usage",
            {"input_tokens": 1, "output_tokens": 20},
            "usage is {'input_tokens': 1, 'output_tokens': 20}",
        ),
        ("stop_reason", "max_tokens", "stop_reason is 'max_tokens'"),
        ("provider", "openai", "provider is 'openai', the run configured"),
        ("response", {"content": 1}, "unexpected response: content"),
        ("response", [], "unexpected response: response: expected an object"),
    ],
)
def test_changed_copy_alone_fails(
    tmp_path: Path, bench: Path, field: str, value: JsonValue, message: str
) -> None:
    results = vendor_run(tmp_path, bench)
    edit(round_file(results, "anthropic"), lambda r: r.update({field: value}))
    code, out = recheck(results, bench)
    assert code == 1
    assert message in out


def test_rescore_without_check_writes_nothing_when_a_round_disagrees(
    tmp_path: Path, bench: Path
) -> None:
    results = vendor_run(tmp_path, bench)
    edit(round_file(results, "google"), lambda r: r.update(text=""))
    code, out, _ = run_cli(
        "rescore", "--results", str(results), "--bench", str(bench), check=StubChecker()
    )
    assert code == 1
    assert "text is not the answer" in out
    assert not (results / "rescore.json").exists()


def test_scripted_answers_are_read_from_their_response(tmp_path: Path, bench: Path) -> None:
    config = setup_run(tmp_path / "conf")
    results = tmp_path / "results"
    run = ("run", "--config", str(config), "--bench", str(bench), "--results", str(results))
    assert run_cli(*run, check=StubChecker())[0] == 0
    assert recheck(results, bench)[0] == 0
    path = results / "recordings" / "rename-step" / "big" / "cel" / "round-0.json"
    edit(path, lambda r: r.update(response={"text": "No manifest returned."}))
    code, out = recheck(results, bench)
    assert code == 1
    assert "big/cel/round-0.json: text is not the answer" in out


def test_answers_of_an_unknown_provider_cannot_be_read() -> None:
    with pytest.raises(ModelError, match="unknown provider 'other'"):
        read_answer("other", None, {})
    with pytest.raises(ModelError, match="unexpected response"):
        read_answer("fake", {"messages": "x"}, {"text": ""})
    assert read_answer("fake", {"messages": []}, {"text": "abcd"}).output_tokens == 2


def test_the_live_run_and_re_scoring_read_a_response_alike() -> None:
    for provider, body in RESPONSES.items():
        answer = read_answer(provider, None, body)
        assert (answer.text, answer.input_tokens, answer.output_tokens) == (ANSWER, 100, 20)
