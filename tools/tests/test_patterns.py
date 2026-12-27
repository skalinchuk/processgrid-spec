"""Regular expressions: the portable subset, and the meaning `pgspec` gives a pattern."""

import re
from pathlib import Path
from typing import cast

import pytest
import yaml

from pgspec.patterns import PatternError, parse, problem, to_ecma_python, to_python
from pgspec.schemas import profile_pattern

from .conftest import REPOSITORY_ROOT, Repo

# The cases every implementation of the subset in this repository is held to.
CASES_FILE = REPOSITORY_ROOT / "spikes" / "regex-subset-cases.yaml"


def _cases() -> dict[str, list[object]]:
    return cast("dict[str, list[object]]", yaml.safe_load(CASES_FILE.read_text(encoding="utf-8")))


SHARED = _cases()
MEANING = [cast("dict[str, object]", case) for case in SHARED["meaning"]]


@pytest.mark.parametrize("pattern", SHARED["accepted"])
def test_shared_accepted_patterns_are_in_the_subset(pattern: str) -> None:
    assert problem(pattern) is None
    re.compile(to_python(pattern))


@pytest.mark.parametrize("pattern", SHARED["rejected"])
def test_shared_rejected_patterns_are_outside_the_subset(pattern: str) -> None:
    assert problem(pattern) is not None
    with pytest.raises(PatternError):
        to_python(pattern)


@pytest.mark.parametrize(
    "case",
    MEANING,
    ids=[f"{case['pattern']}-{case['text']!a}" for case in MEANING],
)
def test_shared_meaning_is_the_meaning_of_the_translation(case: dict[str, object]) -> None:
    pattern, text = str(case["pattern"]), str(case["text"])
    assert (re.search(to_python(pattern), text) is not None) is case["matches"]


def test_shared_case_file_is_not_empty() -> None:
    assert len(SHARED["accepted"]) >= 20
    assert len(SHARED["rejected"]) >= 20
    assert len(MEANING) >= 10


@pytest.mark.parametrize(
    ("pattern", "reason"),
    [
        (r"\p{L}", "Unicode property"),
        ("(?=a)", "lookaround"),
        ("(?<n>a)", "named groups"),
        ("(?i)a", "inline flags"),
        (r"(a)\1", "backreferences"),
        (r"\q", "not an escape"),
        ("x{,3}", "followed by a number"),
        ("x{3", "unterminated"),
        ("a{2,1}", "out of order"),
        ("{", "must be escaped unless"),
        ("}", "must be escaped"),
        ("*a", "nothing to repeat"),
        ("a**", "cannot follow a quantifier"),
        ("^*", "anchor cannot be repeated"),
        ("(a", "missing ')'"),
        ("a)", "unbalanced"),
        ("[]", "empty character class"),
        ("[a", "missing ']'"),
        ("[[a]]", "'[' must be escaped"),
        ("[a&&b]", "set operations"),
        ("[a-z-0]", "'-' must be first or last"),
        (r"[\d-z]", "between two single characters"),
        ("[\u0430-\u044f]", "ASCII"),
        ("[z-a]", "out of order"),
        (r"[\S]", "not allowed inside a character class"),
        ("[\\", "ends with a backslash"),
        (r"\ud800", "surrogate"),
        ("\ud800", "surrogate"),
        (r"\x4", "hexadecimal digits"),
        ("\\", "ends with a backslash"),
    ],
)
def test_rejections_say_why(pattern: str, reason: str) -> None:
    message = problem(pattern)
    assert message is not None
    assert reason in message


@pytest.mark.parametrize(
    ("pattern", "text", "matches"),
    [
        ("^abc$", "abc", True),
        ("^abc$", "abc\n", False),
        ("^a.b$", "a\u2028b", False),
        ("^a.b$", "a\u2029b", False),
        ("^a.b$", "a\nb", False),
        (r"^\d$", "\u0663", False),
        (r"^\D$", "\u0663", True),
        (r"^\W$", "é", True),
        (r"^\s$", "\u00a0", False),
        (r"^\S$", "\u00a0", True),
        (r"^[\w-]+$", "lab-07", True),
        (r"^[^\d]+$", "abc", True),
        ("^(?:ab|cd){2}$", "abcd", True),
        ("^x{2,}$", "xxxx", True),
        ("^x{2,3}?$", "xxxx", False),
        (r"^\x41é\t$", "Aé\t", True),
        ("^[\\-a]+$", "-a-", True),
        ("^😀+$", "😀😀", True),
        ("^$", "", True),
        ("a|", "zzz", True),
    ],
)
def test_translation_has_the_profile_meaning(pattern: str, text: str, matches: bool) -> None:
    assert (re.search(to_python(pattern), text) is not None) is matches


def test_negated_class_matches_code_points_outside_the_basic_plane() -> None:
    pattern = to_python("^[^a-z]$")
    assert re.search(pattern, "a") is None
    assert re.search(pattern, "\U0001f600") is not None
    assert parse("") is not None


def test_patterns_outside_the_subset_keep_their_native_meaning() -> None:
    assert profile_pattern(r"(?=a)a") == r"(?=a)a"
    assert profile_pattern("^a$") == "^[\\x61]\\Z"


def _pattern_repo(repo: Repo, pattern: str) -> Repo:
    path = "schemas/code.schema.json"
    repo.schema(path, {"type": "string", "pattern": pattern})
    repo.write_json("schemas/index.json", {"code": path})
    repo.diagnostics_table()
    return repo


@pytest.mark.parametrize(
    ("pattern", "text"),
    [
        ("^[a-z]+$", "abc\n"),
        (r"^\d+$", "١٢"),
        (r"^\w+$", "é"),
        ("^a.b$", "a\rb"),
    ],
)
def test_examples_are_validated_with_the_profile_meaning(
    repo: Repo, pattern: str, text: str
) -> None:
    _pattern_repo(repo, pattern)
    repo.write_json("examples/invalid/code/native-match.json", text)
    repo.write_json(
        "examples/invalid/code/native-match.json.expected.json",
        [{"code": "PGS014", "pointer": ""}],
    )
    assert repo.codes() == []


def test_pattern_properties_keys_have_the_profile_meaning(repo: Repo) -> None:
    path = "schemas/map.schema.json"
    repo.schema(
        path,
        {
            "type": "object",
            "patternProperties": {"^[a-z]+$": {"type": "integer"}},
            "additionalProperties": False,
        },
    )
    repo.write_json("schemas/index.json", {"map": path})
    repo.diagnostics_table()
    repo.write_json("examples/valid/map/plain.json", {"abc": 1})
    repo.write_json("examples/invalid/map/newline-key.json", {"abc\n": 1})
    repo.write_json(
        "examples/invalid/map/newline-key.json.expected.json",
        [{"code": "PGS005", "pointer": "/abc\n"}],
    )
    assert repo.codes() == []


def test_translation_is_needed_for_the_examples(tmp_path: Path) -> None:
    # The native meaning would accept the text that the profile rejects.
    assert re.search("^[a-z]+$", "abc\n") is not None
    assert re.search(to_python("^[a-z]+$"), "abc\n") is None
    del tmp_path


@pytest.mark.parametrize(
    ("pattern", "text", "matches"),
    [
        ("^(?=a)a", "a", True),
        ("^(?=a)a", "b", False),
        ("^(?!a).", "a", False),
        ("^(?!a).", "b", True),
        ("(?<=ab)c", "abc", True),
        ("(?<=ab)c", "xbc", False),
        ("(?<!a|b)c", "bc", False),
        ("(?<!a|b)c", "xc", True),
        ("(?<=(?:ab|cd))e", "cde", True),
        ("(?<=a{2}(?:)*)b", "aab", True),
        ("(?<=a{2})b", "ab", False),
        # ECMA-262 `\\s` is wider than the portable `\\s`.
        ("^\\s$", "\u00a0", True),
        ("^\\s$", "\u3000", True),
        ("^[\\s]$", "\ufeff", True),
        ("^\\S$", "\u00a0", False),
        ("^\\s$", "\u200b", False),
        ("^\\d$", "\u0663", False),
    ],
)
def test_an_ecma_pattern_has_its_ecma_meaning(pattern: str, text: str, matches: bool) -> None:
    assert (re.search(to_ecma_python(pattern), text) is not None) is matches


@pytest.mark.parametrize(
    ("pattern", "reason"),
    [
        ("(?<=a+)b", "a lookbehind of variable length is not decided here"),
        ("(?<=a|bc)d", "a lookbehind of variable length is not decided here"),
        ("(?=a)*", "a lookaround cannot be repeated"),
        ("(?<n>a)", "named groups are not in the subset"),
        ("\\p{L}", "Unicode property escapes"),
    ],
)
def test_an_ecma_pattern_not_decided_here_says_why(pattern: str, reason: str) -> None:
    with pytest.raises(PatternError, match=re.escape(reason)):
        to_ecma_python(pattern)


def test_the_portable_meaning_is_unchanged_by_the_ecma_reading() -> None:
    assert re.search(to_python("^\\s$"), "\u00a0") is None
    with pytest.raises(PatternError):
        to_python("^(?=a)a")
