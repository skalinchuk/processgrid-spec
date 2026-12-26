# The standard library

Metrics and judges for [evaluation suites](../docs/manifests/eval-suite.md), as one package, `std`, that a package of suites can depend on. The library is **informative**: it is not part of the normative specification, no rule of the specification refers to it, and an engine conforms whether it offers the library or not. It is shipped in the release artefact of the specification ([What the artefact holds](../docs/consuming-the-spec.md#what-the-artefact-holds)) so that authors of suites and engines share one set of definitions.

**Version.** The package has its own version, in [`std/processgrid.yaml`](std/processgrid.yaml), independent of the version of the specification: this is `std` **0.1.0**. It follows [Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html) as every package does: while it is 0.x, a change to the definition of a metric, to the prompt of a judge or to the types of a skill increases the minor version, and every skill keeps the version of the package it was released with.

## Contents

| Path | Contents |
| --- | --- |
| [`std/processgrid.yaml`](std/processgrid.yaml) | The descriptor: the exported skills and the adapter `std/metric`. |
| [`std/metrics.md`](std/metrics.md) | The exact definitions of the deterministic metrics. |
| [`std/skills/`](std/skills/) | The eight deterministic metrics. |
| [`std/judges/`](std/judges/), [`std/prompts/`](std/prompts/) | The five judges, `prompt` skills, and their prompts. |
| [`std/types/judges.schema.json`](std/types/judges.schema.json) | The input types of the judges and their output, the verdict. |
| [`std/calibration/`](std/calibration/), [`std/evals/`](std/evals/) | For each judge, a hand-labelled calibration dataset, the process that runs the judge on a record and the suite that runs that process over the dataset. |

The checker of this repository checks the package as it checks the worked packages ([Packages](../tools/README.md#packages)): every manifest against the schema of its kind, every reference, file and `$ref`, and every record of every dataset. The tests of the checker also check that the library has its eight metrics and five judges, and that each judge has a calibration dataset of at least 20 records whose labels span three bands.

## Using the library

A package depends on `std` with a range such as `^0.1`, and its suites name the skills of `std` in the `uses` of their metrics:

```yaml
metrics:
  answer-correct:
    class: deterministic
    uses: exact-match@^0.1
    threshold: 0.9
  answer-relevant:
    class: model-judged
    uses: answer-relevancy@^0.1
    aggregate: median
    threshold: 0.75
```

A suite with a judge has a [`judge`](../docs/manifests/eval-suite.md#judge) connection, through which every judge calls its model. When a judge is called otherwise than as a metric, as by the calibration processes, it calls its model through its own local connection `judge`, which the environment binds to a connection of the type `model-provider`.

## Deterministic metrics

Each metric is a `Skill` with the input type `{}`, the output `{score}` and no effect. The package holds no code: its implementation is `remote`, through the adapter `std/metric` that the descriptor declares, which an engine that offers the library computes in itself by the definition in [`metrics.md`](std/metrics.md); the endpoint is the address of that definition. A metric always completes, and gives 0 where its definition lacks what it needs.

| Metric | What it scores | Parameter in the record's `metadata` |
| --- | --- | --- |
| `exact-match` | The output equals the expected output as JSON data. | — |
| `fuzzy-match` | The similarity of the output and the expected output as texts, over Unicode code points. | — |
| `schema-validity` | The output is valid against a JSON Schema. | `outputSchema` |
| `tool-correctness` | The skills an agent called, against the expected names, and against the expected inputs where the record gives them. | `expectedTools` |
| `path-match` | The similarity of the path of a process and the expected path. | `expectedPath` |
| `latency` | The latency of the run against a limit. | `latencyLimit` |
| `tokens` | The tokens of the run against a limit. | `tokenLimit` |
| `cost` | The cost of the run against a limit in one currency. | `costLimit` |

The scores are exact values cut to six decimal places toward zero. The [eval cases](../conformance/README.md#eval) of the conformance suite use these metrics, and the checker of this repository recomputes every answer of a metric of `std` that a case records from its definition, so that no case can record a score the definition does not give.

## Judges

Each judge is a `prompt` skill with the effect `model.invoke`, the local connection `judge` and the temperature 0, and returns a **verdict**: `score`, a number from 0 to 1 where 1 is the best, and `explanation`, a sentence or two that is recorded and not interpreted. Its answer is read as it is, without repair ([H-EVAL-5](../semantics/host/evaluation.md#metrics)).

A judge reads its values through expressions, and an expression can read only typed values. The types of the target take their places in the input of a metric, while the `metadata` of a record is a map of any values that no expression can read. A judge therefore reads members of the input, the expected output and the output of the target, each a string, and can be used for a target whose types have them; the types of the target may have other members as well.

| Judge | Reads | Scores |
| --- | --- | --- |
| `answer-relevancy` | `input.question`, `output.answer` | How directly and completely the answer responds to the question, whether or not it is correct. |
| `faithfulness` | `input.question`, `input.context`, `output.answer` | The share of the claims of the answer that the context given to the target supports. |
| `rubric` | `input.question`, `input.rubric`, `output.answer` | The share of the criteria of the rubric that the answer meets, weighted when the rubric gives weights. |
| `hallucination` | `input.question`, `expected.answer`, `output.answer` | 1 when the answer states nothing that the reference answer contradicts and no specific fact that neither the question nor the reference gives. |
| `tone` | `input.tone`, optional, `output.answer` | How well the answer keeps the tone asked for, or a courteous, professional and plain tone. |

When the run failed, the output is absent and the judge sees an empty answer: every judge but `hallucination` scores it 0, and `hallucination` scores 1, since an empty answer states nothing. A suite that wants failed runs to count against it adds a deterministic metric such as `exact-match`.

The rubric travels in the input of the target because no other typed place exists for it. A target that must not see its rubric is wrapped in a process whose input has the rubric and which does not pass it on.

## Calibration

A judge is only as good as its agreement with people. Each judge has a calibration dataset in [`std/calibration/`](std/calibration/), a file in JSON Lines of at least 20 records that a person labelled by hand, and a suite in [`std/evals/`](std/evals/) that runs the judge over it.

**The records.** The `input` of a record is the input the judge receives as a metric, `{case, observation}`, written out: the case the judge reads and the answer of the target. Its `metadata.label` is the score a person gave it, from 0 to 1, and its `expected` is the band of that label:

| Band | Labels |
| --- | --- |
| `low` | below 0.4 |
| `medium` | from 0.4 to below 0.7 |
| `high` | 0.7 and above |

Every dataset has labels in all three bands, among them the edges a judge gets wrong most often: an empty answer, a run that failed, an answer that is correct but off the question, a partial answer, a hedge.

| Judge | Records | `low` | `medium` | `high` |
| --- | --- | --- | --- | --- |
| `answer-relevancy` | 20 | 8 | 4 | 8 |
| `faithfulness` | 20 | 8 | 4 | 8 |
| `rubric` | 20 | 9 | 5 | 6 |
| `hallucination` | 20 | 7 | 5 | 8 |
| `tone` | 20 | 8 | 5 | 7 |

**The suite.** The target of a calibration suite is the process `calibrate-<judge>`, which calls the judge with the input of the record and returns the band of its score by the table above. The suite scores it with `exact-match` against the band of the label, the metric `band-agreement`, with the threshold 0.8: the judge passes its calibration when it puts at least four records in five into the band of their label.

**The procedure.** No model is called in this repository; a calibration is run by whoever adopts a judge, with the judge model they mean to use:

1. Bind the local connection `judge` in an environment to the connection of the judge model, at the temperature the judge gives, and run the suite `<judge>-calibration` for the version of `calibrate-<judge>` in that environment. The score record gives `band-agreement`, the share of the records whose band agrees with the label's.
2. From the run of each record, take the score of the judge, the output of the step `judge`, and set it beside the label of the record. Compute the mean absolute difference between score and label, and the difference for each band.
3. Read the records whose band disagrees: a judge that is lenient on one kind of answer, such as hedges or answers that are off the question, shows as a run of disagreements in one band.
4. Accept the judge with that model when `band-agreement` reaches its threshold and the mean absolute difference is at most 0.2. Record the model, the version of `std` and both numbers with the suite that will use the judge.
5. Calibrate again when the judge model, its connection or the version of `std` changes: a new snapshot of a model is a new judge.

A dataset is extended by adding records with new identifiers and labels; a label that turns out to be wrong is corrected in a new version of the package, never quietly.
