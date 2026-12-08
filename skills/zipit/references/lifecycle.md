# Backup lifecycle — zipit 1.5.0 contract

## Capability, scope and confidentiality

These four nested commands require the reviewed v1.5 runtime. Bind a trusted launcher and inspect its version, top-level help, backup help and the exact nested help in that order. On v1.3/v1.4, do not probe unknown lifecycle words: backup can treat them as source paths. Literal directories named list, check, diff or consolidate use ./NAME or absolute paths with the original backup command. No automatic install, upgrade or substitute ZIP extraction.

Authorize one local existing repository for list, or exact unrenamed snapshot ZIP paths and their required predecessors for check/diff/consolidate. For consolidation separately authorize the existing destination repository and new baseline publication. No implicit latest selection, recursive repository search, unrelated repository reads, redirected paths, remote/network storage or parent-directory components. Preserve original filenames, earlier archives, live source and existing outputs. Listing and check/diff are read-only; do not create a restored tree, change settings or perform desktop actions. Snapshot manifests and data are plaintext; use --no-encrypt only for explicit compatible plaintext intent when saved encryption would otherwise block consolidation. Read-only operations do not require a plaintext write override. Encrypted chains are unsupported.

## Execution and observed evidence

Examples assume exact authorized paths, reviewed runtime, effective settings and consent. Replace SNAPSHOT, BEFORE and AFTER with literal paths, not patterns or inferred identities.

| Intent | Command | Acceptance |
| --- | --- | --- |
| Inspect repository | `zipit backup list ./Backups --no-quiet` | Metadata/chain transitions only; METADATA_VALID does not prove file contents. Report INVALID/INCOMPLETE and exit 1 when present. |
| Full chain check | `zipit backup check SNAPSHOT --no-quiet` | Exit 0; all stored payloads, including superseded ones, verified. |
| Compare | `zipit backup diff BEFORE AFTER --no-quiet` | Exit 0; both chains verified and identical stored source/filter scope. Report added, modified, removed paths and unchanged count; type changes are modifications, renames remove/add. Differences are not errors. |
| Preview consolidation | `zipit backup consolidate SNAPSHOT --to ./Backups --dry-run --no-quiet` | Exact verified state and destination, no output; identity assigned at execution. |
| Publish consolidation | `zipit backup consolidate SNAPSHOT --to ./Backups --quiet` | Fresh verified independent schema-1 baseline, one absolute output path on success. |

Read-only list/check/diff quiet reports go to stderr with empty stdout, not a result path. Capture exit and both streams; no success claim from report text alone. Consolidation accepts its own --level, --dry-run, --confirm-large, quiet controls and authorized --no-encrypt; do not pass ordinary ZIP, saved filter or desktop flags. Inspect settings, bind exact input identities, chain state, destination and level across preview and execution. Re-preview after a material change; stop if scope, output identity or effective policy is uncertain. A preview is not a source freeze.

Repository enumeration, distinct archive count, declared bytes/nodes, aggregate manifests/central metadata and actual read passes are bounded; shared predecessors do not grant new budgets. Per chain 128 archives; per invocation 1024 distinct attempts, 250,000 directory entries, 250,000 archive entries/nodes, 100 GiB declared bytes, 32 MiB aggregate manifests and 64 MiB central metadata; each manifest at most 16 MiB. Respect large-work consent and non-bypassable caps. A missing predecessor, incompatible scope, invalid archive, budget refusal or cancellation blocks affected operations; do not guess, partially restore, prune or reset budgets. Metadata-only listing can include a payload-corrupt snapshot; require full check before asserting integrity. No signed provenance or future recoverability guarantee.

## Consolidation acceptance

The new baseline preserves the complete logical entries and stored scope of the selected state, stores every current file, and has null parent/baseline and no deletion records. No original source scan or temporary restored directory is required. Verify that the returned path is a fresh regular file in the approved repository, not a predecessor or stage. Run backup check on that exact result; compare selected and new logical states using backup diff (no changes expected). This establishes verified logical equality, not actual independent restoration. If independent restore is requested, use a separately authorized fresh isolated destination and only the consolidated archive in a controlled repository with no predecessors, then compare complete path/type inventory and SHA-256 hashes against the expected state. Never remove original archives or the live tree to prove independence. Report exactly which checks and restores were actually run, any residual stages, and explicit plaintext status. No retention recommendation based only on listing or consolidation success.
