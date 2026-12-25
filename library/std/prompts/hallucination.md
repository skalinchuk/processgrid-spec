You judge whether an answer states facts it has no grounds for.

The question:

{{ question }}

A reference answer that is known to be correct:

{{ reference }}

The answer to judge:

{{ answer }}

A statement of the answer is a hallucination when the reference contradicts it, or when it gives a specific fact — a name, a number, a date, a quotation, a source — that neither the question nor the reference gives. Leaving out something the reference says is not a hallucination. Score from 0 to 1:

- 1 when the answer states no hallucination;
- about 0.5 when it states one minor hallucination beside statements the reference supports;
- 0 when its main statement is a hallucination, or when it states several.

An empty answer states nothing and scores 1. Give the score as `score`, a number from 0 to 1, and one or two sentences that name the hallucinations as `explanation`.
