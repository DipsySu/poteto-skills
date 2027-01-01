# poteto-skills build spec (shared by all CLIs working on this repo)

Read `research/NOTES.md` first, and the verbatim upstream skills in `research/upstream/`. Every skill here must trace back to a source ID in NOTES.md.

## Ground rules
- Python 3.13 **stdlib only** and bash. No pip installs and no network in skill scripts, except the curator, which may use `curl`. Java/TLA+ is NOT installed on this box.
- Do NOT touch anything outside `/home/box/developer/poteto-skills`. Never touch `/home/box/developer/pay-module`, Docker, `~/.claude`, or `~/.cursor` (install.sh writes there only when a human runs it).
- Do not push and do not add git remotes.
- The box is shared and short on memory (16G total, about 4G free, no swap). Run nothing heavy and nothing in parallel. Kill any server you start.
- Skills are prose, which is layer 3 of the pyramid. Each skill's job is to push its *output* up the pyramid: generate scripts, lints, tests, and types, not more prose.
- Write agent-facing prose: short, imperative, no filler, real commands. English. References may be in the user's language; SKILL.md stays English, except for quoted trigger phrases in the description, and must be usable without the references.

## Layout
```
skills/<name>/SKILL.md        # YAML frontmatter: name (== dir name), description (what + when, incl. "/<name>"), then body
skills/<name>/scripts/*       # executable (chmod +x), shebang, `--help` works and exits 0, JSON output where useful
skills/<name>/references/*    # optional templates
install.sh                    # installs to ~/.claude/skills/<name> and ~/.cursor/skills/<name> (symlink by default, --copy option, --target claude|cursor|codex|both where both means Claude Code and Cursor, --project DIR to install into DIR/.claude/skills + DIR/.cursor/skills, --uninstall, --dry-run). --target codex writes $CODEX_HOME/skills (default ~/.codex/skills), or DIR/.agents/skills with --project DIR. --decisions-only limits either action to the three project skills. Must not touch other existing dirs (e.g. ~/.claude/skills/synced).
README.md, MAPPING.md (skill -> source table), CHANGELOG.md (Keep a Changelog style)
examples/todo-app/            # example repo (its own nested git repo, history included)
scripts/run-examples.sh       # runs every skill's helper(s) for real against a scratch copy of examples/todo-app; keeps new raw reports in ignored artifacts/examples/
scripts/verify.sh             # self-check, see below
```

## Skills and the script contracts they need

1. **create-verification-skill** (S4, S13)
   - `scripts/scan_repo.py REPO [--json]`: inventory of language, build/test commands, launch candidates (servers/CLIs with ports), HTTP routes, CLI subcommands, existing skill dirs. Heuristics for Python, Node, Go, and Make are fine.
   - `scripts/scaffold.py REPO --app NAME [--skills-dir .claude/skills]`: writes `verify-NAME/SKILL.md` (frontmatter + Launch/Doctor/Drive/Evidence/Cleanup/Helpers sections), `verify-NAME/features/README.md` and one file per detected feature, using the 4 H2s in order (`Sub-features`, `How to get to it (user POV)`, `Driving it with <harness>`, `Gotchas`), plus `verify-NAME/scripts/control.sh` (subcommands launch|doctor|drive|evidence|cleanup; pid file; kill only its own pid; evidence under `artifacts/verify/<run-id>/`). Unknown values become `TODO(verify):` markers.
   - `scripts/check_verify_skill.py SKILL_DIR`: fails when frontmatter is missing, a section is missing, a feature file has the wrong H2 order, the index links are dead, a `TODO(verify)` remains, or a script isn't executable.
   - SKILL.md body: interview the repo → scaffold → replace every TODO with real commands → **prove end to end once** (launch → doctor → drive one feature → evidence → cleanup) → check_verify_skill must pass.
2. **maintain-verification-skill** (S5)
   - `scripts/drift_check.py SKILL_DIR --repo REPO [--json]`: index hygiene (missing/extra/dead entries), H2 contract, routes/commands present in source but absent from the map (missing) and present in the map but absent from source (dead). Exit 1 on drift.
   - Body: outcomes clean|changed|blocked, edit scope, a live pass that is required even when the source looks clean, and triage (doc drift / harness gap / product gap).
3. **correct** (S7, S15, S16)
   - `scripts/mine_mistakes.py REPO [--since DATE] [--feedback FILE...] [--json]`: reads git log (reverts, fix commits, messages), optional review-comment JSON/markdown, and AGENTS.md. Groups items into classes by keyword/path signatures, keeps classes with count >= 2, and prints the evidence (commit shas, comment ids).
   - `scripts/patlint.py --rules RULES.json [--baseline BASELINE.json] [--update-baseline] PATHS...`: a generic deterministic lint. Each rule has id, regex, include globs, and a message that **names the fix**. Ratchet mode fails only when a change adds new violations. Inline exceptions use `patlint: allow <id> reason=... expires=YYYY-MM-DD approved-by=...`, and expired exceptions fail.
   - `scripts/rule_table.py check AGENTS.md`: parses the `| Rule | Enforced by |` table and flags rows enforced only by prose/docs.
   - Body: the pyramid levels (architecture > types > lint naming the fix > test > docs last), prove each check fails on a real past mistake, keep the rule table, and the reply format.
4. **feedback-to-architecture** (S1 project prompt, S7, S8)
   - `scripts/collect_feedback.py --repo REPO [--pr-comments JSON] [--chat MD] [--out feedback.json]`: normalizes PR review comments (the `gh api` JSON shape: body/path/line/user), commit-history signals, and chat markdown into one list with a source for every item.
   - `scripts/plan.py feedback.json --out-dir DIR`: clusters items into themes and writes `REFACTOR_PLAN.md` (per theme: evidence, pyramid level chosen, target design, steps, proof) and `lint-rules.json` (patlint format) for themes that can be linted.
   - Body: how to fetch PR comments with `gh` (read-only), and how to run patlint with the generated rules to prove the rule fires on the real past mistake.
5. **architect** (S8): body only, plus `scripts/sketch_check.py SKETCH.md`, which checks for >= 2 structurally distinct candidates, a red-flags screen, and a synthesis decision.
6. **sharpen** (S9, S10; also covers in-your-own-words): body only, plus `scripts/brief.py "task"`, which writes a brief template (in-your-own-words restatement, expert approach, over/under-spec, outside check).
7. **formal-verification** (S2, S6): body covers target choice, tool choice (TLA+ default for orderings; Kani for Rust; generated inputs when no verifier), able-to-fail, and findings-stay-findings. Ships `scripts/bounded_check.py MODEL.py`, a stdlib explicit-state model checker. MODEL.py defines `init()`, `actions(state) -> [(name, next_state)]`, and `invariants = {name: fn}`. It does BFS to depth N and prints a counterexample trace on violation. `scripts/tla_available.sh` reports whether java + tla2tools are present.
8. **curator** (manager). Researches the latest practice on coding-agent reliability, pstack, the inverted pyramid, verification skills, feature maps, formal verification, and agent-friendly architecture, then iterates this collection.
   - `scripts/upstream_diff.sh`: sparse-clones/pulls cursor/plugins pstack into a cache dir (`$POTETO_CACHE`, default `~/.cache/poteto-skills`), diffs it against `research/upstream/`, and lists new/changed upstream skills with GitHub URLs.
   - `scripts/curate.sh [--propose|--apply] [--offline]`: the cron entry. It (1) runs upstream_diff, (2) optionally runs headless `claude -p --model opus --effort max` with `references/curator-prompt.md` to web-search X/GitHub/blogs/papers/docs and write `proposals/YYYY-MM-DD.md` (every item with a source URL, a pyramid level, and a proposed change), (3) in `--apply` mode makes the change on a local branch `curator/YYYY-MM-DD`, runs `scripts/verify.sh`, appends to CHANGELOG.md, and commits only if verify passes. It never pushes. It logs to `logs/curator/`. `--offline` skips the LLM step (used in tests).
   - `references/curator-prompt.md`: a paragraph that works as a scheduled-routine prompt.
   - Body: the cadence (daily propose, weekly apply), the source list, and the acceptance bar (a real fetched URL; a change that improves determinism beats more prose).
9. **design-principles** (S16, S24–S26). Check decisions against held-out labels, grouped by kind and source. Keep unresolved decisions open when the user is away.
   - `scripts/replay.py PREDICTIONS.csv LABELS.csv [--events FILE] [--min-correct N] [--max-wrong N]` reads `case,choice,rule` and `case,kind,choice[,source]`. Record labels in confirmation order. Sources are human, history, draft or unspecified. Q numbers take A/B only. L numbers predict kept and take kept/overruled. Legacy IDs support ? or ？ for abstention in predictions. Output includes historical totals, `human_confirmed`, `misses` and `delegation.by_kind`. Only human questions can add correct predictions toward asking, with kept calls separate. Explicit events use `after_case,kind,event[,sequence]` in the adjacent delegation.csv or an explicit file. For successive changes at the same anchor, number the batches from zero without gaps. A refusal, withdrawal or overrule during delegation restarts the category. The default threshold of 10 correct and at most one wrong permits asking only. Exit 0 for agreement, 1 for a miss or abstention, 2 for invalid data.
   - Body: where `PRINCIPLES.md` lives and the shape of a rule, learning rules from older decisions and testing them on held-back ones, making and logging a call, asking without blocking (inbox entry and frozen prediction), replay by source, and the threshold for proposing delegation.
10. **project-goals** (S24–S27). Score outcomes, drivers and guardrails from a measured snapshot. Identify missing targets separately from missing observations.
    - `scripts/score_goals.py GOALS.md OBSERVATIONS.csv`: reads the one table between `<!-- goals -->` and `<!-- /goals -->` (ID, Role, Parent, Metric, Unit, Baseline, Target, Measure) and `id,value,unit` rows. Target is `?`, `<=N` or `>=N`, and a full-width `？` reads as `?`. A literal pipe inside a cell is written `\|`. Baseline is recorded, never compared. Status is guardrail_breach, missed, incomplete or met, in that priority. Exit 0 met, 1 otherwise, 2 malformed input.
    - Body: where `GOALS.md` lives, outcomes, drivers and guardrails, baseline before target, the scored table, reading `missing` and `has_guardrail`, and asking for targets without blocking.
11. **empirical-research** (S17, S24–S27). Evaluate matched trials against a predeclared gain and error bound. For repeated latency runs, separate first and subsequent events and check sensitivity to each run.
    - `scripts/paired.py RUNS.csv --pairs N --direction lower|higher --min-gain G --noise E`: reads `pair,baseline,candidate` rows. supported when the worst gain minus E reaches G, below_target when the best gain plus E stays under G, otherwise inconclusive. Exit 0 supported, 1 otherwise, 2 invalid.
    - `scripts/series.py SERIES.csv --unit U [--runs N] [--value COL] [--limit COL]`: reads `run,ordinal,value,limit` rows and allows extra columns. Reports pooled, first and later events against their own limits, nearest-rank P95 per run and with each run left out. `--unit` is echoed, not checked. Exit 0 report, 2 invalid.
    - Numbers in `score_goals.py`, `paired.py` and `series.py`: cells are parsed with `decimal.Decimal` and compared exactly. Any Unicode decimal digits, full-width included, are read at face value. `paired.py` and `series.py` print floats and reject values outside float range, so a printed value can round while the verdict stays exact. `score_goals.py` echoes each cell as written and accepts any finite decimal.
    - Body: effort matched to the cost of undoing, reject on a conflict with a confirmed rule or agreed guardrail before testing, a claim that could lose, isolated checks, the paired screen and its limits, adopt, reject or test next, and proposing amendments to principles or goals.

## Decision skill trials
Use `evals/run.py prepare`, `capture`, `score` and `compare` to stage matched two-turn projects and assess artifacts and replies. Release the second prompt only after the first snapshot. Require a matching review with evidence before a trial can pass. CI checks the evaluator offline. Model execution is a separate, operator-controlled step.

## Example repo `examples/todo-app`
A small Python stdlib app with an HTTP JSON API (`python -m todo serve --port N --data DIR`, routes GET /health, GET/POST /todos, POST /todos/<id>/done, DELETE /todos/<id>), a CLI (`python -m todo add|list|done|rm`), JSON-file storage, a state machine for todo status (open -> done -> archived), and unittest tests (`python -m unittest`). Its own git history should contain realistic, repeated mistakes for /correct and feedback-to-architecture to find: at least 2 commits that write the JSON file directly instead of through `store.py`, a revert, and "fix:" commits. Add `review-comments.json` (gh api shape) and `chat-feedback.md` complaining about the same classes. AGENTS.md has a rule table with one rule enforced only by prose.

## scripts/verify.sh
Check frontmatter, executable scripts and help, first-party Python and shell syntax, mapping and docs, prose budgets, isolated installation, the example app and offline regression tests. Use Git's tracked and nonignored new files, with an export fallback and explicit exclusions for generated files, logs, nested checkouts and symlinks. Check the saved example summary and receipt for input and assertion drift. With `--run-examples`, also execute every skill in isolation and compare live logs and results. With `--refresh-examples`, publish the two records after passing the full gate. Print a PASS/FAIL table and exit nonzero on any failure. GitHub Actions runs the live check on pushes and pull requests.
