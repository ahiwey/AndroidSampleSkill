---
name: optimize-agent-workflow
description: Diagnose agent-workflow inefficiency from task evidence and improve prompts, rules or skills. Use for a single workflow incident, recurring agent rework, or an explicit cross-task process audit. An ordinary product review or one-off coding request follows its own workflow.
---

# Optimize Agent Workflow

## Choose the sample

- **One known case or friction point.** Start from the named chat, artifacts, or rule and the acceptance signal. Read the smallest evidence needed to establish what happened. Report the observation, likely cause, smallest correction and one verification step. Skip a history inventory, measurement table and prompt templates unless the question needs them.
- **Recurring issue or broad audit.** Start from existing task summaries and a bounded sample. Up to 14 days or 20 substantive tasks is a starting point when the user supplied no boundary. Aggregate dates, status, duration and tool failures in the tool call. Read full turns only when a correction, failure, outlier or missing evidence affects the conclusion.

Exclude idle or unfinished tasks from comparable outcomes. Rereads, tool failures and elapsed time require context: a no-match search can be expected, and planned confirmation, changed scope, or a new request is not rework. A missed existing requirement or acceptance criterion is rework. Distinguish direct evidence, inference and unverified questions. Report token counts only if the environment exposes reliable task-level usage.

## Diagnose and apply

Compare the evidence to the active prompt, rules, tools and skill entry points. Find the decision that caused duplicate searches or builds, excess waiting, incorrect validation, or a second pass. Prefer tightening an existing trigger or step. Ask only when missing information changes the proposed fix. Preserve project facts in project rules or `MEMORY.md`, not in reusable skills.

Before a write, name the files, purpose and verification. Apply only approved changes within project boundaries. If evidence is weak, test a reversible candidate before creating a permanent rule. Use the same model, reasoning level, input, rules and permissions to compare current skill, candidate skill and no skill when measuring a trigger or core workflow. Include a reproduced failure and a held-out routine case; check acceptance as well as time, reads or retries. A format score or changed model alone is not evidence of behavioral improvement.

If changing agent root or project rules, synchronize reusable changes to the canonical AndroidEasyRules template and applicable focused rule when its source is available. Keep private paths, brands and product behavior local. For rule-pack changes run its validator and a representative importer `--dry-run --strict`; use the project's required grade. Without the rule pack, restrict the edit to available authorized sources and report the gap. An installed cache can be overwritten by updates.

For an approved skill change, use the `skill-creator` workflow under the authorized `AndroidSampleSkill/skills/<skill-name>/` source. Run `quick_validate.py`, check referenced files and use relevant tests or replay cases. Refresh discoverability metadata or the repository index only if the change affects them. Package installation, commit and publication follow the user's authorization.

## Verify and report

Use the smallest check that covers the fix; rules-only edits do not need an Android build. Report the evidence, changes, actual checks and remaining decisions. For cross-task or recurring audits, use [measurement loop](references/measurement-loop.md) to select the few measures that decide whether to keep the change. Record the baseline or evidence gap, collection method and comparison window. Include updated prompt examples only when they support the requested result.
