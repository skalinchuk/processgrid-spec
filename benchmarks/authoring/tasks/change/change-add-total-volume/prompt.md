The process `pooling` (`processes/pooling.yaml`) collects the aliquots of a study into one pool; its step `collect` returns the pool and the list of aliquots, each with its volume in microlitres, and the list may be empty. Change the process so that its output also reports the total volume:

- Raise its version to `1.1.0`.
- Add the required member `totalVolumeMicrolitres`, an integer of at least 0, to the output type, and give it in the output of `done`: the sum of the volumes of all the aliquots `collect` returned, and 0 when there are none.
- Compute it in the output of `done`; the package has no skill that adds volumes, and no other step is to be added.
- Nothing else changes.
