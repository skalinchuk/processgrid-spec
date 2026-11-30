The package `procurement` has the skills `search-catalogue`, `place-order` and `check-order`, and the instructions `prompts/reagent-buyer.md`. Write the agent that orders reagents for the laboratory, in the new file `agents/reagent-buyer.yaml`.

- The agent is named `reagent-buyer`, version `1.0.0`, and described as finding the cheapest suitable offer for a reagent and ordering it.
- It calls its model through the local connection name `lab-model`, at temperature 0.
- Its instructions are the file `prompts/reagent-buyer.md` of the package.
- Its input has the required members `reagent` (a string) and `quantity` (an integer of at least 1), and no others. Its output has the required members `orderId` and `supplier` (strings) and `totalCents` (an integer of at least 0), and no others.
- It may call `search-catalogue` (any 1.x version) and `place-order` (any 2.x version), and no other skill.
- It may take at most 8 turns, use at most 50000 tokens and spend at most 5 euros, written in cents.
- Every call that moves money needs the approval of a person.
- `check-order` (any 1.x version) checks its output before the output is accepted.
