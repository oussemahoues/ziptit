# zipit roadmap

## Product direction

A safety-conscious ZIP companion for everyday packaging, sharing, inspection and extraction. Optimize the one-command workflow, predictable defaults and recoverability; do not compete with general-purpose archive managers. Preserve the dependency-free ordinary ZIP path and optional encryption backend.

## Current baseline: v1.1.0

Released on `main` at commit `61c564e9cb60195e05e8952f8e61a72ab6d866da`. Includes ZIP creation, listing/checking, non-overwriting batch extraction, saved settings, Windows Send To integration, optional AES-256 AE-2 encryption and broad/large compression confirmation. Windows 11 / Python 3.12.8 local release validation: 86 tests run, 85 passed, zero failed, one skip (symlinks unavailable); all nine real AES tests and independent 7-Zip interoperability passed with pyzipper 0.4.0. Native Explorer desktop behavior remains unverified. Linux/macOS local cross-platform validation is explicitly deferred; do not infer compatibility from Windows results or mock dispatch tests. No GitHub Actions requirement.

## v1.2 — Reliability and refinement (candidate)

Freeze major capabilities. Address the following in priority order; defer optional refinements rather than weaken release safety.

### P1 — Required hardening

Committed P1+P2 candidate: `98a204ef938cc326a75dd60f4eb7b21c68050655` on `release/v1.2`. Native Windows and real AES validation still required. Fixed resource thresholds and filesystem semantics are documented in the candidate README. P2 candidate work extends this baseline. The v1.3 development candidate is built on the committed P1+P2 code; release acceptance is still outstanding.

1. **Complete-before-publish outputs.** Write a uniquely named staging archive beside the final destination, close and verify it as required, then publish with a no-clobber operation. Preserve automatic numbering and explicit-output refusal under concurrent writers. Never use an unconditional replace that overwrites an existing final file. Fail safely where the filesystem cannot support the required publication semantics, including network shares; report residual staging files after interruptions. Stage extracted trees where feasible and publish only completed directories without replacing existing paths. Test abrupt termination, collisions, verification failures and cleanup.
2. **Extraction scope and resource controls.** Preflight declared uncompressed size, entry count, destination space and suspicious expansion ratios for individual archives and combined batches. Require fresh approval for broad/large work, including headless failure and an explicit invocation-only override; distinguish consent thresholds from hard resource budgets. Enforce bounded streaming and actual output limits, not just metadata; do not weaken traversal, link, exclusive-write or AES authentication checks. Include cancel, truncated/malicious metadata and partial batch outcomes in tests.
3. **Consistent path and entry policy.** Share portable filename validation between creation and extraction; detect case/Unicode-equivalent duplicates, reserved names, invalid components and file/directory conflicts before writing. An archive created by zipit should be accepted by its own extractor under the same policy. Preserve source identity checks and explicit errors; do not silently rename or omit content. Test Windows, Unicode and collision fixtures.

### P2 — Bounded everyday usability

Candidate implementation: Windows file clipboard (`--copy-file`), cooperative Explorer progress/cancellation, read-only `zipit doctor`, common-workflow help, a dedicated desktop module, installation updates and release notes. Desktop behavior and the Windows release gate remain pending. License selection requires the owner; create stable tags only after promotion.

4. **Windows file clipboard and desktop feedback.** Preserve `--copy` as path text; consider a distinct opt-in actual-file clipboard action. Add native progress/cancel feedback for long Explorer jobs, especially a single large file. Keep original inputs safe, cleanup deterministic and final status accurate; validate real desktop interactions. Avoid a full archive-manager GUI.
5. **Diagnostics and discoverability.** Plan `zipit doctor` as a read-only check of executable/version, PATH shadowing, Python/AES backend, settings and Explorer registration; never print secrets or auto-repair. Improve help with common workflows before advanced flags. Reduce the 980-line module's coupling at natural boundaries only when tests protect behavior and both pipx and manual installation remain coherent; avoid a rewrite for its own sake.
6. **Distribution hygiene.** Clarify `ziptit` repository/package versus `zipit` command. Maintain concise release notes and stable version tags; ask the owner to select an explicit license before describing the repository as open-source or inviting unrestricted redistribution. Do not pick a license unilaterally. Keep packaging reproducible and avoid adding a background service or hosted CI requirement.

### Local release acceptance

- Pass the existing regression suite plus new targeted tests, retaining all applicable Windows native drive and AES/7-Zip checks. Use `validate_release.py`; extend its checks for the new release. Record OS, Python, dependency versions, pass/fail/skip counts, commit and actual output. No unexpected skips or unresolved P1 defects.
- Verify ordinary and encryption-capable pipx installation and update; test manual installation where maintained. Preserve v1.1 CLI behavior and saved settings unless a change is explicitly documented and approved. Exercise native Explorer interactions on Windows if its behavior changes; mock tests alone are insufficient for that claim.
- Validate new archive/extraction publication and resource limits on supported Windows storage scenarios, including mapped/network storage where available. If a filesystem lacks required guarantees, document and safely reject that mode.
- Local Linux/macOS cross-platform validation is deferred by owner decision and is not a v1.2 release blocker. Track it separately as evidence debt. Keep portable design and platform-specific mock tests; do not advertise native validation until actually performed. No GitHub Actions runs are required.

## v1.3 — Reusable packaging and incremental backup (development candidate)

Implemented as a development candidate on the committed v1.2 P1+P2 baseline. Stable promotion remains gated on inherited v1.2 Windows acceptance and new v1.3 tests. Both additions are explicit opt-ins.

1. **Reusable exclusions (`--exclude-from FILE`).** Implement repeatable UTF-8 pattern files (accept UTF-8 BOM), one pattern per line, trim surrounding whitespace, ignore blank lines and lines beginning with `#`. Combine with existing repeatable `--exclude` and opt-in `--share` using the same case-sensitive custom glob matching against archive-relative paths and basenames. Treat missing, unreadable or invalidly encoded files as errors before output. Keep paths relative to the invocation's working directory unless absolute; support dry-run and excluded-directory pruning. No implicit ignore-file discovery, negation, secret scanning or new dependency. Use `--exclude` for literal leading `#` or edge whitespace. Test cumulative patterns, comments, BOM, bad inputs and preview/execution equivalence.
2. **Incremental backup.** Design a local, user-invoked backup workflow with an initial complete baseline and subsequent archives containing added or changed files, plus a versioned manifest identifying the source scope, exclusions, relative paths, content hashes, baseline/predecessor identity and recorded deletions. Use content verification for change detection; timestamps and sizes alone are not sufficient proof. A deletion record describes the difference between snapshots and must never delete original files. Keep older snapshots immutable and publish new archives and manifests only after verification using v1.2 no-clobber staging. Restore a selected snapshot into a new directory by validating the complete chain and replaying changes and deletion records within that staged tree only. Refuse missing, corrupt, incompatible or misordered predecessors, path conflicts and unauthorized broad scopes. Preserve resource limits and password-handling rules; explicitly address manifest confidentiality and encryption compatibility before supporting encrypted backup chains. No automatic pruning, scheduler, background service, cloud synchronization or full system-image claims. The candidate uses explicit `backup SOURCE --to DIRECTORY [--previous SNAPSHOT]` and `restore SNAPSHOT -o NEW_DIRECTORY`, canonical schema-1 manifests embedded in immutable ZIPs, and content-addressed filenames. Restore reconstructs the selected tree directly from verified payload origins instead of deleting historical files in place. No-change runs return the predecessor. Changed source/filter policy requires a new baseline. Encrypted chains and automated retention are deferred; saved encryption prevents plaintext backup unless explicitly overridden.

### v1.3 acceptance

- Verify reusable filters combine predictably with existing flags and match the preview; invalid pattern files fail before output.
- Test baseline creation, no-change runs, added/modified/renamed/deleted files, exclusion changes, interrupted backup, collisions, invalid chains and complete restore to a new directory. Compare restored paths and content hashes with the intended snapshot; test permission/space failures and actual Windows storage behavior. Keep source data and existing snapshots unchanged.
- Inherit v1.2 safety gates and Windows local validation policy; Linux/macOS validation remains deferred. Document backup and recovery limitations and keep the Agent Skill version-gated so candidate commands are never represented as stable.

## Agent integration

Maintain the portable [zipit Agent Skill](skills/zipit/SKILL.md) against the released command contract. It must distinguish currently available commands from planned features, respect authorization and settings, never bypass large-scope approval or expose passwords, and report real output and exit status. Update the skill with each material CLI change; no automatic installs, secret storage or remote execution assumption.

## Not planned

Full archive GUI, extra archive formats, cloud synchronization, scheduled or unattended backup, AI classification, accounts, telemetry, persistent background polling or a custom cryptographic implementation. Consider any expansion only after evidence of a recurring unmet need and a clear maintenance budget.
