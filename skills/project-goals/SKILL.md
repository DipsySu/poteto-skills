---
name: project-goals
description: "Use for /project-goals, \"how do we know this worked\", \"success criteria\", \"项目目标怎么定\", \"验收指标\", \"怎么算成功\", or before optimizing something that has no agreed target. Defines outcomes, subsystem drivers and guardrails with a baseline, target and measuring command in GOALS.md, then scores a measured snapshot. Not for task breakdown, roadmaps or describing what the product is."
---

# Project goals

What must change for whom, and what must stay true? Reply in the user's language. Start with the existing success criteria, telemetry, tests and any `DECISION-INBOX.md` replies. Goals live where the project already keeps them, or in `GOALS.md` at the project root. Keep one authoritative definition for each metric.

## Define success

1. Anchor each outcome in a user journey. Ask whether the metric could improve while the user still loses. Separate critical phases when an average could hide a regression. Replace activity counts with outcomes or explicitly label them as proxies. Record what falls outside this goal.
2. For each relevant subsystem, trace a driver to its parent outcome and explain the causal step. Name a result that would disprove the link. Keep a separate guardrail for the easiest way to game the target, drawn from the project's principles.
3. Specify units, population, denominator, sampling window, failure handling, environment and repeatable measurement. Run an authorized baseline where possible. Keep its date, revision and evidence in the paragraph above the goals table. When the same build was measured more than once, note the spread beside the baseline and pick a metric that is stable across those sessions. The Baseline cell stays one number. Separate measured values from proposed targets. Use `?` for an unknown. Ask only for a missing value judgment that would change the next decision.
4. Agree on thresholds, review horizon and stop conditions. When definitions change, preserve the old series and remeasure. Never move a target to match a result.

Stop when every outcome has a baseline, a guardrail and a target that the user accepted, or `?` with the question asked or a note on why it can wait.

## Check progress

For numeric goals without an existing scorer, copy the table between `<!-- goals -->` and `<!-- /goals -->` from [GOALS.md](references/GOALS.md). Keep its eight columns (ID, Role, Parent, Metric, Unit, Baseline, Target, Measure) and the roles `outcome`, `driver` and `guardrail`. Write targets as `<=N` or `>=N`. Put the command that reproduces each number in Measure. Save a fresh [snapshot](references/observations.csv) beside the table as `id,value,unit`. Adapt the example to the project. Mark proposed thresholds in prose and keep the scored target unknown until accepted. Run from the project root with `SKILL_DIR` set to this skill's directory.

```bash
python3 "$SKILL_DIR/scripts/score_goals.py" GOALS.md observations.csv
```

Check the actual measurement path and comparability before trusting the arithmetic. The tool reads the supplied values only. The scorer never compares a value with its baseline. Call a change better or worse only after repeat runs bound the noise. Exit 0 means every declared target was met, not that a guardrail exists, so check `has_guardrail` for each outcome. Report the outcome, drivers and guardrails separately with baseline, observed value, target and source. A driver win alone cannot establish the outcome. Surface any breach even if the outcome improved. State the next experiment for missing or contradictory evidence. Use a concrete observable test for qualitative goals.

Use the scorer's `missing` object to choose the next step: recover an absent observation or baseline, write a missing measure, and ask about a missing target only when it changes the decision. More samples cannot replace a missing target.

## Ask without blocking

Ask in chat. If the question is still unanswered when you finish, append it to `DECISION-INBOX.md` at the project root as `## Q<n> · <scope> · open` with four lines: Decide (two workable options and what each costs), Known, Meanwhile (what you will do until answered) and Reply (left empty). Tell the user that editing the file starts nothing until they message you. Ask one question per entry and keep its target `?`. On a reply, record the user's words, date and scope outside the table markers, mark any inbox entry answered and copy an accepted threshold into Target. Keep the previous table there too, with its data, and rescore only comparable evidence.

## Sources

- S24 [Lauren Tan's three skills](https://x.com/poteto/status/2137630422595231887), S27 [measuring the right work](https://github.com/cursor/plugins/blob/main/pstack/skills/principle-explain-the-number/SKILL.md)
- S25 [misleading wins](https://github.com/milesdeutscher/3-skills-2027/tree/main/skills/project-goals), S26 [subsystem goals](https://github.com/frankchu91/elemental-agent-skills/tree/main/skills/project-goals)
