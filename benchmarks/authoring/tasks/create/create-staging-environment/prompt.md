The package `result-review` has the process `result-review` and the agent `result-summariser`, which calls a model through the local connection name `lab-model`. Write the staging environment it is tried in, and the connection to the model that staging uses. Two new files:

`connections/staging-model.yaml`:

- A connection named `staging-model`, of the built-in type `model-provider`, with the provider `example`, the model `example-small-2026-02-01` and the endpoint `https://models.example.com/v1`.
- Its credentials are the secret `model-provider/staging-key` of the secret store.

`environments/staging.yaml`:

- An environment named `staging`.
- It binds the local name `lab-model` to the connection `staging-model`.
- Its secrets come from the store `lab-vault`, under the prefix `review/staging`.
- Its principals are the group `lab-reviewers` and the user `quinn.lab`.
- The channel `stable` of the process `result-review` points to version `1.2.0` and its channel `canary` to `1.3.0-rc.1`; the channel `stable` of the agent `result-summariser` points to `2.0.1`.
- It allows the effects `database.read` and `model.invoke`, and denies `money.move` and `message.send`.
- It keeps inputs in full and outputs only as digests.
