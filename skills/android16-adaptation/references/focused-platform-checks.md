# Android 16 implementation by surface

Use only the sections that match the confirmed scope. [Implementation baseline](implementation-baseline.md) defines baseline evidence and [official baseline](official-baseline.md) lists version and policy sources.

### Dependency and SDK preflight

Before implementation, read [library and SDK recipes](library-and-sdk-recipes.md). Inventory resolved AAR/JAR/native dependencies and SDK sources, inspect the bundled candidate catalog, then decide KEEP / REPLACE / REBUILD_FROM_SOURCE / PATCH_SDK_SOURCE from concrete evidence. Never copy a known-case binary or SDK patch solely by filename. The catalog, candidate AAR, reproduction script and BLE state/event recipe are reusable inputs with explicit applicability and verification limits.

### Build baseline

- Set the application module to `compileSdk 36` and `targetSdk 36` only when in scope.
- Use at least AGP 8.9.1 for API 36. AGP 8.9 uses Gradle 8.11.1 and JDK 17; re-verify before editing.
- Preserve minSdk, bytecode target, applicationId, signing, versioning, database schema, external APIs, protocol fields, and command timing unless explicitly authorized.
- Do not bundle Kotlin 2, AGP 9, broad dependency modernization, or library-module SDK unification into this migration.
- Inspect resolved dependency versions before upgrading only the libraries needed for compatibility.

### Edge-to-edge

- Treat edge-to-edge as mandatory for target 36 on Android 16; remove reliance on opt-out flags.
- Use AndroidX APIs appropriate to XML/View, Compose, or hybrid UI.
- Handle status bars, navigation bars, display cutout, IME, and relevant side/system-gesture insets separately.
- Base padding/margin updates on captured initial values so repeated inset dispatch is idempotent.
- Do not unconditionally consume root insets. Audit dialogs, sheets, WebView, camera/crop, map, video, lists, and activities outside the shared base.
- Validate gesture and three-button navigation, light/dark themes, cutouts, and input screens.
- Input forms must keep focused fields and submit actions reachable with the IME visible; use scrolling when padding alone is insufficient. Include standalone crop/action-bar and health-privacy pages outside the shared base. Preserve system-bar contrast when themes change. Follow project RTL rules; physical left/right cutout insets describe screen edges and are not business-direction exceptions.

### Predictive back

- Replace business reliance on `onBackPressed()`, `KEYCODE_BACK`, and permanent top-level interception with supported AndroidX/platform callbacks.
- Preserve page semantics for editing, WebView history, dialogs, selection modes, transfers, upgrades, payments, recordings, and destructive work.
- Keep callback enablement lifecycle- and state-aware.
- Do not use an application-wide opt-out as completion. A component-level temporary opt-out needs an owner, reason, evidence, and removal date.
- Baseline acceptance preserves navigation and critical-work semantics. Full progress-driven back animations are subsequent UX work unless requested. Classify residual key listeners by their real dialog/popup caller; a symbol hit or a helper merely named `onBackPressed` is not itself a migration defect.

### Conditional platform surfaces

- **Background work**: audit WorkManager, JobScheduler, alarms, download jobs, fixed-rate executors, services, quotas, stop reasons, restart, Doze, and standby buckets. Change `REPLACE` to `UPDATE` only when repeated periodic scheduling must preserve its cycle.
- **BLE**: if bonding is used, model `ACTION_KEY_MISSING`, `ACTION_ENCRYPTION_CHANGE`, OEM fallback, system pairing UI, and recovery as a state/event/expected-action matrix before editing. Persist recovery by normalized device address where automatic reconnect survives process recreation; cancel queued retries, guard actual BLE/pairing/SPP entries and retain an explicit user recovery path. Inspect failure-before-broadcast ordering separately. Do not alter device protocols or association models without authorization.
- **Local network**: find sockets, LAN HTTP, mDNS/SSDP/NSD, hotspots, native networking, and WebView LAN traffic. Exercise the Android 16 compat flag and handle denial/revocation/socket errors accurately. Do not predeclare a future-platform permission without official support for the target.
- **Health**: map legacy sensor permissions to granular health permissions where applicable; align rationale activity, privacy policy, and store declarations. Test partial grant, denial, revocation, and reauthorization.
- **Intent security**: audit exported components, deep links, nested intents, URI grants, FileProvider, PendingIntent mutability, missing actions, and explicit-intent/filter matching. Do not disable launch security protection to hide failures.
- **Media/text/accessibility**: cover selected-photo access, app-owned photos, MediaStore version assumptions, camera/crop/share, high-glyph languages, RTL, deprecated announcement APIs, and themed icon rendering when used.
- **Platform internals**: audit cross-process ordered-broadcast priority assumptions, hidden/non-SDK reflection, ART-sensitive frameworks, virtual displays, and native/GPU vendor dependencies when present.

### 16 KB native libraries

- Always audit final APK/AAB if any direct or transitive `.so` exists; source-tree checks are insufficient.
- Inventory every delivered ABI; apply 16 KB ELF acceptance to `arm64-v8a` / `x86_64`. Check final APK ZIP alignment, AAB metadata and in-scope 16 KB runtime loading separately.
- Preserve `armeabi-v7a` at its existing support baseline. A 4 KB ARMv7 `.so` alone is not a warning or blocker: do not request replacements, waivers or repeat reminders. Only report actual runtime failures, reduced coverage or an explicitly stricter user contract.
- Use `scripts/inspect-native.py` for baseline LOAD/hash inspection; release mode additionally checks RELRO. A LOAD pass does not prove complete native compatibility or Play approval. Preserve known 64-bit risks in the evidence.
- Rebuild owned native code with a supported toolchain or obtain compatible prebuilts from the supplier. Without source, do not claim Gradle flags or binary patching as a formal fix.
- Do not silently remove 32-bit or 64-bit ABIs; changing device coverage is a release decision.
- Compatibility mode is not formal acceptance. A demonstrated incompatible in-scope 64-bit library blocks full native/release acceptance; the accepted legacy ARMv7 baseline does not. Distinguish scoped baseline completion from complete release readiness.

### Temporary large-screen strategy

- On phone/tablet apps, audit ignored orientation, resizability, and aspect-ratio restrictions at `sw600dp` and above.
- If full adaptive layouts are out of scope, a temporary restricted-resizability compatibility property may be used only with explicit scope, merged-manifest proof, owner, and removal deadline.
- Do not present this as Stage B completion; the escape hatch no longer applies when targeting API 37.

## Foldables and tablets (Stage B)

- Inventory reachable pages from manifests, navigation, routes, and callers; separate unreachable/generated components.
- Prioritize launch/auth/home, critical account/device/payment/transfer flows, details/charts/editing, media/chat/WebView, then low-frequency settings/help.
- Use current window size and adaptive size classes, not physical display metrics or device models.
- First achieve no clipping, distortion, inaccessible controls, or lost scrolling; then add constrained content widths or useful list-detail panes.
- Recompute custom drawing after size changes and account for hinges/safe areas.
- Preserve UI and long-running task state across rotation, fold/unfold, split screen, freeform resize, and recreation. Avoid duplicate submissions and restarted transfers.
- Remove the application-level compatibility property when core paths pass; component-level exceptions need owners and deadlines.

## Google Fit retirement

Run this work only when dependencies, OAuth scopes, APIs, stored keys, or server fields prove Google Fit is used.

A legacy class name, commented Fit calls or a residual dependency does not prove an active Fit data path. If the reachable implementation already uses Health Connect, record the remaining dependency cleanup separately; do not force another migration or rename historical keys.

- Inventory data types, scopes, subscriptions, history, server exchange, time zones, deletion, and source identity.
- Introduce an adapter boundary and define Health Connect mapping and deduplication before changing the source.
- Preserve historical preference/database/server keys unless a separately authorized schema or protocol migration exists.
- Prefer a feature flag and staged rollout; avoid combining the first target-36 release with a health-data-source cutover.
- If unused, record dependency, source, manifest, and OAuth evidence for `NOT_APPLICABLE`.
