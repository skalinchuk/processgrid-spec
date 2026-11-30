"""The reference checker of the authoring benchmark.

It checks the manifests a model wrote for a task of `benchmarks/authoring/tasks/`: their validity
(schema validity through the specification's `pgspec validate`, and the static rules listed in
`authoring_checker.static`), the task's structural assertions, and the behaviour of the task's
expressions, in one of the three expression languages the benchmark compares. It is benchmark
tooling, not an engine: it implements a part of static validation, and nothing it reports is a
claim about what an engine must do.
"""

from __future__ import annotations

__version__ = "0.1.0"

from authoring_checker.check import CheckResult, check_solution

__all__ = ["CheckResult", "__version__", "check_solution"]
