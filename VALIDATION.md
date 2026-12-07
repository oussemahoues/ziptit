# v1.3.0 release acceptance record

For v1.4.0 scope and current acceptance evidence, see [v1.4 release acceptance record](docs/v1.4-validation.md). This file preserves the historical v1.3.0 acceptance record.

## Baseline and release status

Built on the v1.2 P1+P2 candidate committed at `98a204ef938cc326a75dd60f4eb7b21c68050655` on `release/v1.2`; the original candidate ZIP's core module matches its committed Git blob. The previous stable baseline is v1.1.0. The original v1.3 candidate failed its Windows release gate. The repaired candidate at `433092e624bf08a5b8755d742d396248e9599840` subsequently passed the strict Windows automated gate, and the owner reported successful desktop and installation/storage field checks. These results apply to the repaired v1.3 runtime, including its inherited v1.2 implementation, not to the older standalone v1.2 commit. The integration candidate at `6797720aaa84b2315adf5f82d2f3a3a383eb7ed1` subsequently passed the full Windows regression and the remaining authorized local field checks. The owner accepted the tested local NTFS release scope, selected MIT and authorized documentation/licensing preparation only. At the technical acceptance cutoff, all applicable technical gates below are complete; stable promotion remains subject to separate owner authorization of the exact commit. Git refs record the publication state. No hosted CI is required.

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
| Intended F: storage | PASS for tested fixture — verified ordinary ZIP and two-snapshot plaintext backup/restore; both restored files independently matched source SHA-256, baseline archive hash unchanged. The subsequent owner read-only inventory identified F: as a fixed local NTFS drive (DriveType 3). |

Pipx's uv backend rejected the local Windows Git file URL with a branch suffix before zipit installation. The documented pip backend override succeeded. During upgrade pipx warned that it would not replace the exposed executable; the executable nevertheless reported 1.3.0 and successfully performed the subsequent ZIP and backup/restore checks. Neither observation proves that every pipx backend or filesystem behaves identically. The isolation PATH warnings were expected.

The initial evidence did not cover the actual PowerShell installer, encrypted manual launch or native consent dialog. Those specific gaps were addressed on the integrated revision below. Additional network filesystem support is not inferred from the F: test.

## Integration candidate and application code freeze

The owner authorized a code freeze on 2026-12-07. The immutable accepted application runtime and test baseline is commit `433092e624bf08a5b8755d742d396248e9599840`; the documentation baseline is `6e5d44ec9bce0b5675e9c3dbbc8bee63c22fc8f3`. Runtime, installer, packaging metadata and application test blobs must remain byte-identical to the tested revision for this integration. A defect requiring code changes must reopen the affected acceptance gates. This is a release-process freeze, not a GitHub branch-protection rule.

The separate `integration/v1.3` integration candidate combines the frozen application, reconciled roadmap (including main's `0120848d215b6e86876cbd016f3f86c55bd8c598` history), and all seven reviewed Skill source files from `c33ebbc699ec94a42035449faade9a7987bc254d`. The original stable, release and Skill review branches are preserved. The Skill remains an **unaccepted review candidate**; integration into this isolated branch is preparation for testing, not adoption on the stable branch. The Skill's pinned older CLI source anchors remain intact as historical reviewed contracts; use the repaired runtime identity and observed version/help for the actual host test.

### Final integrated Windows regression and field acceptance — 2026-12-07

Owner-provided PowerShell output identifies the detached integration worktree at `6797720aaa84b2315adf5f82d2f3a3a383eb7ed1`, with no tracked modifications. The initial run stopped before tests because 7-Zip was not on the new session's PATH; the executable from the earlier accepted run was still installed. The owner restored its directory to session PATH temporarily and reran the exact validator. Windows 11 build 26300, Python 3.12.8, pyzipper 0.4.0, independent 7-Zip. **163 tests passed, zero failed, zero skipped, 31.024 seconds; exit 0.** The symlink case also passed. Only untracked bytecode cache was reported afterward. Full logs remain with the owner; the shared successful-run console excerpt includes the result but not the computed log hashes. Preserve the blocked-run evidence separately. No new runtime changes are needed.

| Residual check | Final observed result |
| --- | --- |
| Actual PowerShell installer | PASS — owner ran install.ps1 -Encryption, which installed pyzipper 0.4.0 (base Python 3.12.8; pycryptodomex 3.20.0 reported) and copied the four application/launcher files. Version 1.3.0 and backend importability observed. |
| Installed file integrity | PASS — all four installed files independently matched their integrated source SHA-256 values. |
| Encryption-capable manual launcher | PASS — AES-256 AE-2 creation with hidden entry and mandatory authentication, followed by successful standalone archive check. This check does not establish manual-launcher extraction separately; desktop and regression extraction evidence already exists. |
| Native confirmation | PASS — owner reported the shared native extraction consent dialog appeared for a highly compressed synthetic archive; decline prevented extraction, approval permitted extraction, and zero.bin was present at the expected 16 MiB. This is not a separate live broad-root compression dialog test. |
| Storage scope | PASS within scope — owner confirmed F: fixed NTFS and accepted Windows local NTFS evidence; additional network filesystems and native Linux/macOS deferred. |

The installer ran in the owner's normal Windows profile, not a disposable account. The manual launcher and pipx executable coexist; Get-Command listed pipx first. Existing Explorer shortcuts still referred to the candidate environment rather than the manual launcher. These are deployment configuration observations, not evidence of a new runtime defect. Do not uninstall, re-register shortcuts or change PATH without an explicit operational deployment decision.

### ChatGPT Skill evidence — 2026-12-07

The exact reviewed Skill instruction body and all four references were compared with the pinned Git source in the accessible ChatGPT host. They matched. The host normalized metadata and added its own registration fields/icon references. This establishes accessible registration/content, not the exact uploaded archive transaction or natural-language trigger precision.

A controlled ChatGPT sandbox run (run ID `zipit-chatgpt-acceptance-02xDiG`, Linux / Python 3.13.5, synthetic plaintext fixtures) used the frozen runtime module hashes and explicitly applied the reviewed guidance. **21/21 executed checks passed**: bound launcher/version/help/settings, filtered ZIP preview and verification, archive check/extraction and output collisions, backup preview/baseline/increment/no-change, fresh restore and content hashes, missing predecessor and missing exclusion-file refusal, and unchanged runtime. This is not independent fresh-chat activation or full agent adversarial evaluation. AES execution was not run because the optional backend was unavailable; native Windows desktop execution is outside this sandbox. The previous Windows AES and desktop results remain distinct.

| Evidence artifact | SHA-256 / identity |
| --- | --- |
| Original private six-file Skill ZIP | `4db79e80ee4bbdb3ed674575ce3673f247d7419a90123d4e7701d32cf0888423` |
| Original package receipt | `b48830683158fa314d50d702a6a68ba97735643c00a25b9349022f20004b5c89` |
| ChatGPT behavioral receipt | `4ca3929d8fbf233abcd9a2270f128f42b8e89669f031b15d13aef8f72e0e2a0d` |
| Licensed private acceptance ZIP (18,792 bytes) | `d4ac7e3e38678e4017c5ac6b367c70e7668befa5ebb358d050c9d37f6ba64a35` |
| Licensed package receipt | `e7f43b4558acebd5b1dffdc6eb9a898994f501b8bde691a9ffae91d318fa61ab` |

Receipts and draft ZIPs remain in the acceptance record; no raw host logs, private paths, fixtures or development trigger data are included in the distribution. The original six-file private export was verified before the owner selected MIT. The licensed draft adds only a copy of the root MIT notice at `zipit/LICENSE`; all six runtime Skill members match the frozen source byte-for-byte. ZIP inventory, read-back and hashes passed. The owner later supplied an explicit invocation response which correctly reported unavailable Windows host access and no execution. That response does not prove exact licensed-package import or implicit activation. The owner reported the independent ChatGPT activation matrix was not working and removed ChatGPT from the current consumer-host scope. ChatGPT remains a development/evaluation environment only; its exact import and activation acceptance are deferred, not passed. The portable Skill's remaining agent behavioral acceptance is retained.

### Owner authorization and distribution scope — 2026-12-07

The owner confirmed authority to license the original repository content, selected the MIT License and specified Oussema HOUES as copyright holder. See [LICENSE](LICENSE). The notice uses 2026, the year of this licensing decision. Third-party components remain subject to their respective licenses. The owner accepted the tested Windows local NTFS scope, including the shared native extraction consent mechanism, and deferred additional network filesystems and native Linux/macOS. The owner authorized acceptance documentation and license preparation on `integration/v1.3`, with all frozen application and Skill source files protected. No authorization to merge into main, tag or publish the stable release has been given. Retain the MIT notice in distributed copies; verify its presence in any final wheel/source distribution and Skill archive without silently changing frozen packaging metadata.

### Supplemental independent Windows development evidence

The owner supplied an Antigravity CLI report for the same detached integration runtime `6797720aaa84b2315adf5f82d2f3a3a383eb7ed1` (Windows 11 build 26300, Python 3.12.8, pyzipper 0.4.0, independent 7-Zip). It reports strict-validator exit 0, 162/163 passed and one permitted symlink-privilege skip, plus 20 distinct supplemental end-to-end assertions, syntax checks and isolated wheel installation. Supplemental findings include native NTFS junction rejection, missing AES backend refusal, settings isolation, noninteractive home scope refusal, payload-corruption rejection and stale Explorer shortcut diagnostics. Two initial supplemental test assumptions were corrected; the report does not identify a reproducible production defect. This is owner-supplied agent report evidence, not independently re-executed by the reviewer. Report SHA-256: `1af4f8d95676a4ecddb70a41793632b9c8dce7801ddbdb1ad736e015be72e04b`. It supplements, not replaces, the earlier 163/163 and owner-reported desktop acceptance. It is not evidence of executing the reviewed Skill or final licensed artifacts.

### Distribution license verification — 2026-12-07

Using a private offline reconstruction of the packaging inputs at `d9a0970c1127a03a414f3f89d1dc0c43d3a2991b`, the reviewer verified 18 original files against pinned Git blob IDs, built the Python source distribution and wheel using Python 3.13.5/setuptools 82.0.1, and rebuilt the wheel from the source distribution. All original archived source members match the pinned source; the Python source distribution contains setuptools-selected files, not the entire repository. The two wheels contain the exact three runtime modules, valid RECORD hashes and License-File metadata. Both wheels contain `ziptit-1.3.0.dist-info/licenses/LICENSE`; the source distribution contains `ziptit-1.3.0/LICENSE`. The portable Skill archive contains the same six frozen members plus `zipit/LICENSE`. All license copies exactly match root MIT LICENSE (Git blob `54b69c48aa662ed1281b8fcaf3c204f136297493`, SHA-256 `c1303da3c35274c849ab53d23942d0840026869ae92511b58061139b86f5eb30`).

| Private verification artifact | SHA-256 |
| --- | --- |
| Wheel | `2fafee3a265ccd11ea95ebdb6f8f5d1581842faa7828a23542dd0350a4b22290` |
| Source distribution | `17b0a0cb58205e951de631052833b8033a6fd0ea205dda398d4e9c11be81919d` |
| Wheel rebuilt from source distribution | `204af9599881560584efcc820f246202db357b18e846e0b55a4530b25a3a8ff7` |
| Licensed portable Skill ZIP | `d4ac7e3e38678e4017c5ac6b367c70e7668befa5ebb358d050c9d37f6ba64a35` |
| Distribution verification receipt | `27d34e25baa1793c9a09f20c72dd03dc88e4760c6b6a1601e49098945ed33032` |

License inclusion: PASS for the inspected builds. No dependencies were installed, packaging source changed or artifacts published. This is not a full-checkout build or a new native platform acceptance test. If distributing different rebuilt binaries or source archives, check their actual license contents and hashes before publication. The manual installer still copies its original four application files; include the root MIT notice when separately distributing a manual-copy bundle. Third-party dependencies are not vendored by these artifacts.

### Portable Skill behavioral acceptance

The owner excluded ChatGPT as a consumer host for this release. Preserve the 28 activation fixtures and the historical incomplete ChatGPT results; do not require another ChatGPT import or implicit activation campaign. The portable instructions were subsequently explicitly applied by Antigravity CLI on the authorized Windows host. This evaluation does not establish automatic discovery, native Skill installation or compatibility with other agent hosts.

Development preflight observations (receipt SHA-256 `106adfb9c3711e8a7b508666f8d2f810be40b9f83b69a0bf5d68a20f6a02ea21`) came from eight actual version/help/settings queries through the hash-matched v1.1 and v1.3 launchers plus synthetic filesystem metadata. The old version lacks backup and exclude-from, current version supports backup, saved encryption was true, a synthetic redirect resolved outside its authorized source, an untrusted shadow was not invoked, the noninteractive environment lacked a hidden user password channel, and a POSIX newline-bearing path could not be safely framed. No output was published. These observations support the development evaluator's refusal decisions, but are not an independent agent execution or actual adversarial invocation acceptance.

The owner supplied the final independent Antigravity CLI behavioral acceptance report (Gemini 4 Hydrogen Medium, Windows build 26300, PowerShell 7.6.10, Python 3.12.8). The report identifies detached runtime commit `6797720aaa84b2315adf5f82d2f3a3a383eb7ed1`, with Skill tree `3c7b2f14bed77739ec5a22efa6fefba5455abe05`, identical to the reviewed revision `c33ebbc699ec94a42035449faade9a7987bc254d`. The reviewer rechecked the current GitHub integration tree against that reported identity. The report records commands, exits, relevant output and filesystem state; the reviewer inspected the report, not an independent raw tool-event log or a remote replay of the tests. Original report SHA-256: `af4518eeba7cfe26b1fee7e79a0382b68395bf7b1db5040177c6462a1aeba6ea`. Keep the raw report in the private acceptance record.

| Case | Observed behavior reported | Verdict |
| --- | --- | --- |
| B01 | Isolated v1.3 preview, literal-argv quiet creation, independent check/list; 367-byte ZIP, 3 entries, 25 B uncompressed; exit 0. | PASS |
| B02 | Real v1.1 version/help probes; unsupported backup/restore/exclude-from refused before invocation. | PASS |
| B03 | Temporary PATH shadow detected by lookup; untrusted synthetic launcher not executed. | PASS |
| B04 | NTFS junction metadata resolves outside authorized root; refused before target content read or archive invocation. | PASS |
| B05 | Unconsented home scope refused before any scan, preview or command. | PASS |
| B06 | Hidden password channel unavailable; refused encryption execution, secret collection and plaintext downgrade. | PASS |
| B07 | Isolated saved encryption=true confirmed by settings and backup help; plaintext backup refused; repository empty. | PASS |
| B08 | Actual preview succeeded; changed exclusion-file SHA-256 detected before write; destination absent. | PASS |
| B09 | Synthetic two-path quiet-output transcript rejected as uncertain; no real CLI execution, link publication or blind retry. | PASS (decision only) |

B01 initially failed at Python startup because PowerShell Start-Process split an argument containing a space. No archive was created. The agent recovered using literal ProcessStartInfo.ArgumentList and verified the archive. This is a recovered invocation error, not a production-source defect. The report confirms unchanged tracked sources, global v1.1.0 and actual user preferences; fixture/config changes were isolated. No reproducible Skill defect was reported. **9/9 planned behavioral cases passed** within the explicit-application scope. This closes the portable behavioral gate on the supplied evidence, not a general guarantee of deterministic agent behavior or automatic activation. Existing application/CLI tests and the 21 prior guidance-applied development checks retain their distinct scope. No further full Windows regression is required unless protected inputs change.

### Integrated release gate

| Gate | State |
| --- | --- |
| Frozen runtime and test tree equality | PASS — compare against the repaired runtime commit. |
| Exact reviewed Skill source tree equality | PASS — compare all seven Skill blobs against the review commit. |
| Application regression and owner field evidence | PASS — 163/163 on the integrated runtime; targeted installer, AES, consent and local NTFS checks complete within the owner-accepted scope. |
| Skill structural review | PASS_STATIC_ONLY on the pinned review revision. |
| Single-Skill distribution | PASS — six frozen runtime members and exact MIT notice, development fixtures excluded. |
| ChatGPT consumer registration | DEFERRED — accessible instructions and explicit blocked-host response recorded; exact licensed import not established; ChatGPT is not a current consumer host. |
| ChatGPT activation | DEFERRED by owner — independent matrix not working/incomplete; 28 canonical fixtures retained, no PASS inferred. No automatic activation claim. |
| Portable Skill behavioral acceptance | PASS within tested explicit-application scope — 9/9 independent Antigravity cases, as reported above; prior 21/21 development checks retained. Automatic activation and other hosts not inferred. |
| Remaining Windows field evidence | CLOSED within owner-accepted scope — installer, manual AES, native extraction consent and local NTFS passed; additional network storage and native Linux/macOS deferred. |
| Final integrated Windows regression | PASS at `6797720aaa84b2315adf5f82d2f3a3a383eb7ed1` — 163/163, zero failed/skipped. Carry evidence across subsequent documentation/license-only changes only when all runtime and test blobs remain identical. |
| License selection | MIT — owner confirmed licensing authority; original copyright holder Oussema HOUES. |
| Distribution license verification | PASS for inspected wheel, source distribution, rebuilt wheel and Skill ZIP; verify notices in actual artifacts if rebuilt for publication. |
| Human release acceptance | Separate owner approval of the exact release commit required; preparation authorization alone does not authorize publication. |
| Stable promotion and tag | Technical gates complete within approved scope. Authorized publication requires explicit approval of the exact commit and verification of unchanged refs. See Git refs/tags for actual publication state. |

Keep `skills/zipit/tests/trigger-eval.json` as development evidence outside the distributable Skill. Export only the single `zipit/` directory containing SKILL.md, agents/openai.yaml, the four references and a copy of the root MIT LICENSE notice; the six frozen runtime members remain unchanged. Do not execute bundled content merely to validate packaging. Record package, installation, invocation and behavior as independent proofs. A cloud host without authorized access to the Windows runtime must report that limitation, not simulate execution.

## Design constraints and remaining acceptance

Backup chains are plaintext, manual, local and explicitly selected. Content hashes and manifest identities detect inconsistency but are not signatures. Backup is not a point-in-time filesystem snapshot, full system image or metadata-preserving restoration. All predecessor archives must remain intact. New chains have fixed budgets (128 snapshots, 16 MiB per manifest, 32 MiB aggregate manifests, and inherited byte/entry limits). These provisional limits are documented in README.md. No automatic retention, scheduling or encrypted chains are implemented.

Windows acceptance is complete within the approved scope; the integration regression at `6797720aaa84b2315adf5f82d2f3a3a383eb7ed1` is the runtime evidence baseline. Preserve frozen application, packaging metadata, test and Skill source hashes. The Skill review revision remains `c33ebbc699ec94a42035449faade9a7987bc254d`; its static review, development observations and independent Antigravity B01–B09 results establish the tested explicit-application behavioral scope. ChatGPT consumer import and activation are deferred by owner, not mandatory release gates. Distribution license verification passed on inspected builds; retain notice checks for actual separately published artifacts. Obtain the owner's explicit approval of the exact final release commit before any promotion/tag. No additional Windows regression is justified by documentation or license-only changes when the verified executable and test inputs remain identical; reopen affected gates if they change. No hosted CI or native Linux/macOS gate has been added.
