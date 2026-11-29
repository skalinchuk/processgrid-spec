"""Every intent, in every language that has an expression for it, gives its expected outcome."""

from __future__ import annotations

import re
from dataclasses import replace

import pytest
from jsonschema import Draft202012Validator

from expressions.common import reference
from expressions.common.diagnostics import Json
from expressions.common.intents import LANGUAGES, Intent, load_all, run, run_naive
from expressions.common.jsonequal import json_equal

INTENTS = load_all()
PAIRS = [(intent, language) for intent in INTENTS for language in LANGUAGES]


def _id(pair: tuple[Intent, str]) -> str:
    return f"{pair[0].id}-{pair[1]}"


@pytest.mark.parametrize("pair", PAIRS, ids=[_id(p) for p in PAIRS])
def test_intent(pair: tuple[Intent, str]) -> None:
    intent, language = pair
    result = run(intent, language)
    assert result.status in ("pass", "inexpressible", "not-detected"), result.detail


@pytest.mark.parametrize("intent", INTENTS, ids=[i.id for i in INTENTS])
def test_intent_is_well_formed(intent: Intent) -> None:
    assert intent.path.stem == intent.id
    assert re.fullmatch(r"[a-z][a-z0-9]*(-[a-z0-9]+)*", intent.id)
    assert 1 <= intent.behaviour <= 45
    for name, variable in intent.variables.items():
        assert name in ("input", "state", "steps", "trigger")
        Draft202012Validator.check_schema(variable["type"])  # type: ignore[arg-type]
        Draft202012Validator(variable["type"]).validate(variable["value"])  # type: ignore[arg-type]
    if intent.more_cases:
        assert intent.expect["outcome"] == "value", "only a value intent has further cases"
    for case in intent.more_cases:
        assert set(case) == {"values", "value"}
        changed = case["values"]
        assert isinstance(changed, dict) and changed
        for name, value in changed.items():
            assert name in intent.variables
            Draft202012Validator(intent.variables[name]["type"]).validate(value)  # type: ignore[arg-type]
    for language in LANGUAGES:
        entry = intent.entries[language]
        if not intent.expressible(language):
            assert entry.get("note"), f"{language} needs a note saying what to do instead"
        if intent.expect["outcome"] == "type-error" and language != "cel":
            assert entry.get("staticCheck") in ("detected", "not-detected")


@pytest.mark.parametrize(
    "pair",
    [(i, lang) for i in INTENTS for lang in LANGUAGES if "naive" in i.entries[lang]],
    ids=_id,
)
def test_naive_expression_gives_the_recorded_value(pair: tuple[Intent, str]) -> None:
    intent, language = pair
    naive = intent.entries[language]["naive"]
    assert isinstance(naive, dict)
    assert json_equal(run_naive(intent, language), naive["value"])


def test_a_solution_that_fails_one_case_fails_the_intent() -> None:
    decimal = next(i for i in INTENTS if i.id == "decimal-sum-exact")
    rounded: dict[str, Json] = {"expression": "$round(input.a + input.b, 2) = 0.3"}
    trial = replace(decimal, entries={**decimal.entries, "jsonata": rounded})
    _, *others = trial.cases
    assert others, "the intent has a case that rounding gets wrong"
    assert run(replace(trial, more_cases=()), "jsonata").status == "pass"
    assert run(trial, "jsonata").status == "fail"


def test_at_least_forty_intents_cover_every_behaviour() -> None:
    assert len(INTENTS) >= 40
    assert {i.behaviour for i in INTENTS} == set(range(1, 46))


# The behaviours the profile must express, marked R in the intents' README.
REQUIRED = {*range(1, 16), 17, *range(19, 25), 26, 29, 35, 42, 43, 44, 45}

# The behaviours the profile does not express: the need as the profile names it, and the reason.
# The profile lists the same needs under "Not expressible in this profile".
CEL_GAPS: dict[int, tuple[str, str]] = {
    16: ("Exact decimal arithmetic", "numbers are binary doubles; the profile has no decimal type"),
    25: ("The first n items of a list", "no slice function; the CEL list extension has one"),
    30: ("Remove duplicates from a list", "no distinct function; the CEL list extension has one"),
    31: ("Sum a field over a list", "no sum function and no fold macro"),
    34: ("Merge two objects", "a map literal cannot take the members of another map"),
    40: ("Lower case before comparing", "no case conversion; the CEL string extension has one"),
}


def test_cel_expresses_every_behaviour_but_the_listed_gaps() -> None:
    behaviours = {i.behaviour for i in INTENTS}
    inexpressible = {i.behaviour for i in INTENTS if not i.expressible("cel")}
    assert inexpressible == set(CEL_GAPS)
    for behaviour in sorted(behaviours - set(CEL_GAPS)):
        intents = [i for i in INTENTS if i.behaviour == behaviour]
        assert all(i.expressible("cel") for i in intents), behaviour


def test_no_required_behaviour_is_a_gap() -> None:
    assert {i.behaviour for i in INTENTS} >= REQUIRED
    assert not REQUIRED & set(CEL_GAPS)


# Gaps of this prototype that the profile closed after the spike, by adopting a function of
# the CEL extension libraries that the prototype does not implement: behaviour -> function.
CLOSED_BY_THE_PROFILE: dict[int, str] = {
    25: "slice",
    30: "distinct",
    40: "lowerAscii",
}


def test_the_profile_lists_the_same_gaps() -> None:
    profile = (INTENTS[0].path.parents[3] / "profiles" / "expression-cel.md").read_text(
        encoding="utf-8"
    )
    section = profile.split("### Not expressible in this profile", 1)[1].split("\n#", 1)[0]
    rows = re.findall(r"^\| ([^|]+?) \|", section, flags=re.MULTILINE)
    listed = {row for row in rows if row not in ("Need", "---")}
    open_gaps = {b: gap for b, gap in CEL_GAPS.items() if b not in CLOSED_BY_THE_PROFILE}
    assert set(CLOSED_BY_THE_PROFILE) <= set(CEL_GAPS)
    assert listed == {need for need, _ in open_gaps.values()}
    adopted = profile.split("#### Functions of the extension libraries", 1)[1].split("\n## ", 1)[0]
    for function in CLOSED_BY_THE_PROFILE.values():
        assert f"| `{function}` |" in adopted, function


# The CEL expressions of the intents, cross-checked against the two CEL libraries for Python.
CEL_VALUE_INTENTS = [
    i for i in INTENTS if "expression" in i.entries["cel"] and i.expect["outcome"] == "value"
]
LIBRARY_DIVERGENCES = {
    ("add-duration", "common-expression-language"): "string(timestamp) writes +00:00, not Z",
}


@pytest.mark.parametrize("library", reference.LIBRARIES)
@pytest.mark.parametrize("intent", CEL_VALUE_INTENTS, ids=[i.id for i in CEL_VALUE_INTENTS])
def test_cel_libraries_agree_on_the_intents(intent: Intent, library: str) -> None:
    values = reference.bound_values(intent.schemas, intent.values)
    found = reference.evaluate(library, str(intent.entries["cel"]["expression"]), values)
    agrees = json_equal(found, intent.expect["value"])
    assert agrees == ((intent.id, library) not in LIBRARY_DIVERGENCES), found
