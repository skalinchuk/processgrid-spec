The package `aliquoting` has the code skill `prepare-aliquot`, which pipettes one aliquot of a sample and says whether it succeeded. Write the process that prepares a whole batch, in the new file `processes/aliquot-batch.yaml`.

- The process is named `aliquot-batch`, version `1.0.0`.
- Its input has the required members `batchId`, a string, and `samples`, a list of samples, and no others. A sample has the required members `sampleId` (a string), `volumeMicrolitres` (an integer of at least 1) and `discarded` (a boolean), and no others.
- Its output has the required members `batchId` (a string), `preparedCount` (an integer of at least 0) and `failedSampleIds` (a list of strings), and no others.
- The run starts with the map step `prepareAll`. It runs once for each sample of the input that has not been discarded, in the order of the input, at most 3 at a time; inside its body the current sample is called `sample`.
- The body starts with the step `prepare`, which calls `prepare-aliquot` (any 1.x version) with the sample identifier and the volume of the current sample, and goes on to the end step `prepared`, which ends the iteration with the output of `prepare`.
- After `prepareAll` the end step `done` ends the run with the batch identifier of the input; `preparedCount`, the number of results of `prepareAll` whose `ok` is true; and `failedSampleIds`, the sample identifiers of the results whose `ok` is false, in order. With no failures it is the empty list.
