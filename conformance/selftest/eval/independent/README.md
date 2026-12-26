# Independent expectations for evaluation, rollouts and drift

The files of this directory are scenarios of evaluation, of canaries and shadow runs, and of drift, each in the format of a conformance case, whose expected results were written from the rules alone: [Evaluation](../../../../semantics/host/evaluation.md), [Canaries and shadow runs](../../../../semantics/host/rollouts.md), [Drift](../../../../semantics/host/drift.md), [RFC 0011](../../../../rfcs/0011-evaluation.md), [RFC 0012](../../../../rfcs/0012-canary-and-shadow.md), [RFC 0013](../../../../rfcs/0013-drift-breach.md), the chapters on [suites](../../../../docs/manifests/eval-suite.md), [policies](../../../../docs/manifests/policy.md) and [environments](../../../../docs/manifests/environment.md), the [metrics of the standard library](../../../../library/std/metrics.md), the schemas they refer to, and the [case format](../../../README.md). They were written and committed before the eval cases of the suite, its canary and shadow cases, and the computation of the checker were read, and then compared with them, so that a case that agrees with the checker only because both repeat one mistake is found.

They are not part of the suite. Like the other [self-tests](../../../README.md#self-tests), an engine does not run them and a runner does not count them in a result file. Unlike the other self-tests, their content is not synthetic: their manifests are valid manifests, and their expectations are what the rules give.

Most scenarios are eval cases. Assignment to a canary is shown by an http case, and the suppression of an effect in a shadow run by a decide case, because those are the types that show them. Every `id` has `independent` after the type.

## Method of the comparison

The scenarios were committed before any case of the suite named above, or the computation of the checker, was read. Then each was compared with the cases of the suite that show the same situation. `pgspec evals` computes the score record, the verdict of a canary window and the events of drift independently of every case, and `pgspec api` the version a fixed run identifier is assigned to; both now run the scenarios of this directory too, and report none of them, so each eval and http scenario agrees with the computation that every case of the suite also agrees with. Each pair was then read side by side for the situation, the rule and the reading of it. The decide scenario has no checker that computes commands, and was compared with its case by hand.

## Comparison

| Scenario | Covering cases | Result |
| --- | --- | --- |
| **Evaluation** | | |
| `eval-independent-mean-one-third` | `eval-mean-of-scores-is-an-exact-third` | agrees |
| `eval-independent-threshold-reached-exactly` | `eval-threshold-reached-exactly` | agrees |
| `eval-independent-threshold-missed-by-a-fraction` | `eval-threshold-missed-by-one-step-of-its-last-digit` | agrees |
| `eval-independent-mean-without-binary-error` | `eval-threshold-reached-where-binary-floating-point-falls-short` | agrees |
| `eval-independent-median-of-an-even-number` | `eval-median-and-min-aggregates` | agrees |
| `eval-independent-median-of-an-odd-number` | `eval-aggregate-median-of-an-odd-number-of-scores` | agrees |
| `eval-independent-min-at-its-threshold` | `eval-median-and-min-aggregates`, `eval-aggregate-min-of-a-failed-call-is-zero` | agrees |
| `eval-independent-failed-call-scores-zero` | `eval-metric-failure-scores-zero`, `eval-judge-call-failure-keeps-its-typed-error` | agrees |
| `eval-independent-judge-score-as-text` | `eval-judge-answer-is-not-repaired` | agrees |
| `eval-independent-judge-score-out-of-range` | `eval-judge-score-out-of-range-is-not-clamped` | agrees |
| `eval-independent-judge-answers-without-a-score` | `eval-judge-answer-is-not-repaired`, `eval-judge-answers-of-the-wrong-type-score-zero` | agrees |
| `eval-independent-output-with-further-members` | `eval-judge-answer-is-not-repaired` | agrees |
| `eval-independent-latency-nearest-rank-holds` | `eval-latency-budget-held-at-its-limit`, `eval-latency-p90-at-an-exact-rank` | agrees |
| `eval-independent-latency-one-millisecond-over` | `eval-latency-budget-exceeded-at-p95`, `eval-latency-p95-of-twenty-records-one-millisecond-over` | agrees |
| `eval-independent-latency-rank-rounded-up` | `eval-latency-budget-held-at-its-limit`, `eval-latency-budget-exceeded-at-p95` | agrees |
| `eval-independent-cost-mean-above-budget` | `eval-cost-budget-compared-without-dividing` | agrees |
| `eval-independent-cost-at-budget` | `eval-cost-budget-is-a-mean-not-a-maximum` | agrees |
| `eval-independent-cost-in-another-currency` | `eval-cost-budget-in-another-currency`, `eval-cost-in-three-currencies-without-a-budget` | agrees |
| `eval-independent-regression-exactly-max` | `eval-verdict-passes-with-every-limit-reached-exactly` | agrees |
| `eval-independent-regression-beyond-max` | `eval-baseline-regression-beyond-its-limit` | agrees |
| `eval-independent-regression-default-zero` | `eval-baseline-without-max-regression-allows-no-fall`, `eval-baseline-improvement-never-regresses` | agrees |
| `eval-independent-baseline-is-the-candidate` | `eval-baseline-channel-points-to-the-candidate` | agrees |
| `eval-independent-one-metric-fails` | `eval-median-and-min-aggregates`, `eval-threshold-around-a-third` | agrees |
| `eval-independent-std-exact-match-failed-run` | `eval-std-exact-match-numbers-compared-by-value`, `eval-failed-run-is-scored` | agrees |
| `eval-independent-std-fuzzy-match-canonical-text` | none before; now `eval-std-fuzzy-match-canonical-json-of-objects` | not covered, case added: every case of `fuzzy-match` compared strings, none the canonical JSON of another value |
| `eval-independent-std-latency-limit-cut` | `eval-std-latency-within-and-beyond-limit`, `eval-std-latency-far-beyond-limit` | agrees |
| `eval-independent-std-tool-correctness-sets` | `eval-std-tool-correctness-sets-of-names` | agrees |
| `eval-independent-std-cost-limit-currencies` | `eval-std-cost-other-currency`, `eval-std-cost-within-and-beyond-limit` | agrees |
| `eval-independent-std-path-match-similarity` | `eval-std-path-match-same-and-shorter-path` | agrees |
| **Canaries and shadow runs** | | |
| `http-independent-canary-basis-points` | `http-start-run-canary-at-a-fraction-of-a-per-cent`, `http-start-run-canary-assigned-by-the-bucket` | agrees; 12.34 %, cutoff 1234; `intake-002464` bucket 1233, `intake-004191` bucket 1234 |
| `http-independent-canary-zero-percent` | `http-start-run-canary-at-zero-per-cent` | agrees; 0 %, cutoff 0; `intake-007472` bucket 0 |
| `http-independent-canary-hundred-percent` | `http-start-run-canary-at-one-hundred-per-cent` | agrees; 100 %, cutoff 10000; `intake-000666` bucket 9999 |
| `eval-independent-canary-promote-at-min-runs` | `eval-canary-window-at-every-threshold-promotes`, `eval-canary-window-promotes-a-passing-canary` | agrees; 5 %, cutoff 500; `run-000160` bucket 195, `run-000166` bucket 353, `run-000173` bucket 26 |
| `eval-independent-canary-wait-below-min-runs` | `eval-canary-window-with-too-few-runs-waits` | agrees; 5 %, cutoff 500; `run-000160` bucket 195, `run-000166` bucket 353 |
| `eval-independent-canary-error-rate-exactly-max` | `eval-canary-window-at-every-threshold-promotes`, `eval-canary-window-one-run-meets-the-default-minimum` | agrees; 5 %, cutoff 500; `run-000160` bucket 195, `run-000166` bucket 353, `run-000173` bucket 26, `run-000269` bucket 429, `run-000277` bucket 298 |
| `eval-independent-canary-abort-for-error-rate` | `eval-canary-window-aborts-above-the-error-rate` | agrees; 5 %, cutoff 500; `run-000160` bucket 195, `run-000166` bucket 353, `run-000173` bucket 26, `run-000269` bucket 429 |
| `eval-independent-canary-abort-for-a-failing-metric` | `eval-canary-window-aborts-when-a-metric-fails` | agrees; 5 %, cutoff 500; `run-000160` bucket 195, `run-000166` bucket 353, `run-000173` bucket 26 |
| `eval-independent-canary-abort-for-a-regression` | `eval-canary-window-regression-from-the-channel-aborts`, `eval-canary-window-regression-at-its-limit-promotes` | agrees; 5 %, cutoff 500; `run-000160` bucket 195, `run-000166` bucket 353 |
| `decide-independent-shadow-skill-suppressed` | `decide-shadow-skill-with-a-write-effect-is-suppressed` | agrees, compared by hand: the same three commands, `fail-run` included |
| **Drift** | | |
| `eval-independent-drift-window-holds` | `eval-drift-scores-that-hold-record-nothing` | agrees |
| `eval-independent-drift-exactly-max-drift` | `eval-drift-fall-of-exactly-max-drift-does-not-breach` | agrees |
| `eval-independent-drift-just-beyond-max-drift` | `eval-drift-fall-beyond-max-drift-breaches` | agrees |
| `eval-independent-drift-breach-that-lasts` | `eval-drift-breach-is-recorded-once-while-it-lasts` | agrees |
| `eval-independent-drift-gap-within-a-breach` | `eval-drift-gap-neither-ends-nor-starts-a-breach` | agrees |
| `eval-independent-drift-breach-held-breach` | `eval-drift-held-window-ends-a-breach` | agrees |
| `eval-independent-drift-run-at-the-end-of-a-window` | `eval-drift-run-ending-at-a-window-end-counts-in-the-next` | agrees |
| `eval-independent-drift-window-not-ended` | `eval-drift-window-that-has-not-ended-is-not-analysed` | agrees |
| `eval-independent-drift-without-a-passing-evaluation` | `eval-drift-without-a-passing-evaluation-records-nothing` | agrees |
| `eval-independent-drift-two-metrics-own-aggregates` | `eval-drift-each-metric-by-its-own-aggregate`, `eval-drift-scores-that-hold-record-nothing` | agrees |
| `eval-independent-drift-window-ends-at-until` | `eval-drift-canary-version-is-watched`, `eval-drift-each-metric-by-its-own-aggregate` | agrees; the text was ambiguous and is clarified (below) |
| `eval-independent-drift-watched-canary-version` | `eval-drift-canary-version-is-watched` | agrees; 5 %, cutoff 500; `run-000017` bucket 108, `run-000042` bucket 153 |
| `eval-independent-drift-min-runs-default` | none before; now `eval-drift-without-min-runs-one-run-decides` | not covered, case added: every drift case gave `minRuns: 2`, so none showed the default of 1 |

No scenario disagrees with a case. Two found situations that no case covered, and one found a sentence of the case format that two readings could take; each is resolved by a change of its own:

| Finding | Cause | Resolution |
| --- | --- | --- |
| A window that ends exactly at `until` | The case format said only that a runner lets the clock of the host reach `until`; a host could end the case before an analysis due at that instant. The checker and several drift cases read it as analysed. | The case format now says that a window that ends at `until` or earlier is analysed before the case ends, and one that ends after it is not; a test of the checker pins both sides of the instant. |
| The default `minRuns` of a drift gate | Every drift case gave `minRuns: 2`. | New case `eval-drift-without-min-runs-one-run-decides`. |
| `fuzzy-match` of values that are not strings | Every case of `fuzzy-match` compared strings. | New case `eval-std-fuzzy-match-canonical-json-of-objects`. |

## Run identifiers of the canary scenarios

The runs of a window of a canary are runs that [H-ROLL-4](../../../../semantics/host/rollouts.md#assignment) assigns to the canary, and the canary scenarios as first written gave runs whose buckets assign them to the version of the channel at the percentage they state; so did the cases of the suite. The identifiers of the runs of the six eval scenarios of a canary and of the live runs of `eval-independent-drift-watched-canary-version` were changed afterwards to identifiers that the canary is assigned at 5 %, and every reference to them with them. Nothing else of those scenarios changed: their expectations do not depend on the identifiers of the runs, and are still the ones written from the rules. For each canary scenario, the comparison above gives the percentage of the canary, the cutoff — the percentage times 100, below which a bucket is the canary's — and the bucket of every run it names; `pgspec evals` now checks the assignment of every run of a window and of every live run of a version that only a canary points to (`PGC016`).

## Readings where the text allows two

- **A window that ends exactly at `until`** (`eval-independent-drift-window-ends-at-until`). The case format says that a runner "lets the clock of the host reach `until`", and [H-DRIFT-4](../../../../semantics/host/drift.md#windows) that a host analyses a window "when it ends". Read together, the analysis due at `until` is made, and the scenario expects the event. The other reading — the case ends as the clock reaches `until`, before an analysis due at that instant — expects none. The sentence of the case format did not say which. It now does, as the first reading: see the comparison above.
- **The `judge` of a score record** (`eval-independent-judge-score-as-text`). [H-EVAL-14](../../../../semantics/host/evaluation.md#the-verdict-and-the-score-record) gives "the name of the connection the environment binds to the judge connection". The scenarios read it as the name of the `Connection` manifest, `judge-provider`, not the local name `judge-model` that the suite gives. The local name would be the other reading; the sentence favours the first, and the case `eval-judge-answer-is-not-repaired` and the checker read it so.
- **The commands after a suppressed entry** (`decide-independent-shadow-skill-suppressed`). [H-ROLL-12](../../../../semantics/host/rollouts.md#suppressed-effects) gives `schedule-step` and `fail-step`, and says that the step's `onError` decides as for any failure. The scenario reads that, for a step without `onError`, the same decision also fails the run, as for any entry that fails at once. The case `decide-shadow-skill-with-a-write-effect-is-suppressed` reads it so.
