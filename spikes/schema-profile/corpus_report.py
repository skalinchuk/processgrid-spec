"""Write `corpus-report.md`: profile membership of the corpus, raw and after normalisation.

Usage: python corpus_report.py [OUTPUT-FILE]
"""

from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import profile_lint
from canonical import load_json
from normalise import REJECTIONS, RULES, normalise, normalise_in_full
from shapes import EMITTERS, HERE, shape_ids

TITLES = {"pydantic": "Pydantic", "zod": "Zod", "typebox": "TypeBox"}

# What the emitted schema does not say about the library's own validation. These were
# checked by hand against each library; the profile check cannot see them.
GAPS: list[tuple[str, str, str]] = [
    (
        "all",
        "refinement",
        "All three libraries emit a plain integer: the custom check is "
        "dropped silently, so the schema accepts odd numbers that the library rejects.",
    ),
    (
        "pydantic",
        "money",
        "max_digits and decimal_places are not emitted, and a Decimal is "
        'emitted as anyOf number or any string: "abc" is valid against the schema.',
    ),
    (
        "pydantic",
        "decimal",
        "A Decimal is emitted as anyOf number or any string, without a pattern.",
    ),
    (
        "pydantic",
        "time",
        "format: time (RFC 3339) requires an offset; Pydantic accepts 10:20:30 without one.",
    ),
    (
        "pydantic",
        "date-time",
        "format: date-time (RFC 3339) requires an offset; Pydantic "
        "accepts 2024-01-01T10:20:30 without one.",
    ),
    (
        "pydantic",
        "map-key-pattern",
        "The key pattern is emitted as patternProperties without "
        "additionalProperties: false, so keys that do not match are allowed by the schema and "
        "rejected by Pydantic. TypeBox emits the same.",
    ),
    (
        "zod",
        "date-time",
        "z.iso.datetime() accepts only the offset Z by default, and the "
        "emitted pattern says so; a schema from another library with format: date-time accepts "
        "every offset.",
    ),
    ("zod", "time", "z.iso.time() is emitted as a pattern without format."),
    (
        "zod",
        "integer",
        "z.number().int() is emitted with the bounds of a safe integer; "
        "Pydantic and TypeBox emit an unbounded integer.",
    ),
    (
        "zod",
        "object-required-fields",
        "z.object strips unknown keys, so the input schema is "
        'open; the output schema (io: "output") closes it with additionalProperties: false.',
    ),
    (
        "typebox",
        "tuple-with-rest",
        "Type.Rest inside Type.Tuple is a static-type instruction; "
        'it is emitted as an item with type: "rest", which is not a JSON Schema type.',
    ),
    (
        "typebox",
        "tuple",
        "Tuples are emitted in the draft 7 form, items as a list with "
        "additionalItems, which is not valid JSON Schema 2020-12.",
    ),
    (
        "pydantic",
        "optional-field",
        "Pydantic cannot leave a field out without a default; "
        'the model needs default "", which is emitted.',
    ),
]


@dataclass
class Outcome:
    emitter: str
    shape: str
    status: str  # inexpressible | raw | normalised | rejected
    rules: list[str] = field(default_factory=list[str])
    raw_constructs: list[str] = field(default_factory=list[str])
    violations: list[profile_lint.Violation] = field(default_factory=list[profile_lint.Violation])
    reason: str = ""
    # construct -> the rules without which it would remain
    handled: dict[str, set[str]] = field(default_factory=dict[str, set[str]])
    # why constructs an approximate rule would rewrite were left as they are
    declined: list[str] = field(default_factory=list[str])
    # the rules that fire when approximate rules are asked for, and whether the result is
    # then in the profile
    approximate_rules: list[str] = field(default_factory=list[str])
    approximate_usable: bool = False

    @property
    def usable(self) -> bool:
        return self.status in ("raw", "normalised")


def construct(violation: profile_lint.Violation) -> str:
    """A short name for the construct a violation is about."""
    if violation.rule == "keyword":
        last = violation.pointer.rsplit("/", 1)[-1].replace("~1", "/").replace("~0", "~")
        return f"keyword {last}"
    return violation.rule


def explain(violations: list[profile_lint.Violation]) -> list[profile_lint.Violation]:
    """The violations worth showing: without the meta-schema's generic line."""
    return [v for v in violations if v.rule != "meta-schema"]


def assess(emitter: str, shape: str, inexpressible: dict[str, str]) -> Outcome:
    if shape in inexpressible:
        return Outcome(emitter, shape, "inexpressible", reason=inexpressible[shape])
    schema = load_json(HERE / "corpus" / emitter / f"{shape}.json")
    raw = profile_lint.lint(schema)
    constructs = sorted({construct(v) for v in explain(raw)})
    if not raw:
        return Outcome(emitter, shape, "raw", approximate_usable=True)
    normalised = normalise_in_full(schema)
    fired = normalised.fired
    after = profile_lint.lint(normalised.schema)
    outcome = Outcome(emitter, shape, "normalised" if not after else "rejected", fired,
                      constructs, explain(after), declined=normalised.declined)  # fmt: skip
    approximate, outcome.approximate_rules = normalise(schema, approximate=True)
    outcome.approximate_usable = profile_lint.in_profile(approximate)
    remaining = {construct(v) for v in outcome.violations}
    for rule in fired:
        ablated, _ = normalise(schema, frozenset({rule}))
        for name in {construct(v) for v in explain(profile_lint.lint(ablated))} - remaining:
            outcome.handled.setdefault(name, set()).add(rule)
    return outcome


def cell(outcome: Outcome) -> str:
    if outcome.status == "inexpressible":
        return "inexpressible"
    if outcome.status == "raw":
        return "in profile"
    if outcome.status == "normalised":
        return "normalised: " + ", ".join(outcome.rules)
    text = "**rejected**: " + ", ".join(sorted({construct(v) for v in outcome.violations}))
    if outcome.approximate_usable:
        inexact = [f"`{r}`" for r in outcome.approximate_rules if not RULES[r].exact]
        text += " (in the profile only with the approximate " + ", ".join(inexact) + ")"
    return text


def percent(part: int, whole: int) -> str:
    return f"{100 * part / whole:.1f} %" if whole else "-"


def render() -> str:
    ids = shape_ids()
    outcomes: dict[str, dict[str, Outcome]] = {}
    for emitter in EMITTERS:
        inexpressible = json.loads(
            (HERE / "corpus" / emitter / "inexpressible.json").read_text(encoding="utf-8")
        )
        outcomes[emitter] = {s: assess(emitter, s, inexpressible) for s in ids}

    lines: list[str] = [
        "# Corpus report",
        "",
        "Generated by [`corpus_report.py`](corpus_report.py) from the [emitter corpus]"
        "(corpus/README.md); do not edit by hand. [`verify.sh`](verify.sh) fails when this "
        "file is not what the script writes.",
        "",
        "For every shape and library: is the emitted schema in the profile as emitted "
        "(**in profile**), after the mechanical rewrites of [`normalise.py`](normalise.py) "
        "(**normalised**, with the rules that fired), or not even then (**rejected**, with "
        "the construct). Membership is decided by [`profile_lint.py`](profile_lint.py): the "
        "meta-schema [`json-schema-profile.schema.json`]"
        "(../../profiles/json-schema-profile.schema.json) and the rules it cannot express. "
        "Normalisation applies the exact rules only, whose result accepts the same instances "
        "as the emitted schema; the approximate rules change which instances are accepted, "
        "so a schema that is in the profile only with them is counted apart.",
        "",
        "## Summary",
        "",
        f"{len(ids)} shapes. The usable share is the number of shapes whose emitted schema is "
        "in the profile, as emitted or after normalisation, divided by all shapes; shapes a "
        "library cannot express count as not usable.",
        "",
        "| Library | Emitted | Inexpressible | In profile as emitted | After exact normalisation "
        "| Rejected | Usable as emitted | Usable after exact normalisation "
        "| Usable with approximate rules too |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for emitter in EMITTERS:
        counts = Counter(o.status for o in outcomes[emitter].values())
        emitted = len(ids) - counts["inexpressible"]
        usable = counts["raw"] + counts["normalised"]
        loose = sum(o.approximate_usable for o in outcomes[emitter].values())
        lines.append(
            f"| {TITLES[emitter]} | {emitted} | {counts['inexpressible']} | {counts['raw']} "
            f"| {usable} | {counts['rejected']} | {counts['raw']}/{len(ids)} = "
            f"{percent(counts['raw'], len(ids))} | {usable}/{len(ids)} = "
            f"{percent(usable, len(ids))} | {loose}/{len(ids)} = {percent(loose, len(ids))} |"
        )
    approximate = [
        o for e in EMITTERS for o in outcomes[e].values()
        if not o.usable and o.approximate_usable
    ]  # fmt: skip
    lines += [
        "",
        f"{len(approximate)} rejected schemas would be in the profile with the approximate "
        "rules (see their caveats below), which are off by default because they change which "
        "instances are accepted: "
        + (", ".join(f"{TITLES[o.emitter]} `{o.shape}`" for o in approximate) or "none")
        + ".",
        "",
        "## Per shape",
        "",
        "| Shape | " + " | ".join(TITLES[e] for e in EMITTERS) + " |",
        "| --- | " + " | ".join("---" for _ in EMITTERS) + " |",
    ]
    for shape in ids:
        lines.append(
            f"| `{shape}` | " + " | ".join(cell(outcomes[e][shape]) for e in EMITTERS) + " |"
        )

    lines += [
        "",
        "## Rejections",
        "",
        "Each schema that is not in the profile even after normalisation, with every "
        "remaining violation and why no rewrite exists.",
        "",
    ]
    for emitter in EMITTERS:
        for outcome in outcomes[emitter].values():
            if outcome.status != "rejected":
                continue
            lines.append(f"### {TITLES[emitter]} `{outcome.shape}`")
            lines.append("")
            for violation in outcome.violations:
                lines.append(f"- `#{violation.pointer}` [{violation.rule}] {violation.message}")
            for reason in outcome.declined:
                lines.append(f"- Why it is not rewritten: {reason}")
            if not outcome.declined:
                reasons = sorted({v.rule for v in outcome.violations} & set(REJECTIONS))
                for rule in reasons:
                    lines.append(f"- Why it is not rewritten: {REJECTIONS[rule]}")
            lines.append("")

    lines += [
        "## Inexpressible shapes",
        "",
    ]
    for emitter in EMITTERS:
        for outcome in outcomes[emitter].values():
            if outcome.status == "inexpressible":
                lines.append(f"- {TITLES[emitter]} `{outcome.shape}`: {outcome.reason}")
    lines += [
        "",
        "## Out-of-profile constructs the emitters produce",
        "",
        "Every construct found in an emitted schema that is outside the profile, how many "
        "schemas have it, and what happens to it.",
        "",
        "| Construct | " + " | ".join(TITLES[e] for e in EMITTERS) + " | Handled by |",
        "| --- | " + " | ".join("---" for _ in EMITTERS) + " | --- |",
    ]
    by_construct: dict[str, Counter[str]] = defaultdict(Counter)
    handled: dict[str, set[str]] = defaultdict(set)
    for emitter in EMITTERS:
        for outcome in outcomes[emitter].values():
            remaining = {construct(v) for v in outcome.violations}
            for name in outcome.raw_constructs:
                by_construct[name][emitter] += 1
                if name in remaining:
                    handled[name].add("rejection")
                handled[name].update(outcome.handled.get(name, set()))
    for name in sorted(by_construct):
        lines.append(
            f"| {name} | "
            + " | ".join(str(by_construct[name][e]) for e in EMITTERS)
            + " | "
            + ", ".join(
                f"`{r}`" if r != "rejection" else "rejection" for r in sorted(handled[name])
            )
            + " |"
        )
    lines += [
        "",
        "A rule is listed against a construct when switching that rule off leaves the "
        "construct in at least one schema; rejection means the construct stays in some "
        "schema after normalisation. Each rule is also tested on its own in "
        "[`tests/test_normalise.py`](tests/test_normalise.py).",
        "",
        "## Normalisation rules",
        "",
        "Schemas counts the schemas a rule rewrites: in normalisation for an exact rule, and "
        "when the approximate rules are asked for, for an approximate one.",
        "",
        "| Rule | Exact | What it does | Schemas |",
        "| --- | --- | --- | --- |",
    ]
    fired = Counter(r for e in EMITTERS for o in outcomes[e].values() for r in o.rules)
    loosely = Counter(
        r for e in EMITTERS for o in outcomes[e].values() for r in o.approximate_rules
    )
    for rule_id, entry in RULES.items():
        text = entry.description + (f" Caveat: {entry.caveat}" if entry.caveat else "")
        exact = "yes" if entry.exact else "no, off by default"
        count = fired[rule_id] if entry.exact else loosely[rule_id]
        lines.append(f"| `{rule_id}` | {exact} | {text} | {count} |")
    lines += [
        "",
        "## What the emitted schemas do not say",
        "",
        "Membership in the profile says nothing about whether the emitted schema describes "
        "what the library validates. These gaps were found by hand while building the "
        "corpus; an edge check built on emitted schemas inherits them.",
        "",
    ]
    for emitter, shape, text in GAPS:
        who = "All" if emitter == "all" else TITLES[emitter]
        lines.append(f"- {who}, `{shape}`: {text}")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    out = Path(argv[1]) if len(argv) > 1 else HERE / "corpus-report.md"
    out.write_text(render(), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
