The package `spectra-release` has the agent `spectrum-reader`, its evaluation suite `peak-identification` and the environment `prod`. Write the policy that decides what a version must have passed before a channel of `prod` may point to it, in the new file `policies/prod-release.yaml`.

- The policy is named `prod-release` and applies to the environment `prod`. Unreleased versions are not allowed.
- The static gate is required, and a warning fails it too.
- The suite `peak-identification` must pass.
- The security gate allows findings of at most medium severity.
- Run with the inputs of `peak-identification`, the version must keep the 95th percentile of its latency within 10 seconds and fail in no more than 2% of the runs.
- No other gate is required.
