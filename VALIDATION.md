# v1.3.0 development candidate validation

## Baseline and release status

Built on the v1.2 P1+P2 candidate committed at `98a204ef938cc326a75dd60f4eb7b21c68050655` on `release/v1.2`; the original candidate ZIP's core module matches its committed Git blob. Stable `main` remains v1.1.0. The original v1.3 candidate failed its Windows release gate. The repaired candidate at `433092e624bf08a5b8755d742d396248e9599840` subsequently passed the strict Windows automated gate, and the owner reported successful desktop and installation/storage field checks. These results apply to the repaired v1.3 runtime, including its inherited v1.2 implementation, not to the older standalone v1.2 commit. Stable promotion has not occurred. No hosted CI is required.

## Executed in the development sandbox

- Linux, Python 3.13.5: 156 tests run, 144 passed, zero failures, 12 skips. All 26 new v1.3 tests passed. The 12 skips are 11 AES-dependent tests (backend unavailable) and one native Windows drive-destination test.
- Reusable exclusions: multiple files and inline rules, BOM, comments, whitespace, blank files, directory pruning, preview/execution equivalence, literal patterns, missing/unreadable/invalid input and no output on failure.
- Backup and restore: complete baseline and increments, same-size and same-timestamp edits, unchanged files, renames, deletions, file/directory transitions, Unicode, empty files/directories and empty trees, explicit branching, no-change results, changed filter policy and preview behavior.
- Fail-closed behavior: missing predecessors, tampered manifests, invalid delta/baseline references, traversal and extra members, incorrect payload hash even with a valid ZIP CRC, scope consent, hard chain/byte limits, overlapping paths, saved encryption, injected permission/space failures, interruption and concurrent destination collisions. Original snapshots and competing destinations remained intact in the tests.
- Built the wheel without network access. Verified that `zipit.py`, `zipit_desktop.py` and `zipit_backup.py` are all present. Installed in an isolated virtual environment, verified CLI version/help, created a filtered baseline and increment, restored the increment and compared source/restored bytes. The POSIX manual launcher with both sibling helper modules also passed filtered ordinary ZIP verification and a baseline restore.
- The strict release validator correctly stopped because `pyzipper==0.4.0` is unavailable in this environment. Real AES and pipx acceptance were not established by this sandbox run; the later Windows evidence is recorded below. The isolated wheel installation is not a pipx test.

## Windows release-gate failure and repair

- Owner-provided validation of commit `56acc6620dc615df20fae3d048fbdcb9a6f46923` on Windows 11 build 26300, Python 3.12.8, pyzipper 0.4.0, pycryptodomex 3.24.2 and independent 7-Zip: 156 tests, 131 passed, 24 failed, one permitted symlink skip. The 24 failures were two streamed desktop compression tests and 22 incremental-backup tests. The independent 7-Zip and native Windows drive-destination tests passed. The gate failed.
- Diagnosis: path-based `lstat` and descriptor-based `fstat` are not interchangeable full identity tuples on CPython Windows 3.12+. In particular, their `st_ctime` semantics can differ; Windows path modes can also include extension-derived executable bits. See CPython v3.12.8 `Modules/posixmodule.c` and `Python/fileutils.c`, and CPython issue #157671. The exact differing field values were not recorded in the owner log.
- Repair: measure regular-file stamps on Windows using `fstat` consistently, verify the path and opened file agree by device/inode, regular type, size and modification time, and independently check that the path and handle do not change during measurement. Refuse unavailable file identities; keep the existing POSIX path and directory policy. Do not remove the handle change-time check or weaken backup hash checks. This is mutation detection, not a point-in-time snapshot or a guarantee against malicious concurrent writers.
- Local repair run on Linux/Python 3.13.5: 163 tests, 151 passed, zero failed, 12 environmental skips (11 AES-dependent tests, one native Windows drive test). All seven added identity tests passed (six simulated metadata cases and one actual local path/handle test). The sandbox repair run alone was not evidence of Windows acceptance.

## Repaired Windows acceptance — 2026-12-07

Tested runtime: commit `433092e624bf08a5b8755d742d396248e9599840` on `release/v1.3`. The owner ran the applied repair, reported all three Git blob hashes below, committed those files, and pushed. The repository tree was independently checked for the same hashes, original parent and exactly six intended changed files. Validation evidence is owner-provided console output, desktop screenshots and owner-reported manual results, not direct remote execution by the reviewer. Raw logs remain with the owner; this record avoids publishing private local paths.

| Runtime or test file | Git blob SHA-1 |
| --- | --- |
| `zipit.py` | `62e3c6b42e35410c9181957c68d200a740d73cad` |
| `validate_release.py` | `1d84e59bfd5bd69375b872be6cd4877a7280ca00` |
| `tests/test_windows_identity.py` | `1b17c5d119fc11c0b263c0434f281f8355fb69de` |

### Automated local release gate

Windows 11 build 26300, Python 3.12.8, pyzipper 0.4.0, pycryptodomex 3.24.2 and independent 7-Zip. `validate_release.py`: 163 tests in 9.701 seconds, 162 passed, zero failed, one permitted skip (symlinks unavailable). All 24 original failures resolved, all seven identity tests and all 26 v1.3 tests passed, all real AES tests including independent 7-Zip interoperability passed, and the native Windows drive test passed. Final validator result: `LOCAL RELEASE GATE PASSED`. The PowerShell 5.1 NativeCommandError formatting of unittest stderr did not represent a test failure.

### Native desktop and distribution field checks

| Check | Result and evidence boundary |
| --- | --- |
| Candidate wheel installation | PASS — owner console output; installed 1.3.0, AES backend and Tcl/Tk importable. |
| Windows Send To | PASS — all three managed shortcuts registered and visible in the classic Send To submenu; owner screenshots/results cover compression, mixed selection and extraction. |
| Clipboard | PASS — published ZIP pasted as a file in Explorer, not text; owner confirmation. |
| AES desktop | PASS — owner-reported masked password entry, short-password refusal, AES creation/authentication and encrypted extraction; screenshots supplement the report. |
| Native progress/cancel | PASS — owner reports progress, cancellation acknowledgement, preserved source, no incomplete final archive and no residual stage. |
| Pipx fresh install and forced replacement | PASS — pipx 1.19.2, Python 3.12.8; isolated stable 1.1.0 installation replaced with 1.3.0 plus pyzipper 0.4.0; installed executable created and checked a verified ZIP. |
| Ordinary pipx upgrade | PASS using pip backend — temporary local advancing Git branch, 1.1.0 to 1.3.0, then upgraded executable created a verified archive on F:. |
| Manual-copy launcher | PASS for ordinary ZIP — four sibling files copied into isolated directory; launcher reported 1.3.0 and verified the archive. |
| Intended F: storage | PASS for tested fixture — verified ordinary ZIP and two-snapshot plaintext backup/restore; both restored files independently matched source SHA-256, baseline archive hash unchanged. Drive type/network protocol not established. |

Pipx's uv backend rejected the local Windows Git file URL with a branch suffix before zipit installation. The documented pip backend override succeeded. During upgrade pipx warned that it would not replace the exposed executable; the executable nevertheless reported 1.3.0 and successfully performed the subsequent ZIP and backup/restore checks. Neither observation proves that every pipx backend or filesystem behaves identically. The isolation PATH warnings were expected.

Evidence boundary: the actual `install.ps1` installer and encryption-capable manual-copy environment were not separately exercised. Native large-scope confirmation dialog behavior is covered by automated tests, but no separate interactive acceptance receipt was supplied. No additional mapped/network filesystem behavior is inferred from the F: test. Linux/macOS native acceptance remains deferred by owner decision.

## Integration candidate and application code freeze

The owner authorized a code freeze on 2026-12-07. The immutable accepted application runtime and test baseline is commit `433092e624bf08a5b8755d742d396248e9599840`; the documentation baseline is `6e5d44ec9bce0b5675e9c3dbbc8bee63c22fc8f3`. Runtime, installer, packaging metadata and application test blobs must remain byte-identical to the tested revision for this integration. A defect requiring code changes must reopen the affected acceptance gates. This is a release-process freeze, not a GitHub branch-protection rule.

The separate `integration/v1.3` integration candidate combines the frozen application, reconciled roadmap (including main's `0120848d215b6e86876cbd016f3f86c55bd8c598` history), and all seven reviewed Skill source files from `c33ebbc699ec94a42035449faade9a7987bc254d`. The original stable, release and Skill review branches are preserved. The Skill remains an **unaccepted review candidate**; integration into this isolated branch is preparation for testing, not adoption on the stable branch. The Skill's pinned older CLI source anchors remain intact as historical reviewed contracts; use the repaired runtime identity and observed version/help for the actual host test.

### Integrated release gate

| Gate | State |
| --- | --- |
| Frozen runtime and test tree equality | PASS — compare against the repaired runtime commit. |
| Exact reviewed Skill source tree equality | PASS — compare all seven Skill blobs against the review commit. |
| Application regression and owner field evidence | PASS on the frozen runtime, within the scope above. |
| Skill structural review | PASS_STATIC_ONLY on the pinned review revision. |
| Single-Skill distribution and actual host registration | NOT_RUN on the integration candidate; retain exact archive/member hashes and host/version. |
| Natural-language and explicit activation | NOT_RUN; execute the 28 cases in `skills/zipit/tests/trigger-eval.json` on the intended agent host, record observed activation separately from expected labels. |
| Skill behavioral acceptance | NOT_RUN; exercise a verified filtered ZIP, read-only preview, check/extract, baseline/increment/no-change/restore, version gating, scope and destination refusal, unavailable hidden prompt, encryption downgrade refusal, unsafe chain and ambiguous output handling. Verify observed tool calls, exit codes, path scope, content hashes and side effects on synthetic fixtures; do not count instructions or mocks as actual execution. |
| Remaining Windows field evidence | OPEN — actual install.ps1, encryption-capable manual-copy installation, native broad-scope confirmation and any intended additional network storage; explicitly resolve or disposition each. |
| Final integrated Windows regression | NOT_RUN; execute validate_release.py against the exact integrated tree before promotion. |
| License selection and human release acceptance | OPEN — owner decision; no license assumed. |
| Stable promotion and tag | BLOCKED until applicable gates are accepted. |

Keep `skills/zipit/tests/trigger-eval.json` as development evidence outside the distributable Skill. Export only the single `zipit/` directory containing SKILL.md, agents/openai.yaml and the four references. Do not execute bundled content merely to validate packaging. Record package, installation, invocation and behavior as independent proofs. A cloud host without authorized access to the Windows runtime must report that limitation, not simulate execution.

## Design constraints and remaining acceptance

Backup chains are plaintext, manual, local and explicitly selected. Content hashes and manifest identities detect inconsistency but are not signatures. Backup is not a point-in-time filesystem snapshot, full system image or metadata-preserving restoration. All predecessor archives must remain intact. New chains have fixed budgets (128 snapshots, 16 MiB per manifest, 32 MiB aggregate manifests, and inherited byte/entry limits). These provisional limits are documented in README.md. No automatic retention, scheduling or encrypted chains are implemented.

The tested Windows automated, desktop, pipx and F: storage workflows passed. Close or explicitly disposition the remaining installer, interactive confirmation and additional storage evidence according to the intended support scope; do not generalize the observed results. The independent Agent Skill v2.0.1 review candidate remains at `c33ebbc699ec94a42035449faade9a7987bc254d` (`PASS_STATIC_ONLY`); actual agent-host activation/behavior and human acceptance are separate. Integrate only accepted Skill changes, reconcile the public roadmap and re-run the strict Windows release gate on the final integrated candidate. License choice, acceptance of residual evidence gaps, promotion and stable tagging remain owner decisions. No hosted CI or native Linux/macOS gate has been added.
