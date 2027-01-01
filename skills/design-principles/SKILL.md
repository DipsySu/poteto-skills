---
name: design-principles
description: "Use for /design-principles, \"which option should we pick\", \"decide this kind of thing yourself next time\", \"项目决策原则\", \"这种取舍以后怎么定\", or when the same tradeoff keeps coming back. Writes and applies the project's decision rules in PRINCIPLES.md, queues choices only the user can make, and scores frozen predictions against the user's real choices before proposing more delegation. Not for visual styling (use the project's design system) or for shaping one module's API."
---

# Design principles

Find the choice the team would make twice. Answer in the user's language. Rules live in the project's existing decision record, or in `PRINCIPLES.md` at the project root. Read it and any `DECISION-INBOX.md` replies first. Write the file when asked to extract, establish or change principles. For a one-off decision, answer inline and write no rule. Its questions and unasked calls still follow the sections below.

## Learn the rule

- Read constraints, accepted and rejected changes, reversals and corrections. Separate project and subsystem scopes. Cite each claim. Workarounds, silence and assistant suggestions cannot prove approval. Hold back the newest decisions for testing and learn from older ones.
- Start with a real fork where both options have a cost. Infer a candidate rule. Where the user's judgment would change the answer, ask one concrete question about the tradeoff. Mark an unconfirmed rule as a draft in its heading. Leave unresolved choices open.
- Give each rule a stable ID and never reuse one. Write it as `## P<n> <choice>` with labelled lines for the trigger, cost, evidence, exception, check and the decision still reserved for the user. Try a nearby case where the opposite choice is right. Drop rules that cannot discriminate. See the [worked example](references/PRINCIPLES.md).
- When the choice is mechanical, point to the enforcing type, test or boundary. If implementation is in scope, reproduce a past failure and make the check catch it. Use the collection's `correct` workflow for repeated violations when available.

Stop when every rule has rejected at least one plausible option. Merge or drop rules beyond about nine.

## Make a call

Name the competing options and the confirmed rule that changes the choice. Use a draft rule only to ask or test. Apply current instructions and hard constraints first. Resolve competing preferences with the affected project goal. Test an uncertain factual premise, using `/empirical-research` when a lookup is not enough. Ask about a remaining value conflict only if it blocks the requested work. State what would reverse the recommendation.

For a kind under `## Delegated`, decide within the recorded scope and report afterwards. Revocation takes effect immediately. If authority is unclear or records conflict, ask first. Under `## Decision log`, log each unasked call with `L<n>`, date, kind (such as `persistence`), call and rule. Leave verdicts blank until explicitly kept or overruled. Report outstanding verdicts.

## Ask without blocking

Do this for every question to the user, including one at the end of an answer and one that proposes delegation:

1. Before asking, append the question ID (`Q<n>`), your predicted answer (`A` or `B`, even if no rule decides) and the deciding rule (or `none`) to `calibration/pending.csv` as `case,choice,rule`. Create the file with that header if needed. Do not tell the user the prediction until they have answered.
2. Ask in chat, and continue work that does not depend on the answer.
3. If it is still unanswered when you finish, append it to `DECISION-INBOX.md` at the project root as `## Q<n> · <scope> · open` with four lines: Decide (two workable options, A and B, and what each costs), Known, Meanwhile (what you will do until answered) and Reply (left empty), as in the [template](references/DECISION-INBOX.md). Put one question in each entry. Tell the user that editing the file starts nothing until they message you.

Record the reply, date and scope in the inbox, adding an entry for chat-only questions. Distinguish typed words from selected options. Silence, ambiguity and untouched defaults leave it open. Mark the entry answered only for an explicit choice. Update only the affected project rules and record the judgment replaced.

For answered A/B questions, even across skills, move the frozen pending row unchanged to `calibration/predictions.csv`. Append the case, kind, choice and `human` to `calibration/labels.csv`. For a third option, archive the prediction and reply in `calibration/evidence.md` and disclose the exclusion. Never force it into A/B. For a logged call, enter `L<n>` in both tables, predicting `kept` and labelling the human verdict `kept` or `overruled`.

## Calibrate delegation

Have a sub-agent or new session that has not seen the outcomes answer the held-back cases. Give it only the rules, the evidence that existed at decision time, and options labelled A and B in an order that hides the real choice. Freeze predictions before revealing independently confirmed labels. Store labels outside the evaluator's reach until then, then copy them to `calibration/labels.csv`. List every file it read and retain misses. Do not send private cases to an external service or model. Run from the project root with `SKILL_DIR` set to this skill's directory.

```bash
python3 "$SKILL_DIR/scripts/replay.py" calibration/predictions.csv calibration/labels.csv
```

Follow the [prediction](references/predictions.csv) and [label](references/labels.csv) headers. Append labels in confirmation order. Only historical IDs may abstain with `?`. Keep evidence and dates in the inbox or `calibration/evidence.md`, keyed by case. Report correct, wrong, abstained and kept counts by kind and source with denominators. Separate explicit choices (`human`) from behavior (`history`), uncommitted work or proposals (`draft`) and unknown provenance (`unspecified`). Recheck old sources. Flag absent human evidence. Identify case and label authors, prior outcome exposure and evaluator overlap with recorded behavior. Repeat without rules and report the difference. Distinguish missing context, exceptions and bad rules. Retain exposed cases for regression and test revisions on fresh ones.

Use `delegation.by_kind`. Only when `eligible_to_ask` is true and records agree, show counts since the last reset and ask to decide that kind alone and report afterwards. Never repeat a pending request. Defaults are 10 correct human Q predictions and at most one mistake. Count kept calls separately. Only the user may change thresholds or grant authority. Label delegation answers `delegation`. Record each explicit grant, refusal or withdrawal in [calibration/delegation.csv](references/delegation.md), using the optional sequence column for multiple changes between answers. Maintain dated, scoped grants under `## Delegated`. Refusal, withdrawal or an overruled delegated call removes the grant and restarts counts. Ask first until explicitly granted again.

## Sources

- S24 [Lauren Tan's three skills](https://x.com/poteto/status/2137630422595231887), S16 [structural enforcement](https://github.com/cursor/plugins/blob/main/pstack/skills/principle-encode-lessons-in-structure/SKILL.md)
- S25 [decision calibration](https://github.com/milesdeutscher/3-skills-2027/tree/main/skills/design-principles), S26 [project records](https://github.com/frankchu91/elemental-agent-skills/tree/main/skills/design-principles)
