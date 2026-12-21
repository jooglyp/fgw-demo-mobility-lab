# 1. The language model fills a draft and code decides

Status: accepted. Implemented and tested.

## Context

A question such as "what happens on R2 in the am peak if buses run every 7 minutes?" has to become one call of one tool with exact arguments. The obvious design gives the model the tool schemas and lets it call them. A small local model then has three ways to be wrong at once: the tool, the arguments, and whether the question should be answered at all.

## Decision

The model fills a `RouterDraft` with six fields: an intent, a route, a band, a change, a number of weeks and an optional reason why the question is unsupported. Code (`router.resolve`) turns the draft into a validated tool request or declines. Code reads what the question states literally and uses that whatever the draft says:

- When the question names exactly one route of the network, that is the route. Otherwise the draft's route must be one the question names (`ROUTE_NOT_IN_QUESTION`).
- When the question names exactly one band in the network's own words ("am peak", "weekend", "Saturdays and Sundays"), that is the band. A band described in other words ("the morning rush") is the model's to fill, and it counts only when the question names a time of day at all. A question without one is about all bands.
- A number of weeks written in digits comes from the question.
- A headway in minutes must appear in the question as a number of minutes or hours, and a multiplier needs a word such as "double" or "percent" in the question (`CHANGE_NOT_IN_QUESTION`).
- A question that asks for a cause is declined.

What is left to the model is the kind of question, a time of day in other words, the kind and size of a change, and the reason a question is unsupported.

The same split is used on the way out. The model words sentences and names the result values each one uses. Code checks every number against the named values and their units, rejects causal wording, and requires that an interval the result offers is stated. If the check fails, a plain report built by code is shown.

## Consequences

- The model cannot reach a tool that changes state, cannot choose a model version and cannot show the asker a number that the result does not hold. What a sentence says about a number is not checked: the check reads digits, signs and units, not meaning.
- A wrong draft usually ends as a decline with a reason code. The evaluation counts those against the run (FM-ANS-02).
- Questions that fit none of the four intents are declined. The lab is narrower than a free tool-calling agent, on purpose.
- Two model calls per answered question. A plain mode with one call exists and is compared in the evaluation.

## Alternatives considered

- Native tool calling. Rejected for the small local model: more ways to fail, and the refusals would have to be re-implemented on the arguments anyway.
- Code-only routing with patterns. This is what the scripted test double does. It handles the phrasings it was written for and nothing else, which the held-out split shows.
