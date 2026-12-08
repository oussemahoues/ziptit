# Changelog

Distribution/repository name: `ziptit`. Installed command: `zipit`.

## 1.5.0 — development candidate

- Implement explicit backup list, check, diff and consolidate operations while preserving schema-1 snapshots. List is metadata-only; full check verifies every payload including superseded data. Diff requires identical stored scope and compares full logical entries, not timestamps. Consolidation streams an independent full baseline and never prunes existing archives.
- Bound aggregate directory enumeration, archive attempts, manifests, central metadata, declared payloads and actual verification passes; share metadata/verification work across common predecessors. Reject redirected paths, saved encryption without explicit plaintext authorization, unsafe stages and concurrent output collisions. Preserve the original backup/restore interface apart from documented first-token lifecycle command names (use ./NAME or absolute paths for literal source directories).
- Audit repairs: charge attempted archive declarations before later metadata rejection, bind verified stage to writer-created identity, and perform final source/parent/stage/settings checks after the last progress checkpoint. Reject explicit Windows UNC/device/drive-relative paths and Windows drives reported as remote. Native path/handle behavior remains subject to host acceptance.
- Add 31 tests across lifecycle and portable Skill coverage, preserve inherited tests with version/fixture adaptations and require at least 262 at the strict gate. Full audited development run: 248 passed, zero failures, 14 environment skips. Exact released v1.4 created the source chain and independently restored the audited v1.5 installed-wheel consolidation without predecessors. Private wheel/sdist/rebuilt wheel, base and reused-YAML installed smokes verified.
- Add Agent Skill v2.2.0 lifecycle contract, metadata/full-check separation and independent-baseline acceptance guidance. Freeze the nine v2.1.0 source blobs alongside the existing seven v2.0.1 blobs; preserve 38 historical expected trigger labels and add ten, not an activation claim. Verified current licensed Studio export and historical v2.1.0 byte-identical export.
- Native Windows strict acceptance, fresh installation combinations, manual-installer disposition and independent v2.2.0 behavior remain pending. Stable v1.4.0 remains unchanged. See [v1.5 evidence](docs/v1.5-validation.md).

## 1.4.0

- Add Standard and Studio Agent Skill source/archive validation, dry-run member inventory and verified `.skill`/ZIP packaging.
- Bound YAML parsing and recognized Markdown resource references; enforce portable names, source identity, SHA-256 content checks, bounded archive reads and no-overwrite publication. No host import, execution of Skill content or automatic dependency installation.
- Add optional pinned `skill` extra (PyYAML 6.0.3), diagnostics and installer switch. Ordinary ZIP operations remain dependency-free.
- Add portable Agent Skill v2.1.0 with version/backend gating, profile selection, plaintext policy, preview reconciliation and truthful output/digest acceptance. Preserve the seven historical v2.0.1 fixture blobs and 28 trigger cases; add ten expected trigger labels, not an activation claim.
- Add 68 regression tests, including a literal malformed-backslash ZIP header fixture that does not depend on Windows writer normalization. Strict Windows gate passed: 231 tests, 229 passed, zero failures, two permitted symlink skips, exit 0. Native junction refusal, four fresh isolated pip installations and eight independent explicit-application Skill cases passed. Final private wheel, source distribution, rebuilt wheel and portable Skill ZIP passed content and MIT notice verification.
- Accepted scope: Windows local NTFS and validated pip installation combinations. The owner explicitly deferred native manual installer/launcher acceptance; the files remain available but unvalidated for this revision. Native Linux/macOS, additional network storage, secondary host profiles and ChatGPT consumer activation remain deferred. See [v1.4 acceptance record](docs/v1.4-validation.md).

## 1.3.0

- Add repeatable `--exclude-from FILE`: UTF-8/BOM, trimmed lines, comments and blank lines, combined with inline patterns and optional share preset. Invalid pattern files stop before writing output.
- Add explicit `backup SOURCE --to DIRECTORY [--previous SNAPSHOT]` and `restore SNAPSHOT -o NEW_DIRECTORY`, with canonical versioned manifests and SHA-256 content hashes. Support complete baselines, changed-file increments, deletion records, directory-only changes, branches and no-change runs.
- Validate every predecessor, scope, transition, path and payload before creating an increment or publishing a restored tree. Preserve immutable previous archives, no-clobber staging, consent and hard chain budgets. No encrypted backup chains, automatic pruning, scheduler or cloud service. Saved encryption fails closed unless plaintext is explicitly authorized.
- Include `zipit_backup.py` in wheel and manual installation; update CLI help, docs, agent skill and release gate. Windows automated acceptance of the repaired v1.3 runtime includes inherited v1.2 coverage; stable publication requires separate owner approval.
- Repair Windows regular-file identity comparisons to use consistent handle-based metadata while checking path binding; add seven regression cases. Native Windows revalidation passed: 163 tests, 162 passed, zero failures and one permitted symlink skip. Owner-reported desktop, pipx and F: storage acceptance passed.
- Integrated runtime `6797720` passed strict Windows regression: 163/163, zero failures or skips. Installer, manual AES and native extraction confirmation passed; the owner accepted local NTFS scope and deferred additional network storage and native Linux/macOS. Frozen runtime and test code unchanged.
- Skill v2.0.1: verified source, accessible registered instructions and 21/21 explicitly guidance-applied ChatGPT sandbox checks; independent explicit-application Antigravity behavioral evaluation passed 9/9 planned cases, including one decision-only transcript test; ChatGPT consumer import/activation deferred by owner. The licensed portable Skill archive preserves all six frozen runtime members and includes the MIT notice.
- Supplemental owner-supplied Antigravity application report confirms 162/163 strict tests, one permitted skip, 20 E2E assertions and isolated packaging. It is not a Skill acceptance result. Offline wheel, source distribution, rebuilt wheel and portable Skill ZIP license notice checks passed against the MIT source.
- Owner selected MIT (copyright 2026 Oussema HOUES) and authorized documentation/licensing preparation. All applicable technical gates passed within the owner-approved scope. Stable promotion and tagging require explicit approval of the exact release commit. See VALIDATION.md.

## 1.2.0 — unreleased P1+P2 candidate

### Reliability and safety (P1)

- Stage ZIP archives and extracted directory trees beside their intended destinations; publish completed results without overwriting a competing writer. Report residual stages and retain originals.
- Bound ZIP metadata, entries, path depth, combined declared/actual read sizes and batch size. Require fresh approval for large or suspicious expansion and reject unsupported safe-publication filesystems.
- Apply one portable entry policy to creation and extraction, including case/Unicode conflicts and invalid or reserved filename components. Check source identity and staged manifest before publication.

### Everyday usability (P2)

- Add opt-in Windows `--copy-file` for published files/folders. Preserve `--copy` as path text and saved settings semantics.
- Add an Explorer progress window, cooperative cancellation and UI-thread password/consent prompts. Keep already published results on cancellation; no force termination.
- Add read-only `zipit doctor` with PATH candidates, settings validity, optional AES backend and managed shortcut diagnostics.
- Put common workflows first in help and separate saved-preference overrides. Move desktop helpers into `zipit_desktop.py`; update wheel and manual installation together.

### Release acceptance

- Windows local validation is required, including real AES and 7-Zip interoperability and targeted P1/P2 tests. The repaired v1.3 candidate later passed inherited automated and owner-reported desktop/storage checks; the standalone historical v1.2 candidate is not separately approved. Linux/macOS native validation is deferred; no GitHub Actions requirement.
- This is not a published stable release. Version tagging follows acceptance. The historical v1.2 candidate was not separately licensed at that stage; the current integrated v1.3 candidate includes the owner's MIT decision.
- Reusable exclusion files and incremental backup are scoped to v1.3.

## 1.1.0 — released

- Optional AES-256 AE-2 creation, hidden password prompts, encrypted inspection/extraction and mandatory read-back authentication with the reviewed optional backend.
- Explicit per-invocation broad/large compression confirmation; Windows drive/share destination restrictions.
- Windows validation: 85 passed, 0 failed, 1 environmental skip; real AES and independent 7-Zip tests passed. Desktop and other-platform evidence remain distinct.

## 1.0.0 — released

- ZIP listing/checking, safe non-overwriting batch extraction, persistent preferences and opt-in per-user Windows Send To integration.

## 0.x — initial releases

- One-command current-folder or mixed-input ZIP creation, naming, filters, verification, quiet output, clipboard path copy and file-manager reveal.
