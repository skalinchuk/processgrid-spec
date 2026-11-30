The policy `prod-release` (`policies/prod-release.yaml`) lets a version of the agent `spectrum-reader` into production once it passes the suite `peak-identification`. The laboratory now wants a version that ran on a canary channel to prove itself on real spectra before it reaches `stable`. Change the policy:

- Add a drift gate on the suite `peak-identification`, scored by its metric that needs no expected output, which is the model-judged one: over the runs of the last 7 days, at least 100 of them, the version may score at most 0.03 below its score in evaluation.
- Add a performance gate measured with the inputs of `peak-identification`: the 95th percentile of the latency within 10 seconds, and at most 1% of runs failing.
- Nothing else changes.
