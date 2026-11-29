// The code skills of the reception, as a JavaScript module.
//
// How an engine passes the input and the connections of a skill to the function, and how
// the function returns its output, is defined by each engine for its language. These
// functions assume an engine that calls them with the input of the skill and an object of
// the connections the skill names, by their local names, and that takes the value of the
// returned promise as the output.

const MINIMUM_GRAMS = { water: 250, soil: 100, food: 50, "air-filter": 0 };

export async function registerRequest(input, { lims }) {
  const row = await lims.insert("requests", {
    portalId: input.requestId,
    submitter: input.submitter.email,
    samples: input.samples.map((sample) => sample.sampleId),
  });
  return { requestNumber: row.number };
}

export async function checkSampleAcceptance(sample) {
  const minimum = MINIMUM_GRAMS[sample.matrix];
  if (sample.grams < minimum) {
    return {
      sampleId: sample.sampleId,
      accepted: false,
      reason: `At least ${minimum} g of ${sample.matrix} are needed.`,
    };
  }
  return { sampleId: sample.sampleId, accepted: true, reason: "" };
}

export async function lookupMethods(input, { lims }) {
  const rows = await lims.select("methods", { matrix: input.matrices, accredited: true });
  return {
    methods: rows.map((row) => ({
      code: row.code,
      title: row.title,
      turnaroundDays: row.turnaroundDays,
    })),
  };
}

export async function estimateQuote(input, { lims }) {
  const prices = await lims.select("prices", { matrix: input.samples.map((s) => s.matrix) });
  const byMatrix = new Map(prices.map((row) => [row.matrix, row.amount]));
  let amount = 0;
  for (const sample of input.samples) {
    amount += byMatrix.get(sample.matrix) ?? 0;
  }
  if (input.urgent) {
    amount += Math.ceil(amount / 2);
  }
  return { amount, currency: "EUR" };
}
