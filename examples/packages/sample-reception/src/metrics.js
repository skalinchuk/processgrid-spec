// The deterministic metric of the classification suite. It computes its score from the case
// and the observation alone; see src/reception.js for how the functions are called.

export async function matchCategory({ case: record, observation }) {
  if (record.expected === undefined || observation.output === undefined) {
    return { score: 0, explanation: "No expected category, or the run failed." };
  }
  const same = observation.output.category === record.expected.category;
  return {
    score: same ? 1 : 0,
    explanation: same ? "The category matches." : `Expected ${record.expected.category}.`,
  };
}
