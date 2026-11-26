# Assignability pairs

Each file is a list of pairs of profile schemas with the verdict that [`assignable.py`](../assignable.py) is expected to give:

```yaml
- name: integer-into-number
  source: {type: integer}
  target: {type: number}
  expected: true
```

`expected` is the verdict of the algorithm. A pair marked `conservative: true` is one where the inclusion holds but the algorithm answers false by design; `note` says why, and [`../assignability.md`](../assignability.md) lists every such case. The property test samples instances of the source of every pair: for `expected: true` and for conservative pairs it must find no instance that the target rejects, and for the other false pairs it reports how often it finds one.

Schemas are written in flow style so that a pair reads on a few lines. Each schema is the root of its own document; `$ref` refers to the `$defs` of the same schema.
