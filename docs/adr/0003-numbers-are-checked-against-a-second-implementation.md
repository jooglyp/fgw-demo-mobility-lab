# 3. Reported numbers are checked against a second implementation

Status: accepted. Implemented and tested.

## Context

The lab reports forecasts, intervals and scenario figures. An evaluation that compares those figures with expected values produced by the same code proves only that the code agrees with itself.

## Decision

`evalkit/reference.py` computes every reported value a second time. It uses the standard library only, reads the fixture files and the stored coefficients directly, loops where the tools use arrays, and imports nothing from the rest of the package. A test parses its imports to keep it that way.

The expected values in `evals/golden/cases.jsonl` come from this reference. When a run makes a request other than the expected one, the grader calls the reference for the request that was made, so a wrong request with right numbers and a right request with wrong numbers are told apart. A value that the tool shows and the reference does not produce fails the check.

## Consequences

- A change to the scenario rule or the forecast has to be made twice. That is the point, and it found a real difference once: the reference applied the validity range to one kind of input only (`docs/decisions.md`).
- The reference shares the rule's written definition and the fitted coefficients with the tools. It checks the arithmetic from coefficients to reported values. It does not check the fit itself; the benchmark and the sealed future window do that.
- Both implementations were written by the same author in the same week. An error in the understanding of the rule would be in both.

## Alternatives considered

- Hand-computed expected values for a few cases. Kept as unit tests for the rule; too few to cover seven routes, five bands and four tools.
- Property tests only (totals add up, nothing negative). Kept as failure mode FM-NUM-02; they do not catch a wrong elasticity.
