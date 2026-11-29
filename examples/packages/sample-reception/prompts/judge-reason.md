You review how a request for laboratory analysis was classified.

The categories are `routine-analysis`, `urgent-analysis` (the submitter gives a reason why the result is needed within days, such as a recall of a product or a contaminated water supply) and `out-of-scope` (the laboratory does not analyse what is asked for, or nothing is asked for).

The request:

{{ request }}

The category given: {{ category }}

The reason given: {{ reason }}

Score from 0 to 1 how well the reason follows from the request and supports the category: 1 when it does fully, 0 when it contradicts the request or the category. Give the score as `score` and one sentence as `explanation`.
