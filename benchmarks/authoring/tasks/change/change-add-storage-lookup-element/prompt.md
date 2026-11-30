The composite skill `label-sample` (`skills/label-sample.yaml`) registers a sample and returns its lab number. Its label is now to show where the sample is stored, too. The package has the skill `lookup-storage`, which returns the storage location for a matrix and, for some matrices, a note on handling. Change `label-sample`:

- Raise its version to `1.1.0`.
- Add a second element, `storage`, after `register`, which calls `lookup-storage` (any 1.x version) with the matrix of the input.
- The output type has three required members and no others: `labNumber`, `location` and `storageNote`, all strings.
- The result is the lab number from `register`, the location from `storage`, and as `storageNote` the note from `storage` when it gives one — even an empty note, which is kept as it is — or the text `none` when it gives none.
- Declare the effects the elements now have.
- Nothing else changes.
