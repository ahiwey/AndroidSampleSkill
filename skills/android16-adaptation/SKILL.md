---
name: android16-adaptation
description: Audit, implement or verify Android 16 (API 36) compatibility, target-36 upgrades and 16 KB Android release readiness. Use for completion checks and Android 16-specific behavior changes. Routine insets, back navigation and adaptive-layout fixes outside that scope follow the project's normal UI workflow.
---

# Android 16 Adaptation

- **One compatibility issue or completion question:** inspect the relevant code, resolved dependencies, or existing artifact. Use the applicable baseline criteria for a completion question. Keep analysis read-only unless the user authorizes changes or tests.
- **API 36 implementation:** use [implementation baseline](references/implementation-baseline.md) to cover applicable app surfaces. Preserve the current product type, behaviors, build and data contracts unless the confirmed scope changes them.
- **Release readiness:** evaluate the intended final APK/AAB, relevant devices and business flows, and applicable Play submission and rollout gates. Recheck date-sensitive policy and tool minimums in [official baseline](references/official-baseline.md).

Start with the actual app module, variant, effective SDK settings and the affected surface. A broad baseline or release audit can run the read-only scanner below, or use the relevant sections of [audit checklist](references/audit-checklist.md) when PowerShell is unavailable. A bounded question can go straight to the affected code or artifact.

```powershell
.\scripts\audit-android16.ps1 -ProjectRoot <PROJECT_ROOT> -AppModule <APP_MODULE>
```

Read [platform implementation](references/focused-platform-checks.md) only for touched surfaces: build/SDK, insets, predictive back, background work, BLE, LAN, health, intents, native libraries or large screens. For changes that depend on vendor/native artifacts or SDK sources, use [library and SDK recipes](references/library-and-sdk-recipes.md). Full adaptive layouts and Google Fit retirement have their own scope and evidence.

For each applicable surface record the evidence and status: `MUST_FIX`, `CONDITIONAL`, `NOT_APPLICABLE`, `DONE`, `BLOCKED`, or `NOT_VERIFIED`. Static search hits are leads. Confirm what the current variant and real runtime path use. If any direct or transitive `.so` is delivered, inspect the matching final APK/AAB or record that native release acceptance is pending. Keep delivered ABIs; existing 4 KB ARMv7 alone does not block the baseline. ELF, APK ZIP alignment, bundle metadata and 16 KB runtime loading are separate checks.

Use [verification and release](references/verification-and-release.md) to select the narrowest checks. Keep source/static, build/package, emulator, physical device, manual business and external evidence distinct. Reuse matches to the current final source or artifact. An existing test, synthetic BLE state, or dispatcher invocation does not establish real device behavior. Follow the project's visual/device authorization and build rules before running tools.

Use [report template](references/report-template.md) for a full completion/release report. State what was evaluated, baseline status, submission blockers, and remaining unverified coverage separately. Update the applicable existing project adaptation document when delivering in scope. Create a new report document only when requested or a destination was authorized. If a tester handoff is requested or useful during handoff, offer the normal (30–40) or enhanced (over 100) checklist after implementation and proportional verification; if already chosen, use [checklist generation](references/test-checklist-generation.md) directly. Initialize manual cases as `NOT_RUN` and missing prerequisites as `BLOCKED`.
