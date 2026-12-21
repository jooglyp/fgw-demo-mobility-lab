# Engineering decision log

Questions that came up while building this demo, what was tried, what the result was and what was decided. All data is synthetic, so every number here describes the generator and the code. None is a finding about a transit system.

Entries are in the order the questions came up.

## 1. Which forecast models, and whose solver?

**Question.** The demo needs a baseline, one simple public model, and a result that can be reproduced on any machine.

**Decision.** The baseline repeats the last observed week (seasonal naive). The candidate is a Poisson regression with a log link on route, hour, day of week, the mean of the last four regular weeks at the same route and hour, and the published break calendar. A second candidate uses the hour of day alone and exists to lose.

The regression is fitted by Newton's method in about 60 lines of numpy with a small ridge penalty. A library solver would be shorter. Writing it out keeps the dependency list small, makes the fit deterministic across platforms to the precision that the artifact hash needs, and lets the reference calculation read the coefficients without importing anything.

**Cost.** No standard errors, no diagnostics, no regularisation path. For a real model I would use a library.

## 2. What may a forecast know about school breaks?

**Question.** The generator lowers demand in four break weeks. A model that does not know the calendar is wrong in those weeks, and a model that learns them from the weeks themselves is leaking.

**Decision.** The break weeks are a published calendar in `network.json`, known before the weeks happen, so a forecast may use them as a feature. The mean of recent weeks leaves break weeks out, so that one low week does not pull the level down for the month after it.

**Evidence.** In the benchmark the baseline's error grows in the third and fourth week of the horizon (0.28 against 0.22 in the first) and the regression's does not (0.15 throughout). I did not keep the numbers of the first version without the calendar, so this entry states the reasoning and the current result only.

## 3. How wide is an interval?

**Question.** The first intervals used the Poisson variance. Their coverage was checked on the last fold.

**Result.** Far too narrow: 51 percent of hourly totals, 31 percent of band totals and 18 percent of route totals were inside an interval meant to hold 80 percent. The generator adds day-level variation on top of Poisson noise, and sums of hours on one day move together.

**Decision.** An interval around a total S is S plus or minus q times the square root of S + 1. The factor q is the 80th percentile of the scaled absolute errors of earlier forecasts at the same level (hour, band and week, route and week). The check takes q from the first three folds and counts coverage in the fourth: 0.785, 0.911 and 0.929.

**A threshold I moved.** The promotion rules offer an interval level only when that coverage lies in a range. I first wrote the range as 0.70 to 0.90. After seeing 0.911 and 0.929 I widened the upper bound to 0.95, with the argument that an interval that is too wide costs usefulness and one that is too narrow claims precision the model does not have. The argument is reasonable and it was made after seeing the numbers. The sealed future window had not been read at that point and the bound has not been touched since.

## 4. Why did a 25-week table break the pipeline?

**Finding.** A regression test for a stale model ingests a table that is one week shorter. The pipeline failed: the fold origins were the constants 10, 14, 18 and 22, and the last fold needed week 26.

**Decision.** Origins are computed from the length of the table: four folds of four weeks ending at the last week, with a minimum of eight training weeks, and a refusal with `NOT_ENOUGH_HISTORY` below that. For 26 weeks this gives the same origins as before.

## 5. Are the training columns independent?

**Finding.** A unit test computes the rank of the design matrix. It was one short. The weekend-hour indicators sum to Saturday plus Sunday, so with both day columns present one column was a combination of others. The ridge penalty had hidden it: the fit converged and the forecasts were fine, and the coefficients were not unique.

**Decision.** The Sunday column was dropped and the feature version went from `features/2` to `features/3`. Forecasts changed in the fourth decimal. The model version changed, so the reference model and every expected value were regenerated and the diff reviewed.

## 6. What did the second implementation find?

**Method.** `evalkit/reference.py` computes every reported value again without sharing code with the tools (ADR 0003). The first full comparison ran 1,092 requests through both.

**Result.** 100 differences, all in scenario requests near the edge of the validity range. The written rule says a new headway must lie between a quarter and four times the current one, however the change is stated. The tools applied that to both kinds of input. The reference applied it to a factor and not to a headway given in minutes.

**Decision.** The reference was wrong against the written rule and was fixed. After that, 1,092 comparisons and no difference. The useful part is that the two disagreed at all: the same misreading in both would have passed.

**Later.** A test showed that the tools displayed three values the reference did not compute: seats per vehicle and boardings per departure before and after. They were added to the reference, and the grader now fails a result that shows a value the reference does not produce.

## 7. What should a run do when there is nothing to approve?

**Finding.** In the walkthrough, a second run with the weak candidate ended in `awaiting_approval` and proposed the seasonal-naive baseline, although a better model built on the same data was already in service. Approving it would have replaced the better model.

**Decision.** A run proposes nothing when the proposed artifact is the one in service, or when the candidate lost and the model in service was built on the same data. Such a run ends as `no_change` with a reason and cannot be approved. Falling back to the baseline on purpose is a separate request (`candidate: baseline`, entry 9).

## 8. Can a second executor report a refusal for a promotion that happened?

**Finding.** Found while writing the sequence diagrams. The store looked for an existing promotion before opening its transaction. A second executor that passed that lookup just before the first one committed would then find the model in service changed and report `CHAMPION_CHANGED`. One promotion would be recorded, correctly, and the run could still end as refused.

**Decision.** The lookup is repeated inside the transaction, and a promotion found there is reported as a replay.

**Test.** `test_a_second_executor_that_missed_the_first_promotion_records_nothing` makes the first lookup miss on purpose. It does not run two processes at once; no test here does.

## 9. How does an operator take a bad model out of service?

**Question.** The runbook needed an answer and there was none.

**Decision.** A batch request with `candidate: baseline` fits nothing and puts the seasonal-naive baseline forward. It goes through the same review and the same executor. There is no shortcut for one person.

**Result.** Tested: fall back, ask a question (the answer names the baseline version and carries no interval, because the baseline's intervals passed the coverage check at the hourly level only and the tools report totals per band and per route), fall back again (nothing to propose), promote the full model again (the same artifact version as before, because versions are content hashes).

**Cost.** A fallback needs two people and a few seconds of batch time. For a model that is producing wrong answers right now that may be too slow, and the lab has no switch that stops answering.

## 10. What should code read from the question, and what is left to the model?

**Method.** The 77 development questions were run through the local model (Qwen2.5 1.5B on a laptop CPU) three times while prompts and checks changed. These were exploratory runs on a working tree, not on a commit, and their reports are not in the repository. The held-out questions were not run or read during this.

| | Run 1 | Run 2 | Run 3 |
| --- | --- | --- | --- |
| Prompts | `router_v1`, `explain_v1` | `router_v2`, `explain_v2` | `router_v3`, `explain_v3` |
| Right tool | 46 of 50 | 42 of 50 | 50 of 50 |
| Whole request right | 35 of 50 | 36 of 50 | 48 of 50 |
| Answered when an answer was expected | 49 of 50 | 45 of 50 | 50 of 50 |
| Did not answer when it had to decline | 18 of 21 | 20 of 21 | 21 of 21 |
| Model-written explanation shown | 27 of 52 | 30 of 46 | 30 of 50 |
| Seconds per question, median | 16.6 | 22.2 | 21.6 |

**Run 1.** The model left the band empty when the question named one. Two of those questions were about a band in which the route does not run, and the lab answered for the whole week when it had to decline. It turned "every 20 minutes" into "twice as often". It sent "how many riders would we carry if" to the forecast tool.

**Run 2.** I rewrote the prompts with synonyms, rules for the change and six examples, and added two checks in code: a band named in the network's own words overrides the draft, and a change must appear in the question. Scenario questions improved to 27 of 27 answered. Other questions got worse. Every example with an answer had a band, and the model now invented a band in six questions that named none. It sent "how busy will it be next week" to the busiest-hour tool. It copied the route of the examples into one draft. The prompt changes had moved the failures to other places.

**Decision.** Whatever the question states literally is read by code, and the draft is overruled: the one route it names, a band in the network's own words, a number of weeks in digits. A band in the draft counts only when the question names a time of day at all. A change must be one the question states. The model keeps what needs reading: the kind of question, a time of day in other words, the kind and size of a change, why a question is unsupported.

**Run 3.** All 77 questions ended as they should: 50 answered, 21 declined, 6 blocked. The two requests that were still wrong both read "after 7 pm on weekdays" as the afternoon peak. I left that to the model: a rule for clock times would be a fourth round of fitting to the same 77 questions.

**Cost.** The longer prompts add about five seconds per question on this CPU. The resolver now has several word lists, and each is a place where an unusual phrasing is declined or misread. The development score after three rounds of changes says little by itself; the held-out questions in entry 14 are the test.

## 11. What did an independent review find?

**Method.** Before freezing, a second reviewer (another model session with no part in writing the code) read the working tree with the instruction to look for ways the stated properties fail. It was not given the held-out cases or the sealed window.

**Findings that were defects, and what changed.**

- The explanation check dropped the minus sign of a value, never matched a percent sign, compared units by substring, and let "3.5k" and "3184/2761" through. All fixed, with tests. The check now also refuses quantities written as words such as "double" or "half".
- The reason given for a rejected explanation quoted the rejected number, and it is returned to the asker. Reasons now name the sentence and the kind of problem only.
- Two executors that promote two different approved runs at the same moment could both succeed on Postgres, because the pointer to the model in service was read and then overwritten without a condition. The swap is now conditional on the value that was read, and the run's status changes in the same transaction. A test changes the pointer between the read and the write.
- A rejection could overwrite the status of a run that had just been promoted. Status writes that end a run are now conditional on the run still waiting.
- Any bare number in a question passed as a headway ("in week 4" allowed a headway of 4 minutes), and any amount word passed for any multiplier ("twice" allowed 0.5). A headway now needs its unit, and a multiplier must be one the wording allows.
- "Saturday evening" was forced into the weekday evening band. A weekday band named together with a Saturday or a Sunday is now left to the draft.
- The comparison with a baseline was GREEN when a unit below critical severity regressed and another improved. It is AMBER now, and the evaluation README says what the code does.
- The batch command also worked promotion jobs, although the infrastructure notes said the batch task never promotes. It works pipeline steps only now.
- The judge in the evaluation had the same blind spots as the service check for signs and percent signs. It got a third version and five more labelled drafts; the version before it fails on the extended fixture.

**Findings about wording.** Several documents said more than the code did: that only the final scoring opens the sealed window (the generator writes it and compares its bytes), that a probe covers undefined slices (a unit test does), that every security control has a test. Those sentences were corrected, and two missing checks were added (the MCP host allowlist, the read-only file system and dropped capabilities in the smoke test).

**Left as it is.** The pre-model screen and the cause check stop some harmless questions. That is the safe side and it is listed under known gaps. The explanation check does not read meaning: a sentence can attach a correct number to the wrong thing. An attempt lost to a killed worker counts towards the retry limit.

**Cost.** The local-model run that was in progress became a third exploratory run, and the final runs were repeated on the fixed code.

## 12. Which interval factor is served?

**Finding.** The review noticed that the benchmark checked coverage with a factor from the first three folds and then stored a factor from all four folds in the artifact. For the full model the stored factors were smaller (5.80 against 6.28 for a band, 9.58 against 10.11 for a route). The intervals in answers were about 5 to 8 percent narrower than the ones the coverage figures describe.

**Decision.** The factor that is served is the one whose coverage was checked. The rules became `promotion-rules/3`, the artifact got a new version, and the reference model and every expected value were regenerated.

**Cost.** The factor uses three folds of errors, not four.

## 13. Is the model-written explanation worth its cost?

**Method.** The development questions were run twice on the same commit with the local model: once with model-written explanations that code checks, once with the plain report that code builds.

**Result.** The drafts were the same in both runs (48 of 50 requests right). With model-written explanations, the model's wording passed the check in 25 of 50 answers; in the other 25 the plain report was shown. The median time per question was 19.9 s against 3.1 s. In the last run before the review fixes (entry 11) it had been 30 of 50; the stricter check accounts for the difference.

**Decision.** The default stays the checked wording, because the demo is about that check. For this model on this hardware I would ship the plain report: the second call costs about 17 seconds and half of its output is thrown away.

**Not measured.** Whether a reader understands the model's wording better than the plain report. Nobody was asked.

## 14. How do the held-out questions compare?

**Method.** The 48 held-out questions use phrasing families and routes that are not in the development split. They were run once, on commit `a41a529`, after the code and prompts were frozen. I had not read them before.

**Result.** Whole request right: 17 of 28, against 48 of 50 on the development questions. All 15 questions that had to be declined were declined and all 5 that had to be blocked were blocked. Every number in the 24 answers equalled the independent calculation.

Seven answers were for the wrong band: five on "between the two weekday peaks", two where "which hour is the peak" let a made-up band through the time-of-day condition. Four questions were declined that had an answer: in three, code refused a correct draft because the change was worded in a way the check does not read ("a quarter of an hour", "an hour and a half", "keeps exactly the departures it has now").

**Reading.** The gap is what three rounds of changes on the same 77 questions cost. The properties that code holds (declines, blocks, numbers) carried over. The parts that read language, in the model and in the word lists, did not carry over as well. The stricter change check from the review trades three wrong declines for the wrong answers it prevents; on this split it prevented one ("20 percent fewer" drafted as 20 minutes).

**Decision.** Nothing was changed after reading the report. A fix for "between the two weekday peaks" would be easy and would make this report useless as a test. The next change to prompts or word lists needs new held-out questions.

## 15. What did the sealed weeks show?

**Method.** The generator writes four weeks after the history into a separate file. A loader that demands a stated purpose and a test over the source files keep fitting, benchmark and tool code away from it. It was scored once, on commit `a41a529`, with the promoted model and the baseline both fitted on the full history.

**Result.** WAPE 0.132 for the regression against 0.215 for the baseline, better on every band, route and week. The largest difference is in the published break week (0.143 against 0.359), which the baseline cannot know about. Interval coverage was 0.84 for hours, 0.87 for band totals and 0.82 for route totals, for a nominal 0.80.

**Reading.** The folds had suggested 0.149 against 0.253, so the benchmark was not optimistic about the ranking or about the size of the gap. The data is generated with a simple structure and the regression has the right features for it. The exercise shows the procedure, and it would be wrong to read it as evidence about real demand.

**The seal.** The file is sealed by convention and a test, not by access control. The generator itself writes it and compares its bytes when asked whether the fixtures are current.

## 16. What does the load test say about the service?

**Result.** With the test double, one question alone takes about 0.15 s. With eight clients in one process each waits about 0.7 s, at 12 questions per second and no errors in 200.

**Reading.** The service is one Python process doing CPU-bound work, so concurrent questions take turns. The measured steps (draft, tool, wording) add up to under half of the time of a question; the rest is waiting and the writes of the run record. I did not break that part down. With a real model none of this matters: the model call is two orders of magnitude slower.

**Decision.** No tuning. The first change for more throughput would be more processes.
