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

For every question, including follow-ups and delegation requests, follow these steps.

1. Before asking, append `Q<n>`, your prediction (`A` or `B` even without a rule) and rule ID or `none` to `calibration/pending.csv`. Use the header `case,choice,rule`. Hide predictions until answered.
2. Ask in chat and continue work that does not depend on the answer.
3. When finishing, append each unanswered question separately to `DECISION-INBOX.md` at the project root as `## Q<n> · <scope> · open`. Use four [lines](references/DECISION-INBOX.md) named Decide (viable A/B options and costs), Known, Meanwhile (independent work) and Reply (blank). Tell users to message you after editing. Edits alone trigger nothing.

Record the reply, date and scope in the inbox, adding an entry for chat-only questions. Distinguish typed words from selected options. Silence, ambiguity and untouched defaults leave it open. Mark the entry answered only for an explicit choice. Update only the affected project rules and record the judgment replaced.

Across skills, move answered A/B rows unchanged to `calibration/predictions.csv` (`case,choice,rule`). Append the actual choice to `calibration/labels.csv` (`case,kind,choice,source`) with source `human`. For a third option, archive the prediction and reply in `calibration/evidence.md` and disclose the exclusion. Never force it into A/B. Enter logged calls as `L<n>` in both tables. Predict `kept` and label the user's verdict `kept` or `overruled`.

## Calibrate delegation

Use a fresh session blind to held-back outcomes. Supply only rules, evidence available then and A/B options ordered to hide the answer. Keep independently confirmed labels inaccessible until predictions freeze, then copy them to `calibration/labels.csv`. List files read and retain misses. Never send private cases to external services or models. From the project root, set `SKILL_DIR` to this skill's directory.

```bash
python3 "$SKILL_DIR/scripts/replay.py" calibration/predictions.csv calibration/labels.csv
```

Match unique case IDs across [predictions](references/predictions.csv) and [labels](references/labels.csv). Append labels in confirmation order. Number Q/L from 1 without leading zeros. Keep pending cases outside replay. Only historical predictions may abstain (`?`). Date evidence by case in the inbox or `calibration/evidence.md`. Separate explicit choices (`human`), behavior (`history`), proposals or uncommitted work (`draft`) and unknown provenance (`unspecified`, including omitted source columns).

Report correct, wrong, abstained and kept counts with denominators by kind and source. Recheck sources. Flag absent human evidence. Identify case and label authors, prior outcome exposure and evaluator overlap with recorded behavior. Repeat without rules and report the difference. Separate missing context, exceptions and bad rules. Keep exposed cases for regression. Retest revisions on fresh cases.

Only when `eligible_to_ask` is true in `delegation.by_kind` and records agree, show counts since reset and request authority for that kind alone with reporting afterwards. Never repeat pending requests. Defaults require 10 correct human Q predictions and at most one mistake. Count kept calls separately. Only users change thresholds or grant authority.

Replay reads [calibration/delegation.csv](references/delegation.md) beside `predictions.csv` and `labels.csv`. Use `after_case,kind,event`. For multiple changes between labels, use `after_case,kind,event,sequence`. With custom filenames or directories, supply `--events PATH` explicitly. Record consent (`granted`), refusal (`declined`) or withdrawal (`revoked`) after the latest human label in confirmation order. Before labels, start with `START` and `granted`. Number successive batches per anchor from 0 without gaps (default 0), once per kind per batch. Label delegation questions `delegation` (reserved, never a target). Record exactly one explicit target in batch 0. Never infer consent from A/B. Use `revoked` only for an active grant of that kind. Date and scope grants under `## Delegated`. Refusal, withdrawal or an overruled delegated call ends authority and resets that kind's counts. Ask first until explicitly reauthorized.

## Sources

- S24 [Lauren Tan's three skills](https://x.com/poteto/status/2137630422595231887), S16 [structural enforcement](https://github.com/cursor/plugins/blob/main/pstack/skills/principle-encode-lessons-in-structure/SKILL.md)
- S25 [decision calibration](https://github.com/milesdeutscher/3-skills-2027/tree/main/skills/design-principles), S26 [project records](https://github.com/frankchu91/elemental-agent-skills/tree/main/skills/design-principles)
