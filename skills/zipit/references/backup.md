# Incremental backup and restore — zipit 1.3.0 through 1.5.0 contract

Use only on the bound trusted launcher after actual `zipit --version`, top-level help and subcommand help establish support. These operations are not ordinary ZIP creation/extraction. Snapshot ZIPs carry a schema-1 manifest and selected changed file data; each manifest defines the complete logical tree and the preceding snapshot identity. The CLI owns hashing, validation and publication.

For v1.5 list/check/diff/consolidate use the separate [lifecycle contract](lifecycle.md); these are not available in earlier versions.

## Preconditions

1. Obtain explicit one-directory source, existing separate repository, and (for restore) exact snapshot and new destination outside the repository. Source and repository must not overlap in either direction; restore destination and repository must not overlap. Resolve and authorize actual source, repository, selected snapshot, necessary predecessor reads and destination parent using the framework. Bind the approved chain and repository identity without guessing or reading unrelated snapshots. Use a controlled writable storage location with enough space. Do not infer authorization for a home/root scan. Keep source quiescent during backup.
2. Confirm the backup may be plaintext. File content, names, source paths and hashes are visible. Encrypted snapshot chains are not supported. A saved encryption preference blocks backup unless the user explicitly authorizes plaintext and `--no-encrypt` is supported. Do not interpret a backup request as permission to downgrade an encryption requirement. Ordinary encrypted ZIPs are a different workflow, not a substitute incremental chain.
3. Freeze effective `--share`/`--no-share`, `--level N`, `--quiet`/`--no-quiet`, inline exclusions and resolved rule-file policy for backup; use `--no-encrypt` only when explicitly approved plaintext is compatible with the request. If not authorized, a saved encryption preference must block backup. Restore accepts only its own flags (including quiet and consent). Preserve resolved source and chain identity. A changed scope/exclusion policy requires a new baseline, not continuation. The predecessor must be explicitly identified inside the repository; never guess from timestamp, filename ordering or latest listing. Preserve original content-addressed names; predecessors must stay alongside the selected snapshot. Do not delete, rename or automatically prune them.

## Execute

- Baseline preview: `zipit backup ./Project --to ./Backups --dry-run`
- Baseline: `zipit backup ./Project --to ./Backups --quiet`
- Increment preview: `zipit backup ./Project --to ./Backups --previous PREDECESSOR --dry-run`
- Increment: `zipit backup ./Project --to ./Backups --previous PREDECESSOR --quiet`
- Restore preview: `zipit restore SNAPSHOT -o ./Restored --dry-run`
- Restore: `zipit restore SNAPSHOT -o ./Restored --quiet`

Replace `PREDECESSOR`/`SNAPSHOT` with exact validated paths as separate arguments; examples assume the effective policy has been explicitly bound. For quiet backup/restore, use the same path-framing contract as ordinary CLI operations: validate control-character-free resolved path policy before execution, capture streams separately, check exit, bind returned path to the authorized repository or fresh restore destination, verify type/existence and distinguish publication from reuse. Backup previews may read/hash source data and validate chain payloads; they do not create a snapshot and cannot predict its final identity. Restore previews validate chain data but do not publish the tree. Preserve scope, filters and confidentiality across preview/execution. Revalidate launcher, resolved paths, predecessor identity, rule-file bytes or frozen patterns and relevant settings; source changes can legitimately alter the snapshot but invalidate materially changed preview or consent. Re-preview where needed.

A no-change increment returns the existing predecessor path (quiet execution) without writing another archive. Distinguish that outcome from new publication by comparing the resolved returned path with the bound predecessor identity; do not assume a new file. SHA-256 detects same-size and same-timestamp content changes. Renames are removal/addition; deletion records affect only reconstructed snapshot state, never original files. Empty directories are represented. Do not use ordinary `--extract` to restore any snapshot.

## Limits and failure

Apply the normal broad/large guards and hard read budgets to source and chain work. Chain validation may itself be expensive and require consent; apply 128 snapshots, 16 MiB per manifest, 32 MiB aggregate manifests and inherited byte/node budgets. Do not bypass them with guessed partial restores. Missing or corrupt predecessor, mismatched identity/scope, invalid manifest, path conflict, collision, insufficient space, cancellation or source changes block publication. A new baseline is a separate authorized operation, not an automatic fallback. Preserve earlier snapshots, original data and pre-existing directories; report leftover stages without deleting them.

## Acceptance

Report baseline/increment/no-change/restore, exact returned path, effective filters, plaintext state, observed verification and any warnings. The CLI verifies payload hashes and chain transitions before publishing; this is not signed authenticity, protection against a malicious replacement of the whole chain, guaranteed point-in-time filesystem consistency, or proof of future recoverability. A successful restore confirms reconstruction of the selected snapshot; for source-equivalence claims compare the restored tree against a separately trusted expected manifest or quiescent source, including paths and hashes. No scheduling, retention automation, cloud synchronization or automatic deletion.
