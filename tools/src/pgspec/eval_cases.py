"""The eval cases of the suite: their given holds together, and their expectation is right.

An eval case gives a suite with everything one run of it needs — the manifests, the dataset,
the observation of every record and the answer of every call of a metric's skill — and
expects the score record (conformance/README.md, `eval`). The schema of a case cannot relate
the members of `given` to each other, nor the expectation to them. This module checks both:

- `PGC016`: what `given` names is there, and an answer and an observation exist exactly
  where a run of the suite needs one; for the analysis of a window of a canary, the channel
  has the canary, the policy of the environment analyses it with the suite, and the records
  have no expected output and are runs whose buckets assign them to the canary; for a
  timeline of drift, the policy of the environment has a drift gate on the suite, the
  version is watched, and every run of the timeline has an answer, an output or a failure,
  of every drift metric and of no other;
- `PGC017`: the case cites rules of evaluation, and only ones that are defined — and rules of
  canaries only when it analyses a window of a canary, rules of drift only with a timeline;
- `PGC018`: every score is an exact score in its one form;
- `PGC019`: the expectation is the score record that the rules of evaluation give for the
  data of the case, the verdict that the rules of canaries give for the window, and the
  events `drift.breached` that the rules of drift give for the timeline (pgspec.drift),
  computed here independently of the case;
- `PGC020`: a metric of the standard library is the skill the library holds, and every
  answer the case records for it is the one its definition gives (pgspec.std_metrics).

The computation follows semantics/host/evaluation.md rule by rule, with exact rational
arithmetic, so that a case whose arithmetic is wrong cannot stand in the suite.
"""

import math
import re
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from decimal import Decimal
from fractions import Fraction
from functools import partial
from pathlib import Path

from pgspec.canary_windows import CanaryWindow, Change, History, windows
from pgspec.case_types import CaseTypes
from pgspec.config import DATA_SUFFIXES
from pgspec.conformance import schema_of
from pgspec.coverage import citing_type, citing_types, host_rule_identifiers, rule_citing_types
from pgspec.diagnostics import DiagnosticTable
from pgspec.digests import canonical
from pgspec.documents import (
    DocumentError,
    JsonValue,
    json_equal,
    load_document,
    pointer_of,
    read_text,
    whole_number,
)
from pgspec.drift import (
    EVALUATION,
    INPUTS_PREFIX,
    SAMPLING,
    Aggregate,
    Features,
    Gate,
    MetricDrift,
    Reevaluation,
    TimedRun,
    Timeline,
    Window,
    analyse,
    breaches,
    instant_ns,
    is_leap_second,
    is_sampled,
    sampling_bucket,
    timestamp_text,
    window_count,
)
from pgspec.findings import Code, Finding
from pgspec.observations import derive
from pgspec.pins import check_case as check_pins
from pgspec.rollouts import assigned_to_canary, bucket, channel_pointer
from pgspec.schemas import SchemaSet
from pgspec.std_metrics import (
    STD_SKILLS,
    Library,
    UndecidedError,
    is_standard,
    load_library,
    metric_of,
    score,
    score_text,
)
from pgspec.versions import parse_version, satisfies

EVAL_CASES = "conformance/cases/eval/"
# The independent expectations for evaluation, canaries and drift: self-tests that are not
# synthetic, written from the rules alone, checked here as the eval cases of the suite are.
INDEPENDENT_EVALS = "conformance/selftest/eval/independent/"
HOST_ROOT = "semantics/host/"
RULE_PREFIX = "H-EVAL-"
ROLLOUT_PREFIX = "H-ROLL-"
DRIFT_PREFIX = "H-DRIFT-"
_PREFIXES = (RULE_PREFIX, ROLLOUT_PREFIX, DRIFT_PREFIX)

type Json = dict[str, JsonValue]

# An exact score: 0, 1, a decimal fraction without a trailing zero, or a fraction n/d.
_EXACT = re.compile(r"^(?:0|1|0\.[0-9]*[1-9]|[1-9][0-9]*/[1-9][0-9]*)$")
_DURATION = re.compile(r"^(?:([0-9]+)d)?(?:([0-9]+)h)?(?:([0-9]+)m)?(?:([0-9]+)s)?(?:([0-9]+)ms)?$")
_UNITS = (86_400_000, 3_600_000, 60_000, 1_000, 1)
PERCENTILES = (("p50", 50), ("p90", 90), ("p95", 95), ("p99", 99))
_CHANNEL_GROUPS = {"agent": "agents", "process": "processes"}
_KINDS = {"agent": "Agent", "process": "Process"}


def is_eval_case(path: str) -> bool:
    """Whether ``path`` is the place of an eval case of the suite."""
    return path.startswith(EVAL_CASES) and path.endswith(DATA_SUFFIXES)


def is_independent_eval(path: str) -> bool:
    """Whether ``path`` is the place of an independent eval scenario.

    The directory also holds scenarios of other types, http and decide, each named after its
    type as the `id` of a case begins; the eval scenarios are those whose name says `eval`.
    """
    name = path.removeprefix(INDEPENDENT_EVALS)
    return (
        path.startswith(INDEPENDENT_EVALS)
        and "/" not in name
        and name.startswith("eval-")
        and path.endswith(DATA_SUFFIXES)
    )


def _obj(value: JsonValue) -> Json:
    return value if isinstance(value, dict) else {}


def _list(value: JsonValue) -> list[JsonValue]:
    return value if isinstance(value, list) else []


def _str(value: JsonValue) -> str | None:
    return value if isinstance(value, str) else None


# ------------------------------------------------------------------ exact scores


def exact_text(value: Fraction) -> str:
    """Write a value in the form of an exact score (H-EVAL-6)."""
    if value.denominator == 1:
        return str(value.numerator)
    rest = value.denominator
    twos = fives = 0
    while rest % 2 == 0:
        rest //= 2
        twos += 1
    while rest % 5 == 0:
        rest //= 5
        fives += 1
    if rest != 1:
        return f"{value.numerator}/{value.denominator}"
    places = max(twos, fives)
    digits = str(value.numerator * 10**places // value.denominator).rjust(places + 1, "0")
    whole, fraction = digits[:-places], digits[-places:].rstrip("0")
    return f"{whole}.{fraction}"


def parse_exact(text: str) -> Fraction | None:
    """The value of an exact score, or ``None`` when ``text`` is not one in its one form.

    The text has the form of the pattern, is the form `exact_text` writes for its value, and
    the value lies from 0 to 1.
    """
    if not _EXACT.match(text):
        return None
    value = Fraction(text) if "/" in text else Fraction(Decimal(text))
    if value > 1 or exact_text(value) != text:
        return None
    return value


def _number(value: JsonValue) -> Fraction | None:
    """The exact value of a JSON number, or ``None`` for anything else."""
    if isinstance(value, bool) or not isinstance(value, int | Decimal):
        return None
    return Fraction(value)


def duration_ms(text: str) -> int | None:
    """The length of a duration in milliseconds, or ``None`` when it is not one."""
    match = _DURATION.match(text)
    if match is None or not text:
        return None
    return sum(int(part or 0) * unit for part, unit in zip(match.groups(), _UNITS, strict=True))


def nearest_rank(latencies: list[int], percent: int) -> int:
    """The percentile of H-EVAL-9: the latency at position ⌈p·N/100⌉ in ascending order."""
    ordered = sorted(latencies)
    position = math.ceil(Fraction(percent * len(ordered), 100))
    return ordered[position - 1]


def aggregate(method: str, scores: list[Fraction]) -> Fraction:
    """The score of a metric over its records (H-EVAL-7)."""
    if method == "min":
        return min(scores)
    ordered = sorted(scores)
    if method == "median":
        middle = len(ordered) // 2
        if len(ordered) % 2:
            return ordered[middle]
        return (ordered[middle - 1] + ordered[middle]) / 2
    return Fraction(sum(ordered)) / len(ordered)


# ------------------------------------------------------------------ the case


@dataclass
class _World:
    """What the given of one case names, once it has been found to hold together."""

    suite: Json
    environment: Json
    kind: str
    name: str
    skills: dict[str, Json]
    records: list[Json]
    observations: Json
    answers: dict[tuple[str, str], Json]
    baseline: Json | None
    types: CaseTypes = field(default_factory=lambda: CaseTypes({}))
    places: dict[int, str] = field(default_factory=dict[int, str])
    analysis: Json | None = None
    history: History | None = None
    watch: "_Watch | None" = None
    # The records whose run completed or failed: every record, unless the run of the suite
    # fails (H-EVAL-1, H-EVAL-11), which it does when `failed` is set.
    ended: list[str] = field(default_factory=list[str])
    failed: bool = False
    gate: "_GateRun | None" = None
    assigned: int = 0

    def place(self, manifest: Json) -> str:
        """The name a manifest has among the manifests of the case."""
        return self.places.get(id(manifest), "")

    def output_errors(self, metric: str, output: JsonValue) -> list[str]:
        """Validate an answer against the output type of the skill of a metric."""
        skill = self.skills[metric]
        output_type = _obj(skill.get("spec")).get("output")
        return self.types.errors(output_type, self.place(skill), output)


@dataclass
class _Watch:
    """What a timeline of drift gives, once it has been found to hold together."""

    timeline: Timeline
    gate: Gate
    metrics: list[str]
    reevaluations: list[Reevaluation] = field(default_factory=list[Reevaluation])


def _manifests(given: Json) -> list[Json]:
    return [m for m in _obj(given.get("manifests")).values() if isinstance(m, dict)]


def _named(manifests: list[Json], kind: str, name: str | None) -> list[Json]:
    return [
        m
        for m in manifests
        if m.get("kind") == kind and _obj(m.get("metadata")).get("name") == name
    ]


def _resolve(manifests: list[Json], kind: str, written: str) -> Json | None:
    """The highest version of ``kind`` among ``manifests`` that a reference resolves to."""
    name, _, version_range = written.partition("@")
    found: list[tuple[tuple[object, ...], Json]] = []
    for manifest in _named(manifests, kind, name):
        version = parse_version(str(_obj(manifest.get("metadata")).get("version")))
        if version is not None and satisfies(version, version_range):
            found.append((version.key(), manifest))
    return max(found, key=lambda item: item[0])[1] if found else None


def _pointer(world: _World, channel: str) -> JsonValue:
    """The pointer of a channel of the target in the environment, as the manifest writes it."""
    channels = _obj(_obj(world.environment.get("spec")).get("channels"))
    group = _obj(channels.get(_CHANNEL_GROUPS[world.kind]))
    return _obj(group.get(world.name)).get(channel)


def _baseline_pointer(world: _World, channel: str) -> str | None:
    """The version a channel points to: its version, never its canary (H-ROLL-2)."""
    return channel_pointer(_pointer(world, channel))[0]


def _manifest_problems(given: Json, schemas: SchemaSet, table: DiagnosticTable) -> list[str]:
    """Every manifest of the case that is not valid under the schema of its kind."""
    problems: list[str] = []
    for name, manifest in _obj(given.get("manifests")).items():
        problems.extend(
            f"the manifest {name!r} is not valid under its schema: {d.code} at {d.pointer!r}"
            for d in schemas.diagnose(schema_of(manifest), manifest, table)
        )
    return problems


def _versions_of(manifests: list[Json], kind: str, name: str) -> list[str]:
    """The versions of the manifests of a target kind and name."""
    return [
        str(_obj(m.get("metadata")).get("version"))
        for m in _named(manifests, _KINDS.get(kind, ""), name)
    ]


def _target_problems(given: Json, manifests: list[Json], target: Json) -> list[str]:
    """Whether `given.target` is a version of the suite's target that its range admits."""
    kind, written = str(target.get("kind")), str(target.get("uses"))
    name, _, version_range = written.partition("@")
    version = str(given.get("target"))
    parsed = parse_version(version)
    if _versions_of(manifests, kind, name).count(version) != 1:
        return [f"`target` {version} is no {kind} {name!r} of the case"]
    if parsed is None or not satisfies(parsed, version_range):
        return [f"`target` {version} does not satisfy the range of {written!r}"]
    return []


def _skills(manifests: list[Json], metrics: Json, problems: list[str]) -> dict[str, Json]:
    """The skill each metric resolves to; a metric whose skill does not resolve is a problem."""
    skills: dict[str, Json] = {}
    for metric, definition in metrics.items():
        uses = str(_obj(definition).get("uses"))
        skill = _resolve(manifests, "Skill", uses)
        if skill is None:
            problems.append(f"the skill {uses!r} of the metric {metric!r} is no skill of the case")
        else:
            skills[metric] = skill
    return skills


def _record_problems(
    ids: list[str], ended: list[str], interrupted: Json, observations: Json
) -> list[str]:
    """Unique records, and an observation for every record whose run completed or failed and
    for no other, each with exactly one of `output` and `error`, as the run either completed
    or failed; a record whose run did not end is a record of the dataset."""
    problems: list[str] = []
    if not ids:
        problems.append("the dataset has no record, so the suite scores nothing")
    if len(set(ids)) != len(ids):
        problems.append("the identifiers of the records of the dataset are not unique")
    for record in sorted(set(interrupted) - set(ids)):
        problems.append(f"`interrupted` names {record!r}, which is no record of the dataset")
    for record, observation in observations.items():
        held = _obj(observation)
        if ("output" in held) == ("error" in held):
            problems.append(
                f"the observation of {record!r} has not exactly one of `output` and `error`"
            )
    if set(observations) != set(ended):
        missing = sorted(set(ended) - set(observations))
        extra = sorted(set(observations) - set(ended))
        problems.append(
            "the observations are not one for each record whose run completed or failed: "
            f"missing {missing}, extra {extra}"
        )
    return problems


# The input type of an agent that declares none: it takes no input (docs/manifests/agent.md).
_NO_INPUT: Json = {"type": "object", "properties": {}, "additionalProperties": False}


def _candidate(manifests: list[Json], kind: str, name: str, version: str) -> Json | None:
    """The manifest of the version of the target that is evaluated."""
    for manifest in _named(manifests, _KINDS.get(kind, ""), name):
        if str(_obj(manifest.get("metadata")).get("version")) == version:
            return manifest
    return None


# The kinds a reference of a step may resolve to, by the kind of the step; the skills of an
# agent may be skills, agents or processes (docs/manifests/agent.md).
_STEP_REFERENCES = {"skill": ("Skill",), "agent": ("Agent",), "subprocess": ("Process",)}
_AGENT_SKILLS = ("Skill", "Agent", "Process")


def _steps(graph: Json) -> Iterator[tuple[str, Json]]:
    """Every step of a graph of a process, at any depth: in the body of a `map` and in the
    branches of a `parallel` as well."""
    for identifier, step in _obj(graph.get("steps")).items():
        held = _obj(step)
        yield identifier, held
        if held.get("kind") == "map":
            yield from _steps(_obj(held.get("body")))
        elif held.get("kind") == "parallel":
            for branch in _obj(held.get("branches")).values():
                yield from _steps(_obj(branch))


def _references_of(manifest: Json) -> Iterator[tuple[str, str, tuple[str, ...]]]:
    """Every reference of a process or an agent: where, what it writes, and the kinds it may
    resolve to."""
    spec = _obj(manifest.get("spec"))
    if manifest.get("kind") == "Process":
        for identifier, step in _steps(spec):
            kinds = _STEP_REFERENCES.get(str(step.get("kind")))
            if kinds is not None:
                yield f"the step {identifier!r}", str(step.get("uses")), kinds
    elif manifest.get("kind") == "Agent":
        for index, skill in enumerate(_list(spec.get("skills"))):
            yield f"skill {index}", str(skill), _AGENT_SKILLS


def _reference_problems(manifests: list[Json], candidate: Json) -> list[str]:
    """Every reference of the target, and of what it leads to, that does not resolve among
    the manifests of the case to a manifest of a kind its position takes (`PGV015`), or
    names only one of another kind (`PGV016`): a host cannot run such a target."""
    problems: list[str] = []
    pending, seen = [candidate], {id(candidate)}
    while pending:
        manifest = pending.pop()
        metadata = _obj(manifest.get("metadata"))
        owner = f"{manifest.get('kind')} {metadata.get('name')!r} {metadata.get('version')}"
        for where, written, kinds in _references_of(manifest):
            found = [m for kind in kinds if (m := _resolve(manifests, kind, written)) is not None]
            if found:
                pending.extend(m for m in found if id(m) not in seen)
                seen.update(id(m) for m in found)
                continue
            name = written.partition("@")[0]
            others = sorted(
                str(m.get("kind"))
                for m in manifests
                if _obj(m.get("metadata")).get("name") == name and m.get("kind") not in kinds
            )
            wanted = " or ".join(kinds)
            article = "an" if others and others[0][0] in "AEIOU" else "a"
            reason = f", but {article} {others[0]} (PGV016)" if others else " (PGV015)"
            problems.append(
                f"{where} of the {owner} uses {written!r}, which is no {wanted} of the case{reason}"
            )
    return problems


def _observed(given: Json) -> dict[str, JsonValue]:
    """Every observation the case gives of a run of the target, by a description of the run:
    of a record of the suite, of a live run of a timeline and of a record of a scheduled
    re-evaluation."""
    found: dict[str, JsonValue] = {
        f"the run of {record!r}": observation
        for record, observation in _obj(given.get("observations")).items()
    }
    timeline = _obj(given.get("timeline"))
    for index, run in enumerate(_list(timeline.get("runs"))):
        if "observation" in _obj(run):
            found[f"run {index} of the timeline"] = _obj(run)["observation"]
    for index, again in enumerate(_list(timeline.get("reevaluations"))):
        for record, observation in _obj(_obj(again).get("observations")).items():
            found[f"the run of {record!r} in scheduled re-evaluation {index}"] = observation
    return found


def _path_problems(candidate: Json, observed: Mapping[str, JsonValue]) -> list[str]:
    """Every step identifier of an observed path that is not a step of the process (H-EVAL-2:
    the path is made of the steps of the run's own events)."""
    known = {identifier for identifier, _step in _steps(_obj(candidate.get("spec")))}
    problems: list[str] = []
    for place, observation in observed.items():
        for step in _list(_obj(observation).get("path")):
            if step not in known:
                problems.append(
                    f"the path of {place} visits {step!r}, which is no step of the target"
                )
    return problems


def _typed_problems(
    world: _World, candidate: Json, records: list[Json], observations: Json
) -> list[str]:
    """Every value of the case that does not have the type of the target it is a value of.

    The `input` of a record has the input type of the target and its `expected` the output
    type (`PGV110`), and so has the output of a run that completed: a host rejects a dataset
    otherwise, and a run never completes with an output of another type.
    """
    spec = _obj(candidate.get("spec"))
    place = world.place(candidate)
    input_type = spec.get("input", _NO_INPUT) if world.kind == "agent" else spec.get("input")
    output_type = spec.get("output")
    problems: list[str] = []
    for member, schema in (("input", input_type), ("output", output_type)):
        problems.extend(
            f"the {member} type of the target cannot be used: {problem}"
            for problem in world.types.problems(schema, place)
        )
    if problems:
        return problems
    checked: list[tuple[str, JsonValue, JsonValue]] = []
    for index, record in enumerate(records):
        checked.append((f"the `input` of record {index}", input_type, record.get("input")))
        if "expected" in record:
            checked.append((f"the `expected` of record {index}", output_type, record["expected"]))
    for identifier, observation in observations.items():
        held = _obj(observation)
        if "output" in held and "error" not in held:
            what = f"the output of the run of {identifier!r}"
            checked.append((what, output_type, held["output"]))
    for what, schema, value in checked:
        problems.extend(
            f"{what} is not valid against the type of the target: {error}"
            for error in world.types.errors(schema, place, value)
        )
    return problems


def _judged_problems(suite: Json, skills: dict[str, Json]) -> list[str]:
    """What a host needs to call a model-judged metric (H-EVAL-5): its skill is a prompt skill
    (`PGV111`), and the suite has a judge to call its model through (`PGV112`)."""
    spec = _obj(suite.get("spec"))
    problems: list[str] = []
    judged = [
        metric
        for metric, definition in _obj(spec.get("metrics")).items()
        if _obj(definition).get("class") == "model-judged"
    ]
    for metric in judged:
        skill = skills.get(metric)
        kind = _obj(_obj(skill.get("spec")).get("implementation")).get("kind") if skill else None
        if skill is not None and kind != "prompt":
            problems.append(
                f"the metric {metric!r} is model-judged, but its skill is a {kind} skill, "
                "not a prompt skill (PGV111)"
            )
    if judged and "judge" not in spec:
        problems.append(
            f"the suite has the model-judged metrics {judged} but no `judge` to call their "
            "model through (PGV112)"
        )
    return problems


def _judge_problems(suite: Json, environment: Json, manifests: list[Json]) -> list[str]:
    """The judge connection of the suite is bound to a model provider of the case (`PGV047`)."""
    judge = _str(_obj(_obj(suite.get("spec")).get("judge")).get("connection"))
    if judge is None:
        return []
    bindings = _obj(_obj(environment.get("spec")).get("connections"))
    if judge not in bindings:
        return [f"the judge connection {judge!r} of the suite is not bound in the environment"]
    bound = _str(_obj(bindings[judge]).get("connection"))
    found = _named(manifests, "Connection", bound)
    if len(found) != 1 or _obj(found[0].get("spec")).get("type") != "model-provider":
        return [
            f"the judge connection {judge!r} is bound to {bound!r}, which is no connection of "
            "the type `model-provider` of the case"
        ]
    return []


def _answers(
    given: Json, metrics: Json, ids: list[str], problems: list[str]
) -> dict[tuple[str, str], Json]:
    """The answers by metric and record: exactly one for each, with one of output and error."""
    answers: dict[tuple[str, str], Json] = {}
    for index, item in enumerate(_list(given.get("answers"))):
        answer = _obj(item)
        key = (str(answer.get("metric")), str(answer.get("record")))
        if ("output" in answer) == ("error" in answer):
            problems.append(f"answer {index} has not exactly one of `output` and `error`")
        if key in answers:
            problems.append(f"answer {index} answers the metric {key[0]!r} for {key[1]!r} again")
        answers[key] = answer
    wanted = {(metric, record) for metric in metrics for record in ids}
    for metric, record in sorted(wanted - set(answers)):
        problems.append(f"no answer of the metric {metric!r} for the record {record!r}")
    for metric, record in sorted(set(answers) - wanted):
        problems.append(f"an answer of {metric!r} for {record!r}, which the suite does not call")
    return answers


def _baseline(world: _World, given: Json, manifests: list[Json], problems: list[str]) -> None:
    """Check `given.baseline` against the suite and the environment, and keep it when needed."""
    spec = _obj(world.suite.get("spec"))
    baseline = _obj(spec.get("baseline"))
    if not baseline:
        if "baseline" in given:
            problems.append("`baseline` is given, but the run of the suite has no baseline")
        return
    pointer = _baseline_pointer(world, str(baseline.get("channel")))
    if pointer is None:
        problems.append(f"the baseline channel {baseline.get('channel')!r} points to no version")
        return
    given_baseline = given.get("baseline")
    if pointer == given.get("target"):
        if given_baseline is not None:
            problems.append("`baseline` is given, but the run of the suite has no baseline")
        return
    if not isinstance(given_baseline, dict):
        problems.append(f"`baseline` is missing: the baseline channel points to {pointer}")
        return
    if given_baseline.get("version") != pointer:
        problems.append(f"`baseline.version` is not {pointer}, where the channel points")
    if pointer not in _versions_of(manifests, world.kind, world.name):
        problems.append(f"the baseline version {pointer} is no manifest of the case")
    if ("scores" in given_baseline) == ("interrupted" in given_baseline):
        problems.append("`baseline` has not exactly one of `scores` and `interrupted`")
    elif "interrupted" in given_baseline:
        ids = {str(record.get("id")) for record in world.records}
        if set(_obj(given_baseline.get("interrupted"))) != ids:
            problems.append(
                "`baseline.interrupted` does not name every record of the dataset: a case "
                "gives no observation of a run of the baseline version"
            )
        return
    elif set(_obj(given_baseline.get("scores"))) != set(_obj(spec.get("metrics"))):
        problems.append("`baseline.scores` does not give exactly the metrics of the suite")
    world.baseline = given_baseline


def _world(case: Json, schemas: SchemaSet, table: DiagnosticTable) -> _World | list[str]:
    """Find what the given of ``case`` names; return the problems when it does not hold."""
    given = _obj(case.get("given"))
    manifests = _manifests(given)
    problems = _manifest_problems(given, schemas, table)
    suites = _named(manifests, "EvalSuite", _str(given.get("suite")))
    environments = _named(manifests, "Environment", _str(given.get("environment")))
    if len(suites) != 1:
        problems.append(f"`suite` names {len(suites)} EvalSuite manifests of the case, not one")
    if len(environments) != 1:
        problems.append(
            f"`environment` names {len(environments)} Environment manifests of the case, not one"
        )
    if problems:
        return problems
    spec = _obj(suites[0].get("spec"))
    target = _obj(spec.get("target"))
    metrics = _obj(spec.get("metrics"))
    problems.extend(_target_problems(given, manifests, target))
    skills = _skills(manifests, metrics, problems)
    records = [r for r in _list(given.get("dataset")) if isinstance(r, dict)]
    ids = [str(r.get("id")) for r in records]
    observations = _obj(given.get("observations"))
    interrupted = _obj(given.get("interrupted"))
    unobtainable = "interrupted" in _obj(given.get("baseline"))
    # When the baseline cannot be obtained, the candidate is not run at all (H-EVAL-11).
    ended = [] if unobtainable else [i for i in ids if i not in interrupted]
    problems.extend(_record_problems(ids, ended, interrupted, observations))
    answers = _answers(given, metrics, ended, problems)
    types = CaseTypes(_obj(given.get("files")))
    places = {id(m): name for name, m in _obj(given.get("manifests")).items()}
    for metric, skill in skills.items():
        output_type = _obj(skill.get("spec")).get("output")
        for problem in types.problems(output_type, places.get(id(skill), "")):
            problems.append(
                f"the output type of the skill of the metric {metric!r} cannot be used: {problem}"
            )
    world = _World(
        suite=suites[0],
        environment=environments[0],
        kind=str(target.get("kind")),
        name=str(target.get("uses")).partition("@")[0],
        skills=skills,
        records=records,
        observations=observations,
        answers=answers,
        baseline=None,
        types=types,
        places=places,
        ended=ended,
        failed=bool(interrupted) or unobtainable,
    )
    candidate = _candidate(manifests, world.kind, world.name, str(given.get("target")))
    if candidate is not None:
        problems.extend(_typed_problems(world, candidate, records, observations))
        problems.extend(_reference_problems(manifests, candidate))
        if world.kind == "process":
            problems.extend(_path_problems(candidate, _observed(given)))
    problems.extend(_judged_problems(suites[0], skills))
    problems.extend(_judge_problems(suites[0], environments[0], manifests))
    _baseline(world, given, manifests, problems)
    _canary(world, case, manifests, problems)
    _timeline(world, case, manifests, problems)
    problems.extend(_history_problems(world, given))
    if world.failed and ("canary" in given or "timeline" in given):
        problems.append(
            "the run of the suite fails, which a window of a canary and the evaluation a "
            "timeline is watched from do not: a case gives `interrupted` or an unobtainable "
            "baseline without `canary` and `timeline`"
        )
    if "gate" in _obj(case.get("given")):
        _gate(world, case, manifests, problems, (schemas, table))
    elif "gate" in _obj(case.get("expect")):
        problems.append("`expect.gate` is given, but the case runs no gate")
    return problems if problems else world


def _history_problems(world: _World, given: Json) -> list[str]:
    """Every history of `histories` belongs to a record whose run completed or failed, began
    with the input of the record, ended as its observation says, and is one an observation
    can be derived from (H-EVAL-2)."""
    problems: list[str] = []
    inputs = {str(record.get("id")): record.get("input") for record in world.records}
    for record, history in _obj(given.get("histories")).items():
        if record not in world.ended:
            problems.append(
                f"`histories` gives a history of {record!r}, which is no record whose run "
                "completed or failed"
            )
            continue
        events = _list(history)
        started = _obj(events[0]) if events else {}
        if "input" in started and not json_equal(started["input"], inputs[record]):
            problems.append(
                f"the history of {record!r} starts its run with another input than the record's"
            )
        problems.extend(
            f"the history of {record!r}: {problem}"
            for problem in derive(events, world.kind == "process").problems
        )
        observation = _obj(world.observations.get(record))
        ended_as = _obj(events[-1]).get("type") if events else None
        if ("output" in observation) != (ended_as == "run.completed"):
            problems.append(
                f"the history of {record!r} ends with {ended_as}, which its observation does not"
            )
    return problems


def _history_findings(path: str, case: Json, world: _World) -> list[Finding]:
    """The observations the histories give (`PGC019`), and the pins of each history.

    A host derives the observation of a record from the history of its run (H-EVAL-2); the
    case gives that observation, which the metrics receive, so it must be the one derived.
    The cost of the run is not in its history and is not compared. The pins of `run.started`
    and of every event are those the manifests of the case give, as in a decide case.
    """
    given = _obj(case.get("given"))
    findings: list[Finding] = []
    for record, history in _obj(given.get("histories")).items():
        derived = derive(_list(history), world.kind == "process").observation
        written = {k: v for k, v in _obj(world.observations.get(record)).items() if k != "cost"}
        if not json_equal(written, derived):
            message = (
                f"the observation of {record!r} is not the one H-EVAL-2 derives from its "
                f"history: {derived!r}"
            )
            place = pointer_of(("given", "observations", record))
            findings.append(Finding(path, Code.CASE_EVAL_WRONG, message, pointer=place))
        pinned: Json = {
            "given": {
                "manifests": given.get("manifests", {}),
                "files": given.get("files", {}),
                "history": history,
            }
        }
        prefix = pointer_of(("given", "histories", record))
        findings.extend(
            Finding(
                path,
                finding.code,
                finding.message,
                pointer=(finding.pointer or "").replace("/given/history", prefix, 1),
            )
            for finding in check_pins(path, pinned)
        )
    return findings


def _policies_of(manifests: list[Json], environment: str) -> list[Json]:
    """The policies that apply to an environment."""
    return [
        m
        for m in manifests
        if m.get("kind") == "Policy"
        and environment in _list(_obj(m.get("spec")).get("environments"))
    ]


def _targets(suite: Json, world: _World, version: str) -> bool:
    """Whether a suite targets the version of the target of the case."""
    target = _obj(_obj(suite.get("spec")).get("target"))
    name, _, version_range = str(target.get("uses")).partition("@")
    parsed = parse_version(version)
    return (
        str(target.get("kind")) == world.kind
        and name == world.name
        and parsed is not None
        and satisfies(parsed, version_range)
    )


def _canary(world: _World, case: Json, manifests: list[Json], problems: list[str]) -> None:
    """Check `given.canary` and `expect.verdict`; keep the canary analysis when it holds.

    The run of the suite is the analysis of one window of the canary of a channel
    (semantics/host/rollouts.md, H-ROLL-6): the channel has a canary of the version `target`,
    exactly one policy applies to the environment and has a canary analysis that lists the
    suite, every suite it lists is a manifest of the case and none but the suite of the case
    targets the canary, and the records, which are runs, have no expected output.
    """
    given, expect = _obj(case.get("given")), _obj(case.get("expect"))
    if "canary" not in given:
        if "verdict" in expect:
            problems.append("`expect.verdict` is given, but the case analyses no canary")
        return
    if "verdict" not in expect:
        problems.append("`expect.verdict` is missing: the case analyses a canary")
    channel = str(_obj(given.get("canary")).get("channel"))
    canary = _obj(_obj(_pointer(world, channel)).get("canary"))
    if canary.get("version") != given.get("target"):
        problems.append(
            f"the channel {channel!r} of {world.name!r} has no canary of the version "
            f"{given.get('target')}"
        )
    environment = str(_obj(world.environment.get("metadata")).get("name"))
    policies = _policies_of(manifests, environment)
    analysis = _obj(_obj(policies[0].get("spec")).get("canary")) if len(policies) == 1 else {}
    history = _obj(given.get("canary")).get("history")
    if history is not None:
        _canary_history(world, case, policies, problems)
    elif "windows" in expect:
        problems.append("`expect.windows` is given, but the canary has no history")
    if history is None and not analysis:
        problems.append(
            f"no one policy of the case with a canary analysis applies to {environment!r}"
        )
        return
    if history is None:
        problems.extend(_analysis_problems(world, analysis, manifests, str(given.get("target"))))
    for index, record in enumerate(world.records):
        if "expected" in record:
            problems.append(f"record {index} has `expected`, which a run of a window has not")
    percentage = channel_pointer(_pointer(world, channel))[2]
    if percentage is not None:
        world.assigned += len(world.records)
        problems.extend(
            _not_assigned(f"record {index}", str(_obj(record).get("id")), percentage)
            for index, record in enumerate(world.records)
            if not assigned_to_canary(str(_obj(record).get("id")), percentage)
        )
    if history is None:
        world.analysis = analysis


def _analysis_problems(
    world: _World, analysis: Json, manifests: list[Json], version: str
) -> list[str]:
    """The window of a canary analysis ends (PGV085), and its suites are those of the case."""
    problems: list[str] = []
    if not duration_ms(str(analysis.get("window", ""))):
        problems.append(
            f"the window {analysis.get('window')!r} of the canary analysis is not a duration "
            "greater than zero (PGV085), so no window would ever end"
        )
    return problems + _analysis_suites(world, analysis, manifests, version)


def _instant(text: JsonValue, place: str, problems: list[str]) -> int | None:
    """The instant of a time of a canary history; a time it cannot place is a problem."""
    instant = instant_ns(str(text))
    if instant is None:
        problems.append(
            f"{place}, {text}, is a time within a leap second, which a case does not give"
        )
    return instant


def _history_changes(
    world: _World, case: Json, until: int | None, problems: list[str]
) -> list[Change]:
    """The changes of the analysis: in the order of their times, before `until`, each
    changing what is in force, the first putting an analysis in force, every analysis one a
    case can analyse."""
    given = _obj(case.get("given"))
    history = _obj(_obj(given.get("canary")).get("history"))
    manifests, version = _manifests(given), str(given.get("target"))
    changes: list[Change] = []
    for index, entry in enumerate(_list(history.get("analyses"))):
        held = _obj(entry)
        at = _instant(held.get("at"), f"`at` of change {index} of the analysis", problems)
        analysis = _obj(held["canary"]) if "canary" in held else None
        previous = changes[-1].analysis if changes else None
        if at is not None and changes and at <= changes[-1].at:
            problems.append(f"change {index} of the analysis is not later than the one before")
        if at is not None and until is not None and at >= until:
            problems.append(f"change {index} of the analysis is not before `until`")
        if (analysis is None and previous is None) or (
            analysis is not None and previous is not None and json_equal(analysis, previous)
        ):
            problems.append(f"change {index} of the analysis changes nothing that is in force")
        window = 0
        if analysis is not None:
            window = duration_ms(str(analysis.get("window", ""))) or 0
            problems.extend(
                f"the analysis of change {index}: {problem}"
                for problem in _analysis_problems(world, analysis, manifests, version)
            )
        if at is not None:
            changes.append(Change(at, analysis, window))
    return changes


def _history_runs(
    history: Json, moved: int | None, until: int | None, problems: list[str]
) -> dict[str, int]:
    """When each run of the history ended: once each, after the move and before `until`."""
    ended: dict[str, int] = {}
    for index, run in enumerate(_list(history.get("runs"))):
        held = _obj(run)
        identifier = str(held.get("run"))
        at = _instant(held.get("at"), f"`at` of run {index} of the history", problems)
        if identifier in ended:
            problems.append(f"the run {identifier!r} is given twice in the history")
        if at is None:
            continue
        ended[identifier] = at
        if moved is not None and until is not None and not moved <= at < until:
            problems.append(
                f"the run {identifier!r} ended at {timestamp_text(at)}, outside the history, "
                "which runs from `moved` up to and not including `until`"
            )
    return ended


def _canary_history(world: _World, case: Json, policies: list[Json], problems: list[str]) -> None:
    """Check `given.canary.history` and keep the windows it gives (H-ROLL-5).

    `expect.windows` is given; the move comes before `until`; the changes of the analysis
    hold (`_history_changes`), and the one policy of the environment is the policy as last
    applied; and the runs of the history are the records of the dataset, each ended after
    the move and before `until`.
    """
    given, expect = _obj(case.get("given")), _obj(case.get("expect"))
    history = _obj(_obj(given.get("canary")).get("history"))
    if "windows" not in expect:
        problems.append("`expect.windows` is missing: the canary has a history")
    before = len(problems)
    moved = _instant(history.get("moved"), "`history.moved`", problems)
    until = _instant(history.get("until"), "`history.until`", problems)
    if moved is not None and until is not None and until <= moved:
        problems.append("the history does not end after the canary was set")
    for index, window in enumerate(_list(expect.get("windows"))):
        bounds = _obj(_obj(window).get("window"))
        for member in ("start", "end"):
            _instant(bounds.get(member), f"the `{member}` of expected window {index}", problems)
    changes = _history_changes(world, case, until, problems)
    entries = _list(history.get("analyses"))
    last = _obj(entries[-1]) if entries else {}
    applied = _obj(policies[0].get("spec")).get("canary") if len(policies) == 1 else None
    if len(policies) != 1 or not json_equal(applied, last.get("canary")):
        problems.append(
            "the one policy of the environment is not the policy as last applied: its `canary` "
            "is not that of the last change of the analysis"
        )
    ended = _history_runs(history, moved, until, problems)
    if set(ended) != {str(record.get("id")) for record in world.records}:
        problems.append("the runs of the history are not the records of the dataset")
    if len(problems) == before and moved is not None and until is not None:
        world.history = History(moved, changes, until, ended)


def _analysis_suites(
    world: _World, analysis: Json, manifests: list[Json], version: str
) -> list[str]:
    """The canary analysis lists the suite of the case, and only suites of the case, none other
    of which targets the canary."""
    problems: list[str] = []
    listed = [str(name) for name in _list(_obj(analysis).get("suites"))]
    suite = str(_obj(world.suite.get("metadata")).get("name"))
    if suite not in listed:
        problems.append(f"the canary analysis of the policy does not list the suite {suite!r}")
    for name in listed:
        found = _named(manifests, "EvalSuite", name)
        if not found:
            problems.append(f"the canary analysis lists {name!r}, which is no suite of the case")
        elif name != suite and _targets(found[0], world, version):
            problems.append(
                f"the canary analysis also runs {name!r} for the canary; a case runs one suite"
            )
    return problems


def _not_assigned(place: str, run: str, percentage: Fraction) -> str:
    """The problem of a run of the canary that its bucket assigns to the version (H-ROLL-4)."""
    shown = Decimal(percentage.numerator) / Decimal(percentage.denominator)
    return (
        f"{place}, the run {run!r} of bucket {bucket(run)}, is assigned to the version of the "
        f"channel at {shown.normalize():f} %, not to its canary (H-ROLL-4)"
    )


def _canary_assignment(world: _World, version: str, runs: list[TimedRun]) -> list[str]:
    """Every run of a timeline of a canary version that no canary of it is assigned.

    A version that is the canary version of a channel and the version of none is run only by
    the runs that a canary of it is assigned (H-ROLL-4): every live run of it has a bucket
    below the percentage of one of them.
    """
    channels = _obj(_obj(world.environment.get("spec")).get("channels"))
    pointers = _obj(_obj(channels.get(_CHANNEL_GROUPS[world.kind])).get(world.name)).values()
    parsed = [channel_pointer(p) for p in pointers]
    if any(own == version for own, _, _ in parsed):
        return []
    percentages = [p for _, canary, p in parsed if canary == version and p is not None]
    if not percentages:
        return []
    world.assigned += len(runs)
    return [
        _not_assigned(f"run {index} of the timeline", run.run, max(percentages))
        for index, run in enumerate(runs)
        if not any(assigned_to_canary(run.run, p) for p in percentages)
    ]


def canary_verdict(analysis: Json, record: Json) -> str:
    """The verdict of a window of a canary from the score record of its one suite (H-ROLL-7).

    `wait` with fewer runs than `minRuns`; otherwise `promote` when the suite passed and the
    failed runs are at most `maxErrorRate` times the runs, compared exactly; otherwise `abort`.
    """
    runs = whole_number(record.get("runs")) or 0
    failed = whole_number(record.get("failedRuns")) or 0
    if runs < (whole_number(analysis.get("minRuns", 1)) or 1):
        return "wait"
    rate = _number(analysis.get("maxErrorRate")) or Fraction(0)
    if record.get("passed") is True and failed <= rate * runs:
        return "promote"
    return "abort"


@dataclass
class _GateRun:
    """What a gate that a case runs gives: the gate, its thresholds in the policy, the suites
    it lists that target the version, and the run of each other suite."""

    gate: str
    thresholds: Json
    listed: list[str]
    others: list[_World]


def _other_suite(case: Json, item: Json) -> Json:
    """The case of the run of a further suite of a gate: the given of the case with the
    suite, the dataset, the observations, the answers and the interrupted records of that
    run, and nothing else that the run of the suite of the case has."""
    left_out = ("baseline", "canary", "timeline", "gate", "histories", "interrupted")
    given = {k: v for k, v in _obj(case.get("given")).items() if k not in left_out}
    for member in ("suite", "dataset", "observations", "answers", "interrupted"):
        if member in item:
            given[member] = item[member]
    return {"given": given, "expect": {}}


def _gate(
    world: _World,
    case: Json,
    manifests: list[Json],
    problems: list[str],
    checker: tuple[SchemaSet, DiagnosticTable],
) -> None:
    """Check `given.gate` and `expect.gate`; keep the run of the gate when it holds.

    The case runs the evaluation or the performance gate of the one policy of the
    environment for the version (H-EVAL-15): the gate runs every suite it lists that targets
    the version, so those are the suite of the case and the further suites of `gate.suites`,
    each of which holds together as the suite of a case does and has no baseline.
    """
    given, expect = _obj(case.get("given")), _obj(case.get("expect"))
    run = _obj(given.get("gate"))
    gate = str(run.get("gate"))
    if "gate" not in expect:
        problems.append("`expect.gate` is missing: the case runs a gate")
    if "canary" in given or "timeline" in given:
        problems.append("a case runs a gate, or gives a canary or a timeline, not both")
    if "earlier" in run and _obj(run.get("earlier")).get("gate") != gate:
        problems.append(f"`gate.earlier` is no result of the {gate} gate")
    environment = str(_obj(world.environment.get("metadata")).get("name"))
    policies = _policies_of(manifests, environment)
    gates = _obj(_obj(policies[0].get("spec")).get("gates")) if len(policies) == 1 else {}
    if gate not in gates:
        problems.append(f"no one policy of the case with a {gate} gate applies to {environment!r}")
        return
    thresholds = _obj(gates[gate])
    version = str(given.get("target"))
    listed: list[str] = []
    for written in _list(thresholds.get("suites")):
        name = str(written)
        found = _named(manifests, "EvalSuite", name)
        if not found:
            problems.append(f"the {gate} gate lists {name!r}, which is no suite of the case")
        elif _targets(found[0], world, version):
            listed.append(name)
    others: list[_World] = []
    for index, item in enumerate(_list(run.get("suites"))):
        further = _str(_obj(item).get("suite"))
        if any("baseline" in _obj(m.get("spec")) for m in _named(manifests, "EvalSuite", further)):
            problems.append(f"the further suite {further!r} has a baseline, which a case gives not")
            continue
        other = _world(_other_suite(case, _obj(item)), *checker)
        if not isinstance(other, _World):
            problems.extend(f"the run of suite {index} of `gate.suites`: {p}" for p in other)
            continue
        others.append(other)
    ran: list[str] = [_name_of(w.suite) for w in (world, *others)]
    if sorted(ran) != sorted(listed) or len(set(ran)) != len(ran):
        problems.append(
            f"the {gate} gate runs the suites {sorted(listed)} it lists that target {version}, "
            f"but the case runs {sorted(ran)}"
        )
    world.gate = _GateRun(gate, thresholds, listed, others)


def _name_of(manifest: Json) -> str:
    return str(_obj(manifest.get("metadata")).get("name"))


def _performance(run: _GateRun, held: list[Json]) -> tuple[Json, bool]:
    """The measured members of a result of the performance gate, pooled over the cases of
    the score records, and whether they pass the policy (H-EVAL-15)."""
    cases = [_obj(c) for record in held for c in _list(record.get("cases"))]
    latencies = [whole_number(c.get("latency")) or 0 for c in cases]
    measured = {name: nearest_rank(latencies, percent) for name, percent in PERCENTILES}
    runs, failed = len(cases), sum(c.get("outcome") == "failed" for c in cases)
    limits = _obj(run.thresholds.get("latency"))
    passes = all(
        measured[name] <= (duration_ms(str(limits[name])) or 0)
        for name, _ in PERCENTILES
        if name in limits
    )
    if "maxErrorRate" in run.thresholds:
        rate = _number(run.thresholds.get("maxErrorRate")) or Fraction(0)
        passes = passes and failed <= rate * runs
    members: Json = {
        "latency": {name: f"{value}ms" for name, value in measured.items()},
        "runs": runs,
        "failedRuns": failed,
    }
    return members, passes


def gate_result(world: _World) -> tuple[Json, bool]:
    """The result the gate that a case runs stores, and whether it passes the policy
    (H-EVAL-15).

    The evaluation gate holds the `passed` of each score record, `false` for a run that
    failed, and passes when every suite it lists that targets the version passed, at least
    one. The performance gate holds the pooled latencies and the numbers of runs and failed
    runs when every run completed, and passes when it holds them, every percentile its
    `latency` gives is at most its limit, and, when it gives `maxErrorRate`, the failed runs
    are at most that rate times the runs, compared exactly.
    """
    run = world.gate
    if run is None:
        return {}, False
    records = {
        _name_of(w.suite): (None if w.failed else score_record(w)) for w in (world, *run.others)
    }
    if run.gate == "evaluation":
        suites: Json = {name: bool(r and r.get("passed") is True) for name, r in records.items()}
        passes = bool(run.listed) and all(suites.get(name) is True for name in run.listed)
        return {"gate": "evaluation", "suites": suites}, passes
    names: list[JsonValue] = [*sorted(records)]
    result: Json = {"gate": "performance", "suites": names}
    held = [record for record in records.values() if record is not None]
    if not held or len(held) != len(records):
        return result, False
    members, passes = _performance(run, held)
    result.update(members)
    return result, passes


def _drift_gate(world: _World, manifests: list[Json], problems: list[str]) -> Json:
    """The drift gate of the one policy of the environment, on the suite of the case."""
    environment = str(_obj(world.environment.get("metadata")).get("name"))
    policies = _policies_of(manifests, environment)
    gate = _obj(_obj(_obj(policies[0].get("spec")).get("gates")).get("drift")) if policies else {}
    if len(policies) != 1 or not gate:
        problems.append(f"no one policy of the case with a drift gate applies to {environment!r}")
        return {}
    suite = str(_obj(world.suite.get("metadata")).get("name"))
    if gate.get("suite") != suite:
        problems.append(f"the drift gate of the policy is on {gate.get('suite')!r}, not {suite!r}")
        return {}
    metrics = _obj(_obj(world.suite.get("spec")).get("metrics"))
    for name in _list(gate.get("metrics")):
        if name not in metrics:
            problems.append(f"the drift gate lists {name!r}, which is no metric of the suite")
    return gate


def _watched(world: _World, version: str) -> bool:
    """Whether a version is the version or the canary version of a channel (H-DRIFT-1)."""
    channels = _obj(_obj(world.environment.get("spec")).get("channels"))
    pointers = _obj(_obj(channels.get(_CHANNEL_GROUPS[world.kind])).get(world.name))
    return any(version in channel_pointer(p)[:2] for p in pointers.values())


_STRUCTURAL = ("branches", "toolCalls", "tokens")


def _features(run: Json, members: list[str]) -> Features:
    """What the distribution measures read of a run of a timeline (H-DRIFT-15)."""
    observation = _obj(run.get("observation"))
    tokens = _obj(observation.get("tokens"))
    given = _obj(run.get("input", {}))
    return Features(
        steps=frozenset(str(step) for step in _list(observation.get("path"))),
        tools=frozenset(
            str(_obj(call).get("skill")) for call in _list(observation.get("toolCalls"))
        ),
        tokens=(whole_number(tokens.get("input")) or 0) + (whole_number(tokens.get("output")) or 0),
        overridden=run.get("overridden") is True,
        inputs={m: canonical(given[m]) if m in given else None for m in members},
    )


def _timed_runs(
    world: _World, timeline: Json, gate: Json, metrics: list[str], problems: list[str]
) -> list[TimedRun]:
    """The runs of a timeline; a run that does not fit the drift gate is a problem.

    A sampled run gives an answer of every drift metric and of no other, and a run that is
    not sampled gives none (H-DRIFT-12); with a measure that reads the observation, every
    run gives one.
    """
    runs: list[TimedRun] = []
    seen: set[str] = set()
    sample = _number(gate.get("sample", 1)) or Fraction(0)
    measures = _obj(gate.get("distribution"))
    members = [str(name) for name in _obj(measures.get("inputs"))]
    for index, item in enumerate(_list(timeline.get("runs"))):
        run = _obj(item)
        identifier = str(run.get("run"))
        if identifier in seen:
            problems.append(f"the run {identifier!r} is in the timeline twice")
        seen.add(identifier)
        if any(m in measures for m in _STRUCTURAL) and "observation" not in run:
            problems.append(
                f"run {index} of the timeline gives no observation, which the distribution "
                "measures of the drift gate read"
            )
        instant = instant_ns(str(run.get("at")))
        sampled = is_sampled(identifier, sample)
        if not sampled:
            if "answers" in run:
                problems.append(
                    f"run {index} of the timeline, {identifier!r} of sampling bucket "
                    f"{sampling_bucket(identifier)}, is not sampled at {exact_text(sample)} "
                    "and gives answers, which no host asks for (H-DRIFT-12)"
                )
            elif instant is not None:
                runs.append(TimedRun(identifier, instant, None, _features(run, members)))
            continue
        answers = _obj(run.get("answers"))
        if set(answers) != set(metrics):
            problems.append(
                f"run {index} of the timeline does not give exactly the drift metrics {metrics}"
            )
            continue
        values: dict[str, Fraction] = {}
        for metric in metrics:
            answer = _obj(answers[metric])
            if ("output" in answer) == ("error" in answer):
                problems.append(
                    f"the answer of {metric!r} for run {index} of the timeline has not exactly "
                    "one of `output` and `error`"
                )
                continue
            if metric in world.skills:
                values[metric] = answer_score(world, metric, answer)[0]
        if instant is not None and len(values) == len(metrics):
            runs.append(TimedRun(identifier, instant, values, _features(run, members)))
    return runs


def _reevaluations(
    world: _World, timeline: Json, metrics: list[str], windows: int, problems: list[str]
) -> list[Reevaluation]:
    """The scheduled re-evaluations of a timeline, one for each window (H-DRIFT-13).

    Each gives the observation of every record whose run completed or failed and an answer
    of every drift metric for each, and none of another metric; a record of `interrupted`
    leaves the re-evaluation without scores.
    """
    found: list[Reevaluation] = []
    given = _list(timeline.get("reevaluations"))
    if len(given) != windows:
        problems.append(
            f"the timeline gives {len(given)} scheduled re-evaluations, but the drift gate "
            f"re-evaluates at the end of each of its {windows} windows"
        )
        return found
    ids = [str(_obj(record).get("id")) for record in world.records]
    for index, item in enumerate(given):
        again = _obj(item)
        interrupted = _obj(again.get("interrupted"))
        ended = [record for record in ids if record not in interrupted]
        place = f"scheduled re-evaluation {index}"
        problems.extend(
            f"{place}: {problem}"
            for problem in _record_problems(
                ids, ended, interrupted, _obj(again.get("observations"))
            )
        )
        wrong: list[str] = []
        answers = _answers(again, {m: {} for m in metrics}, ended, wrong)
        problems.extend(f"{place}: {problem}" for problem in wrong)
        if wrong or len(ended) != len(ids):
            found.append(Reevaluation(len(ids), None))
            continue
        definitions = _obj(_obj(world.suite.get("spec")).get("metrics"))
        scores = {
            metric: aggregate(
                str(_obj(definitions.get(metric)).get("aggregate", "mean")),
                [answer_score(world, metric, answers[(metric, r)])[0] for r in ids],
            )
            for metric in metrics
            if metric in world.skills
        }
        found.append(Reevaluation(len(ids), scores if len(scores) == len(metrics) else None))
    return found


def _leap_seconds(case: Json) -> list[str]:
    """Every time of a timeline, and every bound of an expected window, in a leap second.

    A case gives no table of leap seconds, so whether a window that a leap second falls in
    lasts its `window` of elapsed time or ends at the time of day it would end at without
    one is not given by the case: a time within a leap second cannot be placed among the
    windows, and a case does not give one (conformance/README.md, `eval`).
    """
    timeline = _obj(_obj(case.get("given")).get("timeline"))
    places = [(f"`timeline.{member}`", timeline.get(member)) for member in ("from", "until")]
    places.extend(
        (f"`at` of run {index} of the timeline", _obj(run).get("at"))
        for index, run in enumerate(_list(timeline.get("runs")))
    )
    for index, event in enumerate(_list(_obj(case.get("expect")).get("breaches"))):
        for of in _INSTANTS:
            window = _obj(_obj(event).get(of))
            places.extend(
                (f"the `{member}` of the {_WINDOW_NAMES[of]} of breach {index}", window.get(member))
                for member in ("start", "end")
                if member in window
            )
    return [
        f"{place}, {text}, is a time within a leap second, which a case does not give"
        for place, text in places
        if isinstance(text, str) and is_leap_second(text)
    ]


def _timeline(world: _World, case: Json, manifests: list[Json], problems: list[str]) -> None:
    """Check `given.timeline` and `expect.breaches`; keep the watch when it holds.

    The case watches the version `target` for drift (semantics/host/drift.md): exactly one
    policy applies to the environment and has a drift gate on the suite of the case, whose
    metrics are metrics of the suite; the version is the version or the canary version of a
    channel; the watch ends after it began; and every run of the timeline is unique and
    gives an answer of every drift metric, and of no other, which scores as H-EVAL-4 says.
    """
    given, expect = _obj(case.get("given")), _obj(case.get("expect"))
    if "timeline" not in given:
        if "breaches" in expect:
            problems.append("`expect.breaches` is given, but the case gives no timeline")
        return
    if "breaches" not in expect:
        problems.append("`expect.breaches` is missing: the case gives a timeline")
    if "canary" in given:
        problems.append("a case gives a timeline or a canary, not both")
    gate = _drift_gate(world, manifests, problems)
    version = str(given.get("target"))
    if not _watched(world, version):
        problems.append(
            f"the version {version} is neither the version nor the canary version of a channel "
            f"of {world.name!r}, so it is not watched"
        )
    timeline = _obj(given.get("timeline"))
    leaps = _leap_seconds(case)
    problems.extend(leaps)
    start = instant_ns(str(timeline.get("from")))
    until = instant_ns(str(timeline.get("until")))
    if start is None or until is None:
        if not leaps:
            problems.append("the timeline does not end after it begins")
    elif until <= start:
        problems.append("the timeline does not end after it begins")
    length = duration_ms(str(gate.get("window", "")))
    if gate and not length:
        problems.append(
            f"the window {gate.get('window')!r} of the drift gate is not a duration greater "
            "than zero (PGV085)"
        )
    metrics = [str(name) for name in _list(gate.get("metrics"))]
    runs = _timed_runs(world, timeline, gate, metrics, problems)
    problems.extend(_input_problems(world, manifests, version, timeline))
    problems.extend(_canary_assignment(world, version, runs))
    if start is not None and until is not None:
        problems.extend(
            f"the run {run.run!r} of the timeline ended at {timestamp_text(run.at)}, outside "
            "the watch, which runs from `from` up to and not including `until`"
            for run in runs
            if not start <= run.at < until
        )
    minimum = gate.get("minRuns", 1)
    reevaluate = gate.get("reevaluate") is True
    if "reevaluations" in timeline and not reevaluate:
        problems.append(
            "the timeline gives scheduled re-evaluations, but the drift gate does not "
            "re-evaluate (H-DRIFT-13)"
        )
    if not gate or start is None or until is None or not length:
        return
    shape = Gate(
        window_ms=length,
        min_runs=whole_number(minimum) or 1,
        max_drift=_number(gate.get("maxDrift")) or Fraction(0),
        reevaluate=reevaluate,
        measures=_measures(gate),
    )
    watched = Timeline(start, until, runs)
    again = (
        _reevaluations(world, timeline, metrics, window_count(watched, shape), problems)
        if reevaluate
        else []
    )
    world.watch = _Watch(timeline=watched, gate=shape, metrics=metrics, reevaluations=again)


def _measures(gate: Json) -> dict[str, Fraction]:
    """The threshold of every distribution measure the drift gate names (H-DRIFT-15)."""
    given = _obj(gate.get("distribution"))
    found: dict[str, Fraction] = {
        name: _number(given[name]) or Fraction(0)
        for name in ("branches", "toolCalls", "tokens", "overrides")
        if name in given
    }
    for member, threshold in _obj(given.get("inputs")).items():
        found[INPUTS_PREFIX + member] = _number(threshold) or Fraction(0)
    return found


def _input_problems(
    world: _World, manifests: list[Json], version: str, timeline: Json
) -> list[str]:
    """Every input of a run of a timeline that does not have the input type of the version."""
    candidate = _candidate(manifests, world.kind, world.name, version)
    if candidate is None:
        return []
    spec = _obj(candidate.get("spec"))
    input_type = spec.get("input", _NO_INPUT) if world.kind == "agent" else spec.get("input")
    if world.types.problems(input_type, world.place(candidate)):
        return []
    return [
        f"the `input` of run {index} of the timeline is not valid against the type of the "
        f"target: {error}"
        for index, run in enumerate(_list(timeline.get("runs")))
        if "input" in _obj(run)
        for error in world.types.errors(input_type, world.place(candidate), _obj(run)["input"])
    ]


def _metric_event(drifts: Mapping[str, MetricDrift]) -> Json:
    return {
        "metrics": {
            name: {
                "score": exact_text(d.score),
                "baseline": exact_text(d.baseline),
                "drift": exact_text(d.drift),
                "breached": d.breached,
            }
            for name, d in drifts.items()
        },
    }


def _measure_event(window: Window) -> Json:
    measures: Json = {}
    inputs: Json = {}
    for name, shift in window.measures.items():
        value: Json = {
            "distance": exact_text(shift.distance),
            "maxShift": exact_text(shift.threshold),
            "breached": shift.breached,
        }
        if name.startswith(INPUTS_PREFIX):
            inputs[name.removeprefix(INPUTS_PREFIX)] = value
        else:
            measures[name] = value
    if inputs:
        measures["inputs"] = inputs
    # A window decides for `distribution` only once its baseline is captured (H-DRIFT-14).
    base = window.baseline or window
    return {
        "baseline": {
            "start": timestamp_text(base.start),
            "end": timestamp_text(base.end),
            "runs": base.runs,
        },
        "measures": measures,
    }


def drift_events(world: _World, record: Json) -> tuple[list[Json], list[Window]]:
    """The events `drift.breached` of the timeline, as a case compares them, and every window.

    The release baseline is the score of each drift metric in the score record of the case
    when it passed, and there is none when it did not (H-DRIFT-2). Each event names its
    source and holds the members that source gives (H-DRIFT-10).
    """
    watch = world.watch
    if watch is None:
        return [], []
    results = _obj(record.get("metrics"))
    baseline = (
        {
            m: parse_exact(str(_obj(results.get(m)).get("score"))) or Fraction(0)
            for m in watch.metrics
        }
        if record.get("passed") is True
        else None
    )
    definitions = _obj(_obj(world.suite.get("spec")).get("metrics"))
    aggregates: dict[str, Aggregate] = {}
    for metric in watch.metrics:
        method = str(_obj(definitions.get(metric)).get("aggregate", "mean"))
        aggregates[metric] = partial(aggregate, method)
    windows = analyse(watch.timeline, watch.gate, baseline, aggregates, watch.reevaluations)
    events: list[Json] = []
    for window, source in breaches(windows):
        event: Json = {
            "source": source,
            "window": {"start": timestamp_text(window.start), "end": timestamp_text(window.end)},
        }
        if source == SAMPLING:
            event["runs"] = window.sampled
            event.update(_metric_event(window.metrics))
        elif source == EVALUATION:
            event["runs"] = window.reevaluation_runs
            event.update(_metric_event(window.reevaluated))
        else:
            event["runs"] = window.runs
            event.update(_measure_event(window))
        events.append(event)
    return events, windows


_INSTANTS = ("window", "baseline")
_WINDOW_NAMES = {"window": "window", "baseline": "baseline window"}


def _same_events(expected: JsonValue, computed: list[Json]) -> bool:
    """Whether the expected events are the computed ones, their windows — and the baseline
    window of an event of the distribution — compared as instants."""
    items = _list(expected)
    if not isinstance(expected, list) or len(items) != len(computed):
        return False
    for item, event in zip(items, computed, strict=True):
        written = _obj(item)
        for member in _INSTANTS:
            if (member in written) != (member in event):
                return False
            bounds, window = _obj(written.get(member)), _obj(event.get(member))
            for bound in ("start", "end"):
                if instant_ns(str(bounds.get(bound))) != instant_ns(str(window.get(bound))):
                    return False
            if member == "baseline" and bounds.get("runs") != window.get("runs"):
                return False
        rest = {k: v for k, v in written.items() if k not in _INSTANTS}
        if not json_equal(rest, {k: v for k, v in event.items() if k not in _INSTANTS}):
            return False
    return True


def _case_score(world: _World, metric: str, record: str) -> tuple[Fraction, Json]:
    """The score of one record for one metric, and what the record keeps (H-EVAL-4, -5)."""
    return answer_score(world, metric, world.answers[(metric, record)])


def answer_score(world: _World, metric: str, answer: Json) -> tuple[Fraction, Json]:
    """The score an answer of a metric's skill gives, and what is kept with it (H-EVAL-4).

    A failed call, an output that is not valid against the output type of the skill, and a
    `score` outside 0 to 1 all score 0; the answer of a live run of a timeline is read so too
    (H-DRIFT-5).
    """
    if "error" in answer:
        return Fraction(0), {"outcome": "failed", "score": "0", "error": answer["error"]}
    output = answer.get("output")
    score = _number(_obj(output).get("score"))
    if world.output_errors(metric, output) or score is None or not 0 <= score <= 1:
        invalid: Json = {"type": "output-invalid"}
        return Fraction(0), {"outcome": "failed", "score": "0", "error": invalid}
    return score, {"outcome": "answered", "score": exact_text(score), "output": output}


@dataclass
class _Measured:
    """What the runs of the records measured and what the metrics gave each record."""

    cases: list[JsonValue] = field(default_factory=list[JsonValue])
    scores: dict[str, list[Fraction]] = field(default_factory=dict[str, list[Fraction]])
    latencies: list[int] = field(default_factory=list[int])
    totals: dict[str, int] = field(default_factory=dict[str, int])
    failed: int = 0


def _measure(world: _World, metrics: Json) -> _Measured:
    """The cases of the score record, with the scores, latencies and costs (H-EVAL-4, -14)."""
    measured = _Measured(scores={metric: [] for metric in metrics})
    for record in world.records:
        identifier = str(record.get("id"))
        observation = _obj(world.observations.get(identifier))
        latency = whole_number(observation.get("latency")) or 0
        cost = _obj(observation.get("cost"))
        currency = str(cost.get("currency"))
        added = whole_number(cost.get("amount")) or 0
        measured.totals[currency] = measured.totals.get(currency, 0) + added
        measured.latencies.append(latency)
        outcome = "completed" if "output" in observation else "failed"
        measured.failed += outcome == "failed"
        kept: Json = {}
        for metric in metrics:
            value, kept[metric] = _case_score(world, metric, identifier)
            measured.scores[metric].append(value)
        measured.cases.append(
            {"id": identifier, "outcome": outcome, "latency": latency, "cost": cost, "scores": kept}
        )
    return measured


def _metric_results(world: _World, spec: Json, measured: _Measured) -> Json:
    """The result of every metric: score, threshold and regression (H-EVAL-7, -8, -12)."""
    results: Json = {}
    max_regression = _number(_obj(spec.get("baseline")).get("maxRegression")) or Fraction(0)
    for metric, definition in _obj(spec.get("metrics")).items():
        method = str(_obj(definition).get("aggregate", "mean"))
        value = aggregate(method, measured.scores[metric])
        threshold = _number(_obj(definition).get("threshold")) or Fraction(0)
        result: Json = {"score": exact_text(value), "passed": value >= threshold}
        if world.baseline is not None:
            text = str(_obj(world.baseline.get("scores")).get(metric))
            before = parse_exact(text) or Fraction(0)
            result["baseline"] = text
            result["regressed"] = before - value > max_regression
        results[metric] = result
    return results


def _budgets(spec: Json, measured: _Measured, latencies: dict[str, int], records: int) -> Json:
    """Whether each budget the suite gives holds (H-EVAL-9, H-EVAL-10)."""
    budgets: Json = {}
    budget = _obj(spec.get("budgets"))
    if "latency" in budget:
        limits = _obj(budget.get("latency"))
        budgets["latency"] = all(
            latencies[name] <= (duration_ms(str(limits[name])) or 0)
            for name, _ in PERCENTILES
            if name in limits
        )
    if "costPerCase" in budget:
        limit = _obj(budget.get("costPerCase"))
        amount, currency = whole_number(limit.get("amount")), limit.get("currency")
        budgets["costPerCase"] = (
            set(measured.totals) == {str(currency)}
            and amount is not None
            and measured.totals[str(currency)] <= amount * records
        )
    return budgets


def score_record(world: _World) -> Json:
    """The comparable members of the score record of the run of the suite (H-EVAL-14)."""
    spec = _obj(world.suite.get("spec"))
    measured = _measure(world, _obj(spec.get("metrics")))
    results = _metric_results(world, spec, measured)
    latencies = {name: nearest_rank(measured.latencies, percent) for name, percent in PERCENTILES}
    budgets = _budgets(spec, measured, latencies, len(world.records))
    passed = all(
        _obj(result).get("passed") is True and _obj(result).get("regressed") is not True
        for result in results.values()
    ) and all(value is True for value in budgets.values())
    record: Json = {
        "passed": passed,
        "metrics": results,
        "cases": measured.cases,
        "latency": {name: f"{value}ms" for name, value in latencies.items()},
        "costs": [{"amount": measured.totals[c], "currency": c} for c in sorted(measured.totals)],
        "runs": len(world.records),
        "failedRuns": measured.failed,
        "budgets": budgets,
    }
    judge = _str(_obj(spec.get("judge")).get("connection"))
    if judge is not None:
        bound = _obj(_obj(_obj(world.environment.get("spec")).get("connections")).get(judge))
        record["judge"] = bound.get("connection")
    return record


def _scores_of(case: Json) -> list[tuple[str, str]]:
    """Every exact score a case writes, with its place."""
    found: list[tuple[str, str]] = []
    scores = _obj(_obj(_obj(case.get("given")).get("baseline")).get("scores"))
    found.extend((f"/given/baseline/scores/{m}", str(t)) for m, t in scores.items())
    expect = _obj(case.get("expect"))
    for metric, result in _obj(expect.get("metrics")).items():
        for member in ("score", "baseline"):
            if member in _obj(result):
                found.append((f"/expect/metrics/{metric}/{member}", str(_obj(result)[member])))
    for index, item in enumerate(_list(_obj(expect.get("record")).get("cases"))):
        for metric, result in _obj(_obj(item).get("scores")).items():
            text = str(_obj(result).get("score"))
            found.append((f"/expect/record/cases/{index}/scores/{metric}/score", text))
    for index, item in enumerate(_list(expect.get("breaches"))):
        for metric, result in _obj(_obj(item).get("metrics")).items():
            for member in ("score", "baseline", "drift"):
                text = str(_obj(result).get(member))
                found.append((f"/expect/breaches/{index}/metrics/{metric}/{member}", text))
        measures = dict(_obj(_obj(item).get("measures")))
        inputs = _obj(measures.pop("inputs", {}))
        named = list(measures.items())
        named += [(f"inputs/{name}", value) for name, value in inputs.items()]
        for name, result in named:
            for member in ("distance", "maxShift"):
                text = str(_obj(result).get(member))
                found.append((f"/expect/breaches/{index}/measures/{name}/{member}", text))
    return found


type ShownBy = Mapping[str, tuple[str, ...]]


def citation_findings(
    path: str, case: Json, rules: set[str], shown_by: ShownBy | None = None
) -> list[Finding]:
    """The rules an eval case cites: one of evaluation at least, of canaries only with one,
    of drift only with a timeline, and none that an eval case cannot show."""
    findings: list[Finding] = []
    cited = [rule for rule in _list(case.get("rules")) if isinstance(rule, str)]
    analyses = "canary" in _obj(case.get("given"))
    watches = "timeline" in _obj(case.get("given"))
    if not any(rule.startswith(RULE_PREFIX) for rule in cited):
        message = "the case cites no rule of evaluation `H-EVAL-n`"
        findings.append(Finding(path, Code.CASE_RULE_UNKNOWN, message, pointer="/rules"))
    for index, rule in enumerate(cited):
        if rule.startswith(ROLLOUT_PREFIX) and not analyses:
            message = f"{rule} is a rule of canaries, but the case analyses no canary"
        elif rule.startswith(DRIFT_PREFIX) and not watches:
            message = f"{rule} is a rule of drift, but the case gives no timeline"
        elif rule not in rules or not rule.startswith(_PREFIXES):
            message = (
                f"{rule} is no rule of evaluation, of canaries or of drift that semantics/host/ "
                "defines"
            )
        elif "eval" not in citing_types(rule, shown_by):
            message = (
                f"{rule} is a rule that an eval case cannot show: "
                f"{citing_type(rule, shown_by)} cases show it"
            )
        else:
            continue
        findings.append(Finding(path, Code.CASE_RULE_UNKNOWN, message, pointer=f"/rules/{index}"))
    return findings


def _standard_findings(
    path: str, case: Json, world: _World, library: Library
) -> tuple[list[Finding], int]:
    """The findings about the metrics of `std` of a case, and how many answers were recomputed.

    A metric whose skill names the adapter of `std` must be the skill the library holds, of
    the same name and version and the same content; each answer of it with an output must
    be the output its definition gives for the record and its observation. A failed call is
    an answer the definition does not decide, and is not recomputed.
    """
    findings: list[Finding] = []
    recomputed = 0
    answers = _list(_obj(case.get("given")).get("answers"))
    for metric, skill in world.skills.items():
        if not is_standard(skill):
            continue
        metadata = _obj(skill.get("metadata"))
        key = (str(metadata.get("name")), str(metadata.get("version")))
        held = library.skills.get(key)
        if held is None or not json_equal(held, skill):
            message = (
                f"the skill {key[0]!r} {key[1]} of the metric {metric!r} names the adapter of "
                f"std but is not the skill of that name and version under {STD_SKILLS}"
            )
            names = [
                n for n, m in _obj(_obj(case.get("given")).get("manifests")).items() if m is skill
            ]
            pointer = pointer_of(("given", "manifests", names[0])) if names else "/given"
            findings.append(Finding(path, Code.CASE_STANDARD_WRONG, message, pointer=pointer))
            continue
        definition = metric_of(held) or ""
        for index, item in enumerate(answers):
            answer = _obj(item)
            if answer.get("metric") != metric or "output" not in answer:
                continue
            record = str(answer.get("record"))
            found = [r for r in world.records if r.get("id") == record]
            if not found:
                continue
            observation = _obj(world.observations.get(record))
            try:
                computed = score(definition, found[0], observation)
            except UndecidedError as error:
                message = (
                    f"the definition of {definition} cannot be computed here for the record "
                    f"{record!r}: {error}"
                )
                place = f"/given/answers/{index}/output"
                findings.append(Finding(path, Code.CASE_STANDARD_WRONG, message, pointer=place))
                continue
            recomputed += 1
            if not json_equal(answer["output"], {"score": computed}):
                message = (
                    f"the definition of {definition} gives the output "
                    f'{{"score":{score_text(computed)}}} for the record {record!r}, '
                    f"not {canonical(answer['output'])}"
                )
                findings.append(
                    Finding(
                        path,
                        Code.CASE_STANDARD_WRONG,
                        message,
                        pointer=f"/given/answers/{index}/output",
                    )
                )
    return findings, recomputed


def _score_findings(path: str, case: Json) -> list[Finding]:
    """Every score of a case that is not an exact score in its one form (`PGC018`)."""
    findings: list[Finding] = []
    for pointer, text in _scores_of(case):
        if parse_exact(text) is None:
            message = f"{text!r} is not an exact score from 0 to 1 in its one form"
            findings.append(Finding(path, Code.CASE_EXACT_SCORE, message, pointer=pointer))
    return findings


def check_eval_case(
    path: str, case: Json, schemas: SchemaSet, table: DiagnosticTable, rules: set[str]
) -> list[Finding]:
    """Every finding about one eval case of the suite but those about the metrics of `std`.

    The rules it cites are read with the case types of their prefixes; `check_eval_cases`
    reads them with the tables of the chapters (`citation_findings`).
    """
    return citation_findings(path, case, rules) + _check_eval_case(path, case, schemas, table)[0]


def check_standard_answers(
    path: str, case: Json, schemas: SchemaSet, table: DiagnosticTable, library: Library
) -> tuple[list[Finding], int]:
    """The findings about the metrics of `std` of one eval case, and the answers recomputed.

    A case whose given does not hold together has none: `check_eval_case` reports it.
    """
    world = _world(case, schemas, table)
    if not isinstance(world, _World):
        return [], 0
    return _standard_findings(path, case, world, library)


def _failed_findings(path: str, expect: Json) -> list[Finding]:
    """A run of a suite that fails has no score record and does not pass (H-EVAL-1)."""
    findings: list[Finding] = []
    if expect.get("passed") is not False:
        message = "`passed` is not what the rules give: False, as the run of the suite fails"
        findings.append(Finding(path, Code.CASE_EVAL_WRONG, message, pointer="/expect/passed"))
    for member in ("metrics", "record"):
        if member in expect:
            message = f"`{member}` is given, but the run of the suite fails and has no score record"
            findings.append(
                Finding(path, Code.CASE_EVAL_WRONG, message, pointer=f"/expect/{member}")
            )
    return findings


def _record_findings(path: str, expect: Json, computed: Json) -> list[Finding]:
    """The expected verdict, metrics and members of the score record against the computed."""
    findings: list[Finding] = []
    for member in ("passed", "metrics"):
        if member not in expect:
            message = f"`{member}` is missing: the run of the suite completes with a score record"
        elif not json_equal(expect.get(member), computed[member]):
            message = f"`{member}` is not what the rules give: {computed[member]!r}"
        else:
            continue
        findings.append(Finding(path, Code.CASE_EVAL_WRONG, message, pointer=f"/expect/{member}"))
    for member, value in _obj(expect.get("record")).items():
        if not json_equal(value, computed.get(member)):
            message = (
                f"the record's `{member}` is not what the rules give: {computed.get(member)!r}"
            )
            findings.append(
                Finding(path, Code.CASE_EVAL_WRONG, message, pointer=f"/expect/record/{member}")
            )
    return findings


def _gate_findings(path: str, expect: Json, world: _World) -> list[Finding]:
    """The expected result of the gate the case runs against the computed (H-EVAL-15)."""
    if world.gate is None:
        return []
    result, passes = gate_result(world)
    if json_equal(expect.get("gate"), {"result": result, "passes": passes}):
        return []
    message = f"`gate` is not what the rules give: {{'result': {result!r}, 'passes': {passes}}}"
    return [Finding(path, Code.CASE_EVAL_WRONG, message, pointer="/expect/gate")]


def _check_eval_case(
    path: str, case: Json, schemas: SchemaSet, table: DiagnosticTable
) -> tuple[list[Finding], _World | None]:
    """Every finding about one eval case but those about `std` and the rules it cites, and
    what its given names."""
    findings = _score_findings(path, case)
    world = _world(case, schemas, table)
    if not isinstance(world, _World):
        findings.extend(
            Finding(path, Code.CASE_EVAL_INCONSISTENT, problem, pointer="/given")
            for problem in world
        )
        return findings, None
    expect = _obj(case.get("expect"))
    findings.extend(_history_findings(path, case, world))
    findings.extend(_gate_findings(path, expect, world))
    if world.failed:
        return findings + _failed_findings(path, expect), world
    scored: _World | None = world
    if world.history is not None:
        found, scored = _window_findings(path, expect, world)
        findings.extend(found)
    if scored is None:
        return findings, world
    computed = score_record(scored)
    findings.extend(_record_findings(path, expect, computed))
    if scored.analysis is not None:
        verdict = canary_verdict(scored.analysis, computed)
        if expect.get("verdict") != verdict:
            message = f"`verdict` is not what the rules of canaries give: {verdict!r}"
            findings.append(Finding(path, Code.CASE_EVAL_WRONG, message, pointer="/expect/verdict"))
    if world.watch is not None:
        events, _ = drift_events(world, computed)
        if not _same_events(expect.get("breaches"), events):
            message = f"`breaches` is not what the rules of drift give: {events!r}"
            findings.append(
                Finding(path, Code.CASE_EVAL_WRONG, message, pointer="/expect/breaches")
            )
    return findings, world


def _window_world(world: _World, window: CanaryWindow) -> _World:
    """The run of the suite for one window: its runs as the records, in their order, under
    the analysis in force when the window began (H-ROLL-5, H-ROLL-6)."""
    by_id = {str(record.get("id")): record for record in world.records}
    records = [by_id[run] for run in window.runs]
    return replace(world, records=records, ended=list(window.runs), analysis=window.analysis)


def window_verdicts(world: _World, history: History) -> list[tuple[CanaryWindow, str]]:
    """Every window the host analyses, with its verdict, up to the first that promotes or
    aborts the canary: a promotion or an abort moves the channel, which ends its windows
    (H-ROLL-7, H-ROLL-8, H-ROLL-9). A window without a run waits: `minRuns` is at least 1."""
    analysed: list[tuple[CanaryWindow, str]] = []
    for window in windows(history):
        verdict = "wait"
        if window.runs:
            sub = _window_world(world, window)
            verdict = canary_verdict(window.analysis, score_record(sub))
        analysed.append((window, verdict))
        if verdict != "wait":
            break
    return analysed


def _window_findings(path: str, expect: Json, world: _World) -> tuple[list[Finding], _World | None]:
    """Compare `expect.windows` with the windows the history gives, and return the run of the
    suite of the last window with runs, which the rest of `expect` describes."""
    history = world.history
    if history is None:
        return [], world
    analysed = window_verdicts(world, history)
    findings: list[Finding] = []
    if analysed and analysed[-1][1] != "wait":
        end = analysed[-1][0].end
        late = sorted(run for run, at in history.ended.items() if at >= end)
        if late:
            message = (
                f"the runs {late} ended after the window that ended at {timestamp_text(end)} "
                f"decided {analysed[-1][1]!r}, which ended the canary"
            )
            findings.append(Finding(path, Code.CASE_EVAL_INCONSISTENT, message, pointer="/given"))
    computed: list[JsonValue] = [
        {
            "window": {"start": timestamp_text(w.start), "end": timestamp_text(w.end)},
            "runs": list(w.runs),
            "verdict": verdict,
        }
        for w, verdict in analysed
    ]
    if not _same_windows(expect.get("windows"), computed):
        message = f"`windows` is not what the rules of canaries give: {computed!r}"
        findings.append(Finding(path, Code.CASE_EVAL_WRONG, message, pointer="/expect/windows"))
    with_runs = [w for w, _ in analysed if w.runs]
    if not with_runs:
        message = "no window of the history that the host analyses has a run to score"
        findings.append(Finding(path, Code.CASE_EVAL_INCONSISTENT, message, pointer="/given"))
        return findings, None
    return findings, _window_world(world, with_runs[-1])


def _same_windows(expected: JsonValue, computed: list[JsonValue]) -> bool:
    """Whether the expected windows are the computed ones, their bounds as instants."""
    if not isinstance(expected, list) or len(expected) != len(computed):
        return False
    for one, other in zip(expected, computed, strict=True):
        a, b = _obj(one), _obj(other)
        bounds_a, bounds_b = _obj(a.get("window")), _obj(b.get("window"))
        if any(
            instant_ns(str(bounds_a.get(m))) != instant_ns(str(bounds_b.get(m)))
            for m in ("start", "end")
        ):
            return False
        if a.get("runs") != b.get("runs") or a.get("verdict") != b.get("verdict"):
            return False
    return True


@dataclass
class EvalReport:
    """The findings about the eval cases and what was counted."""

    findings: list[Finding] = field(default_factory=list[Finding])
    cases: int = 0
    records: int = 0
    answers: int = 0
    standard: int = 0
    rules: int = 0
    cited: int = 0
    analyses: int = 0
    timelines: int = 0
    windows: int = 0
    breaches: int = 0
    unsampled: int = 0
    reevaluations: int = 0
    distributions: int = 0
    histories: int = 0
    gates: int = 0
    failed: int = 0
    assigned: int = 0
    canary_windows: int = 0
    independent: int = 0

    def summary(self) -> str:
        """Return the one-line summary of counts."""
        return (
            f"{len(set(self.findings))} findings; {self.cases} eval cases, {self.records} "
            f"records, {self.answers} answers of metrics, {self.standard} answers of standard "
            f"metrics recomputed, {self.analyses} analyses of a canary, {self.canary_windows} "
            f"windows of canary histories derived, {self.assigned} runs of a "
            f"canary assigned to it by their buckets, {self.timelines} "
            f"timelines of drift with {self.windows} windows and {self.breaches} breaches "
            f"recomputed, {self.unsampled} live runs left out of a sample, "
            f"{self.reevaluations} scheduled re-evaluations, {self.distributions} windows "
            f"compared with a distribution baseline, {self.histories} observations derived "
            f"from histories, {self.gates} "
            f"results of gates recomputed, {self.failed} runs of a suite that fail, "
            f"{self.cited} of {self.rules} rules of evaluation, of canaries and of "
            f"drift cited, {self.independent} independent eval scenarios checked"
        )


def _count(report: EvalReport, world: _World) -> None:
    """Count what a case assigned, ran and failed, and the windows and breaches of its watch."""
    report.assigned += world.assigned
    if world.history is not None:
        report.canary_windows += len(window_verdicts(world, world.history))
    report.gates += world.gate is not None
    report.failed += world.failed
    if world.watch is not None and not world.failed:
        events, windows = drift_events(world, score_record(world))
        report.windows += window_count(world.watch.timeline, world.watch.gate)
        report.breaches += len(events)
        report.unsampled += sum(run.scores is None for run in world.watch.timeline.runs)
        report.reevaluations += len(world.watch.reevaluations)
        report.distributions += sum(bool(window.measures) for window in windows)


def _host_chapters(root: Path, files: list[str]) -> dict[str, str]:
    return {
        path: read_text(root / path)
        for path in files
        if path.startswith(HOST_ROOT) and path.endswith(".md")
    }


def evaluation_rules(root: Path, files: list[str]) -> set[str]:
    """The rules of evaluation, of canaries and of drift the chapters of the host define."""
    chapters = _host_chapters(root, files)
    return {rule for rule in host_rule_identifiers(chapters) if rule.startswith(_PREFIXES)}


def shown_by_types(root: Path, files: list[str]) -> ShownBy:
    """The types of the cases that can show each rule that a table of its chapter lists."""
    return rule_citing_types(_host_chapters(root, files)).types


def _count_findings(report: EvalReport) -> list[Finding]:
    """What the eval cases of the suite must hold at least one of, when they hold none."""
    found: list[Finding] = []
    if report.cases == 0:
        message = "the suite has no eval case"
        found.append(Finding(EVAL_CASES, Code.CASE_EVAL_INCONSISTENT, message))
    elif report.records == 0 or report.answers == 0:
        message = f"the {report.cases} eval cases give no record or no answer"
        found.append(Finding(EVAL_CASES, Code.CASE_EVAL_INCONSISTENT, message))
    if report.cases and report.timelines == 0:
        message = "no eval case gives a timeline of drift"
        found.append(Finding(EVAL_CASES, Code.CASE_EVAL_INCONSISTENT, message))
    elif report.timelines and report.windows == 0:
        message = f"the {report.timelines} timelines of drift end before any window does"
        found.append(Finding(EVAL_CASES, Code.CASE_EVAL_INCONSISTENT, message))
    for count, what in (
        (report.unsampled, "gives a live run of a timeline that is not sampled"),
        (report.reevaluations, "gives a scheduled re-evaluation"),
        (report.distributions, "compares a window with a distribution baseline"),
        (report.histories, "derives an observation from a history"),
        (report.gates, "runs a gate"),
        (report.failed, "has a run of a suite that fails"),
    ):
        if report.cases and count == 0:
            message = f"no eval case {what}"
            found.append(Finding(EVAL_CASES, Code.CASE_EVAL_INCONSISTENT, message))
    if report.cases and report.standard == 0:
        message = "no eval case records an answer of a metric of the standard library"
        found.append(Finding(EVAL_CASES, Code.CASE_STANDARD_WRONG, message))
    if report.cases and report.canary_windows == 0:
        message = "no eval case gives a canary history whose windows could be derived"
        found.append(Finding(EVAL_CASES, Code.CASE_EVAL_INCONSISTENT, message))
    if report.cases and report.assigned == 0:
        message = "no eval case gives a run of a canary whose assignment could be checked"
        found.append(Finding(EVAL_CASES, Code.CASE_EVAL_INCONSISTENT, message))
    return found


def check_eval_cases(
    root: Path, files: list[str], schemas: SchemaSet, table: DiagnosticTable
) -> EvalReport:
    """Check every eval case of the suite; fail on none, on no rule of evaluation, and on no
    answer of a metric of the standard library recomputed."""
    report = EvalReport()
    library = load_library(root, files)
    report.findings.extend(
        Finding(STD_SKILLS, Code.CASE_STANDARD_WRONG, problem) for problem in library.problems
    )
    rules, shown_by = evaluation_rules(root, files), shown_by_types(root, files)
    report.rules = len(rules)
    if not any(rule.startswith(RULE_PREFIX) for rule in rules):
        message = "the chapters of the host define no rule of evaluation"
        report.findings.append(Finding(HOST_ROOT, Code.CASE_RULE_UNKNOWN, message))
    cited: set[str] = set()
    for path in sorted(p for p in files if is_eval_case(p)):
        report.cases += 1
        try:
            document = load_document(root / path)
        except DocumentError as error:
            report.findings.append(error.finding(path))
            continue
        case = _obj(document)
        given = _obj(case.get("given"))
        report.records += len(_list(given.get("dataset")))
        report.answers += len(_list(given.get("answers")))
        report.analyses += "canary" in given
        report.timelines += "timeline" in given
        cited.update(r for r in _list(case.get("rules")) if isinstance(r, str) and r in rules)
        found, world = _check_eval_case(path, case, schemas, table)
        report.findings.extend(citation_findings(path, case, rules, shown_by) + found)
        if world is not None:
            _count(report, world)
            report.histories += len(_obj(given.get("histories")))
            standard, recomputed = _standard_findings(path, case, world, library)
            report.findings.extend(standard)
            report.standard += recomputed
    report.cited = len(cited)
    report.findings.extend(_count_findings(report))
    check_independent(root, files, _full_check(schemas, table, rules, library, shown_by), report)
    return report


def _full_check(
    schemas: SchemaSet, table: DiagnosticTable, rules: set[str], library: Library, shown_by: ShownBy
) -> Callable[[str, Json], list[Finding]]:
    """Every check of an eval case of the suite, those about `std` included, as one."""

    def check(path: str, case: Json) -> list[Finding]:
        found, world = _check_eval_case(path, case, schemas, table)
        found = citation_findings(path, case, rules, shown_by) + found
        if world is not None:
            found.extend(_standard_findings(path, case, world, library)[0])
        return found

    return check


def check_independent(
    root: Path, files: list[str], check: Callable[[str, Json], list[Finding]], report: EvalReport
) -> None:
    """Check the independent eval scenarios by ``check``, as eval cases of the suite are.

    They are not part of the suite: they count towards no rule cited and no other count of
    the report but their own, `independent`, which must not be zero.
    """
    for path in sorted(p for p in files if is_independent_eval(p)):
        report.independent += 1
        try:
            document = load_document(root / path)
        except DocumentError as error:
            report.findings.append(error.finding(path))
            continue
        report.findings.extend(check(path, _obj(document)))
    if report.independent == 0:
        message = "there is no independent eval scenario"
        report.findings.append(Finding(INDEPENDENT_EVALS, Code.CASE_EVAL_INCONSISTENT, message))
