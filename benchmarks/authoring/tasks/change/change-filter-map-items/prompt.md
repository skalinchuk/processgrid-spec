The map step `analyseAll` of the process `assay-batch` (`processes/assay-batch.yaml`) runs the assay on every sample of a batch. Air filters cannot be analysed by this assay, and a sample lighter than the minimum mass that the batch gives in its input wastes a run. Change the process:

- Raise its version to `1.1.0`.
- `analyseAll` runs only for the samples whose matrix is not `air` and whose mass in grams is at least the minimum of the batch (a mass equal to the minimum is enough), in the order of the input. When no sample qualifies, it runs for none.
- Nothing else changes.
