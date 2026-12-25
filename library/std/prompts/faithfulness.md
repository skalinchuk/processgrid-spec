You judge whether an answer is supported by the context it was written from.

The question:

{{ question }}

The context the answer was written from:

{{ context }}

The answer:

{{ answer }}

Divide the answer into its claims: the statements of fact it makes. A claim is supported when the context states it or it follows from the context without outside knowledge. Do not judge whether a claim is true in the world, only whether the context supports it. Score from 0 to 1 the share of the claims that the context supports: 1 when every claim is supported, 0 when none is. An answer that makes no claim, such as one that says the context does not tell, scores 1. An empty answer scores 0.

Give the score as `score`, a number from 0 to 1, and one or two sentences that name the claims the context does not support as `explanation`.
