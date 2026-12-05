# v1.3.0 development candidate validation

## Baseline and release status

Built on the v1.2 P1+P2 candidate committed at `98a204ef938cc326a75dd60f4eb7b21c68050655` on `release/v1.2`; the original candidate ZIP's core module matches its committed Git blob. Stable `main` remains v1.1.0. Neither v1.2 nor v1.3 has passed the required Windows release gate. No hosted CI is required.

## Executed in the development sandbox

- Linux, Python 3.13.5: 156 tests run, 144 passed, zero failures, 12 skips. All 26 new v1.3 tests passed. The 12 skips are 11 AES-dependent tests (backend unavailable) and one native Windows drive-destination test.
- Reusable exclusions: multiple files and inline rules, BOM, comments, whitespace, blank files, directory pruning, preview/execution equivalence, literal patterns, missing/unreadable/invalid input and no output on failure.
- Backup and restore: complete baseline and increments, same-size and same-timestamp edits, unchanged files, renames, deletions, file/directory transitions, Unicode, empty files/directories and empty trees, explicit branching, no-change results, changed filter policy and preview behavior.
- Fail-closed behavior: missing predecessors, tampered manifests, invalid delta/baseline references, traversal and extra members, incorrect payload hash even with a valid ZIP CRC, scope consent, hard chain/byte limits, overlapping paths, saved encryption, injected permission/space failures, interruption and concurrent destination collisions. Original snapshots and competing destinations remained intact in the tests.
- Built the wheel without network access. Verified that `zipit.py`, `zipit_desktop.py` and `zipit_backup.py` are all present. Installed in an isolated virtual environment, verified CLI version/help, created a filtered baseline and increment, restored the increment and compared source/restored bytes. The POSIX manual launcher with both sibling helper modules also passed filtered ordinary ZIP verification and a baseline restore.
- The strict release validator correctly stopped because `pyzipper==0.4.0` is unavailable in this environment. Real AES acceptance was not achieved. Pipx-specific installation acceptance remains outstanding from v1.2; the isolated wheel installation is not a pipx test.

## Design constraints and remaining acceptance

Backup chains are plaintext, manual, local and explicitly selected. Content hashes and manifest identities detect inconsistency but are not signatures. Backup is not a point-in-time filesystem snapshot, full system image or metadata-preserving restoration. All predecessor archives must remain intact. New chains have fixed budgets (128 snapshots, 16 MiB per manifest, 32 MiB aggregate manifests, and inherited byte/entry limits). These provisional limits are documented in README.md. No automatic retention, scheduling or encrypted chains are implemented.

Run the strict Windows release gate (`validate_release.py`, 156 or more tests) in an environment with the encryption extra and independent 7-Zip. Exercise native Explorer interaction, clipboard paste, cancellation, pipx and manual installation, storage publication semantics, and backup/restore against non-sensitive fixtures on actual intended Windows storage. Verify restored paths and hashes independently. Do not promote until inherited and new applicable Windows acceptance criteria are met. Linux/macOS native cross-platform validation remains deferred. License choice and stable tagging remain owner decisions.
