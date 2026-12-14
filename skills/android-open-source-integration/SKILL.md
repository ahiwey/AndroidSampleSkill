---
name: android-open-source-integration
description: Evaluate and integrate a named or requested open-source Android app or feature into an existing Android app. Use for source selection, licensing and a reachable, removable integration of third-party code and assets.
---

# Android Open-Source Integration

1. Identify the requested source, target feature, entry path and scope. If the user supplied a source, check it directly. If they asked for options, evaluate enough candidates to support a decision, with links to current license and revision evidence. Use [integration rules](references/integration_rules.md) for compatibility and license checks; read [report templates](references/output_templates.md) when preparing a plan or handoff.
2. Before editing, map the relevant target entry points, source subset, assets, dependencies, manifest and effective Release rules. Follow the project confirmation boundary and reuse already approved source/scope. List only meaningful pages, resources, dependencies and switch sites that the requested feature needs. Apply any explicit size or source-count targets during planning.
3. Integrate real reachable paths. Preserve the target structure and naming, reuse compatible existing dependencies, and keep the imported feature removable. Use the target's existing feature toggle if the scope calls for gating; use a named `Application` switch and `Insert qc start` / `Insert qc end` markers when specified by the project or the confirmed plan. Show where the feature is reachable with the toggle enabled and what happens when it is disabled.
4. Record source revision, applicable licenses/attribution, asset ownership, imported subset, actual entry points, and removal steps in the project's agreed source record (for the Insert qc workflow, `docs/insert_qc_sources.md`). Check production entry wiring, scoped packages/resources/dependencies, manifest, R8 rules and removability. Build or run only as required and authorized by the target project.
