# RFC 0011: Evaluation rules and the eval case type

- Status: accepted
- Authors: Sergii Kalinchuk (@skalinchuk)
- Created: 2026-12-25
- Decided: 2026-12-27
- Supersedes: —
- Superseded by: —

## Summary

A new chapter of the host, [`semantics/host/evaluation.md`](../semantics/host/evaluation.md), states as numbered rules `H-EVAL-n` how a host runs an `EvalSuite`: the observation of each record, the input of a metric, how the answer of a metric and of a judge is read, exact scores and their aggregation, thresholds, the latency budget by the nearest rank, the cost budget in integer minor units, the baseline and regression, the verdict of a suite, the **score record** a host keeps of every run, and how the evaluation and performance gates take their results from runs of suites. The score record has a schema, [`schemas/evals/score-record.schema.json`](../schemas/evals/score-record.schema.json), and a score is written as an [exact score](../schemas/common/exact-score.schema.json), a text such as `1/3`. The reserved case type `eval` becomes active: a case gives a suite, the observation of every record and the answer of every call of a metric, so that nothing runs and no model is called, and expects the score record. The result of the performance gate in an http case records the numbers of runs and of failed runs in place of a proportion.

## Motivation

The chapter on suites says what a suite is and what its result means, and leaves open what two hosts can read differently:

- whether the mean of the scores 1, 0 and 0 is compared with a threshold of 0.3333333333333333 as greater, equal or smaller: in binary floating point it depends on the order of the additions;
- whether a score exactly at a threshold passes, and a metric that falls by exactly `maxRegression` regresses;
- what a judge's answer `{"score": "0.9"}` scores — 0.9 after a conversion, 0, or a failure of the whole suite;
- how a mean cost of 7/3 cents is compared with a budget of 2 cents a case;
- which record of the baseline is read, and what happens when the baseline channel points to the candidate itself;
- what a host keeps of a run, so that a gate, a later baseline and a drift gate can read it.

The case format reserves `eval` and defines nothing for it, so none of this can be tested. Example: a suite with one metric of threshold 0.75 whose four records score 1, 0.5, 0.75 and 0.75. Under this proposal the score is exactly 0.75, written `0.75`, and the metric passes ([H-EVAL-8](../semantics/host/evaluation.md#scores)); the case [`eval-threshold-reached-exactly`](../conformance/cases/eval/eval-threshold-reached-exactly.yaml) expects it.

## Proposal

### Schemas and profiles

- [`schemas/common/exact-score.schema.json`](../schemas/common/exact-score.schema.json): a score from 0 to 1 as text, `0`, `1`, a decimal fraction without a trailing zero, or a fraction in lowest terms; every value has one form, so equal scores are equal texts. The text has no greatest length, so that every score a metric can answer and every aggregate of such scores has one.
- [`schemas/evals/score-record.schema.json`](../schemas/evals/score-record.schema.json): the suite and the target version with their digests, the environment, the judge connection, the time, the baseline version, every case with its outcome, latency, cost and, for every metric, exactly one answer — `answered`, with the score and the output, or `failed`, with the score `0` and the error —, every metric's score, verdict, baseline score and regression, the latencies at `p50`, `p90`, `p95` and `p99` in milliseconds, the costs by currency, the numbers of runs and of failed runs, the budgets that held, and the verdict.

No manifest changes.

### Semantics

The chapter [`semantics/host/evaluation.md`](../semantics/host/evaluation.md), with fifteen rules:

1. one run of the target for each record; a run of a record that cannot be started, is cancelled or has not ended makes the run of the suite fail, without a score record, and a suite is never judged on a part of its dataset;
2. the observation, derived from the history of the run: the step of the last frame of each activation for the path, each call of a skill with the skill and arguments of its request, the latency rounded down, the tokens of the completed model calls, and the cost as the engine accounts for it;
3. the input of a metric, `{case, observation}`, one call for each metric and record, not retried;
4. the answer of a metric: a valid output with a score from 0 to 1 is the score, and the output is kept; a failed call or an output that is not valid scores 0 and keeps the error (`output-invalid` for the latter), and the suite goes on;
5. the answer of a judge is read as it is: no conversion, no clamping, no reading of text, no second call;
6. scores are exact rationals, never binary floating point, and are written as exact scores;
7. aggregation by `mean`, `median` and `min`, failures included as 0;
8. a score at the threshold passes;
9. the latency percentiles by the nearest rank, ⌈*p* × *N* / 100⌉, with a worked example, and a latency at the limit holds;
10. the cost budget holds when every cost is in its currency and the sum is at most the amount times the number of records;
11. the baseline version is the one the baseline channel points to when the run begins; none when it is the candidate; its latest score record of the same suite digest in the environment, or a run of the suite for it, which, when it fails, fails the run for the candidate, and the candidate is not run;
12. a metric regresses when it falls by more than `maxRegression`;
13. the verdict: every metric passes, every budget holds, none regresses;
14. the score record, kept for every run of a suite that completes, against the digest of the candidate, and never changed;
15. both gates run every listed suite that targets the version; the evaluation gate stores the `passed` of each suite's score record, `false` for a run that failed; the performance gate the pooled latencies and the numbers of runs and failed runs, none when a run failed, and passes a policy exactly when it holds them, every percentile its `latency` gives holds as in a latency budget, and, when it gives `maxErrorRate`, `failedRuns` is at most `maxErrorRate` times `runs`; the latest result counts, so a gate whose suite failed withdraws an earlier pass.

The normative sentences of [EvalSuite](../docs/manifests/eval-suite.md) on the failure of a metric, aggregation, the cost budget, the baseline and the result of a suite are replaced by links to the rules. [H-GATE-1](../semantics/host/lifecycle.md#gate-results) stores the numbers of runs and of failed runs for the performance gate instead of their proportion, which is not always a finite decimal.

### Conformance

- The case type `eval` is active. `given` holds the manifests, the environment, the suite, the candidate version, the dataset as records (the runner writes the dataset file as their canonical JSON, one on a line), the observation of each record, the answer of each call of a metric's skill, and, with a baseline, the baseline version and its scores; `expect` holds the verdict, the result of every metric and, optionally, further members of the score record. Scores are compared as exact-score texts, without tolerance; floats were not chosen because a mean such as 1/3 has no exact JSON number and a rounded one would make a case depend on the arithmetic of an engine.
- A runner answers every call of a metric from the case, and fails the case when a call has another input than H-EVAL-3 gives, is made twice, or anything else is run or called.
- The rules of evaluation are cited by eval cases, the other rules of the host by http cases; the coverage report and `pgspec generate` count both.
- `pgspec evals` checks every eval case: that its given holds together (`PGC016`), that it cites defined rules of evaluation (`PGC017`), that every score is an exact score in its one form (`PGC018`), and that its expectation is the score record the rules give, computed independently (`PGC019`). It fails without eval cases.
- `given.registry.gateResults` of an http case: the result of the performance gate has `runs` and `failedRuns` in place of `errorRate`, and leaves them out with its latencies when the run of a suite failed. No case used it.
- An eval case can give the records whose run did not end, `interrupted`, and a baseline that cannot be obtained, and then expects no score record; the histories of the runs of records, from which the host derives the observations it passes to the metrics; and a gate that runs, `gate`, with a result the host holds already and the runs of the other suites of the gate, and then expects in `expect.gate` the result the gate stores and whether it passes the policy. `pgspec evals` checks them (`PGC016`, `PGC019`), and the pins of a history as in a decide case.
- Every rule is cited by an eval case that shows it.

### Examples

A suite with the metric `reading-matches` of threshold 0.3 whose three records score 1, 0 and 0 has the score record member `metrics: {reading-matches: {score: "1/3", passed: true}}` and passes. The same with the score expected as the JSON number `0.3333333333333333` is rejected by the case schema with `PGS002`.

## Compatibility

No manifest changes meaning. A host whose arithmetic was binary floating point may score a suite differently at the edge of a threshold. Activating `eval` changes the case format: runners have to implement it before they run the suite of the release that contains it. The change of the performance result in `gateResults` is breaking for runners of http cases; none exists yet, and no case used the member.

## Alternatives

- **Scores as JSON numbers with a tolerance.** Simpler to write, but a tolerance makes a score just below a threshold pass on one engine and fail on another, which is the ambiguity the rules remove.
- **Scores as reduced fractions only.** One form, but `3/4` reads worse than `0.75`; decimals are kept where they are exact.
- **Running deterministic metrics in the case.** A metric is a skill, usually code; running it would put an implementation into a case. The answers of all metrics are data, as the results of skills are in decide cases.
- **An interpolated percentile.** Common in tools, but it produces latencies that no run had and depends on the interpolation chosen; the nearest rank is what the chapter on suites already described.
- **The proportion of failed runs as an exact score.** It would keep one member; two counts say more and need no new form.

## Security and privacy

None beyond what a suite already does. The answers of a judge are kept in the score record as they were given; a host that keeps payloads redacted applies its rules to them as to any output.

## Unresolved questions

- How a model's answer reaches a prompt skill as a value: the rules read the value the model answered with; a model that answers with text that is not JSON data is, for the engine, a call that failed. Proposed: no rule reads text.
- Whether the performance gate may reuse the runs of an evaluation of the same version in the same environment instead of running the datasets again. Proposed: it may; H-EVAL-15 fixes what is measured, not where the runs come from.
- `passRate` of the results of the `unit` and `simulation` gates is still a JSON number, with the same problem as `errorRate` had. Proposed: counts, in a later change.
- A case does not compare the digests in a score record, nor its time. Proposed: digests are compared by a case once the checker of this repository computes the digest of a suite with its dataset.

## Decision

Filled in by the maintainer when the RFC is accepted or rejected.
