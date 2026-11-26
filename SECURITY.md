# Security policy

## What counts as a security problem here

This repository contains a specification and the data that goes with it, not an engine. A security problem in this repository is, for example:

- a rule in the specification that, when implemented as written, makes every conforming engine unsafe — for instance one that lets a manifest read data or reach a system it was not granted;
- a schema, conformance case or example that causes a validator or an engine's test runner to do something harmful when it merely reads the file;
- a vulnerability in the checking tools in this repository;
- a secret or personal data committed by mistake.

A vulnerability in one particular engine is reported to that engine's project, unless it follows from the specification itself.

## How to report

Do not open a public issue, pull request or discussion for a security problem.

Report it privately to: [TODO(maintainer): security-contact — private channel for security reports]

Please include:

- what the problem is and which files or sections are affected;
- how it can be reproduced or exploited, with the smallest manifest or case that shows it;
- which engines or tools you know to be affected, if any;
- whether and when you intend to disclose it.

## What happens next

The maintainer confirms that the report was received, assesses it and tells you the outcome. If the problem is confirmed, the maintainer prepares a correction and agrees with you when and how it is disclosed, so that implementers of engines have time to react. A problem in the specification itself may need a change through the RFC process; in that case the public discussion starts only once disclosure is agreed. You are credited for the report unless you prefer not to be.

## Supported versions

The specification is at version 0.x. Corrections are made to the latest version only.
