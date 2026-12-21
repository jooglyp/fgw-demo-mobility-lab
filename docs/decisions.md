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
