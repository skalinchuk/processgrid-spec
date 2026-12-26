# Independent expectations for evaluation, rollouts and drift

The files of this directory are scenarios of evaluation, of canaries and shadow runs, and of drift, each in the format of a conformance case, whose expected results were written from the rules alone: [Evaluation](../../../../semantics/host/evaluation.md), [Canaries and shadow runs](../../../../semantics/host/rollouts.md), [Drift](../../../../semantics/host/drift.md), [RFC 0011](../../../../rfcs/0011-evaluation.md), [RFC 0012](../../../../rfcs/0012-canary-and-shadow.md), [RFC 0013](../../../../rfcs/0013-drift-breach.md), the chapters on [suites](../../../../docs/manifests/eval-suite.md), [policies](../../../../docs/manifests/policy.md) and [environments](../../../../docs/manifests/environment.md), the [metrics of the standard library](../../../../library/std/metrics.md), the schemas they refer to, and the [case format](../../../README.md). They were written and committed before the eval cases of the suite, its canary and shadow cases, and the computation of the checker were read, and then compared with them, so that a case that agrees with the checker only because both repeat one mistake is found.

They are not part of the suite. Like the other [self-tests](../../../README.md#self-tests), an engine does not run them and a runner does not count them in a result file. Unlike the other self-tests, their content is not synthetic: their manifests are valid manifests, and their expectations are what the rules give.

Most scenarios are eval cases. Assignment to a canary is shown by an http case, and the suppression of an effect in a shadow run by a decide case, because those are the types that show them. Every `id` has `independent` after the type.

## Scenarios

### Evaluation

| Scenario | What it shows |
| --- | --- |
| `eval-independent-mean-one-third` | The mean of 1, 0 and 0 is `1/3` and passes 0.3 |
| `eval-independent-threshold-reached-exactly` | A mean exactly at its threshold passes |
| `eval-independent-threshold-missed-by-a-fraction` | A mean of 0.74995 fails 0.75, and with it the suite |
| `eval-independent-mean-without-binary-error` | The mean of 0.1, 0.2 and 0.3 is exactly 0.2 and reaches 0.2 |
| `eval-independent-median-of-an-even-number` | The median of four scores is the mean of the two middle ones |
| `eval-independent-median-of-an-odd-number` | The median of three scores is the middle one |
| `eval-independent-min-at-its-threshold` | A `min` aggregate at its threshold passes |
| `eval-independent-failed-call-scores-zero` | A failed metric call scores 0 and keeps its error |
| `eval-independent-judge-score-as-text` | A judge's `"0.9"` scores 0 with `output-invalid` |
| `eval-independent-judge-score-out-of-range` | A judge's 1.2 is not clamped and scores 0 |
| `eval-independent-judge-answers-without-a-score` | Text and an object without `score` score 0; the mean is `7/30` |
| `eval-independent-output-with-further-members` | A valid output is kept whole |
| `eval-independent-latency-nearest-rank-holds` | p50 and p90 by the nearest rank, at their budget |
| `eval-independent-latency-one-millisecond-over` | A p50 1 ms over its budget fails the suite |
| `eval-independent-latency-rank-rounded-up` | Of ten latencies p95 is the tenth |
| `eval-independent-cost-mean-above-budget` | A mean of 7/3 cents exceeds 2 cents |
| `eval-independent-cost-at-budget` | A total exactly at the budget holds |
| `eval-independent-cost-in-another-currency` | A cost in another currency fails the budget; `costs` by currency |
| `eval-independent-regression-exactly-max` | A fall of exactly `maxRegression` does not regress |
| `eval-independent-regression-beyond-max` | A fall beyond it regresses and fails the suite |
| `eval-independent-regression-default-zero` | Without `maxRegression` any fall regresses; a rise never does |
| `eval-independent-baseline-is-the-candidate` | No baseline when the channel points to the candidate |
| `eval-independent-one-metric-fails` | One failing metric fails the suite |
| `eval-independent-std-exact-match-failed-run` | `exact-match`: 7.20 equals 7.2; a failed run scores 0 |
| `eval-independent-std-fuzzy-match-canonical-text` | `fuzzy-match` on canonical JSON: 15/16 |
| `eval-independent-std-latency-limit-cut` | `latency`: 0.25 and 0.999 |
| `eval-independent-std-tool-correctness-sets` | `tool-correctness`: the Jaccard index 1/3 cut to 0.333333 |
| `eval-independent-std-cost-limit-currencies` | `cost`: another currency scores 0 |
| `eval-independent-std-path-match-similarity` | `path-match`: 2/3 cut to 0.666666 |

### Canaries and shadow runs

| Scenario | What it shows |
| --- | --- |
| `http-independent-canary-basis-points` | At 12.34 %, bucket 1233 starts the canary and bucket 1234 the version |
| `http-independent-canary-zero-percent` | At 0 %, bucket 0 starts the version |
| `http-independent-canary-hundred-percent` | At 100 %, bucket 9999 starts the canary |
| `eval-independent-canary-promote-at-min-runs` | Exactly `minRuns` runs decide, and promote |
| `eval-independent-canary-wait-below-min-runs` | Fewer than `minRuns` runs wait |
| `eval-independent-canary-error-rate-exactly-max` | Exactly `maxErrorRate` failed runs promote |
| `eval-independent-canary-abort-for-error-rate` | More failed runs abort, though the suite passes |
| `eval-independent-canary-abort-for-a-failing-metric` | A failing suite aborts |
| `eval-independent-canary-abort-for-a-regression` | A regression against the version of the channel aborts |
| `decide-independent-shadow-skill-suppressed` | A shadow run does not deliver a skill that writes |

### Drift

| Scenario | What it shows |
| --- | --- |
| `eval-independent-drift-window-holds` | A small fall records nothing |
| `eval-independent-drift-exactly-max-drift` | A fall of exactly `maxDrift` does not breach |
| `eval-independent-drift-just-beyond-max-drift` | A fall of 0.0501 breaches and records the event |
| `eval-independent-drift-breach-that-lasts` | Two breached windows record one event |
| `eval-independent-drift-gap-within-a-breach` | An insufficient window between two breaches records no second event |
| `eval-independent-drift-breach-held-breach` | A window that held between two breaches gives two events |
| `eval-independent-drift-run-at-the-end-of-a-window` | A run at the end of a window counts in the next |
| `eval-independent-drift-window-not-ended` | A window not ended at `until` is not analysed |
| `eval-independent-drift-without-a-passing-evaluation` | No release baseline, no breach |
| `eval-independent-drift-two-metrics-own-aggregates` | `mean` and `min` drift metrics; a rise has drift 0 |
| `eval-independent-drift-window-ends-at-until` | A window that ends exactly at `until` is analysed |
| `eval-independent-drift-watched-canary-version` | A canary version is watched |
| `eval-independent-drift-min-runs-default` | Without `minRuns` one run decides |

## Readings where the text allows two

- **A window that ends exactly at `until`** (`eval-independent-drift-window-ends-at-until`). The case format says that a runner "lets the clock of the host reach `until`", and [H-DRIFT-4](../../../../semantics/host/drift.md#windows) that a host analyses a window "when it ends". Read together, the analysis due at `until` is made, and the scenario expects the event. The other reading — the case ends as the clock reaches `until`, before an analysis due at that instant — expects none. The sentence of the case format does not say which.
- **The `judge` of a score record** (`eval-independent-judge-score-as-text`). [H-EVAL-14](../../../../semantics/host/evaluation.md#the-verdict-and-the-score-record) gives "the name of the connection the environment binds to the judge connection". The scenarios read it as the name of the `Connection` manifest, `judge-provider`, not the local name `judge-model` that the suite gives. The local name would be the other reading; the sentence favours the first.
- **The commands after a suppressed entry** (`decide-independent-shadow-skill-suppressed`). [H-ROLL-12](../../../../semantics/host/rollouts.md#suppressed-effects) gives `schedule-step` and `fail-step`, and says that the step's `onError` decides as for any failure. The scenario reads that, for a step without `onError`, the same decision also fails the run, as for any entry that fails at once.
