"""Extraction of answers, configuration, tasks and prompts."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path

import pytest

from authoring_runner.answers import extract_files, normalise_path
from authoring_runner.checking import CheckOutcome, run_check
from authoring_runner.config import (
    ConfigError,
    Price,
    load_config,
    parse_config,
    readiness_problems,
)
from authoring_runner.jsonvalue import (
    DataError,
    as_bool,
    as_int,
    as_list,
    as_number,
    as_object,
    as_str,
    to_json,
)
from authoring_runner.model import Message, worst_case_input_tokens
from authoring_runner.tasks import (
    TaskError,
    assemble_prompt,
    discover_tasks,
    file_block,
    info_string,
    load_task,
    revisions,
)

from .conftest import EXAMPLE_CONFIG, fake_model

# --------------------------------------------------------------------------- answers


def test_extracts_files_and_ignores_prose() -> None:
    text = (
        "Here you are.\n\n```yaml path=processes/a.yaml\nkind: A\n```\n"
        "Some words.\n~~~json path='b.json'\n{}\n~~~\n"
    )
    extraction = extract_files(text)
    assert extraction.files == {"processes/a.yaml": "kind: A\n", "b.json": "{}\n"}
    assert extraction.ignored == ()


def test_later_block_wins_and_longer_fences_hold_backticks() -> None:
    text = (
        '```yaml path="./x.yaml"\nold\n```\n'
        "````md path=x.yaml\nnew\n```\ninner\n````\n"
        "```yaml path=empty.yaml\n```\n"
    )
    files = extract_files(text).files
    assert files == {"x.yaml": "new\n```\ninner\n", "empty.yaml": ""}


def test_blocks_that_are_not_files_are_listed() -> None:
    text = (
        "```yaml\nno path\n```\n"
        "```yaml path=../escape.yaml\nx\n```\n"
        "```yaml path=/abs.yaml\nx\n```\n"
        "```yaml path=open.yaml\nnever closed\n"
    )
    extraction = extract_files(text)
    assert extraction.files == {}
    assert len(extraction.ignored) == 4
    assert "not closed" in extraction.ignored[-1]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("a/b.yaml", "a/b.yaml"),
        ("./a//./b.yaml", "a/b.yaml"),
        ("a\\b.yaml", "a/b.yaml"),
        ("C:/x.yaml", None),
        ("", None),
        ("./", None),
        ("a/../b", None),
    ],
)
def test_normalise_path(raw: str, expected: str | None) -> None:
    assert normalise_path(raw) == expected


def test_file_block_round_trips() -> None:
    text = "a\n```\nb"
    block = file_block("dir/file.yaml", text)
    assert block.startswith("````yaml path=dir/file.yaml\n")
    assert extract_files(block).files == {"dir/file.yaml": text + "\n"}
    assert info_string("x.json") == "json"
    assert info_string("x.md") == "markdown"
    assert info_string("x.cel") == "text"


# --------------------------------------------------------------------------- configuration


def test_example_configuration_parses_and_is_not_ready() -> None:
    config = load_config(EXAMPLE_CONFIG)
    assert config.spend_cap_usd == 150
    assert config.task_set == revisions(EXAMPLE_CONFIG.parent)[-1], "the latest revision"
    assert {m.provider for m in config.models} == {"anthropic", "openai", "google"}
    assert sorted(m.tier for m in config.models) == ["frontier"] * 3 + ["small"] * 3
    assert {m.key_env for m in config.models} == {
        "ANTHROPIC_API_KEY",
        "OPENAI_API_KEY",
        "GEMINI_API_KEY",
    }
    problems = readiness_problems(config)
    assert len(problems) == 12
    first = as_object(as_list(config.snapshot()["models"], "models")[0], "model")
    assert first["price"] is None
    assert config.model("openai-small").provider == "openai"
    with pytest.raises(ConfigError):
        config.model("nobody")


def _with_model(**changes: object) -> dict[str, object]:
    return {"spend_cap_usd": 1, "models": [{**fake_model("m", "frontier"), **changes}]}


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ([], "expected an object"),
        ({"spend_cap_usd": 1, "models": [], "other": 1}, "unknown keys"),
        ({"spend_cap_usd": 0, "models": []}, "positive"),
        ({"spend_cap_usd": 1, "models": []}, "at least one model"),
        (_with_model(extra=1), "unknown keys"),
        (_with_model(name="Bad Name"), "label"),
        (_with_model(provider="other"), "provider"),
        (_with_model(tier="medium"), "tier"),
        (_with_model(key_env="lower"), "variable"),
        (_with_model(provider="openai"), "required for provider"),
        (_with_model(max_output_tokens=0), "positive"),
        (_with_model(script=None), "script"),
        (_with_model(price={"input_per_million": 1}), "expected a number"),
        (_with_model(price={"input_per_million": -1, "output_per_million": 1}), "negative"),
        (_with_model(price={"input_per_million": 1, "x": 1}), "unknown keys"),
        (
            {"spend_cap_usd": 1, "models": [fake_model("m", "small"), fake_model("m", "small")]},
            "unique",
        ),
        ({**_with_model(), "languages": ["python"]}, "not one of"),
        ({**_with_model(), "languages": []}, "at least one"),
        ({**_with_model(), "correction_rounds": -1}, "negative"),
        ({**_with_model(), "retry": {"attempts": 0}}, "at least one"),
        ({**_with_model(), "retry": {"other": 0}}, "unknown keys"),
    ],
)
def test_bad_configurations_are_rejected(data: object, message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        parse_config(data)


NON_FINITE = (".nan", ".inf", "-.inf", ".NaN", "-.Inf")


def _yaml_config(cap: str = "150", input_price: str = "1", output_price: str = "1") -> str:
    return (
        f"spend_cap_usd: {cap}\n"
        "models:\n"
        "  - name: m\n"
        "    provider: anthropic\n"
        "    model: model-id\n"
        "    tier: frontier\n"
        "    key_env: SOME_KEY\n"
        "    price:\n"
        f"      input_per_million: {input_price}\n"
        f"      output_per_million: {output_price}\n"
    )


@pytest.mark.parametrize("value", NON_FINITE)
@pytest.mark.parametrize(
    ("where", "field"),
    [
        ("cap", "spend_cap_usd"),
        ("input_price", "input_per_million"),
        ("output_price", "output_per_million"),
    ],
)
def test_non_finite_caps_and_prices_are_rejected(
    tmp_path: Path, value: str, where: str, field: str
) -> None:
    path = tmp_path / "config.yaml"
    path.write_text(_yaml_config(**{where: value}), encoding="utf-8")
    with pytest.raises(ConfigError, match=field):
        load_config(path)


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({**_with_model(), "spend_cap_usd": -1}, "spend_cap_usd"),
        ({**_with_model(), "timeout_s": float("nan")}, "timeout_s"),
        ({**_with_model(), "timeout_s": 0}, "timeout_s"),
        ({**_with_model(), "retry": {"initial_delay_s": float("inf")}}, "initial_delay_s"),
        ({**_with_model(), "retry": {"max_delay_s": -1}}, "max_delay_s"),
        (_with_model(max_output_tokens=10**12), "max_output_tokens"),
    ],
)
def test_insane_numbers_are_rejected(data: object, message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        parse_config(data)


def test_configuration_file_errors(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="cannot be read"):
        load_config(tmp_path / "absent.yaml")
    bad = tmp_path / "bad.yaml"
    bad.write_text("a: [", encoding="utf-8")
    with pytest.raises(ConfigError, match="cannot be read"):
        load_config(bad)


def test_price_and_worst_case() -> None:
    assert Price(3.0, 15.0).cost(1_000_000, 100_000) == pytest.approx(4.5)
    messages = (Message("user", "héllo"), Message("assistant", "x"))
    assert worst_case_input_tokens(messages) == 64 + 16 + 6 + 16 + 1


# --------------------------------------------------------------------------- tasks


def test_discovers_tasks_in_order(bench: Path) -> None:
    tasks = discover_tasks(bench)
    assert [t.id for t in tasks] == ["rename-step", "route-sample", "fix-filter"]
    assert tasks[2].inexpressible == ("jmespath",)
    assert [t.id for t in discover_tasks(bench, ("fix-filter",))] == ["fix-filter"]
    with pytest.raises(TaskError, match="no such tasks"):
        discover_tasks(bench, ("nothing",))


def test_bad_tasks_are_rejected(bench: Path) -> None:
    directory = bench / "tasks" / "create" / "route-sample"
    (directory / "task.yaml").write_text("id: other\nfamily: create\noutputs: []\n")
    with pytest.raises(TaskError, match="directory name"):
        load_task(directory)
    (directory / "task.yaml").write_text("id: route-sample\nfamily: repair\noutputs: []\n")
    with pytest.raises(TaskError, match="family"):
        load_task(directory)
    (directory / "task.yaml").write_text("id: route-sample\nfamily: create\n")
    with pytest.raises(TaskError, match="expected a list"):
        load_task(directory)


def test_prompt_is_preamble_guide_request_outputs_and_start(bench: Path) -> None:
    task = load_task(bench / "tasks" / "change" / "rename-step")
    cel = assemble_prompt(bench, task, "cel")
    jsonata = assemble_prompt(bench, task, "jsonata")
    assert cel.index("Fixture preamble") < cel.index("guide for cel") < cel.index("Rename")
    assert "- `processes/flow.yaml`" in cel
    assert "```yaml path=connections/http.yaml\nkind: Connection" in cel
    assert cel.replace("guide for cel", "guide for jsonata") == jsonata
    create = assemble_prompt(bench, load_task(bench / "tasks" / "create" / "route-sample"), "cel")
    assert "Starting files" not in create
    with pytest.raises(TaskError):
        assemble_prompt(bench, task, "python")


# --------------------------------------------------------------------------- data and checks


def test_json_narrowing() -> None:
    assert as_object({"a": 1}, "x") == {"a": 1}
    calls: tuple[Callable[[], object], ...] = (
        lambda: as_object({1: 1}, "x"),
        lambda: as_object([], "x"),
        lambda: as_list({}, "x"),
        lambda: as_str(1, "x"),
        lambda: as_int(True, "x"),
        lambda: as_number("1", "x"),
        lambda: as_bool(1, "x"),
        lambda: to_json(object()),
    )
    for call in calls:
        with pytest.raises(DataError):
            call()
    assert to_json(("a", {"b": None})) == ["a", {"b": None}]


def test_check_outcome_round_trip() -> None:
    class Result:
        solved = "yes"

    def check(task_dir: Path, language: str, files: Mapping[str, str]) -> Result:
        del task_dir, language, files
        return Result()

    with pytest.raises(TypeError):
        run_check(check, Path(), "cel", {})
    outcome = CheckOutcome(True, {"validity": True}, [{"code": "PGZ001"}])
    assert CheckOutcome.from_json(outcome.to_json()) == outcome
    assert CheckOutcome.from_json({"diagnostics": "x"}).diagnostics == []
