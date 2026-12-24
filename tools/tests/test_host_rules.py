"""The rules of the host: their coverage by http cases, and the worked schedule instants.

Every way the rules can fail to be accounted for is seeded once; the committed chapters
and cases have none of them.
"""

import re
import shutil
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast
from zoneinfo import ZoneInfo

import pytest

from pgspec.coverage import (
    EngineTested,
    SuiteCase,
    engine_tested_rules,
    host_rule_definitions,
    host_rule_identifiers,
    host_rule_problems,
    host_rules_section,
    http_citations,
    rule_identifiers,
)
from pgspec.documents import JsonValue, load_document, read_text
from pgspec.generate import HOST_ROOT, GenerationError, generate

from .conftest import REPOSITORY_ROOT

TRIGGERS = "semantics/host/triggers.md"
MARKER = "<!-- engine-tested -->"
HEADER = "| Rule | Why no request shows it |\n| --- | --- |\n"


def host_chapters() -> dict[str, str]:
    root = REPOSITORY_ROOT / HOST_ROOT
    return {
        str(path.relative_to(REPOSITORY_ROOT)): read_text(path)
        for path in sorted(root.glob("*.md"))
    }


def chapter(rules: str, table: str) -> dict[str, str]:
    return {"semantics/host/x.md": f"{rules}\n{MARKER}\n{HEADER}{table}\nAfter the table.\n"}


def http_case(identifier: str, rules: list[str]) -> SuiteCase:
    document: dict[str, JsonValue] = {"id": identifier, "type": "http", "rules": list(rules)}
    return SuiteCase(identifier, f"conformance/cases/http/{identifier}.yaml", document)


# ------------------------------------------------------------------ the committed rules


def test_the_committed_host_rules_are_all_accounted_for() -> None:
    chapters = host_chapters()
    rules = host_rule_identifiers(chapters)
    engine = engine_tested_rules(chapters)
    assert len(rules) >= 37
    assert engine.problems == []
    assert engine.reasons
    generated = generate(REPOSITORY_ROOT)
    total, cited, tested = generated.host_rules
    assert total == len(rules)
    assert cited + tested == total
    assert cited > 0
    assert tested == len(engine.reasons)
    assert "## Host rules" in generated.files["conformance/COVERAGE.md"]


def test_host_rules_are_not_interpreter_rules() -> None:
    chapters = host_chapters()
    assert rule_identifiers(chapters) == {}
    assert all(rule.startswith("H-") for rule in host_rule_identifiers(chapters))


def test_host_rule_identifiers_are_read_from_their_definitions() -> None:
    chapters = {"semantics/host/a.md": "**H-TRIG-2. Two.** x\n**H-TRIG-1.** y\nSee **H-TRIG-9.**\n"}
    assert host_rule_identifiers(chapters) == {
        "H-TRIG-2": "semantics/host/a.md",
        "H-TRIG-1": "semantics/host/a.md",
    }


LIFE = "semantics/host/lifecycle.md"
TWO_RULES = "**H-LIFE-1. One.** Text.\n\n**H-LIFE-2. Two.** Text.\n"


def semantics_chapters() -> dict[str, str]:
    root = REPOSITORY_ROOT / "semantics"
    return {
        str(path.relative_to(REPOSITORY_ROOT)): read_text(path)
        for path in sorted(root.rglob("*.md"))
    }


def test_the_committed_host_rule_definitions_have_no_problem() -> None:
    rules, problems = host_rule_definitions(semantics_chapters())
    print(f"{len(rules)} host rules defined")  # noqa: T201 - the count
    assert problems == []
    assert rules == host_rule_identifiers(host_chapters())


@pytest.mark.parametrize(
    ("chapters", "fragment"),
    [
        ({LIFE: TWO_RULES + "\n**H-LIFE-2. Again.** Text.\n"}, "H-LIFE-2 is defined twice"),
        (
            {LIFE: TWO_RULES, TRIGGERS: "**H-LIFE-2. Elsewhere.** Text.\n"},
            "H-LIFE-2 is defined twice",
        ),
        ({LIFE: TWO_RULES + "\n- **H-LIFE-3. Listed.** Text.\n"}, "not in the canonical form"),
        ({LIFE: TWO_RULES + "\n**H-LIFE-3** Without the dot.\n"}, "not in the canonical form"),
        ({LIFE: TWO_RULES + "\nSee **H-LIFE-1.**\n"}, "not in the canonical form"),
        ({LIFE: TWO_RULES + "\n**H-LIFE-03. Zero.** Text.\n"}, "not in the canonical form"),
        (
            {LIFE: TWO_RULES, "semantics/events.md": "**H-EVT-1.** Text.\n"},
            "outside semantics/host/",
        ),
        ({LIFE: TWO_RULES + "\n**H-LIFE-4. Four.** Text.\n"}, "H-LIFE-3 is missing"),
        ({LIFE: "**H-LIFE-2. Two.** Text.\n"}, "H-LIFE-1 is missing"),
    ],
    ids=[
        "duplicate-in-a-chapter",
        "duplicate-in-two-chapters",
        "list-item",
        "without-the-dot",
        "bold-in-prose",
        "leading-zero",
        "outside-the-host",
        "gap",
        "not-from-one",
    ],
)
def test_each_fault_of_a_host_rule_definition_is_a_problem(
    chapters: dict[str, str], fragment: str
) -> None:
    rules, problems = host_rule_definitions(chapters)
    print(f"{len(rules)} rules, {len(problems)} problems")  # noqa: T201 - the count
    assert len(problems) == 1, problems
    assert fragment in problems[0]


def test_well_formed_host_rule_definitions_have_no_problem() -> None:
    code = "Written `**H-LIFE-9. …**` in a span of code.\n"
    rules, problems = host_rule_definitions(
        {LIFE: TWO_RULES + code, "semantics/x.md": "**E-X-1.** Y.\n" + code}
    )
    assert problems == []
    assert rules == {"H-LIFE-1": LIFE, "H-LIFE-2": LIFE}


def test_the_generator_fails_on_a_duplicated_host_rule(tmp_path: Path) -> None:
    root = tmp_path / "root"
    shutil.copytree(
        REPOSITORY_ROOT, root, ignore=shutil.ignore_patterns(".git", ".venv", ".verify-logs")
    )
    subprocess.run(["git", "init", "--quiet"], cwd=root, check=True)
    path = root / LIFE
    path.write_text(read_text(path) + "\n**H-LIFE-3. Again.** Text.\n", "utf-8")
    with pytest.raises(GenerationError, match="H-LIFE-3 is defined twice"):
        generate(root)


# ------------------------------------------------------------------ the engine-tested table


def test_the_table_of_engine_tested_rules_is_read() -> None:
    read = engine_tested_rules(chapter("", "| `H-TRIG-1` | A reason. |\n| `H-TRIG-3` | Another. |"))
    assert read.problems == []
    assert read.reasons == {"H-TRIG-1": "A reason.", "H-TRIG-3": "Another."}


def test_a_chapter_without_the_marker_lists_nothing() -> None:
    read = engine_tested_rules({"semantics/host/x.md": "**H-TRIG-1.** Text.\n"})
    assert read == EngineTested({}, [])


@pytest.mark.parametrize(
    ("table", "fragment"),
    [
        ("", "is empty"),
        ("| `H-TRIG-1` |  |", "malformed"),
        ("| H-TRIG-1 | No backticks. |", "malformed"),
        ("| `H-TRIG-1` | One. |\n| `H-TRIG-1` | Two. |", "listed twice"),
    ],
)
def test_each_fault_of_the_table_is_a_problem(table: str, fragment: str) -> None:
    read = engine_tested_rules(chapter("", table))
    assert read.problems
    assert any(fragment in problem for problem in read.problems)


# ------------------------------------------------------------------ accounting for every rule


RULES = {"H-TRIG-1": "semantics/host/x.md", "H-TRIG-2": "semantics/host/x.md"}


def test_rules_cited_or_listed_once_each_have_no_problem() -> None:
    engine = EngineTested({"H-TRIG-2": "A reason."}, [])
    citing = http_citations([http_case("http-a", ["H-TRIG-1", "PGA001"])])
    assert citing == {"H-TRIG-1": ["http-a"]}
    assert host_rule_problems(RULES, engine, citing) == []
    section = host_rules_section(RULES, engine, citing)
    assert "Cited: 1 of 2 (50.0 %); engine-tested: 1." in section
    assert "| `H-TRIG-1` | [semantics/host/x.md](../semantics/host/x.md) | `http-a` |" in section
    assert (
        "| `H-TRIG-2` | [semantics/host/x.md](../semantics/host/x.md) | engine-tested: A reason. |"
        in (section)
    )


@pytest.mark.parametrize(
    ("reasons", "citing", "fragment"),
    [
        ({"H-TRIG-2": "R."}, {}, "H-TRIG-1 is cited by no http case and not listed"),
        (
            {"H-TRIG-1": "R.", "H-TRIG-2": "R."},
            {"H-TRIG-1": ["http-a"]},
            "H-TRIG-1 is cited by http cases (http-a) and listed",
        ),
        (
            {"H-TRIG-2": "R.", "H-TRIG-9": "R."},
            {"H-TRIG-1": ["http-a"]},
            "H-TRIG-9 is listed as engine-tested but defined nowhere",
        ),
        (
            {"H-TRIG-2": "R."},
            {"H-TRIG-1": ["http-a"], "H-TRIG-8": ["http-b"]},
            "H-TRIG-8 is cited by http cases (http-b) but defined nowhere",
        ),
    ],
)
def test_each_way_a_rule_is_not_accounted_for_is_a_problem(
    reasons: dict[str, str], citing: dict[str, list[str]], fragment: str
) -> None:
    problems = host_rule_problems(RULES, EngineTested(reasons, []), citing)
    assert len(problems) == 1
    assert problems[0].startswith(fragment)


def test_a_semantics_without_host_rules_is_a_problem() -> None:
    assert host_rule_problems({}, EngineTested({}, []), {}) == [
        "the semantics define no rule of the host"
    ]


def test_problems_of_the_table_are_kept() -> None:
    engine = EngineTested({"H-TRIG-1": "R.", "H-TRIG-2": "R."}, ["x.md: the table is empty"])
    assert host_rule_problems(RULES, engine, {}) == ["x.md: the table is empty"]


def test_only_http_cases_cite_host_rules() -> None:
    decide = SuiteCase("decide-a", "p", {"id": "decide-a", "type": "decide", "rules": ["H-TRIG-1"]})
    assert http_citations([decide]) == {}


def test_the_generator_fails_on_a_rule_that_is_not_accounted_for(tmp_path: Path) -> None:
    root = tmp_path / "root"
    shutil.copytree(
        REPOSITORY_ROOT, root, ignore=shutil.ignore_patterns(".git", ".venv", ".verify-logs")
    )
    subprocess.run(["git", "init", "--quiet"], cwd=root, check=True)
    path = root / TRIGGERS
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("| `H-TRIG-14` | The time", "| `H-TRIG-99` | The time"), "utf-8")
    with pytest.raises(GenerationError) as raised:
        generate(root)
    message = str(raised.value)
    assert "H-TRIG-14 is cited by no http case and not listed as engine-tested" in message
    assert "H-TRIG-99 is listed as engine-tested but defined nowhere" in message


# ------------------------------------------------------------------ the schedule instants


_ROW = re.compile(
    r"^\| `(?P<zone>[^`]+)` \| `(?P<cron>[^`]+)` \| (?P<local>\d{4}-\d{2}-\d{2} \d{2}:\d{2}) "
    r"\| (?P<occurrence>only|first|second|skipped) \| (?P<fires>.+) \|$"
)


def schedule_rows() -> list[dict[str, str]]:
    text = read_text(REPOSITORY_ROOT / TRIGGERS)
    lines = text.split("<!-- schedule-instants -->", 1)[1].strip("\n").splitlines()
    rows: list[dict[str, str]] = []
    for line in lines[2:]:
        if not line.startswith("|"):
            break
        match = _ROW.match(line)
        assert match is not None, line
        rows.append(match.groupdict())
    return rows


def _matches(field: str, value: int) -> bool:
    return field == "*" or value in {int(part) for part in field.split(",")}


def expected_instant(zone: str, local: datetime, occurrence: str) -> datetime | None:
    """The instant a matched local time fires at, by H-TRIG-20 and H-TRIG-21."""
    tz = ZoneInfo(zone)
    first = local.replace(tzinfo=tz, fold=0).astimezone(UTC)
    second = local.replace(tzinfo=tz, fold=1).astimezone(UTC)
    exists = first.astimezone(tz).replace(tzinfo=None) == local
    if not exists:
        assert occurrence == "skipped"
        # The first instant after the gap: the instant at which the offset changes.
        instant = min(first, second)
        while (
            instant.astimezone(tz).utcoffset()
            == (instant + timedelta(minutes=1)).astimezone(tz).utcoffset()
        ):
            instant += timedelta(minutes=1)
        return instant + timedelta(minutes=1)
    if first != second:
        assert occurrence in ("first", "second")
        return first if occurrence == "first" else None
    assert occurrence == "only"
    return first


def test_the_schedule_instants_follow_the_rules() -> None:
    rows = schedule_rows()
    assert len(rows) >= 12
    assert {row["occurrence"] for row in rows} >= {"skipped", "second"}
    assert len({row["zone"] for row in rows if row["zone"] != "UTC"}) >= 2
    for row in rows:
        local = datetime.strptime(row["local"], "%Y-%m-%d %H:%M")
        minute, hour = row["cron"].split()[:2]
        assert _matches(minute, local.minute), row
        assert _matches(hour, local.hour), row
        expected = expected_instant(row["zone"], local, row["occurrence"])
        if expected is None:
            assert row["fires"] == "does not fire", row
        else:
            assert row["fires"].split(",")[0] == expected.strftime("%Y-%m-%dT%H:%M:%SZ"), row


def test_a_wrong_instant_in_the_table_is_caught() -> None:
    local = datetime(2026, 3, 29, 1, 30)
    assert expected_instant("Europe/Lisbon", local, "skipped") == datetime(
        2026, 3, 29, 1, 0, tzinfo=UTC
    )
    local = datetime(2026, 10, 25, 1, 30)
    assert expected_instant("Europe/Lisbon", local, "second") is None
    assert expected_instant("Europe/Lisbon", local, "first") != datetime(
        2026, 10, 25, 1, 30, tzinfo=UTC
    )


def test_the_lifecycle_rules_are_exercised_by_http_cases() -> None:
    """The lifecycle has at least 15 http cases, with a refused promotion and both re-applies."""
    cases: list[dict[str, Any]] = []
    for path in sorted((REPOSITORY_ROOT / "conformance/cases/http").glob("*.yaml")):
        document = load_document(path)
        assert isinstance(document, dict)
        rules = document.get("rules")
        if isinstance(rules, list) and any(
            isinstance(rule, str) and rule.startswith(("H-LIFE-", "H-GATE-")) for rule in rules
        ):
            cases.append(cast("dict[str, Any]", document))
    assert len(cases) >= 15
    codes = {
        diagnostic["code"]
        for case in cases
        for response in case["expect"]["responses"]
        if response.get("body", {}).get("match") == "diagnostics"
        for diagnostic in response["body"]["diagnostics"]
    }
    assert {"PGV059", "PGV061", "PGV062", "PGV063"} <= codes
    assert any("H-LIFE-2" in case["rules"] for case in cases)
