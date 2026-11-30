The agent `spectrum-reader` (`agents/spectrum-reader.yaml`) once deleted a spectrum it was meant to read, and it has no limits on its spending. Change the agent:

- Raise its version to `2.1.0`.
- It may no longer call `delete-spectrum`; the other two skills stay.
- It may take at most 6 turns, use at most 30000 tokens and spend at most 3 euros (written in cents).
- Every call that writes to a database needs the approval of a person.
- The skill `screen-personal-data` (any 1.x version) checks its input before it starts.
- Nothing else changes.
