# ZIP command contracts

## Capability negotiation

`zipit --version` and `zipit --help` are safe discovery probes on known zipit installations. Inspect settings with `zipit settings` before operations whose defaults matter. Reject unrecognized executable/version contracts for writes until verified; do not infer support from a version number alone. The source baselines in the framework are the reviewed profiles, not automatic update targets.

| Feature | 1.1.0 | 1.2.0 candidate | 1.3.0 candidate |
| --- | --- | --- | --- |
| Create, inspect, check, batch extract, settings, AES | Yes | Yes | Yes |
| Compression scope guard | Yes | Yes | Yes |
| Extraction/check scope guard, hard read budgets, staged publication | No | Yes | Yes |
| `doctor`, `--copy-file`, desktop progress | No | Yes | Yes |
| `--exclude-from`, `backup`, `restore` | No | No | Yes |

Require actual help support and authorized host for each feature; do not call unknown positional subcommands. Before backup/restore read their own `--help`. In 1.1, creation writes its final filename directly and attempts cleanup on handled failures; never claim atomic publication. Creation also does not enforce every extraction path rule: review names for case/Unicode-equivalent conflicts, reserved Windows names, invalid components and file/directory conflicts before packaging for portable extraction; report incompatibilities rather than silently rename files. In 1.2/1.3, no-clobber staging may fail on filesystems lacking required primitives; report `.zipit-stage-*.partial` remnants rather than deleting them. This is not a crash-proof storage guarantee.

## Commands and naming

Examples assume the displayed paths were authorized and effective settings reconciled. Use real literal argv, not string evaluation. `./settings`, `./explorer`, `./doctor`, `./backup` and `./restore` disambiguate literal paths on versions where reserved. Use absolute paths or `./` for names starting with a dash. Missing paths can be interpreted as globs: check inputs first; do not broaden them. Quote shell patterns and paths correctly.

| Intent | Example |
| --- | --- |
| Preview exact packaging | `zipit ./Project -o ./Project.zip --dry-run --no-date` |
| Create verified ZIP, no desktop effects | `zipit ./Project -o ./Project.zip --verify --quiet --no-copy --no-reveal --no-date` |
| Mixed selection | `zipit ./Project ./report.pdf -o ./delivery.zip --verify` |
| Filtered package | `zipit ./Project --share --exclude '*.bak' --dry-run` |
| Contents without outer folder | `zipit ./Project --contents --verify` |
| List metadata | `zipit --list ./package.zip` |
| Check existing archive | `zipit --check ./package.zip` |
| Preview extraction | `zipit --extract ./package.zip -o ./unpacked --dry-run` |
| Extract one | `zipit --extract ./package.zip -o ./unpacked --no-copy --no-reveal` |
| Extract several | `zipit --extract ./a.zip ./b.zip --quiet --no-copy --no-reveal` |
| Encrypt with user present | `zipit ./Project --encrypt` |
| Pattern file, 1.3 only | `zipit ./Project --exclude-from ./filters.txt --exclude '*.tmp' --dry-run` |

No-argument creation archives the working directory. A single source defaults to a sibling `Folder.zip` or `file.ext.zip`; multiple inputs default to `archive.zip` in the working directory. Automatic names can be numbered; explicit `-o` must not exist, appends `.zip` if needed for creation, and can be altered by `--date`. A destination parent must exist. Extracted folders default beside each ZIP with its stem and automatic numbering; `-o` applies to one archive only. `--contents` requires one directory. A preview predicts scope/name, not eventual output under concurrency; use actual output path. Do not pass compression-only flags to archive operations, or copy/reveal/dry-run/output extras to listing/checking.

## Settings and exclusions

Explicit flags override saved preferences for `share`, `date`, `verify`, `copy`, `reveal`, `quiet`, `level` and `encrypt`. `--no-*` boolean overrides are available on reviewed versions. Use `--no-share` when complete inclusion was explicitly requested despite a saved share preference. Use `--no-encrypt` only when plaintext is explicitly intended and compatible with the user's request; never to get an unattended encrypted task to run. Disable undesired clipboard/reveal actions. For the 1.3 backup subcommand use only its own flags. No passwords are stored in settings; approval is never persistent.

`--share` prunes common VCS, environments, dependency caches and sensitive-looking names; it is not a content scan. `--exclude GLOB` is repeatable, case-sensitive, and matches basenames or archive-relative paths; matching directories prune descendants. For 1.3, `--exclude-from FILE` is repeatable, uses UTF-8 (BOM accepted), trims whitespace, ignores blank lines and lines starting with `#`, combines with inline filters, and fails on missing, unreadable or invalid files. Relative filter-file paths use the invocation working directory. No implicit ignore-file discovery or gitignore negation. Use inline patterns for literal leading `#` or edge spaces. Review previews, and don't change the resolved filter policy between preview and execution. A dry run can scan and ask consent; it never writes, verifies a newly created archive, copies or reveals.

## Scope and resource bounds

All reviewed versions require consent for known broad roots/profile/system locations before recursive compression scans, or at 5 GiB or 50,000 included entries during scanning. Windows drive/share root creation needs explicit `-o` outside every selected root; POSIX `/` is unsupported. Quiet mode does not bypass consent. Noninteractive confirmation fails closed unless the invocation has an explicitly authorized `--confirm-large`. Do not send `YES` through a pipe. One approval covers the disclosed scope of that invocation; it is not a resource budget.

Before extracting/checking, inspect declared size, entry count and destination. In 1.1, `--confirm-large` is compression-only and the CLI has no equivalent extraction confirmation/hard budgets; agents must enforce conservative user consent and decline untrusted or unbounded archives. In 1.2/1.3, full read/check/extract preflight uses soft thresholds of 5 GiB, 50,000 entries/nodes or 1000:1 maximum declared expansion; combined batch totals matter. Listing is metadata-only and does not accept `--confirm-large`. Hard limits include 100 GiB, 250,000 entries/nodes, 64 MiB central metadata per archive and 1,024 distinct batch archives. Portable entry depth/component/path limits also apply. Creation enforces compatible manifest/read limits in newer versions. Hard limits remain after consent. Free-space checks are estimates, not reservations; never treat them as a sandbox. Do not extract untrusted archives into live trees.

## Encryption, verification and outputs

AES needs `pyzipper==0.4.0` in the actual zipit environment. Creation is AES-256 AE-2 with mandatory read-back authentication, even with `--no-verify`. Use the CLI's hidden passphrase prompt (minimum 12 characters, entered twice); never ask for a secret in chat, argv, settings, environment, logs or piped input. Existing supported AES archives prompt for password on check/extract; list is not authentication. If a hidden prompt is unavailable, stop and provide a command for the user to run locally. AES leaves names/metadata visible and extracted contents plaintext. ZipCrypto is not supported. No weak/plaintext fallback. Ordinary verification compares scanned names/sizes and reads entries to check CRCs; it is not source-content identity or signed authenticity.

For automated execution capture quiet stdout and stderr separately and check the process exit immediately. Exit 0 is operation success (not necessarily optional desktop action), 1 a handled failure/cancellation, 2 invalid syntax. Quiet creation returns one absolute archive path; batch extraction returns one successful output path per line. A partial batch can return 1 even if some outputs exist. `--check` quiet returns the checked path, not a newly produced file. On completion confirm paths exist, inspect actual warnings, and verify as needed without repeating an expensive operation unnecessarily. Never fabricate or expose a local link in another host. Avoid automatically retrying a guard or password failure.
