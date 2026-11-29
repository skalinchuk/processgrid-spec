"""The digests in the lockfiles of the packages under examples/packages/, recomputed.

Every lockfile pins each package it depends on to the package digest of
docs/versioning.md. This test computes the digest of every package under
examples/packages/ by that rule and compares it with what each lockfile records, so that
a change to a file of a package that is not followed by a new lockfile fails.
"""

from pathlib import Path

import pytest

from pgspec.documents import JsonValue, load_yaml

from .conftest import REPOSITORY_ROOT
from .test_versioning import canonical, sha256

PACKAGES = REPOSITORY_ROOT / "examples" / "packages"
DESCRIPTOR = "processgrid.yaml"
LOCKFILE = "processgrid.lock"


def package_digest(root: Path) -> str:
    """Return the digest of the package at ``root``: the descriptor with every other file."""
    files: dict[str, JsonValue] = {}
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        relative = path.relative_to(root).as_posix()
        if relative in (DESCRIPTOR, LOCKFILE):
            continue
        if any(segment.startswith(".") for segment in relative.split("/")):
            continue
        files[relative] = sha256(path.read_bytes())
    manifest = load_yaml((root / DESCRIPTOR).read_text(encoding="utf-8"))
    return sha256(canonical({"manifest": manifest, "files": files}).encode("utf-8"))


def packages() -> dict[str, tuple[str, str]]:
    """Return the name of every package under examples/packages/ with its version and digest."""
    found: dict[str, tuple[str, str]] = {}
    for descriptor in sorted(PACKAGES.glob(f"*/{DESCRIPTOR}")):
        data = load_yaml(descriptor.read_text(encoding="utf-8"))
        assert isinstance(data, dict)
        metadata = data["metadata"]
        assert isinstance(metadata, dict)
        name, version = metadata["name"], metadata["version"]
        assert isinstance(name, str)
        assert isinstance(version, str)
        found[name] = (version, package_digest(descriptor.parent))
    return found


LOCKFILES = sorted(PACKAGES.glob(f"*/{LOCKFILE}"))


def test_there_is_a_lockfile_with_a_digest_to_check() -> None:
    assert any("digest:" in path.read_text(encoding="utf-8") for path in LOCKFILES)


@pytest.mark.parametrize("lockfile", LOCKFILES, ids=[p.parent.name for p in LOCKFILES])
def test_every_locked_package_has_the_digest_of_its_content(lockfile: Path) -> None:
    known = packages()
    data = load_yaml(lockfile.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    locked = data["packages"]
    assert isinstance(locked, dict)
    for name, entry in locked.items():
        assert isinstance(entry, dict)
        assert name in known, f"{name} is not a package under examples/packages"
        version, digest = known[name]
        assert entry["version"] == version
        assert entry["digest"] == digest, f"the digest of {name} is now {digest}"


def test_a_change_to_any_file_of_a_package_changes_its_digest(tmp_path: Path) -> None:
    for source in PACKAGES.glob(f"*/{DESCRIPTOR}"):
        target = tmp_path / source.parent.name
        target.mkdir()
        for path in source.parent.rglob("*"):
            if path.is_file():
                copy = target / path.relative_to(source.parent)
                copy.parent.mkdir(parents=True, exist_ok=True)
                copy.write_bytes(path.read_bytes())
        before = package_digest(target)
        (target / LOCKFILE).write_text("changed\n", encoding="utf-8")
        (target / ".hidden").write_text("ignored\n", encoding="utf-8")
        assert package_digest(target) == before
        (target / "README.md").write_bytes((target / "README.md").read_bytes() + b"\n")
        assert package_digest(target) != before
