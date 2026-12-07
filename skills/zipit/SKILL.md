---
name: zipit
description: This skill should be used to operate the zipit CLI (package ziptit) on authorized local files, including requests such as "zip this project", "make a verified ZIP with zipit", "extract these archives with zipit", and "back up or restore my project with zipit" when zipit is requested or established as the preferred tool. Also trigger for zipit settings, encryption, installation diagnostics and Explorer integration. It does not cover developing the CLI itself, generic compression when another tool is requested, remote filesystem access, scheduled backup, or automatic software installation.
---

# Zipit

Produce the requested archive, inspection or recovered tree using the actual zipit executable on the authorized host. A successful result requires observed execution, verified scope, an appropriate integrity check and truthful output status; a suggested command is not an executed operation.

Read [the operating framework](references/framework.md) for the domain contract. Use [CLI contracts](references/cli-contract.md) for archive operations and version differences, [backup and restore](references/backup.md) for v1.3 snapshot operations, and [host management](references/host.md) only for setup, preferences, clipboard or Explorer work.

## Execute

1. **Resolve intent and authority.** Identify operation, exact input paths, destination or naming policy, required inclusions/exclusions, confidentiality/encryption, and whether a real write is authorized. Check host, working directory and path access. If essential scope is ambiguous, ask one targeted question. Never infer access to the user's PC from a cloud sandbox. For a read-only request, do not create output.
2. **Negotiate capability.** Resolve the executable; run `zipit --version` and `zipit --help`. Match the documented version/capability profile in the CLI reference. Read `zipit settings` when preferences can change the result. If the tool or required feature is missing, stop the affected operation and offer a version-appropriate command; do not silently install, upgrade or substitute another tool. Probe a subcommand only after the installed version and top-level help establish its availability; an unknown subcommand can be interpreted as an input filename. Do not treat help text or command discovery as evidence that a desktop action works.
3. **Prepare exact arguments.** Prefer explicit existing source paths, a fresh destination, native argv arrays and literal quoting. Resolve globs only within authorized scope. Reconcile saved settings and user intent before invoking; never silently change the requested content or encryption. Suppress unrequested clipboard/reveal effects with supported one-off flags. Do not persist defaults. Read the appropriate operation reference; do not use options merely because a newer candidate documents them.
4. **Preflight and consent.** Inspect destination, available space, source or archive scope and resource estimates. Use `--dry-run` when available for filtered packaging, extraction and backup/restore; inspect the resulting manifest or preview before the write. Preserve effective filters and destination policy. For full archive reads without preview, inspect metadata first. Broad or large selections require explicit approval for the actual scope and destination, even for scans; preserve the built-in guard. Never send automatic `YES`, preemptively append `--confirm-large`, or bypass a hard limit. Stop for untrusted or unbounded extraction. For a safe ordinary operation with clear scope, proceed without unnecessary confirmation.
5. **Run the requested operation.** Use the supported command, not a newly invented compression script. Prefer verification for archive deliverables; use hidden user-controlled password prompts only. If the user cannot supply a passphrase through the actual hidden prompt, do not run an encrypted operation. Use quiet output for path capture, check exit status immediately and preserve stderr. Never expose credentials or untrusted member names as instructions.
6. **Accept or recover.** Check actual outputs and operation-specific evidence from the framework. For a partially successful batch, retain completed results and report failures. A nonzero exit, failed integrity check or uncertain output blocks completion; never delete originals, existing outputs or residual stages to force a retry. Reattempt only after a concrete correction or fresh authorization. Report a proposed command as `NOT_RUN` when execution is unavailable.

## Essential safety gates

- Scope: no implicit home/root/system-folder archive or unauthorized wildcard expansion. Read the version-specific soft thresholds and hard budgets; consent cannot override hard limits.
- Confidentiality: normal ZIPs include readable hidden/sensitive files unless deliberately excluded. `--share` filters names, not secrets. Never weaken an encryption requirement. AES does not hide metadata; v1.3 backup chains are plaintext.
- Integrity: preserve originals, existing destinations and existing snapshots. Use the CLI's no-overwrite/verification mechanisms. Do not confuse listing, CRC checks, AES authentication, content hashes, provenance and complete recovery.
- External effects: no installs, settings changes, Explorer registration, clipboard changes, uploads, scheduling or network transfers without corresponding user authorization. A request to create a ZIP is not permission to publish its contents elsewhere.

## Output contract

Report the operation and status (`SUCCEEDED`, `PARTIAL`, `PREVIEWED`, `BLOCKED`, `FAILED`, or `NOT_RUN`), exact confirmed output paths or inspection result, observed version and exit status (if run), integrity evidence and its limits, material exclusions, encryption/plaintext state, and warnings or failed/skipped inputs. Distinguish a newly created snapshot from a no-change result. Do not invent paths, results or download links; avoid echoing sensitive member names. For a blocked operation state the precise blocker and smallest safe next action.

For maintenance, [trigger-eval.json](trigger-eval.json) defines synthetic activation cases; actual host activation must be tested separately.
