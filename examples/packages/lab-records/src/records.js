// The code skill of the records database, as a JavaScript module.
//
// How an engine passes the input, the connections and the idempotency key of a skill to the
// function, and how the function returns its output, is defined by each engine for its
// language. This function assumes an engine that calls it with the input of the skill, an
// object of the connections the skill names, by their local names, and an object with the
// idempotency key and the attempt number of the delivery, and that takes the value of the
// returned promise as the output.
//
// It assumes a connection `lims` with two operations: `insertIfAbsent(table, key, row)`
// inserts the row with the members of `key` unless a row with the same values of those
// members exists, as one atomic operation that a unique constraint on them backs, and does
// nothing otherwise; `select(table, where)` returns the rows that match `where`.

// Every delivery of one invocation has the same idempotency key, and an engine delivers an
// invocation again when it does not know whether an earlier delivery acted. Registering
// under the key makes the record exist once however often the invocation is delivered, and
// reading it back returns the number of that one record to every delivery, the first
// included: a reply that was lost is given again.
export async function registerRequest(input, { lims }, { idempotencyKey }) {
  await lims.insertIfAbsent(
    "requests",
    { idempotencyKey },
    {
      portalId: input.portalId,
      submitter: input.submitter,
      samples: input.sampleIds,
    },
  );
  const [row] = await lims.select("requests", { idempotencyKey });
  return { requestNumber: row.number };
}
