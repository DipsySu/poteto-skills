---
name: design-principles
description: "Use for /design-principles, \"which option should we pick\", \"decide this kind of thing yourself next time\", \"项目决策原则\", \"这种取舍以后怎么定\", or when the same tradeoff keeps coming back. Writes and applies the project's decision rules in PRINCIPLES.md, queues choices only the user can make, and scores frozen predictions against the user's real choices before proposing more delegation. Not for visual styling (use the project's design system) or for shaping one module's API."
---

# Design principles

Find the choice the team would make twice. Answer in the user's language. Rules live in the project's existing decision record, or in `PRINCIPLES.md` at the project root. Read it and any `DECISION-INBOX.md` replies first. Write the file when asked to extract, establish or change principles. For a one-off decision, answer inline and write no rule. Its questions and unasked calls still follow the sections below.

## Learn the rule

- Read relevant constraints, accepted and rejected changes, reversals and explicit corrections. Keep project and subsystem scopes separate. Record where each claim came from. A workaround, a quiet review or an assistant's past suggestion carries no evidence of approval. Before drafting, hold back the newest decisions as test cases and learn rules from the older ones.
- Start with a real fork where both options have a cost. Infer a candidate rule. Where the user's judgment would change the answer, ask one concrete question about the tradeoff. Mark an unconfirmed rule as a draft in its heading. Leave unresolved choices open.
- Give each rule a stable ID and never reuse one. Write it as `## P<n> <choice>` with labelled lines for the trigger, cost, evidence, exception, check and the decision still reserved for the user. Try a nearby case where the opposite choice is right. Drop rules that cannot discriminate. See the [worked example](references/PRINCIPLES.md).
- When the choice is mechanical, point to the enforcing type, test or boundary. If implementation is in scope, reproduce a past failure and make the check catch it. Use the collection's `correct` workflow for repeated violations when available.

Stop when every rule has rejected at least one plausible option. Merge or drop rules beyond about nine.

## Make a call

Name the competing options and the confirmed rule that changes the choice. Use a draft rule only to ask or test. Apply current instructions and hard constraints first. Resolve competing preferences with the affected project goal. Test an uncertain factual premise, using `/empirical-research` when a lookup is not enough. Ask about a remaining value conflict only if it blocks the requested work. State what would reverse the recommendation.

For a kind listed under `## Delegated` in `PRINCIPLES.md`, decide and report afterwards. Log every call you make without asking under `## Decision log` there: `L<n>`, date, kind (a short category such as `persistence`), call and rule. Leave the verdict blank until the user says kept or overruled. Silence is not a verdict. When you report, list the calls still waiting for one.

## Ask without blocking

Do this for every question to the user, including one at the end of an answer and one that proposes delegation:

1. Before asking, append the question ID (`Q<n>`), your predicted answer (`A` or `B`, even if no rule decides) and the deciding rule (or `none`) to `calibration/pending.csv` as `case,choice,rule`. Create the file with that header if needed. Do not tell the user the prediction until they have answered.
2. Ask in chat, and continue work that does not depend on the answer.
3. If it is still unanswered when you finish, append it to `DECISION-INBOX.md` at the project root as `## Q<n> · <scope> · open` with four lines: Decide (two workable options, A and B, and what each costs), Known, Meanwhile (what you will do until answered) and Reply (left empty), as in the [template](references/DECISION-INBOX.md). Put one question in each entry. Tell the user that editing the file starts nothing until they message you.

On a reply, record the user's words, date and scope in the entry, adding one if you only asked in chat, and mark it answered. An explicit answer confirms only its stated scope. Silence, an unclear reply, a skipped question or a default the user never touched leaves the question open. Revise the affected rules in `PRINCIPLES.md` and note which judgment the reply replaced. Keep project preferences in the project, not in this skill. When an answered question has a row in `calibration/pending.csv`, even if another skill recorded the reply, move that row to `calibration/predictions.csv` and add the case, its kind and the user's choice to `calibration/labels.csv` with source `human`. For a verdict on a logged call, add case `L<n>` to both files with `kept` as the prediction and the verdict, `kept` or `overruled`, as the label.

## Calibrate delegation

Have a sub-agent or new session that has not seen the outcomes answer the held-back cases. Give it only the rules, the evidence that existed at decision time, and options labelled A and B in an order that hides the real choice. Freeze predictions before revealing independently confirmed labels. Store labels outside the evaluator's reach until then, then copy them to `calibration/labels.csv`. Afterwards list every file it read. Use `?` for abstention and retain misses. Do not send private cases to an external service or model. Run from the project root with `SKILL_DIR` set to this skill's directory.

```bash
python3 "$SKILL_DIR/scripts/replay.py" calibration/predictions.csv calibration/labels.csv
```

Use the [prediction](references/predictions.csv) and [label](references/labels.csv) formats. Report correct, wrong, abstained and kept counts per kind and source with the denominator. A kept call only shows that the user approved finished work, so `replay.py` does not count it as correct. An overruled call is wrong. Use only explicit user choices (`human`) to estimate preference agreement. Separate recorded behavior (`history`), proposals (`draft`) and unknown provenance (`unspecified`). Record each label's evidence and date in its inbox entry, or by case ID in `calibration/evidence.md`. The CSVs take no extra columns. Uncommitted work is `draft`. Recheck sources before quoting an old replay. With no `human` cases, say so. Say who wrote the cases and labels, whether they knew the outcomes, and whether the evaluator's model produced the recorded behavior. Run the same evaluator without the rules and report the difference. Distinguish missing context, an exception, and a bad rule. Keep exposed cases for regression and evaluate revisions on fresh ones.

When one kind has at least 10 correct `human` cases and at most one wrong, show the counts, with kept calls listed separately, and ask whether you may decide that kind alone and report afterwards. Label the answer with the kind `delegation`, which is never delegated. Record a yes, or a grant the user volunteers, with its date and scope under `## Delegated` in `PRINCIPLES.md`. After a no, or when a call in a delegated kind is overruled, keep that kind off the list and ask first. Propose it again only when the cases recorded since then, run through `replay.py` on their own, meet both numbers. The user can change these numbers. Only the user can expand delegation.

## Sources

- S24 [Lauren Tan's three skills](https://x.com/poteto/status/2137630422595231887), S16 [structural enforcement](https://github.com/cursor/plugins/blob/main/pstack/skills/principle-encode-lessons-in-structure/SKILL.md)
- S25 [decision calibration](https://github.com/milesdeutscher/3-skills-2027/tree/main/skills/design-principles), S26 [project records](https://github.com/frankchu91/elemental-agent-skills/tree/main/skills/design-principles)
