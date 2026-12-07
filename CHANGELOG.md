# Changelog

Distribution/repository name: `ziptit`. Installed command: `zipit`.

## 1.4.0 — development candidate

- Implement Standard and Studio Skill source and archive validation, dry-run inventory and verified `.skill`/ZIP packaging.
- Bound YAML parsing and recognized Markdown resource references; enforce path, inventory, hash, output and source-mutation checks. No host import, code execution or automatic dependency installation.
- Add optional pinned `skill` extra, installer switch, diagnostics and distribution manifest. Preserve dependency-free ordinary ZIP operations.
- Add 65 regression tests; development suite: 228 total, 215 passed, zero failed, 13 explicitly scoped skips. See [v1.4 validation](docs/v1.4-validation.md).
- Portable Skill v2.1.0 adds the Standard/Studio packaging contract, version/backend gating, plaintext policy and output/digest acceptance rules. Preserve all seven v2.0.1 fixture blobs under tests/fixtures and add ten expected trigger labels and two application regression tests. Current development regression: 230 total, 217 passed, zero failures, 13 scoped skips; new Skill checks 66/67 passed, one native Windows skip. The subsequent native campaign passed fresh isolated installations (4/4), native junction refusal and independent v2.1.0 behavior (8/8); strict Windows gate failed one backslash-path fixture. Reproduced Windows separator normalization in fixture generation, not a production-reader defect. Construct the literal malformed ZIP header names explicitly and test both reader branches. Development regression now 231 total, 218 passed, zero failures, 13 scoped skips. The corrected native strict retest passed on Windows: 231 tests, 229 passed, zero failures, two permitted symlink skips; exit 0. The isolated manual installer remains blocked. Secondary host profiles are deferred. Stable v1.3.0 is unchanged.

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
