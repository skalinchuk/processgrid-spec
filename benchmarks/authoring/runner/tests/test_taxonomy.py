"""The failure taxonomy counted from recordings."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from authoring_runner import cli
from authoring_runner.taxonomy import TaxonomyError, kind_of, read_cells, yaml_kind

FILE = "processes/p.yaml"


def files(line: str) -> dict[str, str]:
    return {FILE: f"kind: Process\nspec:\n{line}\n"}


@pytest.mark.parametrize(
    ("line", "kind"),
    [
        ("  note: ${ has(a.b) ? a.b : 'none' }", "yaml-expression"),
        ("  - ${ {id: a.id} }", "yaml-expression"),
        ("  - when: ${ x ? 1 : 2 }", "yaml-expression"),
        ("  title: Service: fault for ${ input.id }", "yaml-template"),
        ("  title: Fault ${ input.id }: call service", "yaml-template"),
        ("  note: '${ {a: b, c: not_null(d, 'x')} }'", "yaml-other"),
        ('  note: "${ a ? b : c }"', "yaml-other"),
        ("  note: plain: text", "yaml-other"),
        ("  note: ${ a.b }", "yaml-other"),
    ],
)
def test_yaml_errors_are_told_apart_by_their_line(line: str, kind: str) -> None:
    assert yaml_kind("Line 3: invalid YAML: mapping values", files(line), FILE) == kind


@pytest.mark.parametrize(
    ("message", "source"),
    [
        ("invalid YAML without a line", FILE),
        ("Line 9: invalid YAML", FILE),
        ("Line 0: invalid YAML", FILE),
        ("Line 3: invalid YAML", "processes/other.yaml"),
    ],
)
def test_a_yaml_error_without_a_line_to_read_is_another_cause(message: str, source: str) -> None:
    assert yaml_kind(message, files("  a: ${ b ? c : d }"), source) == "yaml-other"


@pytest.mark.parametrize(
    ("code", "kind"),
    [
        ("PGB001", "missing-file"),
        ("PGB002", "assertion"),
        ("PGB003", "wrong-value"),
        ("PGB004", "case-error"),
        ("PGB005", "case-error"),
        ("PGB007", "undecided"),
        ("PGX201", "unknown-variable"),
        ("PGX202", "unknown-field"),
        ("PGX204", "expression-other"),
        ("PGS019", "schema"),
        ("PGV021", "static"),
        ("PGB006", "other"),
        ("", "other"),
    ],
)
def test_each_code_has_its_kind(code: str, kind: str) -> None:
    assert kind_of({"code": code}, {}) == kind


def write_round(
    root: Path,
    *,
    task: str,
    model: str,
    language: str,
    tier: str,
    number: int,
    solved: bool,
    diagnostics: list[dict[str, str]],
    answer: dict[str, str] | None = None,
) -> None:
    path = root / "recordings" / task / model / language / f"round-{number}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "task": task,
        "model": model,
        "language": language,
        "tier": tier,
        "check": {"solved": solved, "diagnostics": diagnostics},
        "extraction": {"files": answer if answer is not None else {FILE: "kind: Process\n"}},
    }
    path.write_text(json.dumps(record), encoding="utf-8")


def make_run(root: Path) -> Path:
    yaml_error = {"code": "PGV001", "message": "Line 3: invalid YAML", "source": FILE}
    # Solved in a correction round after a YAML error inside an expression.
    write_round(
        root,
        task="t1",
        model="m1",
        language="cel",
        tier="frontier",
        number=0,
        solved=False,
        diagnostics=[yaml_error],
        answer=files("  a: ${ b ? c : d }"),
    )
    write_round(
        root,
        task="t1",
        model="m1",
        language="cel",
        tier="frontier",
        number=1,
        solved=True,
        diagnostics=[],
    )
    # Never solved; the last round has an unknown field and an assertion.
    write_round(
        root,
        task="t1",
        model="m1",
        language="jsonata",
        tier="frontier",
        number=0,
        solved=False,
        diagnostics=[{"code": "PGS001"}, {"code": "PGB003"}],
    )
    write_round(
        root,
        task="t1",
        model="m1",
        language="jsonata",
        tier="frontier",
        number=1,
        solved=False,
        diagnostics=[{"code": "PGX202"}, {"code": "PGB002"}],
    )
    # Never solved, no file returned.
    write_round(
        root,
        task="t1",
        model="m2",
        language="jsonata",
        tier="small",
        number=0,
        solved=False,
        diagnostics=[{"code": "PGB001"}],
        answer={},
    )
    # Solved at once.
    write_round(
        root,
        task="t2",
        model="m2",
        language="cel",
        tier="small",
        number=0,
        solved=True,
        diagnostics=[],
    )
    return root


def test_cells_keep_their_rounds_in_order(tmp_path: Path) -> None:
    run = make_run(tmp_path)
    write_round(
        run,
        task="t3",
        model="m1",
        language="cel",
        tier="frontier",
        number=10,
        solved=True,
        diagnostics=[],
    )
    write_round(
        run,
        task="t3",
        model="m1",
        language="cel",
        tier="frontier",
        number=2,
        solved=False,
        diagnostics=[],
    )
    cells = {(c.task, c.model, c.language): c for c in read_cells(run)}
    assert [r.number for r in cells[("t3", "m1", "cel")].rounds] == [2, 10]
    assert cells[("t1", "m1", "cel")].solved
    assert not cells[("t1", "m1", "jsonata")].solved


def test_the_command_writes_the_tables(tmp_path: Path) -> None:
    out, err = io.StringIO(), io.StringIO()
    assert cli.main(["taxonomy", "--results", str(make_run(tmp_path))], out=out, err=err) == 0
    text = out.getvalue()
    assert text.startswith("Counted from 6 recorded rounds of 4 cells that made a call.")
    assert (
        "| YAML not readable: `: ` inside an unquoted expression (`PGV001`) | 1 (1) | 0 (0) |"
        in text
    )
    assert "| expression: unknown field (`PGX202`) | 0 (0) | 1 (0) |" in text
    assert "| frontier | 0 of 1 | 1 of 1 |" in text  # first attempts with an expression diagnostic
    assert "| expression: a wrong value on a case (`PGB003`) | 0 (0) | 1 (1) |" in text
    assert "| frontier | 1 of 1 | 0 of 1 |" in text  # fixed in a correction round
    assert "| small | 0 of 0 | 0 of 1 |" in text
    assert "| no file returned | 0 | 1 |" in text
    assert "| **unsolved cells** | 0 | 2 |" in text
    assert err.getvalue() == ""


def test_a_run_without_recordings_is_refused(tmp_path: Path) -> None:
    with pytest.raises(TaxonomyError, match="no recordings"):
        read_cells(tmp_path)
    err = io.StringIO()
    assert cli.main(["taxonomy", "--results", str(tmp_path)], out=io.StringIO(), err=err) == 2
    assert "no recordings" in err.getvalue()


def test_an_unreadable_round_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "recordings" / "t" / "m" / "cel" / "round-0.json"
    path.parent.mkdir(parents=True)
    path.write_text("{}", encoding="utf-8")
    with pytest.raises(TaxonomyError, match="cannot be read"):
        read_cells(tmp_path)
