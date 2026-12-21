# Judge fixture

Twenty-nine explanation drafts over small invented results, each labelled by hand for two failure modes:

- `FM-EXP-01`: does the text state only numbers that are values the sentence names?
- `FM-EXP-02`: is the text well formed (every sentence names a value, units fit, the interval is stated when the result has one, no claim of a cause or a certainty)?

`items.jsonl` holds the drafts. `labels.jsonl` holds one label per draft and failure mode, with a note that says why. The label source is `author`: the person who wrote the judges also wrote the labels. No second person has reviewed them yet, and `make release-check` stays AMBER until someone does.

Item `j-14` is a miss on purpose. It states a false quantity in words ("roughly double"), and no judge version reads words. Items `j-25` to `j-29` were added after a review found that the judge ignored a minus sign, a percent sign and a number scaled with "k"; the version before that fix fails on three of them. Item `j-23` is a strict reading of the rule that a person might not share.

All content is synthetic.
