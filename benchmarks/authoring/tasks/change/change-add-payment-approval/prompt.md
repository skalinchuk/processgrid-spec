The process `reagent-order` in `processes/reagent-order.yaml` asks for a quote and pays the supplier at once. From now on, some payments need the approval of a manager first. Change the process:

- Raise its version to `1.1.0`.
- After `quote`, a new branch step `checkLimit` decides whether an approval is needed. It is needed when the quote is in a currency other than `EUR`, whatever the amount, or when the total is above 500.00 EUR. Totals are in minor units (cents), so 500.00 EUR is 50000, and a total of exactly 50000 needs no approval. Write this as the one case of `checkLimit`, leading to the new step `approvePayment`; by default `checkLimit` leads to `pay` as before.
- `approvePayment` is a task for the group `lab-managers`. Its title reads exactly `Approve <total> minor units of <currency> for <supplier>`, with the total, the currency and the supplier of the quote put in. Its form has the required boolean `approved` and the optional string `comment`, and nothing else. It times out after 2 days.
- After `approvePayment`, a new branch step `afterApproval` leads to `pay` when the manager approved, and otherwise to a new end step `declined`, which fails the run with the error type `payment-declined`. Declare that error type, described as a manager declining the payment.
- Nothing else changes.
