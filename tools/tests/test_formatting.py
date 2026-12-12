"""Canonical form: (d) formatting."""

import pytest

from pgspec.check import run_format
from pgspec.formatting import canonical_json, is_exempt

from .conftest import Repo

CANONICAL_JSON = (
    '{\n  "b": 1,\n  "a": [\n    1.0,\n    1e5,\n    "é"\n  ],\n  "e": {},\n  "l": []\n}\n'
)
CANONICAL_YAML = (
    "# leading comment\na:\n  b: 1  # trailing comment\n  c:\n    - x\n    - y: 1\n      z: 2\n"
)


def rendered(repo: Repo, *, rewrite: bool = False) -> list[str]:
    return [f.render() for f in run_format(repo.root, rewrite=rewrite).sorted_findings()]


def test_canonical_files_pass(repo: Repo) -> None:
    repo.write("data/a.json", CANONICAL_JSON)
    repo.write("data/a.yaml", CANONICAL_YAML)
    repo.write("data/empty.yml", "")
    report = run_format(repo.root, rewrite=False)
    assert report.sorted_findings() == []
    assert report.formatted_files == 3


def test_canonical_json_keeps_key_order_and_number_spelling() -> None:
    assert canonical_json('{"b":1,"a":[1.0,1e5,"\\u00e9"],"e":{},"l":[]}') == CANONICAL_JSON


@pytest.mark.parametrize(
    ("text", "line"),
    [
        ('{\n    "a": 1\n}\n', 2),
        ('{"a": 1}\n', 1),
        ('{\n  "a": 1\n}', 3),
        ('{\n  "a": 1\n}\n\n', 4),
        ('{\n  "a": 1 \n}\n', 2),
        ('{\r\n  "a": 1\r\n}\r\n', 1),
        ('{\n\t"a": 1\n}\n', 2),
    ],
)
def test_json_not_in_canonical_form_is_a_finding(repo: Repo, text: str, line: int) -> None:
    repo.write("a.json", text)
    assert rendered(repo) == [
        f"a.json:{line}: PGF001 not in canonical JSON form; `pgspec fmt` rewrites it"
    ]


def test_json_is_rewritten(repo: Repo) -> None:
    repo.write("a.json", '{"b":1,"a":[1.0,1e5,"\\u00e9"],"e":{},"l":[]}')
    report = run_format(repo.root, rewrite=True)
    assert report.rewritten == ["a.json"]
    assert report.sorted_findings() == []
    assert repo.read("a.json") == CANONICAL_JSON


def test_json_that_does_not_parse_is_reported_and_left_alone(repo: Repo) -> None:
    repo.write("a.json", '{"a": 1,}\n')
    repo.write("b.json", '{"a": 1, "a": 2}\n')
    findings = rendered(repo, rewrite=True)
    assert [line.split(" ")[0:2] for line in findings] == [
        ["a.json:1:", "PGD002"],
        ["b.json#:", "PGD004"],
    ]
    assert repo.read("a.json") == '{"a": 1,}\n'
    assert repo.read("b.json") == '{"a": 1, "a": 2}\n'


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("a: 1 \nb: 2\n", ["a.yaml:1: PGF002 trailing whitespace"]),
        ("a: 1\nb: 2", ["a.yaml:2: PGF004 no newline at end of file"]),
        ("a: 1\n\n\n", ["a.yaml:3: PGF004 blank line at end of file"]),
        (
            "a: 1\r\nb: 2\r\n",
            ["a.yaml:1: PGF006 carriage return", "a.yaml:2: PGF006 carriage return"],
        ),
        ("\ufeffa: 1\n", ["a.yaml:1: PGF006 starts with a byte order mark"]),
        ('a: "x\ty"\n', ["a.yaml:1: PGF003 tab character"]),
        (
            "a:\n    b: 1\n",
            ["a.yaml:2: PGF005 nested block is indented to column 5, expected column 3"],
        ),
        (
            "a:\n- x\n- y\n",
            ["a.yaml:2: PGF005 nested block is indented to column 1, expected column 3"],
        ),
        (
            "-   a: 1\n    b: 2\n",
            ["a.yaml:1: PGF005 nested block is indented to column 5, expected column 3"],
        ),
        ("a: 1\na: 2\n", ["a.yaml:2: PGD004 duplicate key 'a'"]),
        ("a: [1\n", None),
    ],
)
def test_yaml_not_in_canonical_form_is_a_finding(
    repo: Repo, text: str, expected: list[str] | None
) -> None:
    repo.write("a.yaml", text)
    findings = rendered(repo)
    if expected is None:
        assert len(findings) == 1
        assert " PGD003 invalid YAML" in findings[0]
    else:
        assert findings == expected


def test_yaml_flow_collections_and_scalars_are_not_indentation_checked(repo: Repo) -> None:
    repo.write("a.yaml", "a: {b: [1,\n      2]}\nc: |\n      deep text\nd: &x\n  k: 1\ne: *x\n")
    assert rendered(repo) == []


def test_yaml_anchored_and_tagged_blocks_are_measured_at_their_content(repo: Repo) -> None:
    repo.write(
        "a.yaml", "a: &m\n  k: 1\nb: &s\n  # note\n  - 1\n  - &n\n    - 2\nc: !!seq\n  - 3\n"
    )
    assert rendered(repo) == []
    repo.write("a.yaml", "a: &m\n    k: 1\nb: &s\n\n    - 1\n")
    assert rendered(repo) == [
        "a.yaml:2: PGF005 nested block is indented to column 5, expected column 3",
        "a.yaml:5: PGF005 nested block is indented to column 5, expected column 3",
    ]


def test_yaml_whitespace_is_fixed_and_comments_survive(repo: Repo) -> None:
    repo.write("a.yaml", "\ufeff# keep me \r\na: 1   # and me\t\r\nb:\r\n  - x  \r\n\r\n\r\n")
    report = run_format(repo.root, rewrite=True)
    assert report.rewritten == ["a.yaml"]
    assert report.sorted_findings() == []
    assert repo.read("a.yaml") == "# keep me\na: 1   # and me\nb:\n  - x\n"


def test_yaml_indentation_is_reported_but_not_rewritten(repo: Repo) -> None:
    text = "a:\n    b: 1\n"
    repo.write("a.yaml", text)
    report = run_format(repo.root, rewrite=True)
    assert report.rewritten == []
    assert [f.code.value for f in report.sorted_findings()] == ["PGF005"]
    assert repo.read("a.yaml") == text


def test_yaml_is_not_rewritten_when_that_would_change_the_data(repo: Repo) -> None:
    text = "a: |\n  line with trailing spaces  \n  end\n"
    repo.write("a.yaml", text)
    report = run_format(repo.root, rewrite=True)
    assert report.rewritten == []
    assert [f.render() for f in report.sorted_findings()] == [
        "a.yaml:2: PGF002 trailing whitespace"
    ]
    assert repo.read("a.yaml") == text


def test_yaml_holding_only_a_newline_is_emptied(repo: Repo) -> None:
    repo.write("a.yaml", "\n")
    assert rendered(repo) == ["a.yaml:1: PGF004 blank line at end of file"]
    assert run_format(repo.root, rewrite=True).sorted_findings() == []
    assert repo.read("a.yaml") == ""


@pytest.mark.parametrize(
    "path",
    [".github/workflows/ci.yml", "package-lock.json", "tools/pnpm-lock.yaml", "x/deps.lock.json"],
)
def test_exempt_files_are_not_rewritten_but_must_parse(repo: Repo, path: str) -> None:
    assert is_exempt(path)
    loose = '{"a":   1}' if path.endswith(".json") else "a:\n      b: 1   \n"
    repo.write(path, loose)
    report = run_format(repo.root, rewrite=True)
    assert report.sorted_findings() == []
    assert report.rewritten == []
    assert repo.read(path) == loose

    repo.write(path, "{")
    codes = [f.code.value for f in run_format(repo.root, rewrite=False).sorted_findings()]
    assert codes in (["PGD002"], ["PGD003"])


@pytest.mark.parametrize(
    "path", ["block.json", "locksmith.yaml", "github/x.yaml", "a/.github.json"]
)
def test_similar_names_are_not_exempt(path: str) -> None:
    assert not is_exempt(path)


def test_the_lockfile_of_a_package_is_formatted(repo: Repo) -> None:
    # Unlike the lockfiles of other tools, `processgrid.lock` is YAML in canonical form.
    path = "lab-bench/processgrid.lock"
    assert not is_exempt(path)
    repo.write(path, "packages:\n    lab-bench: {}\n")
    codes = [f.code.value for f in run_format(repo.root, rewrite=False).sorted_findings()]
    assert codes == ["PGF005"]
    repo.write(path, "packages:\n  lab-bench: {}\n")
    assert run_format(repo.root, rewrite=False).sorted_findings() == []


def test_files_git_ignores_are_not_checked(repo: Repo) -> None:
    repo.write(".gitignore", "build/\n")
    repo.write("build/out.json", "{")
    repo.write("notes.txt", "{")
    report = run_format(repo.root, rewrite=False)
    assert report.sorted_findings() == []
    assert report.formatted_files == 0
