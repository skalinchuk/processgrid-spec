"""The command line, root discovery and running offline."""

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

import pgspec
from pgspec.cli import main
from pgspec.findings import Code, Finding
from pgspec.repo import RepositoryError, find_root, list_files

from .conftest import REPOSITORY_ROOT, WIDGET, Repo, git

ZEROS = (
    "0 schemas, 0 valid examples, 0 invalid examples, 0 cases, 0 events of decide histories, "
    "0 events of eval histories, 0 formatted files, 0 package files, "
    "0 library files"
)


def test_empty_repository_passes_and_reports_zeros(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--root", str(repo.root), "check"]) == 0
    assert capsys.readouterr().out == f"pgspec check: 0 findings; {ZEROS}\n"


def test_absent_directories_and_a_bare_tree_are_tolerated(repo: Repo) -> None:
    repo.write("README.md", "# readme\n")
    report = repo.check()
    assert report.sorted_findings() == []
    assert report.summary() == f"0 findings; {ZEROS}"


def test_check_prints_findings_and_exits_non_zero(
    widget_repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    widget_repo.write("examples/valid/widget/bad.yaml", "kind: Widget\n")
    widget_repo.write("loose.json", '{"a":1}\n')
    assert main(["check", "--root", str(widget_repo.root)]) == 1
    assert capsys.readouterr().out.splitlines() == [
        "examples/valid/widget/bad.yaml#: PGE003 PGS001 'spec' is a required property",
        "loose.json:1: PGF001 not in canonical JSON form; `pgspec fmt` rewrites it",
        "pgspec check: 2 findings; 1 schemas, 1 valid examples, 0 invalid examples, 0 cases, "
        "0 events of decide histories, 0 events of eval histories, 5 formatted files, "
        "0 package files, 0 library files",
    ]


def test_check_writes_results(
    widget_repo: Repo, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    widget_repo.write("examples/valid/widget/ok.yaml", "kind: Widget\nspec:\n  size: 1\n")
    target = tmp_path / "results.json"
    assert main(["--root", str(widget_repo.root), "check", "--results", str(target)]) == 0
    assert '"verdict": "pass"' in target.read_text(encoding="utf-8")
    assert "0 findings" in capsys.readouterr().out


def test_fmt_check_reports_and_fmt_rewrites(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    repo.write("a.json", '{"a":1}')
    repo.write("b.yaml", "a:\n    b: 1 \n")
    assert main(["--root", str(repo.root), "fmt", "--check"]) == 1
    assert capsys.readouterr().out.splitlines() == [
        "a.json:1: PGF001 not in canonical JSON form; `pgspec fmt` rewrites it",
        "b.yaml:2: PGF002 trailing whitespace",
        "b.yaml:2: PGF005 nested block is indented to column 5, expected column 3",
        "pgspec fmt: 3 findings; 2 formatted files",
    ]
    assert repo.read("a.json") == '{"a":1}'

    assert main(["--root", str(repo.root), "fmt"]) == 1
    assert capsys.readouterr().out.splitlines() == [
        "formatted a.json",
        "formatted b.yaml",
        "b.yaml:2: PGF005 nested block is indented to column 5, expected column 3",
        "pgspec fmt: 1 findings; 2 formatted files",
    ]
    assert repo.read("a.json") == '{\n  "a": 1\n}\n'
    assert repo.read("b.yaml") == "a:\n    b: 1\n"

    repo.write("b.yaml", "a:\n  b: 1\n")
    assert main(["--root", str(repo.root), "fmt"]) == 0


def test_usage_errors_exit_with_status_two(capsys: pytest.CaptureFixture[str]) -> None:
    for arguments in ([], ["frobnicate"], ["check", "--no-such-option"]):
        with pytest.raises(SystemExit) as caught:
            main(arguments)
        assert caught.value.code == 2
    capsys.readouterr()


def test_version_is_printed(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as caught:
        main(["--version"])
    assert caught.value.code == 0
    assert capsys.readouterr().out == f"pgspec {pgspec.__version__}\n"


def test_directory_that_is_not_a_repository_is_a_finding(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "a.json").write_text("{", encoding="utf-8")
    assert main(["--root", str(tmp_path), "check"]) == 1
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith(".: PGT001 git ls-files failed")
    assert main(["--root", str(tmp_path / "absent"), "fmt", "--check"]) == 1
    assert capsys.readouterr().out.startswith(".: PGT001 ")


def test_missing_git_is_a_finding_not_a_pass(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", "")
    assert [f.code for f in repo.check().sorted_findings()] == [Code.FILES_UNLISTABLE]


def test_root_is_found_from_the_package_location() -> None:
    package = Path(pgspec.__file__).parent
    assert find_root(package, Path("/")) == REPOSITORY_ROOT


def test_root_of_an_installed_copy_is_the_git_top_level(repo: Repo, tmp_path: Path) -> None:
    installed = tmp_path / "site-packages" / "pgspec"
    installed.mkdir(parents=True)
    nested = repo.root / "a" / "b"
    nested.mkdir(parents=True)
    assert find_root(installed, nested) == repo.root.resolve()
    with pytest.raises(RepositoryError):
        find_root(installed, tmp_path)


def test_no_root_is_a_usage_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    installed = tmp_path / "site-packages" / "pgspec" / "cli.py"
    installed.parent.mkdir(parents=True)
    monkeypatch.setattr("pgspec.cli.__file__", str(installed))
    monkeypatch.chdir(tmp_path)
    assert main(["check"]) == 2
    assert "no repository root" in capsys.readouterr().err


def test_file_list_holds_tracked_and_new_files_but_not_ignored_or_deleted(repo: Repo) -> None:
    repo.write(".gitignore", "ignored/\n")
    repo.write("tracked.json", "{}\n")
    repo.write("gone.json", "{}\n")
    git(repo.root, "add", ".")
    (repo.root / "gone.json").unlink()
    repo.write("new/file.yaml", "a: 1\n")
    repo.write("ignored/file.yaml", "a: 1\n")
    assert list_files(repo.root) == [".gitignore", "new/file.yaml", "tracked.json"]


def test_git_variables_of_a_calling_hook_do_not_redirect_the_file_list(
    repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo.write("a.json", "{}\n")
    other = tmp_path / "other"
    other.mkdir()
    Repo(other).write("b.json", "{}\n")
    monkeypatch.setenv("GIT_DIR", str(other / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(other))
    assert list_files(repo.root) == ["a.json"]


def test_finding_renders_line_pointer_or_bare_path() -> None:
    assert Finding("a.yaml", Code.YAML_SYNTAX, "bad", line=3).render() == "a.yaml:3: PGD003 bad"
    assert (
        Finding("a.json", Code.SCHEMA_ID, "bad", pointer="/$id").render()
        == "a.json#/$id: PGM003 bad"
    )
    assert Finding("a.json", Code.SIDECAR_MISSING, "bad").render() == "a.json: PGE005 bad"


def test_module_and_console_script_run_the_same_program(repo: Repo) -> None:
    for command in ([sys.executable, "-m", "pgspec"], ["pgspec"]):
        completed = subprocess.run(
            [*command, "--root", str(repo.root), "check"],
            capture_output=True,
            text=True,
            check=False,
        )
        assert completed.returncode == 0, completed.stderr
        assert completed.stdout == f"pgspec check: 0 findings; {ZEROS}\n"


OFFLINE_PROBE = """
import sys
from pgspec.cli import main
status = main(["--root", sys.argv[1], "check"])
loaded = sorted({"socket", "ssl", "http.client", "urllib.request"} & set(sys.modules))
print("status", status, "network modules", loaded)
"""


def test_check_runs_without_loading_any_network_module(widget_repo: Repo) -> None:
    widget_repo.schema("schemas/other.schema.json", {"$ref": "widget.schema.json"})
    widget_repo.write("examples/valid/widget/ok.yaml", "kind: Widget\nspec:\n  size: 1\n")
    widget_repo.write("examples/invalid/widget/bad.yaml", "kind: Widget\n")
    widget_repo.write_json(
        "examples/invalid/widget/bad.yaml.expected.json", [{"code": "PGS001", "pointer": ""}]
    )
    completed = subprocess.run(
        [sys.executable, "-c", OFFLINE_PROBE, str(widget_repo.root)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.stdout.splitlines()[-1] == "status 0 network modules []", completed.stderr


def test_reference_to_a_remote_schema_is_reported_without_fetching_it(widget_repo: Repo) -> None:
    # The autouse guard fails this test if anything opens a socket.
    widget_repo.schema(WIDGET, {"properties": {"x": {"$ref": "https://example.com/x.json"}}})
    widget_repo.write("examples/valid/widget/a.yaml", "x: 1\n")
    assert [line.split(" ")[0:2] for line in widget_repo.codes()] == [
        ["examples/valid/widget/a.yaml#:", "PGE003"],
        ["schemas/widget.schema.json#/properties/x/$ref:", "PGM006"],
    ]
    assert "PGS021" in widget_repo.codes()[0]


@pytest.mark.parametrize("command", [["check"], ["fmt", "--check"]])
def test_unexpected_error_is_a_finding_with_its_own_exit_status(
    repo: Repo,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    command: list[str],
) -> None:
    def explode(*_args: object, **_kwargs: object) -> None:
        raise LookupError("the unexpected\nhappened")

    monkeypatch.setattr("pgspec.cli.run_check", explode)
    monkeypatch.setattr("pgspec.cli.run_format", explode)
    results = tmp_path / "results.json"
    extra = ["--results", str(results)] if command == ["check"] else []
    assert main(["--root", str(repo.root), *command, *extra]) == 3
    captured = capsys.readouterr()
    assert captured.out == (
        ".: PGT003 internal error, nothing was checked completely: "
        "LookupError: the unexpected happened\n"
    )
    assert "Traceback" not in captured.out + captured.err
    assert not results.exists()


def test_unexpected_error_does_not_escape_the_program_as_a_traceback(repo: Repo) -> None:
    probe = (
        "import sys, pgspec.cli as cli\n"
        "def explode(root): raise ZeroDivisionError('boom')\n"
        "cli.run_check = explode\n"
        "sys.exit(cli.main(['--root', sys.argv[1], 'check']))\n"
    )
    completed = subprocess.run(
        [sys.executable, "-c", probe, str(repo.root)], capture_output=True, text=True, check=False
    )
    assert completed.returncode == 3
    assert completed.stderr == ""
    assert completed.stdout.startswith(".: PGT003 internal error")


def test_interrupt_is_not_reported_as_an_internal_error(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    def interrupt(*_args: object, **_kwargs: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr("pgspec.cli.run_check", interrupt)
    with pytest.raises(KeyboardInterrupt):
        main(["--root", str(repo.root), "check"])


# ------------------------------------------------------------------ validate

VALID_AGENT = REPOSITORY_ROOT / "examples/valid/agent/minimal.yaml"
INVALID_AGENT = REPOSITORY_ROOT / "examples/invalid/agent/approval-effect-of-the-wrong-form.yaml"
CASE = REPOSITORY_ROOT / "examples/valid/conformance-case/decide-example-no-commands.yaml"


def validated(capsys: pytest.CaptureFixture[str], *arguments: str) -> tuple[int, Any]:
    status = main(["--root", str(REPOSITORY_ROOT), "validate", *arguments])
    output = capsys.readouterr().out
    return status, json.loads(output) if output.startswith("{") else output


def test_validate_reports_the_diagnostics_of_its_sidecar(
    capsys: pytest.CaptureFixture[str],
) -> None:
    status, report = validated(capsys, str(VALID_AGENT), str(INVALID_AGENT))
    assert status == 1
    assert report["formatVersion"] == 1
    assert report["valid"] is False
    valid, invalid = report["files"]
    assert valid == {
        "path": str(VALID_AGENT),
        "schema": "schemas/agent.schema.json",
        "valid": True,
        "diagnostics": [],
    }
    expected = json.loads(Path(f"{INVALID_AGENT}.expected.json").read_text(encoding="utf-8"))
    assert [{"code": d["code"], "pointer": d["pointer"]} for d in invalid["diagnostics"]] == (
        expected
    )
    assert {d["severity"] for d in invalid["diagnostics"]} == {"error"}


def test_validate_reports_the_expected_member_and_fix_of_an_unmatched_union(
    capsys: pytest.CaptureFixture[str],
) -> None:
    renamed = REPOSITORY_ROOT / "examples/invalid/trigger/schedule-type-under-another-name.yaml"
    status, report = validated(capsys, str(renamed))
    assert status == 1
    (found,) = report["files"][0]["diagnostics"]
    assert found["code"] == "PGS019"
    assert found["pointer"] == "/spec/schedule"
    assert found["expected"] == "type: one of cron, interval, once"
    assert found["fix"]["replacement"] == {
        "pointer": "/spec/schedule",
        "value": {"type": "cron", "cron": "30 2 * * 1-5"},
    }


def test_validate_exits_zero_when_every_file_is_valid(capsys: pytest.CaptureFixture[str]) -> None:
    status, report = validated(capsys, str(VALID_AGENT))
    assert status == 0
    assert report["valid"] is True


def test_validate_takes_a_kind_or_a_schema(capsys: pytest.CaptureFixture[str]) -> None:
    status, report = validated(capsys, "--kind", "Process", str(VALID_AGENT))
    assert status == 1
    assert report["files"][0]["schema"] == "schemas/process.schema.json"
    schema = "conformance/case.schema.json"
    status, report = validated(capsys, "--schema", f"./{schema}", str(CASE))
    assert (status, report["files"][0]["schema"]) == (0, schema)


def test_validate_reports_a_file_that_cannot_be_read(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    twice = tmp_path / "twice.yaml"
    twice.write_text("kind: Agent\nkind: Skill\n", encoding="utf-8")
    missing = tmp_path / "missing.json"
    status, report = validated(capsys, str(twice), str(missing))
    assert status == 1
    first, second = report["files"]
    assert first["schema"] is None
    assert [d["code"] for d in first["diagnostics"]] == ["PGD004"]
    assert first["diagnostics"][0]["line"] == 2
    assert [d["code"] for d in second["diagnostics"]] == ["PGD001"]


def test_validate_prints_text_on_request(capsys: pytest.CaptureFixture[str]) -> None:
    status, output = validated(capsys, "--format", "text", str(VALID_AGENT), str(INVALID_AGENT))
    assert status == 1
    lines = output.splitlines()
    assert lines[0].startswith(f"{INVALID_AGENT}#/spec/policy/approvals/0/effect: PGS014 ")
    assert lines[1] == "pgspec validate: 1 diagnostics; 2 files, 1 invalid"


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (["--kind", "Workflow"], "no manifest kind 'Workflow'"),
        (["--schema", "schemas/absent.schema.json"], "no schema 'schemas/absent.schema.json'"),
    ],
)
def test_validate_rejects_a_selection_that_names_no_schema(
    capsys: pytest.CaptureFixture[str], arguments: list[str], message: str
) -> None:
    status = main(["--root", str(REPOSITORY_ROOT), "validate", *arguments, str(VALID_AGENT)])
    assert status == 2
    assert message in capsys.readouterr().err


def test_validate_needs_a_file_and_one_selection(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as raised:
        main(["validate"])
    assert raised.value.code == 2
    with pytest.raises(SystemExit) as both:
        main(["validate", "--kind", "Agent", "--schema", "x", str(VALID_AGENT)])
    assert both.value.code == 2
    del capsys
