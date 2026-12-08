# zipit roadmap

## Product direction

A safety-conscious ZIP companion for everyday packaging, sharing, inspection and extraction. Optimize the one-command workflow, predictable defaults and recoverability; do not compete with general-purpose archive managers. Preserve the dependency-free ordinary ZIP path and optional encryption backend.

## Previous stable baseline: v1.1.0

Released on `main` at commit `61c564e9cb60195e05e8952f8e61a72ab6d866da`. Includes ZIP creation, listing/checking, non-overwriting batch extraction, saved settings, Windows Send To integration, optional AES-256 AE-2 encryption and broad/large compression confirmation. Windows 11 / Python 3.12.8 local release validation: 86 tests run, 85 passed, zero failed, one skip (symlinks unavailable); all nine real AES tests and independent 7-Zip interoperability passed with pyzipper 0.4.0. Native Explorer desktop behavior remains unverified. Linux/macOS local cross-platform validation is explicitly deferred; do not infer compatibility from Windows results or mock dispatch tests. No GitHub Actions requirement.

## Release sequence and current state

| Milestone | State | Acceptance boundary |
| --- | --- | --- |
| v1.1.0 | Previous stable baseline | Existing Windows local release gate passed; desktop and deferred platform gaps remain documented. |
| v1.2.0 | Historical candidate on `release/v1.2` | Inherited P1/P2 coverage passed on repaired v1.3; standalone v1.2 not separately approved. |
| v1.3.0 | Published previous release | Integrated Windows regression 163/163, owner-accepted local NTFS field scope, portable Skill behavior and inspected distribution notice checks complete. |
| Agent Skill v2.0.1 | Behavior accepted within tested explicit-application scope | Static review, 21 development sandbox checks and 9/9 independent Antigravity cases passed. ChatGPT consumer import and activation deferred by owner. Skill version is independent of CLI version. |
| v1.4.0 | Published stable | Standard and Studio; strict Windows gate passed (231 total, 229 passed, two permitted skips), four pip installation combinations, independent Skill behavior and final distribution checks passed. Native manual installer acceptance explicitly deferred. Published at the authorized v1.4.0 tag. |
| Agent Skill v2.1.0 | Behavior accepted within tested explicit-application scope | Updated v1.4 guidance, licensed self-export, 8/8 development cases and 8/8 independent explicit-application cases on unchanged source. Historical v2.0.1 fixture preserved. |
| v1.5.0 | Audited development candidate | Lifecycle implementation repaired and tested; 262 tests, 248 passed, 14 environment skips; final private builds and cross-version schema-1 restore verified. Native acceptance pending. |
| Agent Skill v2.2.0 | Development candidate | Lifecycle guidance and licensed self-export verified; both historical fixtures preserved. Independent explicit-application behavior pending. |
| v1.6.0 | Planned | Encrypted incremental backup and restore. |

The owner accepted v1.4 Windows local NTFS and validated isolated pip installation scope, and explicitly deferred native manual installer acceptance. All applicable technical gates are complete. Preserve the verified distribution artifacts and obtain approval of the exact release commit before promotion/tag. Git refs and releases establish publication state; keep the previous stable v1.3.0 tag and historical branches unchanged. Additional network storage and native Linux/macOS remain deferred. No hosted CI dependency.

## v1.2 — Reliability and refinement (candidate)

Freeze major capabilities. Address the following in priority order; defer optional refinements rather than weaken release safety.

### P1 — Required hardening

Committed P1+P2 candidate: `98a204ef938cc326a75dd60f4eb7b21c68050655` on `release/v1.2`. The standalone v1.2 candidate was not separately accepted; inherited native Windows and real AES automated checks passed on repaired v1.3. Fixed resource thresholds and filesystem semantics are documented in the candidate README. P2 candidate work extends this baseline. The frozen v1.3 integration includes the committed P1+P2 code and passed the Windows runtime acceptance gate; stable publication remains governed by separate owner authorization.

1. **Complete-before-publish outputs.** Write a uniquely named staging archive beside the final destination, close and verify it as required, then publish with a no-clobber operation. Preserve automatic numbering and explicit-output refusal under concurrent writers. Never use an unconditional replace that overwrites an existing final file. Fail safely where the filesystem cannot support the required publication semantics, including network shares; report residual staging files after interruptions. Stage extracted trees where feasible and publish only completed directories without replacing existing paths. Test abrupt termination, collisions, verification failures and cleanup.
2. **Extraction scope and resource controls.** Preflight declared uncompressed size, entry count, destination space and suspicious expansion ratios for individual archives and combined batches. Require fresh approval for broad/large work, including headless failure and an explicit invocation-only override; distinguish consent thresholds from hard resource budgets. Enforce bounded streaming and actual output limits, not just metadata; do not weaken traversal, link, exclusive-write or AES authentication checks. Include cancel, truncated/malicious metadata and partial batch outcomes in tests.
3. **Consistent path and entry policy.** Share portable filename validation between creation and extraction; detect case/Unicode-equivalent duplicates, reserved names, invalid components and file/directory conflicts before writing. An archive created by zipit should be accepted by its own extractor under the same policy. Preserve source identity checks and explicit errors; do not silently rename or omit content. Test Windows, Unicode and collision fixtures.

### P2 — Bounded everyday usability

Candidate implementation: Windows file clipboard (`--copy-file`), cooperative Explorer progress/cancellation, read-only `zipit doctor`, common-workflow help, a dedicated desktop module, installation updates and release notes. Owner-reported native desktop checks and the strict automated Windows gate passed on repaired v1.3; see VALIDATION.md. The owner selected MIT for the integrated candidate; create stable tags only after promotion.

4. **Windows file clipboard and desktop feedback.** Preserve `--copy` as path text; consider a distinct opt-in actual-file clipboard action. Add native progress/cancel feedback for long Explorer jobs, especially a single large file. Keep original inputs safe, cleanup deterministic and final status accurate; validate real desktop interactions. Avoid a full archive-manager GUI.
5. **Diagnostics and discoverability.** Plan `zipit doctor` as a read-only check of executable/version, PATH shadowing, Python/AES backend, settings and Explorer registration; never print secrets or auto-repair. Improve help with common workflows before advanced flags. Reduce the 980-line module's coupling at natural boundaries only when tests protect behavior and both pipx and manual installation remain coherent; avoid a rewrite for its own sake.
6. **Distribution hygiene.** Clarify `ziptit` repository/package versus `zipit` command. Maintain concise release notes and stable version tags; preserve the owner-selected MIT copyright and permission notice in distributed copies, and verify third-party licensing separately. Keep packaging reproducible and avoid adding a background service or hosted CI requirement.

### Local release acceptance

- Pass the existing regression suite plus new targeted tests, retaining all applicable Windows native drive and AES/7-Zip checks. Use `validate_release.py`; extend its checks for the new release. Record OS, Python, dependency versions, pass/fail/skip counts, commit and actual output. No unexpected skips or unresolved P1 defects.
- Verify ordinary and encryption-capable pipx installation and update; test manual installation where maintained. Preserve v1.1 CLI behavior and saved settings unless a change is explicitly documented and approved. Exercise native Explorer interactions on Windows if its behavior changes; mock tests alone are insufficient for that claim.
- Validate new archive/extraction publication and resource limits on supported Windows storage scenarios, including mapped/network storage where available. If a filesystem lacks required guarantees, document and safely reject that mode.
- Local Linux/macOS cross-platform validation is deferred by owner decision and is not a v1.2 release blocker. Track it separately as evidence debt. Keep portable design and platform-specific mock tests; do not advertise native validation until actually performed. No GitHub Actions runs are required.

## v1.3 — Reusable packaging and incremental backup

Implemented on `release/v1.3` at `56acc6620dc615df20fae3d048fbdcb9a6f46923`, based on the v1.2 P1+P2 baseline. The original Windows run failed 24 tests; the repair at `433092e624bf08a5b8755d742d396248e9599840` resolved them. Strict Windows regression: 163 tests, 162 passed, zero failures and one permitted skip. Owner-reported desktop, pipx and F: backup/restore tests also passed. The integrated regression at `6797720aaa84b2315adf5f82d2f3a3a383eb7ed1` subsequently passed 163/163, and owner-reported installer, manual AES and native extraction consent checks passed. See VALIDATION.md for the accepted Windows local NTFS scope and deferred storage/platform evidence. Independent portable Skill behavior passed 9/9 planned cases in Antigravity CLI. Stable publication requires explicit final owner approval. Distribution notice verification passed for the inspected builds; preserve the notice in actual published artifacts. Both additions are explicit opt-ins.

1. **Reusable exclusions (`--exclude-from FILE`).** Implement repeatable UTF-8 pattern files (accept UTF-8 BOM), one pattern per line, trim surrounding whitespace, ignore blank lines and lines beginning with `#`. Combine with existing repeatable `--exclude` and opt-in `--share` using the same case-sensitive custom glob matching against archive-relative paths and basenames. Treat missing, unreadable or invalidly encoded files as errors before output. Keep paths relative to the invocation's working directory unless absolute; support dry-run and excluded-directory pruning. No implicit ignore-file discovery, negation, secret scanning or new dependency. Use `--exclude` for literal leading `#` or edge whitespace. Test cumulative patterns, comments, BOM, bad inputs and preview/execution equivalence.
2. **Incremental backup.** Design a local, user-invoked backup workflow with an initial complete baseline and subsequent archives containing added or changed files, plus a versioned manifest identifying the source scope, exclusions, relative paths, content hashes, baseline/predecessor identity and recorded deletions. Use content verification for change detection; timestamps and sizes alone are not sufficient proof. A deletion record describes the difference between snapshots and must never delete original files. Keep older snapshots immutable and publish new archives and manifests only after verification using v1.2 no-clobber staging. Restore a selected snapshot into a new directory by validating the complete chain and replaying changes and deletion records within that staged tree only. Refuse missing, corrupt, incompatible or misordered predecessors, path conflicts and unauthorized broad scopes. Preserve resource limits and password-handling rules; explicitly address manifest confidentiality and encryption compatibility before supporting encrypted backup chains. No automatic pruning, scheduler, background service, cloud synchronization or full system-image claims. The candidate uses explicit `backup SOURCE --to DIRECTORY [--previous SNAPSHOT]` and `restore SNAPSHOT -o NEW_DIRECTORY`, canonical schema-1 manifests embedded in immutable ZIPs, and content-addressed filenames. Restore reconstructs the selected tree directly from verified payload origins instead of deleting historical files in place. No-change runs return the predecessor. Changed source/filter policy requires a new baseline. Encrypted chains and automated retention are deferred; saved encryption prevents plaintext backup unless explicitly overridden.

### v1.3 acceptance

- Verify reusable filters combine predictably with existing flags and match the preview; invalid pattern files fail before output.
- Test baseline creation, no-change runs, added/modified/renamed/deleted files, exclusion changes, interrupted backup, collisions, invalid chains and complete restore to a new directory. Compare restored paths and content hashes with the intended snapshot; test permission/space failures and actual Windows storage behavior. Keep source data and existing snapshots unchanged.
- Inherit v1.2 safety gates and Windows local validation policy; Linux/macOS validation remains deferred. Document backup and recovery limitations and keep the Agent Skill version-gated so candidate commands are never represented as stable.

## v1.4 — Agent Skill packaging

Development branch: `release/v1.4`, based on the stable v1.3.0 tag. See the [v1.4 implementation contract](docs/v1.4-spec.md) for the precise command, safety, profile and acceptance rules. Standard and Studio are implemented and accepted within the recorded Windows local NTFS and pip scope. Secondary host profiles are deferred pending surface-specific verification. See [acceptance evidence](docs/v1.4-validation.md).

Provide a controlled packaging utility, not a Skill authoring, installation or behavioral-evaluation engine. The format is ordinary ZIP with a `.skill` or `.zip` extension; `.skill` is a convenience artifact, not a universal host import format.

### Command contract

| Command | Intended operation |
| --- | --- |
| `zipit skill pack .` | Validate and package the selected Skill directory as NAME.skill. |
| `zipit skill pack ./my-skill` | Package one explicitly selected Skill. |
| `zipit skill check ./my-skill` | Read-only source validation. |
| `zipit skill check my-skill.skill` | Read-only structural and integrity validation of a Skill archive (also accept .zip). |
| `zipit skill pack . --dry-run` | Preview the validation results, exact member inventory, omissions and destination; no output. |
| `zipit skill pack . --format zip` | Produce a verified single-Skill ZIP (NAME.zip). |
| `zipit skill pack . --profile studio` | Apply Skill Studio distribution rules and report development-only exclusions. |

Standard and Studio commands are implemented in v1.4; they are not available in v1.3. Host-specific profiles remain unimplemented. Default profile is `standard`; default output is a fresh sibling archive outside the selected source, using the validated Skill name. Support explicit `-o`, no overwrite and a clear collision error. Keep `skill` an explicit command namespace; document disambiguation for literal input paths named skill. Preserve ordinary ZIP behavior and dependency-free installation.

### Validation profiles and distribution rules

Use the [Agent Skills specification](https://agentskills.io/specification) as the standard authority. Recheck the specification and target host instructions during implementation; document the version or retrieval date and validator provenance. Prefer the official skills-ref validator or a reviewed safe YAML parser as an optional Skill-packaging dependency, with reproducible installation and a fail-closed missing-dependency error. Do not invent a partial YAML parser or execute frontmatter tags.

- **Standard:** exactly one selected directory with case-exact root `SKILL.md`, valid UTF-8 YAML frontmatter and nonempty instructions. Validate required name/description and applicable optional fields against the specification (including name length/slug/parent-directory match, description length, compatibility length and metadata types). Reject malformed or ambiguous YAML. Treat recommended length and progressive disclosure as warnings, not universal mandatory rules. Additional resource directories are allowed. Check local references and paths without executing code.
- **Studio:** extend standard using the [Skill Studio export contract](https://github.com/oussemahoues/skill-studio/blob/main/distributions/chatgpt/skill-studio/references/host-and-export.md). Require a usable embedded `references/framework.md` linked by SKILL.md; distinguish development sources from export members. Exclude evaluation fixtures (including `tests/trigger-eval.json`), private project context, notebooks, receipts, credentials and unrelated Skills; surface omissions, and block if a shipped dependency would be removed. Use explicit, reviewable rules rather than silently omitting arbitrary assets.
- **ChatGPT (deferred):** one Skill directory within `skill.zip` following the verified upload contract; validate `agents/openai.yaml` under the project's ChatGPT metadata profile. Do not equate archive validity with registration or activation.
- **Claude (deferred):** apply the documented target upload layout and current host-specific rules, without treating Studio-only requirements as universal. Filesystem-host deployment and installation remain outside this feature.

Archive layout: one enclosing folder named for the validated Skill slug, with `SKILL.md` directly inside that folder and preserved relative resource paths. Do not flatten, invent wrapper levels or accept multiple Skills. Read-only checking must reject traversal, links, case/Unicode-equivalent name conflicts, duplicate entrypoints, unsupported encryption and resource-limit violations. Inspect the actual selected member set; report suspicious sensitive filenames and prohibited development material. Filename screening is not a content-based secret scan. Never silently ignore a failing required reference or package a different scope than previewed. Do not execute packaged scripts, install Skills, use the network to fetch missing resources automatically, or claim behavioral safety.

### v1.4 acceptance

- Reuse v1.2 staging, no-clobber publication, scope authorization, portable entry validation, streaming/resource limits and mandatory read-back verification; compare archive inventory and source content hashes. Reject unsafe outputs, missing dependencies, cancellation and source changes without publishing a partial artifact. Never silently downgrade a user's confidentiality requirement; plaintext Skill export must be explicitly compatible with intent and saved encryption preferences.
- Positive, negative and regression fixtures: minimal valid external Skill, optional metadata fields, invalid slug/name mismatch, malformed YAML, missing or wrong-case root SKILL.md, multiple/nested Skills, unresolved or escaping references, excluded referenced resources, links, conflicts, oversize archives, corrupted ZIP, output collisions and preview/member equivalence. Validate both source and archive and preserve authorized resources.
- Use the repaired zipit Skill v2.0.1 at commit `c33ebbc699ec94a42035449faade9a7987bc254d` as a version-pinned regression fixture. Verify that the Studio export retains required runtime files while excluding development trigger fixtures. Do not modify the pinned fixture or treat its static review result as host acceptance.
- Test the optional dependency and normal dependency-free installations, CLI help and Agent Skill capability gating. Record local Windows evidence and package checksums. Installation, activation and behavior in each claimed host remain separate tests; no cross-host compatibility claim from a successful ZIP check. Keep Skill Studio responsible for conceptual review, behavioral evaluation and release governance.

## v1.5 — Backup lifecycle management (development)

Development branch: `release/v1.5`, based on published v1.4.0. All four lifecycle commands are implemented, audited and development-tested. Aggregate rejection accounting, stage ownership and final identity-check ordering were repaired. The active Skill v2.2.0 is structurally checked; native and independent behavior acceptance remain separate. Listing is metadata-only; check/diff validate complete chains. The new shared ledger bounds aggregate work across branches. See the [v1.5 implementation contract](docs/v1.5-spec.md) and [development evidence](docs/v1.5-validation.md).

Build on the accepted v1.3 snapshot format and v1.4 milestone. Extend the backup module without automatic deletion or changes to existing immutable snapshots.

- `zipit backup list`: enumerate snapshots in an explicitly selected repository; display snapshot identity, predecessor/chain relationships and available metadata. Report invalid or incomplete chains separately; never infer completeness from filenames.
- `zipit backup check`: validate a selected snapshot and its complete predecessor chain, including manifest/schema, content identities and stored payload hashes, without restoring or modifying any file.
- `zipit backup diff`: compare two explicitly identified, validated snapshot states and classify added, modified, removed and unchanged relative paths using content hashes. Treat rename inference as optional and clearly labeled rather than inventing history.
- `zipit backup consolidate SNAPSHOT --to DIRECTORY`: create a new independent full baseline from a verified selected snapshot, without changing or removing its predecessors. Stream directly into a verified ZIP; independent v1.4 restore from a v1.5 consolidation passed in development. See [v1.5 evidence](docs/v1.5-validation.md).

### v1.5 acceptance

- Preserve schema-1 compatibility or explicitly version any necessary format evolution. Require explicit repository and snapshot selection; no implicit discovery of unrelated sources. Apply existing authorization, privacy, resource and no-overwrite rules to all operations.
- Test valid, branched, corrupt, missing and incompatible chains; diff additions/deletions/renames and same-size content changes; consolidation of empty and nonempty trees, cancellation, collision and disk exhaustion. Verify an independent restored tree against the selected snapshot's manifest and hashes without relying on the original chain. Listing/check/diff remain read-only. Older snapshots remain unchanged; automatic retention/pruning is not part of v1.5.

## v1.6 — Encrypted incremental backup and restore (planned)

Treat this as a separate security-sensitive design milestone, not a password flag on plaintext schema-1 snapshots. Define the threat model, format version, migration/compatibility, key/passphrase handling and chain identity before implementation. Use a reviewed cryptographic backend; no custom cryptography, plaintext fallback, stored passwords, plaintext CLI arguments or silent metadata downgrade.

- Protect backup payloads and sensitive manifest content (relative filenames, source paths, hashes, deletions and relationships as required by the threat model). Ordinary WinZip AES leaves central-directory filenames and some metadata visible; explicitly design around that limitation or document residual leakage and decline unsupported confidentiality promises.
- Authenticate data and chain metadata before accepting a predecessor or publishing a restore. Specify what public identifiers remain visible, how wrong passwords and missing/altered predecessors fail, and how versioned plaintext chains remain readable without ambiguous mixing. Never claim signed provenance from checksums or password-based authentication alone.
- Preserve immutable snapshots, staged no-clobber publication, bounded resources, explicit scope and hidden user-controlled passphrase entry. Do not create plaintext temporary copies of sensitive data outside the authorized destination; clearly document any unavoidable restore plaintext. Defer unattended secret management and automatic retention.

### v1.6 acceptance

- Independent security design review and approved format/threat model before implementation. Test encrypted baseline, increments, no-change, verified restore, chain tampering, manifest substitution, wrong password, missing backend, cancellation, corruption, metadata exposure, resource limits and cleanup. Compare restored hashes and paths, confirm originals and older snapshots unchanged, and verify no plaintext fallback or unintended disclosure in arguments, logs, settings or staged archives.
- Run applicable Windows local regression, cryptographic interoperability checks where the format permits, and actual host tests for claims about prompts or desktop behavior. Distinguish supported format compatibility from the inability of ordinary ZIP tools to reconstruct a protected backup chain.

## Agent integration

Maintain the portable [zipit Agent Skill](skills/zipit/SKILL.md) against the released command contract. It must distinguish currently available commands from planned features, respect authorization and settings, never bypass large-scope approval or expose passwords, and report real output and exit status. Update the skill with each material CLI change; no automatic installs, secret storage or remote execution assumption.

Previous accepted Skill revision: [Agent Skill v2.0.1](https://github.com/oussemahoues/ziptit/tree/c33ebbc699ec94a42035449faade9a7987bc254d/skills/zipit), commit `c33ebbc699ec94a42035449faade9a7987bc254d` on `review/zipit-skill`. The independent repair preserved application code and all release refs, and contains 28 trigger fixtures in `tests/trigger-eval.json`. Its historical review status is `PASS_STATIC_ONLY`; the exact source is included in the isolated integration branch, where Windows regression passed. The accessible ChatGPT instruction body and four references match, and 21 explicitly guidance-applied sandbox checks passed. The owner excluded ChatGPT as a consumer for this release; exact licensed-package import and the incomplete 28-case ChatGPT activation evaluation are deferred, not passed. Independent explicitly applied portable agent behavior passed B01–B09 in Antigravity CLI; one case is decision-only. Do not infer automatic activation, native Skill installation or other-host compatibility from these results. The licensed draft includes a copy of the root MIT notice while preserving all six runtime members. Keep review evidence separate from exported runtime packages. Adopt on stable only after applicable gates pass and the owner approves the final release commit.

## Not planned

Full archive GUI, additional compression/archive formats beyond ZIP-compatible Skill packaging, cloud synchronization, scheduled or unattended backup, automatic snapshot deletion/pruning, AI classification, accounts, telemetry, persistent background polling, a custom cryptographic implementation, Skill authoring/evaluation engines or automatic Skill installation. Consider any expansion only after evidence of a recurring unmet need and a clear maintenance budget.

The v1.4 branch now contains Agent Skill v2.1.0 with a dedicated Skill packaging contract. Its v2.0.1 regression fixture is copied without modification into tests/fixtures/zipit-v2.0.1/zipit and remains pinned to the review revision. The new Skill's 38 trigger fixtures are expected labels, not independent activation results. Static structure, actual verified self-packaging, eight development guidance-applied checks and eight independent explicit-application cases passed within the reported scope. The unchanged Skill retains that evidence across the test-fixture repair. The corrected native strict gate passed. Native manual installer acceptance is explicitly deferred by the owner, not passed. Do not repeat ChatGPT consumer activation testing.
