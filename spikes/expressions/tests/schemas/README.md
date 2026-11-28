# Normalised schemas

Schemas emitted by Pydantic, Zod and TypeBox for one discriminated union, after the normaliser of the [schema-profile spike](../../../schema-profile/README.md) has rewritten them into the type profile. The CEL mapping is tested against them in [`test_schema_mapping.py`](../test_schema_mapping.py), so that what the type profile produces is what the expression profile can read.

Each file was produced, from the directory `spikes/schema-profile`, by:

```sh
uv run --locked python normalise.py corpus/<emitter>/discriminated-union.json \
  > ../expressions/tests/schemas/discriminated-union-<emitter>.json
```

with `<emitter>` one of `pydantic`, `zod` and `typebox`. Regenerate them with the same command when the corpus or the normaliser changes.
