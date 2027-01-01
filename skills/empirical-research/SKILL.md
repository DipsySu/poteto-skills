---
name: empirical-research
description: "Use for /empirical-research, \"is this worth building\", \"does this claim hold\", \"实证研究\", \"值不值得做\", \"先测一下再决定\", or when a new ask, idea or optimization should be checked against the project's principles and goals before building. Picks the cheapest check that could prove it wrong, runs it, and recommends adopt, reject or test next. Not for open-ended background research or for checking that a finished change works (use the project's verification skill)."
---

# Empirical research

Decide what to recommend. Answer in the user's language. Keep small investigations inline. Match effort to the cost of undoing: a reversible change needs a lookup or one measurement, while a hard-to-reverse one needs predeclared thresholds and a written record. For a durable study, use the existing research log or `docs/research/<topic>.md` when writing is in scope. See the [worked examples](references/experiment.md).

## Before seeing results

- Read the project's principles and goals (`PRINCIPLES.md` and `GOALS.md` unless it keeps them elsewhere), existing verification recipes and any `DECISION-INBOX.md` replies. Cite the rule and goal IDs that actually affect the decision. Where absent, work from explicit constraints and mark assumptions. Skip building a full project handbook.
- If a confirmed rule or a hard constraint already forbids the proposal, or an agreed guardrail cannot hold, reject now and cite the ID or source. Test anyway only to learn whether the rule itself should change. A draft rule is a reason to ask or test, never to reject.
- Compare the idea with keeping today's behavior and the cheapest credible alternative. Identify the pivotal uncertainty. Write a claim that could lose, including the population, baseline, minimum useful effect, guardrails and what would change the decision.
- Choose the cheapest observation that distinguishes the explanations. Prefer a real user path and inspect the resulting state. For documentary questions, trace claims to original evidence, collapse repeated reports and look for failures in similar conditions. Keep observed facts separate from inference.

## Test

Run authorized checks in isolation. A research request supplies no permission to deploy, send, spend or change production. Preserve inputs, versions, commands, raw results and failures. Count independent trials and distinct inputs separately. Confirm that both sides time the same start and end events. If blocked, report the missing observation and a feasible next check.

Predeclare at least two matched trials, `lower` or `higher`, and justify a positive minimum gain. Record metric and unit. Bound paired error with same-version repeats, checking existing records first. Report spread alongside each difference. Claim improvement or regression only beyond that spread. Match workloads, alternate order and check for skipped work, warm caches and losses. Never pair unrelated rows.

Set `SKILL_DIR` to this skill's directory. Use [runs.csv](references/runs.csv) with `pair,baseline,candidate`, one unique ID and two finite observations per pair. Match `--pairs` exactly. Use one unit throughout. Set `--noise` to the nonnegative error bound, using zero only for exact counts.

```bash
python3 "$SKILL_DIR/scripts/paired.py" runs.csv --pairs 3 --direction lower --min-gain 40 --noise 5
```

Exit 0 (`supported`) means every observed gain minus noise meets the minimum. Few pairs weaken this evidence. A best gain plus noise below the minimum yields `below_target`. Other unresolved results are `inconclusive`. Both exit 1. Judge adoption separately.

For first versus later events, use `run,ordinal,value,limit` in [series.csv](references/series.csv). Supply at least two runs, consecutive ordinals from 1 per run and finite nonnegative durations and limits in one unit. Neither helper establishes significance or verifies guardrails.

```bash
python3 "$SKILL_DIR/scripts/series.py" series.csv --unit ms
```

## Decide

Explain the spread and plausible limiting mechanism. Unbounded noise, missing controls, an incomplete capture or a conflicting outcome can leave the claim unresolved.

Before blaming a symptom on the change or making it the next target, check whether it also appears in the baseline and with the change disabled. Label findings outside the pre-result plan as exploratory and keep them out of the headline. Keep the chat summary no stronger than the study record.

Recommend **adopt**, **reject** or **test next**. Give the decisive evidence, strongest contrary observation, limitations and reversal condition. A hard guardrail breach overrides a speedup. When critical segments disagree without an agreed priority, choose **test next** and ask the user which segment matters more. Label retrospective comparisons and test new predictions on fresh evidence. Keep a recommendation separate from authorization to implement. Feed repeatable failures into a regression check when in scope. If the result shows a rule or goal is wrong, propose the amendment with the evidence, and change `PRINCIPLES.md` or `GOALS.md` only after the user agrees.

## Ask without blocking

Ask in chat and continue independent checks. At finish, append each unanswered question separately to `DECISION-INBOX.md` at the project root as `## Q<n> · <scope> · open`. Use four lines named Decide (two viable options and costs), Known, Meanwhile (independent work) and Reply (blank). Tell users to message you after editing. Edits alone trigger nothing. Record the user's words or selected option with the date, mark the entry answered, update the recommendation and say which evidence the reply outweighed. Label criteria set after results and keep revised recommendations provisional until a fresh batch settles them.

## Sources

- S24 [Lauren Tan's three skills](https://x.com/poteto/status/2137630422595231887), S17 [direct verification](https://github.com/cursor/plugins/blob/main/pstack/skills/principle-prove-it-works/SKILL.md), S27 [measurement](https://github.com/cursor/plugins/blob/main/pstack/skills/principle-explain-the-number/SKILL.md)
- S25 [contrary evidence](https://github.com/milesdeutscher/3-skills-2027/tree/main/skills/empirical-research), S26 [testing a proposal](https://github.com/frankchu91/elemental-agent-skills/tree/main/skills/empirical-research)
