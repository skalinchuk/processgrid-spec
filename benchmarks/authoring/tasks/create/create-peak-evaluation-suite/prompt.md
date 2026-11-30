The package `spectra` has the agent `spectrum-reader`, the dataset `evals/spectra.jsonl`, a deterministic metric skill `match-peak`, a model-judged metric skill `judge-explanation` and the connection `judge-model`. Write the evaluation suite of the agent, in the new file `evals/peak-identification.yaml`.

- The suite is named `peak-identification` and evaluates the agent `spectrum-reader`, any 2.x version.
- Its dataset is the file `evals/spectra.jsonl` of the package.
- The model-judged metric is judged through the local connection name `judge-model`.
- Metric `peak-match`: deterministic, scored by `match-peak` (any 1.x version); it passes at 0.95.
- Metric `explanation-sound`: model-judged, scored by `judge-explanation` (any 1.x version), aggregated by the median; it passes at 0.8.
- The 95th percentile of the latency of a case may be at most 8 seconds, and a case may cost at most 50 cents of a euro.
- The version under test may score at most 0.01 below the version on the channel `stable`.
