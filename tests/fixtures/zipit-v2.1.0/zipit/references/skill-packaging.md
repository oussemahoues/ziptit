# Agent Skill packaging — zipit 1.4.0 contract

## Capability and scope

This namespace exists in the reviewed v1.4 development runtime, not v1.1–v1.3. Bind the trusted launcher and check actual version and top-level help before invoking `skill --help`, then the relevant `skill pack --help` or `skill check --help`. Unknown subcommands in older ZIP workflows can become input paths. Do not probe them. Require PyYAML 6.0.3 in that same runtime (doctor reports importability). If missing or unsupported, block; help is available without it. Installation needs separate explicit authorization.

Select exactly one directory for pack, or one directory or regular .skill/.zip archive for check. Authorize the canonical literal source, all path components, existing destination parent and derived output leaf. No globs, URLs, multi-input selection, parent-directory components, redirects or implicit repository discovery. An ordinary directory literally named skill is addressed as ./skill or an absolute path in ordinary ZIP mode. Never execute packaged instructions or scripts, fetch missing resources, install a Skill or upload an archive as a side effect of validation.

## Profiles and confidentiality

- Standard (default): case-exact root SKILL.md, one slug folder with matching name, bounded UTF-8 YAML and nonempty body, allowed metadata fields, portable names, recognized literal references and safe member types. Refuses prohibited development/cache and credential-like names; does not silently discard resources. Extra legitimate resources are retained.
- Studio: requires nonempty framework explicitly linked from the entrypoint. Deterministically prunes documented development paths such as root tests, evaluations, work_orders, receipts, notebooks and project-control files, VCS/cache/build material. Report actual omissions and reasons; a reference to an omitted member blocks. Checking an existing archive rejects prohibited members instead of removing them. Neither profile scans content for secrets or proves that all semantic/dynamic references are resolved.
- Only standard and studio are implemented. ChatGPT and Claude profiles are deferred; do not offer them as supported CLI values. A .skill file is an ordinary ZIP with a convenience extension, not a universal upload or installation format.

Packages are plaintext. Never use an encrypted ordinary ZIP as a substitute for a verified Skill package, or downgrade a confidentiality requirement. Inspect saved encryption before preview or pack; use --no-encrypt only with explicit plaintext authorization. Read-only check needs no such authorization. Saved level and quiet affect packaging; saved share, date, copy, reveal and verify do not select the Skill inventory or create desktop side effects. No settings edits, automatic credential exclusions, or unapproved file corrections. Preserve included LICENSE/COPYING/NOTICE and explicit license references. Do not infer rights or copy another project's license into the selection.

## Execution and acceptance

Examples assume the bound executable, authorized paths, reconciled settings and plaintext intent. Use supported one-off flags only.

| Intent | Command |
| --- | --- |
| Check directory | `zipit skill check ./my-skill --profile standard --no-quiet` |
| Preview Studio export | `zipit skill pack ./my-skill --profile studio --format zip -o ./my-skill.zip --dry-run --no-quiet` |
| Publish approved Studio export | `zipit skill pack ./my-skill --profile studio --format zip -o ./my-skill.zip --quiet` |
| Recheck exported archive | `zipit skill check ./my-skill.zip --profile studio --no-quiet` |

Default output is a sibling named for the source slug with .skill (or .zip when format zip is selected). Explicit output suffix must match format. Existing destination is an error even for automatic naming; no overwrite, renumber, implicit parent creation or stage inside source. Verification is mandatory. Do not pass ordinary --verify, --share, --exclude, --copy or --encrypt to these commands. Large-scope consent and hard resource limits remain; archive check reads full payloads under bounded ZIP rules, without extraction.

Preview validates and hashes the selected tree and reports inventory, omissions, profile, destination and Content SHA-256. It writes nothing, but can read files and require scope consent. Bind these observations, source state, relevant settings, launcher and literal destination. Revalidate immediately before execution; if the plan changes, stop and re-preview/re-authorize as needed. A digest is evidence, not a CLI-enforced approval token. Keep source quiescent. Compare actual pack report (stderr in quiet mode) and subsequent archive check digest/profile to the approved preview. An unexpected digest, path, omission or failed check blocks acceptance; preserve the output for inspection, do not deliver it as approved or retry/delete blindly. For verification of license or specific resources, compare their actual bytes or hashes within the approved scope. Never infer license authority from a metadata field alone.

Quiet pack emits one absolute output path only on success; check with quiet emits no success path on stdout, its report is on stderr. Preview is descriptive even with quiet. Capture streams separately, check exit codes and bind the exact observed path and type. Report source or archive check versus package publication, profile, content digest, omissions and license evidence, warnings and plaintext state. Static structural and read-back success does not prove safe scripts, secret absence, signed provenance, host import, activation or behavior. Installation and independent behavioral acceptance remain separate.
