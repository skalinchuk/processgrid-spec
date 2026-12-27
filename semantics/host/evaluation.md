# Evaluation

How a host runs an [`EvalSuite`](../../docs/manifests/eval-suite.md) for a version of its target: what it observes of each record of the dataset, how each metric scores a record and how a judge's answer is read, how the scores are aggregated and compared with the thresholds, the budgets and a baseline, what the suite's verdict is, and what the host keeps of the run as its **score record**. The manifest of a suite, its dataset, the contract of a metric and the judge connection are defined in [EvalSuite](../../docs/manifests/eval-suite.md); the gates that run suites in [Policy](../../docs/manifests/policy.md); how gate results are stored and which one counts in [Gate results](lifecycle.md#gate-results). This chapter says what a host does when it runs a suite.

This chapter is normative. The key words MUST, MUST NOT, REQUIRED, SHALL, SHALL NOT, SHOULD, SHOULD NOT, RECOMMENDED, NOT RECOMMENDED, MAY and OPTIONAL are to be interpreted as described in BCP 14 ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) when, and only when, they appear in all capitals. The rules were proposed in [RFC 0011](../../rfcs/0011-evaluation.md). Every rule binds a host. The [`eval` cases](../../conformance/README.md#eval) of the conformance suite cite them, every rule by at least one case that shows it.

## Contents

- [Running a suite](#running-a-suite)
- [Metrics](#metrics)
- [Scores](#scores)
- [Budgets](#budgets)
- [Baseline](#baseline)
- [The verdict and the score record](#the-verdict-and-the-score-record)

## Running a suite

A **run of a suite** evaluates one version of its target, the **candidate**, in one environment: for a gate, the version the gate runs for, and otherwise the version the reference of the suite's `target` resolves to ([Target](../../docs/manifests/eval-suite.md#target)).

**H-EVAL-1. One run for each record.** A host MUST run the candidate once for each record of the dataset, with the record's `input` as the input of the run, in the environment the suite runs in. When the run of a record cannot be started, is cancelled, or has not ended when the run of the suite ends, the run of the suite **fails**: it has no score record and does not pass, the host MUST NOT call a metric for that record, and it need not call the metrics of the other records. Only the runs that completed or failed have an observation, and a suite is never judged on a part of its dataset. A run of a suite that fails neither so nor for its baseline (H-EVAL-11) **completes**.

**H-EVAL-2. The observation.** A host MUST build the [observation](../../docs/manifests/eval-suite.md#the-metric-contract) of a record from the history of its run: `output` from `run.completed` and `error` from `run.failed`; `path`, for a process, the step identifiers of the `step.completed` and `step.failed` events of the run in the order of the history — the step of the last frame of the event's [activation](../events.md#identifiers) — and for an agent the empty list; `toolCalls`, one for each tool call the run dispatched, in the order of the history of its result: each `agent.tool-call-completed` and `agent.tool-call-failed` event that follows an `agent.tool-call-requested` event of the same activation, turn and index, with the name and version of the skill pinned in that request and its `arguments`, as `input`, and the `output` or the `error` of the event — an `agent.tool-call-failed` event with no such request is a tool call the interpreter rejected ([`reject-tool-call`](../commands.md#reject-tool-call)), which was never made, and gives no tool call, as a tool call whose approval was denied gives none; `latency`, the `time` of the final event of the run less the `time` of `run.started`, in whole milliseconds, rounded down; `tokens`, the `inputTokens` and the `outputTokens` of the `usage` of every `agent.model-call-completed` event of the run, each added up, as `input` and `output`; and `cost`, the cost of the run as the engine accounts for it, which the history does not hold.

## Metrics

**H-EVAL-3. The input of a metric.** For each record whose run completed or failed and each metric of the suite, after the run of the record has ended, a host MUST call the skill the metric's `uses` resolves to exactly once, with the input `{"case": r, "observation": o}`, where *r* is the record as the dataset holds it and *o* its observation, and with no other member. A failed call is not retried: its failure is the answer.

**H-EVAL-4. The answer of a metric.** When the call of a metric's skill for a record completes with an output that is valid against the output type of the skill and whose `score` is a number from 0 to 1, the score of the record for the metric is that `score`, and the host MUST keep the whole output with it, further members included, which it does not interpret. Otherwise the score is 0, and the host MUST keep the failure in place of the output: the typed error of the call when the call failed, and an error of the type `output-invalid` without `message` or `payload` when the output is not valid or its `score` is outside 0 to 1. A failed metric is a score of the record and not a failure of the run of the suite, which goes on with the next call.

**H-EVAL-5. The answer of a judge.** The output of the skill of a model-judged metric is the value the judge's model answered with, called through the suite's [judge connection](../../docs/manifests/eval-suite.md#judge). A host MUST read it by H-EVAL-4 as it is, and MUST NOT repair it: it MUST NOT convert a value of another type, such as the text `"0.9"`, into a number, MUST NOT bring a score outside 0 to 1 into that range, MUST NOT read a score out of text, and MUST NOT ask the model again. An answer that is not valid is a score of 0, whatever the answer was meant to say.

## Scores

**H-EVAL-6. Scores are exact.** The score of a record is the exact value of its `score`, as every number of a manifest and of the data is exact ([Numbers](../../docs/manifests/common.md#reading-a-manifest)). A host MUST compute the aggregates and MUST make every comparison of this chapter with exact rational numbers — never with binary floating-point numbers, and never after rounding — and the thresholds and `maxRegression` of the suite are exact as written. A host MUST write every score of a score record as an [exact score](../../schemas/common/exact-score.schema.json): `0` or `1`; `0.` and the digits of the decimal expansion without a trailing zero, when the value has a finite one; otherwise `n/d`, the fraction in lowest terms. The text is as long as the value needs, and a host MUST NOT shorten or round it: the score `1e-260` is written `0.` and 259 zeros before the digit `1`, and the mean of it, 0 and 0 as the fraction whose denominator is 3 followed by 260 zeros. The mean of the scores 1, 0 and 0 is written `1/3`, and the mean of 1 and 0 is written `0.5`.

**H-EVAL-7. Aggregation.** The score of a metric is the aggregate of the scores of all the records of the dataset for that metric, the scores of 0 of failed metrics included: for `mean` their arithmetic mean; for `median` the middle score of the scores in ascending order, or the arithmetic mean of the two middle scores when their number is even; for `min` the lowest score.

**H-EVAL-8. Thresholds.** A metric **passes** when its score is greater than or equal to its `threshold`: a score exactly at the threshold passes.

## Budgets

The latencies are those of the observations of the records, in milliseconds; a duration of a budget is its length in milliseconds, a day being 86 400 000, an hour 3 600 000, a minute 60 000 and a second 1 000.

**H-EVAL-9. The latency budget.** The percentile *p* of the latencies of the *N* records is the latency at position ⌈*p* × *N* / 100⌉ of the latencies in ascending order, counting from 1: the **nearest rank**, which is the smallest latency that at least *p* per cent of the latencies do not exceed. A host MUST measure `p50`, `p90`, `p95` and `p99` so, and the latency budget **holds** when the measured latency at every percentile it gives is less than or equal to the duration it gives there.

Of the 20 latencies 100, 200, …, 2000 milliseconds, `p95` is at position ⌈95 × 20 / 100⌉ = 19 and is 1900 ms; `p50` is at position 10, 1000 ms; `p99` is at position ⌈19.8⌉ = 20, 2000 ms. A budget `p95: 1900ms` holds for them, and `p95: 1s899ms` does not. Of the three latencies 1840, 2210 and 8000 milliseconds, `p50` is at position ⌈1.5⌉ = 2, 2210 ms, and `p90`, `p95` and `p99` are all at position 3, 8000 ms.

**H-EVAL-10. The cost budget.** The cost budget **holds** when the cost of every record is in the currency of `costPerCase` and the sum of their amounts is less than or equal to the amount of `costPerCase` times the number of records, so that the mean cost of a record is compared without dividing and nothing is rounded. A cost in another currency is not converted, and the budget then does not hold.

## Baseline

**H-EVAL-11. The baseline.** The **baseline version** of a suite with a `baseline` is the version the channel `baseline.channel` of the target points to in the environment when the run of the suite begins. When it is the candidate itself, the run has no baseline and nothing is compared. Otherwise the baseline score of each metric MUST be its score in the latest score record of the baseline version obtained in the same environment with a suite of the same digest; when the host holds none, it MUST first run the suite for the baseline version, as for a candidate without a baseline, and keep that score record. When that run fails (H-EVAL-1), the run of the suite for the candidate fails as well, with no score record, and the host MUST NOT run the candidate for it: a suite with a baseline is never judged without one.

**H-EVAL-12. Regression.** A metric **regresses** when its baseline score less its score is greater than `maxRegression`, 0 when the suite does not give it: a metric that falls by exactly `maxRegression` does not regress, and a metric that improves never does.

## The verdict and the score record

**H-EVAL-13. The verdict of a suite.** A run of a suite **passes** when every metric passes (H-EVAL-8), every budget the suite gives holds (H-EVAL-9, H-EVAL-10), and no metric regresses (H-EVAL-12). It is the one verdict of the run: a host MUST NOT pass a suite whose metric fails because another metric scores high, nor fail one for a measure that the suite does not limit.

**H-EVAL-14. The score record.** For every run of a suite that completes (H-EVAL-1), a host MUST keep a score record, of the schema [`evals/score-record.schema.json`](../../schemas/evals/score-record.schema.json), stored against the digest of the candidate, and MUST NOT change it afterwards. It holds:

| Member | Content |
| --- | --- |
| `suite` | The name and the digest of the suite. |
| `target` | The kind and the name of the target, and the version and the digest of the candidate. |
| `environment` | The environment the suite ran in. |
| `judge` | The name of the connection the environment binds to the judge connection, when the suite has a `judge`. |
| `at` | When the run of the suite ended. |
| `baseline` | The version and the digest of the baseline version, when the run has a baseline (H-EVAL-11). |
| `cases` | For each record, in the order of the dataset: its `id`; `outcome`, `completed` or `failed` as its run ended; the `latency` and the `cost` of its observation; and for each metric exactly one of two answers of H-EVAL-4: `outcome` `answered`, with its `score` and the whole `output`, when the call completed with a valid output; or `outcome` `failed`, with the `score` `0` and the `error`, when the metric failed. |
| `metrics` | For each metric: its `score` (H-EVAL-7) and whether it `passed` (H-EVAL-8); with a baseline, also the `baseline` score and whether it `regressed` (H-EVAL-12). |
| `latency` | The latencies at `p50`, `p90`, `p95` and `p99` (H-EVAL-9), each written as a whole number of milliseconds and `ms`, such as `2210ms`. |
| `costs` | For each currency in which the cost of a record was accounted, the sum of the costs in it, in ascending order of the code of the currency. |
| `runs`, `failedRuns` | The number of records, and the number of them whose run failed. |
| `budgets` | Whether the `latency` budget and the `costPerCase` budget held, for each that the suite gives. |
| `passed` | The verdict of the run (H-EVAL-13). |

Every score in it is an exact score (H-EVAL-6). A run of a suite that fails has no score record, and nothing of it is kept as one. The score record is the observation that the gates read and that a later run reads as its baseline: it records what was measured and the verdict at the suite's own thresholds, and a policy decides at its own thresholds whether a gate passes ([H-GATE-2](lifecycle.md#gate-results)).

**H-EVAL-15. Gate results from score records.** When the evaluation gate or the performance gate runs for a version in an environment, it MUST run every suite of the policy's `suites` for that gate whose target names the version and whose range admits it, and MUST store its result ([H-GATE-1](lifecycle.md#gate-results)) so:

- the result of the evaluation gate holds in `suites`, for each suite it ran, the `passed` of that run's score record, or `false` when the run failed (H-EVAL-1, H-EVAL-11);
- the result of the performance gate holds in `suites` the names of the suites it ran and, when it ran at least one and every run completed, the latencies at the four percentiles of H-EVAL-9 taken over the latencies of the cases of all their score records together, and the numbers of those cases and of those whose run failed, as `runs` and `failedRuns`; when a run failed, or it ran none, it holds no latency and no number.

A result of the performance gate **passes** a policy exactly when it holds latencies and both of these hold: every percentile the `latency` of the policy's gate gives is at least the latency the result holds there, a latency equal to its limit holding, as for a latency budget (H-EVAL-9); and, when the gate gives `maxErrorRate`, `failedRuns` is less than or equal to `maxErrorRate` times `runs`, compared exactly. A threshold the gate does not give limits nothing, and a gate gives at least one ([PGV116](../../docs/validation.md#pgv116)). A result of the evaluation gate passes a policy as the [table of gates](../../docs/manifests/policy.md#the-gates) says. The result of a gate whose suite failed is stored like any other and, as the latest, is the one that counts ([H-GATE-2](lifecycle.md#gate-results)): it withdraws an earlier result that passed.
