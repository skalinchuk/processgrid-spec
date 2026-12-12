"""The test pairs of the normalisation of derived schemas, against the chapter and the registry."""

import shutil
from pathlib import Path
from typing import cast

import pytest

from pgspec.check import Report
from pgspec.config import PROFILE_META_SCHEMA_PATH
from pgspec.diagnostics import DiagnosticTable
from pgspec.documents import JsonValue, load_document
from pgspec.findings import Code
from pgspec.normalisation import (
    CHAPTER_PATH,
    PAIRS_PATH,
    REGISTRY_PATH,
    PairReport,
    chapter_rules,
    run,
)
from pgspec.yamltext import dump

from .conftest import REPOSITORY_ROOT

FILES = (PAIRS_PATH, CHAPTER_PATH, REGISTRY_PATH, PROFILE_META_SCHEMA_PATH)


@pytest.fixture
def copy(tmp_path: Path) -> Path:
    """A repository that holds only the files the check of the pairs reads."""
    for name in FILES:
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPOSITORY_ROOT / name, target)
    return tmp_path


def _pairs(root: Path) -> list[dict[str, JsonValue]]:
    document = cast("dict[str, JsonValue]", load_document(root / PAIRS_PATH))
    return cast("list[dict[str, JsonValue]]", document["pairs"])


def _write(root: Path, pairs: list[dict[str, JsonValue]]) -> None:
    document: JsonValue = {"pairs": cast("list[JsonValue]", pairs)}
    (root / PAIRS_PATH).write_text(dump(document), encoding="utf-8")


def _codes(report: PairReport) -> list[Code]:
    return sorted({finding.code for finding in report.findings})


def _run(root: Path, table: DiagnosticTable) -> PairReport:
    report = run(root, table)
    assert report is not None
    return report


def test_the_pairs_of_the_repository_pass(repository_table: DiagnosticTable) -> None:
    report = _run(REPOSITORY_ROOT, repository_table)
    assert report.findings == []
    assert report.pairs >= 40
    assert report.rejections >= 10
    rules = chapter_rules((REPOSITORY_ROOT / CHAPTER_PATH).read_text(encoding="utf-8"))
    assert report.rules == len(rules)
    assert sum(rule.startswith("P-NORM-") for rule in rules) >= 17
    assert sum(rule.startswith("P-REJECT-") for rule in rules) >= 9


def test_the_check_prints_what_it_counted(repository_report: Report) -> None:
    assert repository_report.pairs is not None
    summary = repository_report.summary()
    assert summary.endswith(repository_report.pairs.summary())
    assert "normalisation pairs (" in summary and "rejections" in summary


def test_a_normalised_schema_outside_the_profile_fails(
    copy: Path, repository_table: DiagnosticTable
) -> None:
    pairs = _pairs(copy)
    seeded = next(p for p in pairs if "normalised" in p)
    seeded["normalised"] = {"type": "object", "properties": {"a": {"type": "string"}}}
    _write(copy, pairs)
    report = _run(copy, repository_table)
    assert _codes(report) == [Code.PAIRS_OUTSIDE_PROFILE]
    assert report.findings[0].pointer is not None
    assert report.findings[0].pointer.endswith("/normalised")


def test_an_unregistered_code_fails(copy: Path, repository_table: DiagnosticTable) -> None:
    pairs = _pairs(copy)
    seeded = next(p for p in pairs if "rejection" in p)
    seeded["code"] = "PGV999"
    _write(copy, pairs)
    report = _run(copy, repository_table)
    assert _codes(report) == [Code.PAIRS_CODE]
    assert "PGV999" in report.findings[0].message


def test_a_missing_file_fails(copy: Path, repository_table: DiagnosticTable) -> None:
    (copy / PAIRS_PATH).unlink()
    report = _run(copy, repository_table)
    assert _codes(report) == [Code.PAIRS_MALFORMED]
    assert report.pairs == 0
    assert "missing" in report.findings[0].message


def test_a_missing_chapter_fails(copy: Path, repository_table: DiagnosticTable) -> None:
    (copy / CHAPTER_PATH).unlink()
    report = _run(copy, repository_table)
    assert _codes(report) == [Code.PAIRS_MALFORMED]
    assert CHAPTER_PATH in report.findings[0].message


def test_a_tree_without_the_chapter_and_the_pairs_is_not_checked(
    copy: Path, repository_table: DiagnosticTable
) -> None:
    (copy / CHAPTER_PATH).unlink()
    (copy / PAIRS_PATH).unlink()
    assert run(copy, repository_table) is None


def test_an_empty_file_fails(copy: Path, repository_table: DiagnosticTable) -> None:
    (copy / PAIRS_PATH).write_text("", encoding="utf-8")
    report = _run(copy, repository_table)
    assert _codes(report) == [Code.PAIRS_MALFORMED]
    assert "empty" in report.findings[0].message


def test_zero_pairs_fail(copy: Path, repository_table: DiagnosticTable) -> None:
    _write(copy, [])
    report = _run(copy, repository_table)
    assert _codes(report) == [Code.PAIRS_MALFORMED]
    assert report.pairs == 0
    assert "no pairs" in report.findings[0].message


def test_a_rule_that_no_pair_cites_fails(copy: Path, repository_table: DiagnosticTable) -> None:
    pairs = [p for p in _pairs(copy) if p.get("rejection") != "P-REJECT-5"]
    _write(copy, pairs)
    report = _run(copy, repository_table)
    assert _codes(report) == [Code.PAIRS_RULES]
    assert [f.message for f in report.findings] == ["no pair cites P-REJECT-5"]


def test_an_unknown_rule_fails(copy: Path, repository_table: DiagnosticTable) -> None:
    pairs = _pairs(copy)
    seeded = next(p for p in pairs if "rules" in p)
    seeded["rules"] = ["P-NORM-99", "P-NORM-1"]
    _write(copy, pairs)
    report = _run(copy, repository_table)
    assert Code.PAIRS_RULES in _codes(report)
    assert any("P-NORM-99" in f.message for f in report.findings)


def test_a_rejection_of_a_profile_schema_fails(
    copy: Path, repository_table: DiagnosticTable
) -> None:
    pairs = _pairs(copy)
    seeded = next(p for p in pairs if "rejection" in p)
    seeded["emitted"] = {"type": "string"}
    _write(copy, pairs)
    report = _run(copy, repository_table)
    assert Code.PAIRS_RULES in _codes(report)
    assert any("is a profile schema" in f.message for f in report.findings)


def test_a_pair_without_its_members_fails(copy: Path, repository_table: DiagnosticTable) -> None:
    pairs = _pairs(copy)
    del pairs[0]["emitted"]
    pairs[1]["id"] = pairs[2]["id"]
    _write(copy, pairs)
    report = _run(copy, repository_table)
    assert Code.PAIRS_MALFORMED in _codes(report)
    assert len([f for f in report.findings if f.code == Code.PAIRS_MALFORMED]) == 2
