The process `shipment-receipt` (`processes/shipment-receipt.yaml`) checks in the parcels of a shipment of samples. Its parallel step `receive` ends when either branch ends: the branch `checkIn` records, in the state, the sample identifiers received so far and whether the shipment was cancelled; the branch `watch` waits in its step `awaitComplete`. At present that wait ends only when the shipment is cancelled. Change the process:

- Raise its version to `1.1.0`.
- The wait of `awaitComplete` ends when the shipment was cancelled, or when every sample identifier that the input expects is among the identifiers received so far. Identifiers received that were not expected do not matter, and a shipment that expects no sample is complete at once.
- Nothing else changes.
