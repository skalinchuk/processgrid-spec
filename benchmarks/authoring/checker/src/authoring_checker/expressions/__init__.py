"""A promoted copy of the expression prototypes of `spikes/expressions/`.

The modules below are the spike's modules, unchanged except that their imports of
`expressions.` read `authoring_checker.expressions.`: the CEL prototype (parser, type checker,
evaluator), the `${ ... }` embedding, the diagnostics, and the adapters of JSONata and JMESPath
with their names-only checks. The copy lets the checker be installed into any environment;
`tests/test_promoted.py` fails as soon as a module differs from the spike, so a change is made in
the spike and copied here with `python -m authoring_checker.promote`.
"""
