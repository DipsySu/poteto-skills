# poteto-skills

Agent skills for Claude Code, Cursor and Codex that push their own output up the inverted pyramid. Each skill is prose, but what it leaves behind is a script, a lint rule, a test, a model check, or a type, so the next agent gets a check that fails instead of an instruction it can skip.

Built on [pstack](https://github.com/cursor/plugins/tree/main/pstack) by Lauren Tan ([@poteto](https://x.com/poteto)), MIT licensed. The skills here adapt pstack's ideas in new words and add deterministic helper scripts. See [Credits](#credits).

## The inverted pyramid

From Lauren Tan's [post](https://x.com/poteto/status/2111133080526495985) (S1 in [research/NOTES.md](research/NOTES.md)). Put the most effort into the top layer and the least into the bottom:

1. **Codebase improvements**: architecture, types, invariants, clear boundaries. Agents copy what exists and take the shortest path, so make the easy thing the right thing.
2. **Static analysis**: lint rules, tests, CI, verification (for example TLA+). Cheap, deterministic, run on every change.
3. **Prose**: comments, rules, AGENTS.md, skills. Use it minimally; nothing fails when it is ignored.
4. **Human review**: the hardest layer to scale. Spend it on designing an environment where agents do the right thing by default.

## Skills

| Skill | Use it for | Leaves behind |
|---|---|---|
| [`/design-principles`](skills/design-principles/SKILL.md) | learning recurring tradeoffs and checking delegation | scoped principles, a decision inbox and blind replay by source and kind |
| [`/project-goals`](skills/project-goals/SKILL.md) | defining success across subsystems | per-outcome checks for breaches, missing targets and missing observations |
| [`/empirical-research`](skills/empirical-research/SKILL.md) | deciding whether an idea is worth pursuing | matched gains or first and later event timings, sensitivity and a decision |
| [`/create-verification-skill`](skills/create-verification-skill/SKILL.md) | an app agents can't yet launch, drive, and prove | `verify-<app>/` with asserted HTTP/CLI recipes, write read-backs, and a `control.sh` harness (launch, doctor, drive, evidence, cleanup, prove) |
| [`/maintain-verification-skill`](skills/maintain-verification-skill/SKILL.md) | keeping that map honest, daily | a drift report (exit 1), a live pass, at most one PR |
| [`/correct`](skills/correct/SKILL.md) | mistakes agents repeat | mistake classes from history, `patlint` rules proven on past mistakes, an enforced rule table |
| [`/feedback-to-architecture`](skills/feedback-to-architecture/SKILL.md) | review feedback that keeps coming back | `REFACTOR_PLAN.md` plus lint rules replayed against git history |
| [`/architect`](skills/architect/SKILL.md) | non-trivial design | a checked `SKETCH.md`: two or more distinct candidates, a red-flag screen, a synthesis decision |
| [`/sharpen`](skills/sharpen/SKILL.md) | framing a task before starting (includes in-your-own-words) | a brief with one runnable outside check |
| [`/formal-verification`](skills/formal-verification/SKILL.md) | races, retries, state machines, parsers | a model with a one-command check and mutants that prove it can fail |
| [`/curator`](skills/curator/SKILL.md) | keeping this collection current | dated, sourced proposals and verified local `curator/` branches |

[MAPPING.md](MAPPING.md) maps each skill to its upstream sources and lists every helper script.

## Three project skills

These are independent implementations of [Lauren Tan’s proposal](https://x.com/poteto/status/2137630422595231887). The Chinese examples use a fictional task manager. Can a faster save justify losing a confirmed task?

1. [Write the decision](skills/design-principles/references/PRINCIPLES.md) with its scope and exception. Withhold later choices to test it.
2. [Define success](skills/project-goals/references/GOALS.md) for the user and storage subsystem, including the cost of a lost write.
3. [Test an idea](skills/empirical-research/references/experiment.md) against both. All three pairs improve by 48 ms, yet one confirmed task disappears. Reject early acknowledgement.

When a choice needs the user's judgment, the skills ask in the conversation and leave what is still unanswered in one [decision inbox](skills/design-principles/references/DECISION-INBOX.md). Continue independent checks. Unanswered choices stay open. The skills read replies when invoked and run no background service.

Each skill can run alone. Name the one you want, because Codex 0.180 shows the model skill names without their descriptions by default. In Codex try `$design-principles 根据最近的评审提炼存储取舍，标出还需要我确认的部分`, `$project-goals 定义保存体验和持久化的验收指标`, or `$empirical-research 验证提前确认保存是否值得做`.

### When to ask about delegation

Append explicit answers in confirmation order. Use [the delegation example](skills/design-principles/references/delegation.md) to record a grant, refusal or withdrawal. The replay report separates lifetime totals from current counts. Only confirmed forward questions can add correct predictions. A kept call is separate. A refusal, withdrawal or overruled delegated call restarts that category. Reaching the threshold permits a question only.

[Try the skills with a model](evals/README.md) on fictional projects. The trials record responses and project files before revealing the next turn. They require a separate review of meaning and scope.

## Install

```bash
git clone <this repo> poteto-skills && cd poteto-skills
./install.sh --dry-run            # see what it would do
./install.sh                      # symlink every skill into ~/.claude/skills and ~/.cursor/skills
./install.sh --target codex --decisions-only  # just the three project skills
./install.sh --copy --target claude
./install.sh --project ~/code/app # into ~/code/app/.claude/skills and ~/code/app/.cursor/skills
./install.sh --uninstall          # removes only what install.sh created, in the default targets
./install.sh --uninstall --target codex --decisions-only  # a Codex install needs its own --target
```

`install.sh` only creates, updates, or removes entries named after this collection's skills, and it leaves anything it didn't install alone (for example `~/.claude/skills/synced`). For Codex, use `--target codex` for user skills or add `--project DIR` for `DIR/.agents/skills`. User skills go to `$CODEX_HOME/skills` (default `~/.codex/skills`), the directory Codex's bundled skill-installer also uses. `--uninstall` only looks in the targets you name, so repeat the `--target` and `--project` you installed with. Install the older workflows together. The `feedback-to-architecture` skill reuses `correct`'s scripts, and `maintain-verification-skill` reuses `create-verification-skill`'s.

Requirements: Python 3.11+ (developed on 3.13) using the stdlib only, bash, and git. `gh` is optional, for reading PR comments. The curator also uses `curl` and, for its online steps, the `claude` CLI; panel mode uses the CLIs configured in [panel.json](skills/curator/references/panel.json). TLA+ needs Java and `tla2tools.jar`; without them, `formal-verification` falls back to its stdlib `bounded_check.py`.

## Quick start

```bash
S=~/.claude/skills
python3 $S/correct/scripts/mine_mistakes.py .
python3 $S/create-verification-skill/scripts/scan_repo.py .
python3 $S/create-verification-skill/scripts/scaffold.py . --app myapp
python3 $S/formal-verification/scripts/bounded_check.py $S/formal-verification/references/example_model.py --mutants
```

Then invoke a skill by name in your agent, for example `/correct agents keep writing the data file directly`.

## Layout

```text
skills/<name>/SKILL.md        frontmatter (name, description) + agent-facing body + Sources footer
skills/<name>/scripts/        executable helpers, stdlib Python or bash, all with --help
skills/<name>/references/     templates and worked examples
install.sh                    symlink or copy into Claude Code / Cursor / Codex skill dirs
research/                     NOTES.md (source inventory) and verbatim upstream snapshots
examples/todo-app/            example repo the helpers are exercised against
scripts/verify.sh             the collection's self-check; scripts/run-examples.sh runs every helper for real
scripts/prose_budget.py       SKILL.md word-count ratchet; budgets in scripts/prose-budget.json
```

## Credits

The ideas, structure, and much of the vocabulary come from [pstack](https://github.com/cursor/plugins/tree/main/pstack) by Lauren Tan, © 2026, MIT license ([copy](research/upstream/PSTACK_LICENSE)). Snapshots of the upstream files these skills adapt are kept verbatim in [research/upstream/](research/upstream/) under that license. Each SKILL.md ends with a Sources footer that links the upstream files it draws on. The helper scripts are new to this collection.

## Reproduce the example and checks

```bash
./examples/build-todo-app.sh           # build ignored examples/todo-app/, including its dated git history
./scripts/run-examples.sh             # keep fresh diagnostics under ignored artifacts/examples/
./scripts/verify.sh                   # local checks, unit tests and integrity of saved results
./scripts/verify.sh --run-examples    # CI command, run all eleven skills and compare with saved results
./scripts/verify.sh --refresh-examples  # run the gate and publish the verified summary and receipt
python3 scripts/check_docs.py         # helper paths/flags, links, counts, every source citation
python3 scripts/prose_budget.py       # skill prose budgets and misplaced branch history
```

The docs check reads README.md, MAPPING.md, and first-party `skills/*/SKILL.md`. It checks supported flags using cached, bounded `--help` calls, without executing examples. A skill's explicit `check-docs: readme-avoid` policy keeps README defaults aligned; other supported flags may appear only in README. Generated `verify-*` and vendored `tools/` commands belong to the target app. Source IDs come from NOTES.md; adding a row needs no checker edit, but any explicit source-range claim must be updated too.

The builder uses committed source plus explicit history edits, fixed dates and identity; repeated builds produce the same commit IDs. It refuses a nonempty destination. The outer repo ignores `examples/todo-app/`; no nested `.git` files or gitlinks are stored. Pass a new destination to the builder to make another copy.

The fast check prints `SAVED`. It verifies the assertion lists against a receipt and fingerprints the example runner, helpers, skills, examples, research inputs, README, mapping, changelog, trial guide, installer and the historical review note used by regression tests. This detects drift, but anyone able to change both files can recreate the receipt. Pushes and pull requests therefore run the live gate on Python 3.11 and 3.14. Only one filesystem-dependent case-alias probe may take its documented skip path. The live command compares the other assertions verbatim and leaves tracked files untouched.

When these inputs change, run `./scripts/verify.sh --refresh-examples` and review both `logs/examples/summary.json` and `logs/examples/receipt.json`. The refresh reads fresh assertion lines from every live log and updates the two files only after the checks pass. Existing raw logs and example artifacts under `logs/examples/` are historical. Use the standalone example runner to keep a fresh per-run log and its artifacts for diagnosis. The `--output-dir PATH` option requires a new directory. These local reports can contain absolute paths. The scratch project under `${TMPDIR:-/tmp}` is removed unless you pass `--keep-scratch`.

Syntax checks and executable discovery start from tracked and nonignored new Python and shell files. Standalone exports use a filesystem walk. Both skip root `artifacts/`, `logs/`, generated `examples/todo-app/`, nested checkouts, virtual environments, caches and symlinks. The example suite uses a local upstream fixture and simulated panel commands. It makes no model or network requests. Opening localhost sockets is required and a denied bind fails the check.
