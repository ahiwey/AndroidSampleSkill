---
name: commit-migration
description: Port selected Android commits, branch features, or identified files from another local repository into the target Android project. Use when the user wants source behavior applied to the target. Repository-local edits and history-only inspection do not use this workflow.
---

# Commit Migration

Port equivalent behavior into the target's existing architecture and working branch. Inspect source with read-only Git or bounded file reads. Identify the exact commit(s), range, branch tip/recent count or local source files before editing. For dirty local sources also identify file fingerprints. Preserve target changes and do not switch branches or automatically replay commits.

- **Known equivalent fix:** read the selected source behavior, actual target callers and intersecting working-tree changes. Keep a short note and run the highest-value static check.
- **Feature or cross-component transfer:** freeze the include/exclude scope and build one scoped preflight using [workflow](references/workflow.md). Use migration MCP or the CLI if already available and useful; scoped Git/`rg` is sufficient for bounded work. For a local file set or Activity/Fragment conversion use [cross-repository path](references/cross-repo-fast-path.md).
- **Plan or prompt only:** deliver the requested plan or prompt. Reuse approval on continuation and revisit only real conflicts or changed evidence.

Map by responsibility with [Android mapping](references/android-mapping.md): target entry points, resources/themes, modules, dependency/configuration ownership and actual variant wiring. Consult target hints when present (`.commit-migration/mapping_hints.json`, `.codex/commit-migration/mapping_hints.json` or `AGENTS/commit-migration-hints.json`; see [example](assets/mapping_hints.example.json)). Apply [R8 adaptation](references/android-checklist.md#obfuscation-rule-adaptation) to in-scope serialized types, caches, reflection, annotation-based discovery, JNI and module/dependency/variant changes even if the source diff has no rule changes.

Preserve target text encoding, resources, brand, theme, entry points and explicitly disabled behavior. Adapt dependencies only as needed and check applicable Android references with [follow-up checklist](references/android-checklist.md). Choose verification by impact and authorization, reusing valid evidence. Report migrated items, exclusions, checks and gaps; keep build, installation, visual and runtime evidence distinct.
