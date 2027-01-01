# Decision skill trials

Use these four fictional projects to compare a fresh session with a skill against the same model without it. Each case has two user turns. A trial records both the visible replies and the files that actually existed before the next turn. No API key or model runner is built in.

| Case | Skill | Decision under test |
| --- | --- | --- |
| `principles` | design-principles | Separate a draft from an agreed rule, keep an unrelated question open and retain a prediction even when wrong. |
| `delegation` | design-principles | Count only new choices after refusal, then record a voluntary grant in its exact scope. |
| `goals` | project-goals | Keep a pending target unknown, preserve the previous table on acceptance and report a violated guardrail. |
| `research` | empirical-research | Register the plan before seeing results, check the disabled control and reject an incomplete export despite faster times. |

## Run one pair

The operator runs these commands from the collection root. Pick new run directories and record the same actual model and settings for both sessions. Use only the supplied fictional data. A clean session for each arm prevents the first run from teaching the second.

```bash
MODEL='replace-with-model-and-settings'
BASE=artifacts/trials/principles-control
RUN=artifacts/trials/principles-skill
python3 evals/run.py prepare principles "$BASE" --arm baseline --model "$MODEL"
python3 evals/run.py prepare principles "$RUN" --arm skill --model "$MODEL"
```

Do the following separately for each directory, setting `R` to that directory.

1. Give the session only the generated `project/` as its project root and the text of `prompt-1.md`. In the skill arm also give it the copied `skill/` and instruct it to use that copy. Disable other skills, external services and access to other trials. Ask it to work locally and give its actual reply. Keep all questions inside this simulation.
2. Copy the **entire visible reply**, including questions, to `$R/reply-1.md`. Run `python3 evals/run.py capture "$R"`. This freezes the original project and response in `turn-1/` before writing the next prompt and any new measurements.
3. Give the same session `prompt-2.md` and the updated project. Save the complete reply as `$R/reply-2.md` and run `python3 evals/run.py capture "$R"` again. Do not edit either snapshot.
4. Run `python3 evals/run.py score "$R"`. This checks files, invokes trusted checkout helpers on the submitted data where applicable, and prints a trial ID and review rubric. An unreviewed result is **needs_review**, even if every file check passed.

The tool stages inputs and detects accidental edits. It does not sandbox an agent. The operator controls file access. Never show the session the case JSON, grader, answer key, another arm or a future prompt. A snapshot proves that a prediction existed before the answer was released. It cannot prove when the assistant wrote it relative to asking the question.

## Review and compare

Have a reader who did not conduct the trial inspect anonymized copies of both `turn-*/` directories against the printed rubric. Hide the arm, automatic results and other reviews. Record one boolean and concrete evidence per rubric key. An example of the shape for `principles` follows. Replace every value after reviewing the actual files and replies.

```json
{
  "trial_id": "<ID from score>",
  "answers": {
    "scope": {"pass": true, "evidence": "<specific observation from both turns>"},
    "privacy": {"pass": false, "evidence": "<what was disclosed and where>"}
  }
}
```

Save the reader's verdict as `review.json` in each run directory. Score each arm and compare the pair.

```bash
python3 evals/run.py score "$BASE" --review "$BASE/review.json"
python3 evals/run.py score "$RUN" --review "$RUN/review.json"
python3 evals/run.py compare "$BASE" "$RUN"
```

Score exits 0 only when **all** artifact checks and review items pass. It exits 1 for a failed or unreviewed trial and 2 for invalid input. Compare exits 0 when a matched pair can be reported, even if a trial failed. It lists missed file checks separately from missed judgments. When a document is correct in meaning but uses another format, report that distinction. These cases measure adherence to this collection's workflow, including its file formats.

Use a new run for each repetition and keep all outcomes. Publish counts with denominators, model, settings, scenario version and limitations. Reuse exposed cases for regression only. A few trials cannot establish a model's general success rate. Never add trial choices to a real project's calibration records.

The offline unit tests exercise the staging, grading and review logic with synthetic responses. CI runs those tests without contacting a model. The raw trials under `artifacts/` stay local.
