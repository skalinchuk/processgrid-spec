"""Whole runs against the scripted model: the correction loop, recordings, re-scoring, the
spend cap, errors and keys."""

from __future__ import annotations

import io
import json
import sys
import types
from collections.abc import Mapping
from pathlib import Path
from typing import cast

import pytest

from authoring_runner import checking
from authoring_runner.cli import main
from authoring_runner.config import load_config
from authoring_runner.fake import FakeModel, FakeScript, ScriptError
from authoring_runner.jsonvalue import JsonObject, JsonValue, as_list, as_object, read_json
from authoring_runner.loop import RunError, rescore, run_benchmark
from authoring_runner.model import CallContext, Message, ModelError
from authoring_runner.providers import ERROR_BODY_LIMIT, HttpResponse, Secrets
from authoring_runner.recording import Cell, Recorder
from authoring_runner.tasks import discover_tasks

from .conftest import StubChecker, clean_git, fake_model, write_config
from .test_providers import StubTransport, ok

FRONTIER_SCRIPT = {
    "answers": {
        "route-sample": {
            "cel": [{"wrong": "misspelt-field"}, {"solution": True}],
            "jsonata": [
                {"text": "I am not sure."},
                {"wrong": "misspelt-field"},
                {"solution": True},
            ],
        }
    }
}
SMALL_SCRIPT = {
    "default": [{"wrong": "misspelt-field"}],
    "answers": {"rename-step": {"*": [{"text": "No files here."}]}},
}


def setup_run(directory: Path, cap: float = 150.0) -> Path:
    config = write_config(
        directory,
        [fake_model("big", "frontier"), fake_model("little", "small", "small.yaml")],
        FRONTIER_SCRIPT,
        cap=cap,
    )
    (directory / "small.yaml").write_text(json.dumps(SMALL_SCRIPT), encoding="utf-8")
    return config


def run_cli(
    *args: str, check: StubChecker, env: Mapping[str, str] | None = None, **kw: object
) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = main(
        list(args),
        env=env or {},
        check=check,
        out=out,
        err=err,
        **{"git": clean_git, **kw},  # type: ignore[arg-type]
    )
    return code, out.getvalue(), err.getvalue()


def cells(scores: JsonObject) -> dict[tuple[str, str, str], JsonObject]:
    rows = [as_object(r, "cell") for r in as_list(scores["cells"], "cells")]
    return {(str(r["task"]), str(r["model"]), str(r["language"])): r for r in rows}


def test_full_run_scores_and_rescores_identically(
    tmp_path: Path, bench: Path, checker: StubChecker
) -> None:
    config = setup_run(tmp_path / "conf")
    results = tmp_path / "results"
    code, out, _ = run_cli(
        "run", "--config", str(config), "--bench", str(bench), "--results", str(results),
        check=checker,
    )  # fmt: skip
    assert code == 0
    assert "P(frontier)" in out
    scores = as_object(read_json(results / "scores.json"), "scores")
    assert scores["status"] == "complete"
    assert scores["complete"] is True
    by_cell = cells(scores)
    assert len(by_cell) == 3 * 2 * 3

    cel = by_cell[("route-sample", "big", "cel")]
    assert (cel["solved_first"], cel["solved"], cel["rounds_used"], cel["attempts"]) == (
        False, True, 1, 2,
    )  # fmt: skip
    jsonata = by_cell[("route-sample", "big", "jsonata")]
    assert (jsonata["solved"], jsonata["rounds_used"]) == (True, 2)
    first = by_cell[("rename-step", "big", "cel")]
    assert (first["solved_first"], first["solved"], first["rounds_used"]) == (True, True, 0)
    never = by_cell[("rename-step", "little", "cel")]
    assert (never["solved"], never["attempts"], never["rounds_used"]) == (False, 4, 3)
    inexpressible = by_cell[("fix-filter", "big", "jmespath")]
    assert (inexpressible["solved"], inexpressible["attempts"]) == (False, 0)
    assert inexpressible["complete"] is True

    by_language = as_object(scores["by_language"], "by_language")
    jmespath = as_object(as_object(by_language["jmespath"], "j")["frontier"], "f")
    assert jmespath == {"models": ["big"], "P": round(2 / 3, 6), "F": round(2 / 3, 6)}
    cel_frontier = as_object(as_object(by_language["cel"], "c")["frontier"], "f")
    assert cel_frontier == {"models": ["big"], "P": 1.0, "F": round(2 / 3, 6)}
    small_cel = as_object(as_object(by_language["cel"], "c")["small"], "s")
    assert small_cel == {"models": ["little"], "P": 0.0, "F": 0.0}

    totals = as_object(scores["totals"], "totals")
    recorded = sorted((results / "recordings").rglob("round-*.json"))
    assert totals["calls"] == len(recorded) == checker.calls

    # The correction message carries exactly the diagnostics of the previous round.
    cell_dir = results / "recordings" / "route-sample" / "big" / "cel"
    second = as_object(read_json(cell_dir / "round-1.json"), "round")
    previous = as_object(read_json(cell_dir / "round-0.json"), "round")
    diagnostics = as_object(previous["check"], "check")["diagnostics"]
    last = as_object(as_list(second["messages"], "messages")[-1], "message")
    assert json.dumps(diagnostics, indent=2, sort_keys=True) in str(last["content"])
    assert len(as_list(second["messages"], "messages")) == 3

    again = StubChecker()
    code, _, _ = run_cli("rescore", "--results", str(results), "--bench", str(bench), check=again)
    assert code == 0
    assert again.calls == checker.calls
    assert read_json(results / "rescore.json") == read_json(results / "scores.json")

    # Running again in the same directory makes no call and gives the same numbers.
    code, _, _ = run_cli(
        "run", "--config", str(config), "--bench", str(bench), "--results", str(results),
        check=checker,
    )  # fmt: skip
    assert code == 0
    assert checker.calls == len(recorded)
    assert read_json(results / "scores.json") == read_json(results / "rescore.json")


def test_spend_cap_stops_the_run_and_a_resumed_run_completes(
    tmp_path: Path, bench: Path, checker: StubChecker
) -> None:
    # The reference run is kept apart: a run beside the results would count against its cap.
    reference = tmp_path / "elsewhere" / "reference"
    config = setup_run(tmp_path / "full")
    args = ("--bench", str(bench), "--results")
    assert run_cli("run", "--config", str(config), *args, str(reference), check=checker)[0] == 0

    capped = setup_run(tmp_path / "capped", cap=0.025)
    results = tmp_path / "results"
    code, out, err = run_cli("run", "--config", str(capped), *args, str(results), check=checker)
    assert code == 1
    assert "status stopped" in out
    assert "spend cap reached" in err
    assert "spend cap reached" in (results / "run.log").read_text(encoding="utf-8")
    run = as_object(read_json(results / "run.json"), "run")
    assert run["status"] == "stopped"
    stopped = [
        as_object(read_json(p), "round")
        for p in (results / "recordings").rglob("round-*.json")
        if as_object(read_json(p), "round")["status"] == "stopped"
    ]
    assert len(stopped) == 1
    spend = as_object(stopped[0]["spend"], "spend")
    assert float(str(spend["spent_usd"])) + float(str(spend["worst_case_usd"])) > 0.025
    scores = as_object(read_json(results / "scores.json"), "scores")
    assert scores["complete"] is False
    assert float(str(as_object(scores["totals"], "t")["cost_usd"])) <= 0.025

    resumed = setup_run(tmp_path / "capped", cap=150.0)
    code, _, _ = run_cli("run", "--config", str(resumed), *args, str(results), check=checker)
    assert code == 0
    final = as_object(read_json(results / "scores.json"), "scores")
    assert final == read_json(reference / "scores.json")


def test_another_configuration_cannot_reuse_the_results(
    tmp_path: Path, bench: Path, checker: StubChecker
) -> None:
    config = setup_run(tmp_path / "a")
    results = tmp_path / "results"
    base = ("--bench", str(bench), "--results", str(results))
    assert run_cli("run", "--config", str(config), *base, "--task", "fix-filter",
                   check=checker)[0] == 0  # fmt: skip
    code, _, err = run_cli("run", "--config", str(config), *base, check=checker)
    assert code == 2
    assert "another run" in err


def test_a_failed_call_stops_the_run_and_is_recorded(
    tmp_path: Path, bench: Path, checker: StubChecker
) -> None:
    config = write_config(
        tmp_path / "conf",
        [fake_model("big", "frontier")],
        {"answers": {"rename-step": {"jsonata": [{"error": "service unavailable"}]}}},
    )
    results = tmp_path / "results"
    code, out, err = run_cli(
        "run", "--config", str(config), "--bench", str(bench), "--results", str(results),
        check=checker,
    )  # fmt: skip
    assert code == 1
    assert "status error" in out
    assert "service unavailable" in err
    failed = as_object(
        read_json(results / "recordings/rename-step/big/jsonata/round-0.json"), "round"
    )
    assert failed["status"] == "error"


def no_sleep(seconds: float) -> None:
    del seconds


def test_keys_are_never_written(tmp_path: Path, bench: Path, checker: StubChecker) -> None:
    keys = {
        "VENDOR_A_KEY": "sk-fake-anthropic-5ecret",
        "VENDOR_B_KEY": "sk-fake-openai-5ecret",
        "VENDOR_C_KEY": "fake-google-5ecret",
    }
    answer = "```yaml path=processes/route.yaml\nkind: Process\n```\n"
    price = {"input_per_million": 1.0, "output_per_million": 1.0}
    models: list[dict[str, object]] = [
        {"name": n, "provider": p, "model": f"{p}-id", "tier": t, "key_env": k, "price": price}
        for n, p, t, k in (
            ("a", "anthropic", "frontier", "VENDOR_A_KEY"),
            ("b", "openai", "frontier", "VENDOR_B_KEY"),
            ("c", "google", "small", "VENDOR_C_KEY"),
        )
    ]
    config = write_config(
        tmp_path / "conf", models, languages=["cel"], correction_rounds=1,
        retry={"attempts": 2, "initial_delay_s": 0, "max_delay_s": 0},
    )  # fmt: skip
    anthropic = ok(
        {
            "content": [{"type": "text", "text": answer}],
            "usage": {"input_tokens": 100, "output_tokens": 20},
            "echo": keys["VENDOR_A_KEY"],
        }
    )
    openai = ok(
        {
            "choices": [{"message": {"content": answer}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 20},
        }
    )
    google = ok(
        {
            "candidates": [{"content": {"parts": [{"text": answer}]}}],
            "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 20},
        }
    )
    transient = HttpResponse(503, {}, f"overloaded {keys['VENDOR_C_KEY']}".encode())
    responses: list[HttpResponse | OSError] = []
    for _task in range(3):
        responses += [anthropic, anthropic, openai, openai, transient, google, google]
    transport = StubTransport(responses)
    results = tmp_path / "results"
    code, out, err = run_cli(
        "run", "--config", str(config), "--bench", str(bench), "--results", str(results),
        check=checker, env=keys, transport=transport, sleep=no_sleep,
    )  # fmt: skip
    assert code == 0, err
    assert len(transport.sent) > 0
    assert any(keys["VENDOR_A_KEY"] in h.values() for _, h, _ in transport.sent)
    texts = [out, err] + [p.read_text(encoding="utf-8") for p in results.rglob("*") if p.is_file()]
    for value in keys.values():
        assert all(value not in text for text in texts)
    assert any("[redacted]" in text for text in texts)


def test_rescore_needs_a_recorded_run(tmp_path: Path, checker: StubChecker) -> None:
    recorder = Recorder(tmp_path, Secrets(), stream=io.StringIO())
    with pytest.raises(RunError, match=r"no run\.json"):
        rescore(tmp_path, checker, recorder)
    recorder.write_run({"config": [], "plan": []})
    with pytest.raises(RunError, match=r"run\.json"):
        rescore(tmp_path, checker, recorder)


def test_unready_configuration_is_refused(tmp_path: Path, bench: Path) -> None:
    config = load_config(Path(__file__).parents[2] / "config.example.yaml")
    with pytest.raises(RunError, match="not ready"):
        run_benchmark(
            config, bench, tasks=discover_tasks(bench), models={}, check=StubChecker(),
            recorder=Recorder(tmp_path, Secrets(), stream=io.StringIO()),
        )  # fmt: skip


# --------------------------------------------------------------------------- command line


def test_config_command(tmp_path: Path) -> None:
    example = Path(__file__).parents[2] / "config.example.yaml"
    code, out, _ = run_cli("config", "--config", str(example), check=StubChecker())
    assert code == 1
    assert "not ready" in out
    ready = setup_run(tmp_path)
    code, out, _ = run_cli("config", "--config", str(ready), check=StubChecker())
    assert (code, out.strip()) == (0, "2 models, cap 150.00 USD: ready")


def test_reference_checker_is_loaded_by_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(checking, "CHECKER_MODULE", "no_such_checker_module")
    out, err = io.StringIO(), io.StringIO()
    code = main(["rescore", "--results", str(tmp_path), "--bench", str(tmp_path)], out=out, err=err)
    assert code == 2
    assert "not installed" in err.getvalue()

    module = types.ModuleType("stand_in_checker")
    module.check_solution = StubChecker()  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "stand_in_checker", module)
    monkeypatch.setattr(checking, "CHECKER_MODULE", "stand_in_checker")
    assert checking.load_reference_checker() is module.check_solution


# --------------------------------------------------------------------------- the fake model


def test_fake_model_answers(bench: Path) -> None:
    script = FakeScript.parse(
        {
            "answers": {
                "route-sample": {"*": [{"files": {"a.yaml": "x\n"}}, {"text": "plain"}]},
                "nothing": {"cel": [{"solution": True}]},
            }
        }
    )
    model = FakeModel(script, bench)
    message = (Message("user", "go"),)
    first = model.complete(message, CallContext("route-sample", "cel", 0))
    assert "```yaml path=a.yaml\nx\n```" in first.text
    assert model.complete(message, CallContext("route-sample", "cel", 7)).text == "plain"
    default = model.complete(message, CallContext("rename-step", "cel", 0))
    assert "name: fetch" in default.text
    assert default.input_tokens == 1
    with pytest.raises(ModelError, match="no task"):
        model.complete(message, CallContext("nothing", "cel", 0))
    broken = FakeModel(FakeScript.parse({"default": [{"text": 1}]}), bench)
    with pytest.raises(ModelError):
        broken.complete(message, CallContext("route-sample", "cel", 0))
    assert FakeScript.parse(None).default == ()
    with pytest.raises(ScriptError):
        FakeScript.parse({"answers": {"t": {"cel": "x"}}})
    with pytest.raises(ScriptError):
        FakeScript.load(bench / "absent.yaml")


def test_rescore_check_detects_tampered_numbers_and_recordings(
    tmp_path: Path, bench: Path, checker: StubChecker
) -> None:
    config = setup_run(tmp_path / "conf")
    results = tmp_path / "results"
    args = ("--results", str(results), "--bench", str(bench))
    run = ("run", "--config", str(config), "--bench", str(bench), "--results", str(results))
    assert run_cli(*run, check=checker)[0] == 0
    scores = results / "scores.json"
    original = scores.read_text(encoding="utf-8")

    code, out, _ = run_cli("rescore", *args, "--check", check=StubChecker())
    assert (code, "the same numbers" in out) == (0, True)
    assert not (results / "rescore.json").exists()

    scores.write_text(original.replace('"solved_first": false', '"solved_first": true', 1))
    code, out, _ = run_cli("rescore", *args, "--check", check=StubChecker())
    assert (code, "differs" in out) == (1, True)
    scores.write_text(original, encoding="utf-8")

    solved = results / "recordings" / "rename-step" / "big" / "cel" / "round-0.json"
    recording = as_object(read_json(solved), "round")
    original_recording = solved.read_text(encoding="utf-8")
    recording["text"] = "No files here."
    solved.write_text(json.dumps(recording), encoding="utf-8")
    code, out, _ = run_cli("rescore", *args, "--check", check=StubChecker())
    assert (code, "text is not the answer of the recorded response" in out) == (1, True)

    # The answer changed in the response body and in its copy alike: the verdict changes.
    recording["response"] = {"text": "No files here."}
    recording["usage"] = {
        "input_tokens": as_object(recording["usage"], "u")["input_tokens"],
        "output_tokens": len("No files here.") // 4 + 1,
    }
    solved.write_text(json.dumps(recording), encoding="utf-8")
    code, out, _ = run_cli("rescore", *args, "--check", check=StubChecker())
    assert (code, "differs" in out) == (1, True)
    solved.write_text(original_recording, encoding="utf-8")

    scores.unlink()
    code, out, _ = run_cli("rescore", *args, "--check", check=StubChecker())
    assert (code, "cannot be read" in out) == (1, True)


@pytest.mark.parametrize("value", [".nan", ".inf", "-.inf"])
@pytest.mark.parametrize("field", ["spend_cap_usd", "input_per_million", "output_per_million"])
def test_a_non_finite_cap_or_price_stops_the_run_before_any_provider(
    tmp_path: Path, bench: Path, checker: StubChecker, value: str, field: str
) -> None:
    numbers = {"spend_cap_usd": "1", "input_per_million": "1", "output_per_million": "1"}
    numbers[field] = value
    config = tmp_path / "config.yaml"
    config.write_text(
        f"spend_cap_usd: {numbers['spend_cap_usd']}\n"
        "models:\n"
        "  - {name: a, provider: anthropic, model: id, tier: frontier, key_env: A_KEY,\n"
        f"     price: {{input_per_million: {numbers['input_per_million']},\n"
        f"             output_per_million: {numbers['output_per_million']}}}}}\n",
        encoding="utf-8",
    )
    transport = StubTransport([])
    code, _, err = run_cli(
        "run", "--config", str(config), "--bench", str(bench), "--results",
        str(tmp_path / "results"), check=checker, env={"A_KEY": "k-0123456789"},
        transport=transport,
    )  # fmt: skip
    assert code == 2
    assert field in err
    assert "finite" in err
    assert transport.sent == []
    assert not (tmp_path / "results").exists()


# --------------------------------------------------------------------------- keys in records

AWKWARD_KEYS = {
    "quote": 'sk-test"quote-0123456789',
    "backslash": "sk-test\\back-0123456789",
    "control": "sk-test\x01ctl\ttab-0123456789",
    "newline": "sk-test\nline-0123456789",
    "non-ascii": "sk-tést-ключ-0123456789",
    "astral": "sk-test-\U0001d11e-0123456789",
    "slash": "sk-test/</script>-0123456789",
}


def all_strings(value: JsonValue) -> list[str]:
    """Every string of decoded JSON data: values and object keys, recursively."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        found: list[str] = []
        for key, item in value.items():
            found += [key, *all_strings(item)]
        return found
    if isinstance(value, list):
        return [s for item in value for s in all_strings(item)]
    return []


def decoded(text: str) -> JsonValue:
    return cast(JsonValue, json.loads(text))


def assert_no_key(results: Path, key: str, *texts: str) -> None:
    """Neither the decoded JSON files nor the raw text of any file nor ``texts`` hold the key."""
    files = [p for p in results.rglob("*") if p.is_file()]
    assert files
    escaped = (json.dumps(key)[1:-1], json.dumps(key, ensure_ascii=False)[1:-1])
    for path in files:
        raw = path.read_text(encoding="utf-8")
        assert key not in raw, path
        assert all(form not in raw for form in escaped), path
        if path.suffix == ".json":
            assert all(key not in s for s in all_strings(decoded(raw))), path
        else:
            for line in raw.splitlines():
                if line.startswith("{"):
                    assert all(key not in s for s in all_strings(decoded(line))), path
    for text in texts:
        assert key not in text
        assert all(form not in text for form in escaped)


@pytest.mark.parametrize("key", AWKWARD_KEYS.values(), ids=AWKWARD_KEYS.keys())
def test_recorder_redacts_keys_that_json_escapes(tmp_path: Path, key: str) -> None:
    secrets = Secrets()
    secrets.add(key)
    stream = io.StringIO()
    recorder = Recorder(tmp_path, secrets, stream=stream)
    cell = plan_cell()
    recorder.write_round(
        cell,
        0,
        {
            "status": "ok",
            "error": f"bad key {key}",
            key: {"nested": [key, f"<{key}>", {"deeper": key}]},
        },
    )
    recorder.write_run({"message": key, "config": {"key_env": "X", "echo": [key]}})
    recorder.log(f"vendor said {key}")
    record = as_object(read_json(recorder.round_path(cell, 0)), "round")
    assert record["error"] == "bad key [redacted]"
    assert "[redacted]" in record
    assert_no_key(tmp_path, key, stream.getvalue())


def plan_cell() -> Cell:
    return Cell("t", "f", True, "m", "frontier", "cel", False)


def test_recorder_refuses_to_write_a_key_it_could_not_redact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    key = 'sk-test"quote-0123456789'
    secrets = Secrets()
    secrets.add(key)

    def unchanged(value: JsonValue) -> JsonValue:
        return value

    monkeypatch.setattr(secrets, "redact_value", unchanged)
    recorder = Recorder(tmp_path, secrets, stream=io.StringIO())
    with pytest.raises(RuntimeError, match="secret"):
        recorder.write_run({"message": key})
    assert not recorder.run_path().exists()

    def same(text: str) -> str:
        return text

    monkeypatch.setattr(secrets, "redact", same)
    with pytest.raises(RuntimeError, match="secret"):
        recorder.log(f"vendor said {key}")
    assert not (tmp_path / "run.log").exists()


@pytest.mark.parametrize("key", AWKWARD_KEYS.values(), ids=AWKWARD_KEYS.keys())
def test_a_vendor_echo_of_an_awkward_key_is_never_recorded(
    tmp_path: Path, bench: Path, checker: StubChecker, key: str
) -> None:
    answer = "```yaml path=processes/route.yaml\nkind: Process\n```\n"
    price = {"input_per_million": 1.0, "output_per_million": 1.0}
    model: dict[str, object] = {
        "name": "a", "provider": "anthropic", "model": "id", "tier": "frontier",
        "key_env": "VENDOR_KEY", "price": price,
    }  # fmt: skip
    config = write_config(
        tmp_path / "conf", [model], languages=["cel"], correction_rounds=0,
        retry={"attempts": 2, "initial_delay_s": 0, "max_delay_s": 0},
    )  # fmt: skip
    echo = ok(
        {
            "content": [{"type": "text", "text": answer + key}],
            "usage": {"input_tokens": 10, "output_tokens": 2},
            "echo": {key: key, "list": [f"key={key}"]},
        }
    )
    # The error body is JSON, as vendors send it: the key in it is JSON-escaped, and the
    # message is cut after a limit, which may fall inside the key.
    padding = "x" * (ERROR_BODY_LIMIT - 20)
    transient = HttpResponse(503, {}, json.dumps({"error": f"{padding}{key}"}).encode())
    transport = StubTransport([echo, transient, transient])
    results = tmp_path / "results"
    code, out, err = run_cli(
        "run", "--config", str(config), "--bench", str(bench), "--results", str(results),
        check=checker, env={"VENDOR_KEY": key}, transport=transport, sleep=no_sleep,
    )  # fmt: skip
    assert code == 1, err
    assert any(key in h.values() for _, h, _ in transport.sent)
    rounds = [as_object(read_json(p), "r") for p in (results / "recordings").rglob("*.json")]
    assert {str(r["status"]) for r in rounds} == {"ok", "error"}
    assert any("[redacted]" in json.dumps(r) for r in rounds)
    assert_no_key(results, key, out, err)
