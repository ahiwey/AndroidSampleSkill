# Integration Rules

## Source and compatibility

- Confirm the exact feature, repo and target architecture. Complete source apps are appropriate when the user wants a full flow; use the smallest dependency closure that preserves it. Evaluate Kotlin/Java, layout binding, AndroidX, minimum API, resources and tools against current project compatibility. A Compose or legacy view-binding source needs adaptation when the target uses XML/ViewBinding. Request agreement if that requires an architectural or dependency change.
- For named sources, inspect their revision, code organization, actual demo or app flow, dependencies and license. For open selection, compare enough viable candidates by relevance, compatibility, license, maintenance and removal cost. Record stars/publication only if they are part of the requested decision or source record.
- Check licenses and notices for code and separately for bundled images/fonts/media. Use only rights-compatible sources and preserve required notices. If code licenses or asset reuse are unclear, omit or replace the affected materials with licensed resources, or request a decision if the prerequisite is essential. Scan dependency purpose, Maven coordinates, maintenance status and license. Reuse current dependencies first.
- When the confirmed scope includes a numeric target, count actual unique reachable paths, assets or required dependencies and report gaps. Do not generate filler pages, duplicate guard sites, unused resources or unnecessary dependencies to meet a target.

## Target mapping and approval

- Map source screen and behavior to the target host, meaningful entry, outcomes, and cut decisions. Estimate changed app files, new packages/resources, relationships to existing routes, and removable points. Isolate the imported subset in the target's source roots with cohesive feature packages and resource aliases; check collisions across flavors/themes and retain the existing names.
- Keep manifest changes scoped. Newly internal Activities use `android:exported="false"`; ask for approval before new dangerous permissions, exported components, deep links, providers, services, receivers, launcher or global security changes if the project requires it. Add scoped rules for actual reflected or serialized models and resolved dependencies, and check Release behavior where warranted. New repositories, plugins and external dependencies follow the target approval boundary.
- If the confirmed rollout uses an `Application` switch, reuse the project's mechanism or use the approved new method such as `isInsertQcEnabled()`. Keep gate checks near distinct, meaningful entry paths. Preserve the original behavior when off and demonstrate normal reachability and behavior when on. No dead branches, hidden review-dependent behavior or artificial duplication.
- For the Insert qc workflow, mark changed Kotlin/Java/Gradle blocks using `// Insert qc start` and `// Insert qc end`, XML sections with `<!-- Insert qc start -->` / `<!-- Insert qc end -->`, and use the native syntax for resource and R8 files. Group entries into marked sections when an inline comment is unsafe. Document per-source packages, suffixes, entry points, deps and removal steps in `docs/insert_qc_sources.md`.

## Verification

Check the target's real production routing, both flag states when used, resource IDs and variants, permission behavior, dependency references, license notices and removability. Reuse the project naming, RTL and language conventions. If the accepted plan requires release or device proof, keep static, build, package and runtime evidence distinct. Verify that after documented removal the target has no leftover branch, shared callback, merged manifest or keep rule referring to the feature.
