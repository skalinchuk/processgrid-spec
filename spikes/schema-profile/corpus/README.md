# Emitter corpus

The JSON Schemas that three libraries emit for the [type shapes](../shapes.md), exactly as the libraries produce them, written in the repository's canonical JSON form. Nothing here is edited by hand, and nothing is normalised: [`normalise.py`](../normalise.py) works on these files, it does not rewrite them.

| Directory | Library | Emitted by | How |
| --- | --- | --- | --- |
| [`pydantic/`](pydantic) | Pydantic 2.14.4 (pydantic-core 2.50.5) | [`emit_pydantic.py`](../emit_pydantic.py) | `TypeAdapter(T).json_schema(mode="validation")` |
| [`zod/`](zod) | Zod 4.6.7 | [`ts/src/emit.ts`](../ts/src/emit.ts) | `z.toJSONSchema(schema, {target: "draft-2020-12", io: "input"})` |
| [`typebox/`](typebox) | TypeBox 1.4.7 (package `typebox`) | [`ts/src/emit.ts`](../ts/src/emit.ts) | the schema object itself, serialised with `JSON.stringify` |

Each directory holds `<shape>.json` for every shape the library expresses and `inexpressible.json`, an object that maps each shape it cannot express to the reason.

## Versions

Every dependency is pinned by exact version and locked: [`../pyproject.toml`](../pyproject.toml) with [`../uv.lock`](../uv.lock), and [`../ts/package.json`](../ts/package.json) with [`../ts/package-lock.json`](../ts/package-lock.json). The corpus was produced with Python 3.12 and Node.js 24, which runs the TypeScript sources directly with type stripping.

| Package | Version |
| --- | --- |
| pydantic | 2.14.4 |
| pydantic-core | 2.50.5 |
| email-validator | 2.4.0 (needed by `EmailStr`) |
| zod | 4.6.7 |
| typebox | 1.4.7 |
| typescript (type checking only) | 7.0.2 |

## Choices

- **Zod's emitter.** Zod 4 has a native emitter, `z.toJSONSchema`, maintained with the library. `zod-to-json-schema` was written for Zod 3, and its maintainers point Zod 4 users to the native emitter, so it is not used.
- **Input side.** Pydantic is asked for its validation schema and Zod for its input schema: the values a type accepts. Both libraries also have an output (serialisation) side, which differs: a field with a default is required on the output side, and Zod closes objects there with `additionalProperties: false`. TypeBox has one schema for both.
- **TypeBox package.** TypeBox 1.x is published as `typebox`; `@sinclair/typebox` is the 0.x line.

## Reproducing

```sh
uv run python emit_pydantic.py           # from spikes/schema-profile
(cd ts && node src/emit.ts zod && node src/emit.ts typebox)
```

[`../verify.sh`](../verify.sh) runs each emitter into a temporary directory and fails unless the output is byte for byte the committed corpus.
