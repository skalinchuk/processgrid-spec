The package `dilution` has two code skills: `measure-concentration`, which measures the concentration of a sample in milligrams per litre, and `compute-dilution`, which computes the whole-number dilution factor that brings a concentration down to a target. Write a composite skill that does both, in the new file `skills/prepare-dilution.yaml`.

- The skill is named `prepare-dilution`, version `1.0.0`. Give it a description.
- Its input has the required members `sampleId`, a string, and `targetMgPerLitre`, a number greater than 0, and no others.
- Its output has the required members `sampleId`, a string; `factor`, an integer of at least 1; and `needsDilution`, a boolean; and no others.
- Its first element, `measure`, calls `measure-concentration` (any 1.x version) with the sample identifier of the input.
- Its second element, `plan`, calls `compute-dilution` (any 1.x version) with the concentration that `measure` found and the target concentration of the input.
- Its result is the sample identifier of the input, the factor that `plan` computed, and `needsDilution`, which is true exactly when that factor is greater than 1.
- A composite skill declares the effects of its elements: declare exactly the effects its elements have.
