# zipit

A small ZIP companion for everyday packaging, inspection and extraction, with optional AES password protection. The v1.5.0 development candidate adds backup lifecycle listing, checking, comparison and independent consolidation while preserving schema-1 snapshots. Published v1.4.0 provides Standard and Studio Agent Skill packaging; its accepted scope is Windows local NTFS and isolated pip installation (base, Skill, encryption and combined extras), with 231 strict native tests (229 passed, two permitted skips) and eight independent portable Skill cases. Native v1.5 acceptance and publication remain pending. See [v1.5 implementation contract](docs/v1.5-spec.md), [v1.5 development evidence](docs/v1.5-validation.md) and [v1.4 acceptance record](docs/v1.4-validation.md). ChatGPT is a development/evaluation environment, not a supported consumer host.

## Install

Requires Python 3.8 or later. Ordinary ZIP operations require no third-party runtime packages or external ZIP programs. AES encryption is optional and requires the reviewed `pyzipper==0.4.0` backend. Skill validation and packaging require the separate optional extra `skill` (`PyYAML==6.0.3`). Ordinary ZIP operations do not require either extra.

### Windows pip installation (v1.4 validated; v1.5 native acceptance pending)

From the reviewed source checkout or extracted source distribution, choose one installation in a fresh isolated environment. The four pip combinations (base, encryption only, Skill only, both extras) passed the v1.4 Windows installation campaign. Repeat isolated acceptance for v1.5 before claiming native installation support.

```powershell
py -3 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install ".[encryption,skill]"
& .\.venv\Scripts\zipit.exe --version
```

For the dependency-free base replace the install argument with `.`; for one optional backend use `.[encryption]` or `.[skill]`. Use the trusted interpreter and launcher from that environment. Do not replace an existing environment or global installation unintentionally.

### Alternative: pipx (separate host acceptance)

With Python, Git and pipx installed, the following convenience route uses the repository's current default branch. Pin a reviewed release ref for reproducibility. The v1.4 fresh-install evidence covers pip virtual environments; this pipx route is not separately accepted for v1.4.

```sh
pipx install git+https://github.com/oussemahoues/ziptit.git
zipit --version
```

For a local checkout, use an isolated environment. The optional extras are `.[encryption]`, `.[skill]`, or `.[encryption,skill]`; plain `.` installs the dependency-free base. Only use `pipx install --force` to replace an existing installation intentionally. If the command is not on PATH, run `pipx ensurepath` and open a new terminal. Update with `pipx upgrade ziptit`; on Windows run `zipit explorer uninstall` before `pipx uninstall ziptit` if you installed the Send To shortcuts.

### Windows: manual installer (acceptance deferred)

The revised `install.ps1` and `zipit.cmd` are retained but were not executed in an isolated native Windows profile. This route is explicitly outside the accepted v1.4 scope; use the validated pip route above. The following manual instructions describe the retained implementation and are not an acceptance claim. They can modify the live user PATH and installation. Use only with separate authorization and a suitable test environment.

From the reviewed source directory in PowerShell:

```powershell
.\install.ps1
```

The installer copies `zipit.py`, `zipit_desktop.py`, `zipit_backup.py`, `zipit_skill.py` and `zipit.cmd` into `$HOME\bin`, together with `zipit-LICENSE.txt` and adds that directory to your user PATH without requiring administrator privileges. It updates a prior manual installation in that location. Use `-Skill` for the pinned Skill backend, `-Encryption` for AES, or both switches together. For v1.4, native acceptance was deferred by the owner because an isolated Windows profile/host was unavailable. The v1.5 installer disposition is a separate gate. The pip installation evidence does not establish manual installer or launcher acceptance. If PowerShell blocks the script, inspect it first and use the manual commands below rather than weakening system-wide execution policy. Choose one installation method to avoid duplicate commands.

```powershell
$bin = Join-Path $HOME 'bin'
New-Item -ItemType Directory -Force -Path $bin | Out-Null
Copy-Item -LiteralPath .\zipit.py, .\zipit_desktop.py, .\zipit_backup.py, .\zipit_skill.py, .\zipit.cmd -Destination $bin
Copy-Item -LiteralPath .\LICENSE -Destination (Join-Path $bin "zipit-LICENSE.txt")
$userPath = [Environment]::GetEnvironmentVariable('Path','User')
if (($userPath -split ';') -notcontains $bin) {
    [Environment]::SetEnvironmentVariable('Path', ("$userPath;$bin").Trim(';'), 'User')
}
$env:Path = "$bin;$env:Path"
zipit --help
```

The launcher uses `py -3` if available, otherwise `python`. To uninstall, first run `zipit explorer uninstall` if you installed the Send To shortcuts, then remove `$HOME\bin\zipit.py`, `$HOME\bin\zipit_desktop.py`, `$HOME\bin\zipit_backup.py`, `$HOME\bin\zipit_skill.py`, `$HOME\bin\zipit.cmd` and `$HOME\bin\zipit-LICENSE.txt`; keep the PATH entry if it contains other tools.

### Linux/macOS: manual installation (native acceptance deferred)

```sh
mkdir -p "$HOME/.local/bin"
cp zipit.py "$HOME/.local/bin/zipit"
cp zipit_desktop.py "$HOME/.local/bin/zipit_desktop.py"
cp zipit_backup.py "$HOME/.local/bin/zipit_backup.py"
cp zipit_skill.py "$HOME/.local/bin/zipit_skill.py"
cp LICENSE "$HOME/.local/bin/zipit-LICENSE.txt"
chmod +x "$HOME/.local/bin/zipit"
export PATH="$HOME/.local/bin:$PATH"
zipit --help
```

Add the export to your shell startup file (`~/.bashrc` or `~/.zshrc`) for future sessions. Remove the launcher, all three helper modules and the copied license notice with `rm "$HOME/.local/bin/zipit" "$HOME/.local/bin/zipit_desktop.py" "$HOME/.local/bin/zipit_backup.py" "$HOME/.local/bin/zipit_skill.py" "$HOME/.local/bin/zipit-LICENSE.txt"`. Alternatively, run `python3 /path/to/zipit.py` with all three helper modules beside it. Do not mix helper modules from different versions.

## Usage

```text
zipit [paths ...] [options]
```

| Command | Result |
| --- | --- |
| `zipit` or `zipit .` | Archive the current directory beside it; broad or large selections require explicit confirmation. |
| `zipit Project` | Archive a selected directory. |
| `zipit report.pdf` | Create `report.pdf.zip`. |
| `zipit a.pdf b.txt Project` | Bundle mixed inputs into `archive.zip`. |
| `zipit "*.pdf"` | Match files using a wildcard. |
| `zipit "My Project"` | Handle paths with spaces. |
| `zipit -o backup.zip` | Set the output name/path. |
| `zipit --share` | Opt into a sharing exclusion preset. |
| `zipit --exclude "*.bak" --exclude "drafts"` | Exclude custom patterns. |
| `zipit Project --exclude-from rules.txt` | Read reusable exclusion patterns (repeatable). |
| `zipit --contents` | Omit the enclosing directory (one folder only). |
| `zipit --date` | Append local date/time, e.g. `Project_2026-12-05_120700.zip`. |
| `zipit --reveal` | Request File Explorer/Finder or open the containing directory on Linux. |
| `zipit --share --dry-run` | Preview included/excluded paths and destination without writing. |
| `zipit --share --date --reveal` | Create a timestamped sharing archive and locate it. |
| `zipit --verify` | Read the finished archive and check its entries, sizes and CRCs. |
| `zipit --encrypt` | Create an AES-256 AE-2 ZIP using hidden passphrase entry and mandatory verification. |
| `zipit --copy` | Copy the absolute ZIP path as plain text to the clipboard. |
| `zipit --copy-file` | Copy the published ZIP itself to the Windows file clipboard (paste as a file). |
| `zipit -q` or `zipit --quiet` | Print only the absolute ZIP path on successful creation. |
| `zipit --share --verify --copy` | Create a filtered archive, verify it, and copy its path. |
| `zipit --list bundle.zip` | List archive entries without extracting. |
| `zipit --check bundle.zip` | Check an existing archive's sizes and CRCs. |
| `zipit --extract a.zip b.zip` | Extract one or more archives to separate new folders. |
| `zipit --level 9` | Override compression level (0-9). |
| `zipit --confirm-large` | Explicitly approve a broad or large compression, extraction or check for this command only; hard limits still apply. |
| `zipit settings` | Display effective settings, built-in defaults and source. |
| `zipit explorer install` | Add Windows Explorer Send To ZIP, Extract and password-protected ZIP actions. |
| `zipit doctor` | Read-only installation, PATH, settings, AES and Explorer diagnostics. |
| `zipit backup Project --to Backups` | Create a complete, verified plaintext backup snapshot. |
| `zipit backup Project --to Backups --previous SNAPSHOT` | Extend the specified backup chain. |
| `zipit backup list Backups` | Inspect snapshot metadata and chain structure; no payload integrity claim. |
| `zipit backup check SNAPSHOT` | Fully verify selected snapshot and all predecessors. |
| `zipit backup diff BEFORE AFTER` | Verify and compare two same-scope logical states. |
| `zipit backup consolidate SNAPSHOT --to Backups` | Publish a verified independent full baseline. |
| `zipit restore SNAPSHOT -o Restored` | Restore a verified snapshot chain into a new directory. |
| `zipit --version` | Show installed version. |
| `zipit --help` or `zipit -h` | Show all options. |

Quote paths with spaces and glob patterns for consistent shell behavior. Use `./-filename` for names starting with a hyphen. Ordinary ZIP options can be combined; ordinary `--dry-run` always displays the preview and suppresses creation, verification, clipboard copy and reveal (even with `--quiet`). Backup/restore previews are read-only but verify existing chain data. Use `./backup` or `./restore` to archive a literal path with a reserved subcommand name. `--contents` requires exactly one directory; nested directory structures are preserved.

### Accidental large-archive protection

Ordinary projects, files and folders still ZIP without a confirmation prompt. The scope guard checks both implicit and explicit selections (including `zipit`, `zipit .`, globs and Explorer selections). It requires fresh confirmation in either of these cases:

- **Before recursive scanning:** a home/profile directory, its parent container, a drive/share or mounted filesystem root, or a recognized broad system/application-data location. On Windows this includes the system/profile containers at drive roots (Windows, Users, Program Files, ProgramData, Recovery, Recycle Bin and System Volume Information), profile AppData and environment-defined system/application folders. On macOS/Linux it includes conventional system, home, application-data and storage containers. Ordinary subfolders are not blocked merely because they live within a protected directory.
- **During scanning:** the included input reaches **5 GiB of uncompressed file data or 50,000 entries** (files plus directories, combined across all selected sources). Excluded files and pruned subtrees are not counted toward those thresholds. Confirmation occurs before archive creation and before any encryption password prompt. A directory listing may already have been read; the guard is not a scan-time or resource quota.

At a terminal, type uppercase `YES` to continue; any other answer, EOF or cancellation stops the operation with exit code 1 and no new archive. Explorer uses a native Yes/No warning dialog, defaulting to No. One affirmative answer covers that invocation; broad selections already approved before scanning are not prompted again at the size threshold. Quiet mode does not suppress safety confirmation. A dry run can also require approval because it scans the same source scope, but never creates output.

In unattended use, if confirmation is required, the command fails closed rather than reading redirected/piped input as consent. Pass `--confirm-large` only when the selection is intentional. It is invocation-only, not a saved setting. Example in PowerShell:

```powershell
zipit "D:\LargeProject" --confirm-large --verify
```

Windows drive and UNC share roots additionally require an explicit output ZIP path outside every selected root. For example, after confirming that the destination exists and is suitable:

```powershell
zipit 'D:\' -o 'E:\Backups\D-drive.zip'
```

The same prompt applies to this explicit root selection, unless `--confirm-large` is supplied. A root selected from Explorer or a bare command at a drive root without `-o` is refused with a hint to use the CLI. Archiving the entire POSIX `/` filesystem remains unsupported. Root and system-folder selections can still fail on unreadable files, links, junctions or other unsupported entries; confirmation never disables those safeguards. This is not a system imaging or disaster-recovery tool.

### Verified sharing and scripting

```sh
zipit --share --verify --copy --reveal
```

Verification reopens the finished ZIP, compares its entry names and uncompressed sizes against the scanned manifest, and reads every entry to check its CRC. This adds read/decompression time. It detects corruption and certain input changes, but does not prove source-file identity, confidentiality, authenticity or malware safety. On verification failure, zipit attempts to remove the failed archive and returns exit code 1 before any copy or reveal action.

Clipboard copy uses PowerShell on Windows, `pbcopy` on macOS, or `wl-copy` (Wayland), `xclip` / `xsel` (X11) on Linux. A graphical session and one supported utility are required; there are no additional Python dependencies. The copied value is a path, not the file itself. Paste it into a file picker or terminal as appropriate. If clipboard copy or file-manager launch fails, zipit keeps the archive and warns on stderr; exit code 0 still means archive creation (and optional verification) succeeded.

```sh
archive=$(zipit --verify --quiet)
```

```powershell
$archive = zipit --verify --quiet
```

Quiet mode suppresses normal summaries, progress and success messages for copy/reveal, while retaining warnings and errors on stderr. The archive path remains on stdout; check the exit code before using it. `--help`, `--version` and `--dry-run` still produce their requested output.

### Complete-before-publish outputs (v1.2)

ZIP creation and extraction use uniquely named sibling staging paths (`.zipit-stage-*.partial`). The ZIP is closed, its metadata and portable entry policy are checked, and its data is verified when requested (always for AES). Extraction authenticates/checks every entry before publication. The completed output is then published using a no-overwrite operation. Automatic names are renumbered on collisions, including concurrent publication; an explicit destination is never replaced. On Windows this uses exclusive rename, on POSIX files use a no-clobber hard link, and directories require a supported native no-replace rename. Unsupported publication operations fail rather than replacing another output. Use a destination you control, on a filesystem that implements the required semantics; remote/network filesystem behavior must be validated separately.

Handled errors and cancellation attempt to remove only the invocation's stage. Forced process termination can leave a staging path instead of a partial final archive or folder. Later writes report up to three existing stages in the output parent. They may belong to an active process; inspect them before manually removing anything. Staging paths are rejected as compression inputs unless explicitly excluded. Atomic visibility is not a guarantee of durability after hardware/power loss or on a filesystem that does not honor the required operations. Do not use this utility against adversarial concurrent changes to source/destination trees or treat it as a crash-consistent system backup.

### Windows file clipboard (explicit opt-in)

```powershell
zipit Project --verify --copy-file
zipit --extract a.zip b.zip --copy-file
```

`--copy-file` sets the Windows file-drop clipboard, so compatible desktop applications can paste the archive or the successfully extracted folders as items. It is not a file upload or a move/cut action. This option is Windows-only and uses PowerShell in STA mode with the Windows Forms clipboard API. It never runs on a dry run or for an unpublished stage. Explicit `--copy` and `--copy-file` are mutually exclusive; `--copy-file` overrides a saved path-copy preference for that invocation. It is not a persistent setting. Non-Windows use is rejected before any archive operation. Clipboard failure warns without invalidating the published result; a batch can still exit 1 while copying only its successful outputs. Paste support and clipboard availability depend on the receiving application and desktop session. Native Windows Explorer paste of a published ZIP was confirmed by the owner; paste of extracted folders and other receiving applications is not inferred from that check.

## Where the ZIP goes

| Input | Default output |
| --- | --- |
| Current directory / one directory | Beside the directory, named `Folder.zip`. |
| Single file | Beside the file, named `file.ext.zip`. |
| Multiple inputs | `archive.zip` in the current working directory. |
| `-o PATH` | The explicit path relative to the working directory (or absolute). |

The normal archive retains each source's outer name. With `--contents`, entries start inside the source folder. `-o` appends `.zip` if needed; its parent must exist. `--date` also applies to custom output names. Automatic names get `-2`, `-3`, etc. if needed; explicit output names must not already exist. Original files are not modified. A newly created ZIP is never included in itself; older archives in a selected directory are included unless excluded.

## Inspect and extract

```sh
zipit --list package.zip
zipit --check package.zip
zipit --extract package.zip
zipit --extract package.zip -o unpacked
zipit --extract a.zip b.zip --reveal
zipit --extract package.zip --dry-run
```

Listing is read-only; checking reads the entries and checks sizes and CRCs without extracting. Extracting creates a new folder beside each input ZIP, named after its stem (`package`, `package-2`, etc.). An explicit `-o` is allowed for one archive only; its parent must exist and its destination must not exist. The original ZIP is never deleted. Multiple inputs are processed independently; a failure does not undo a successful extraction of another archive. Duplicate input paths are skipped, and any failure returns exit code 1. Quiet extraction prints one successful output path per line. With multiple successful extractions, `--copy` copies the newline-separated result paths and `--reveal` requests the file manager for the first result. Dry run displays the proposed paths without creating files or launching desktop actions.

Creation and extraction share a portable entry policy: reject absolute/traversing paths, backslashes, links or unsupported special entries, Windows-reserved names, invalid components, and duplicate/case/Unicode-equivalent file and directory conflicts. Maximum path depth is 64 components, maximum UTF-8 component length is 255 bytes, and maximum UTF-8 archive entry length is 4096 bytes. A source that fails the policy is not silently renamed. Native filesystem name/length restrictions can still cause extraction to fail. The tool does not restore link targets, permissions or original timestamps.

### Extraction and check limits (v1.2)

Before checking or extracting, zipit preflights bounded central-directory metadata and declared sizes, entry/node counts, and expansion ratios. For a batch, it combines the eligible archive sizes and counts, checks available space per destination volume, then obtains any required consent before creating output or asking for passwords. Invalid members fail individually; a hard resource limit or declined confirmation stops the invocation before writes. Previously completed batch outputs survive a later handled failure. Cancel or a runtime hard-budget failure stops further extraction. `--dry-run` preflights but does not write or ask for passwords. `--list` is metadata-only; its metadata bounds apply even without decompression.

| Control | Threshold | Can approval override? |
| --- | --- | --- |
| Large aggregate input | 5 GiB or 50,000 entries/nodes | Yes, per invocation |
| Suspicious declared expansion | 1000:1 (any member or archive) | Yes, per invocation |
| Uncompressed data (creation/check/extraction) | 100 GiB | No |
| Entries or extraction nodes (including implicit directories) | 250,000 | No |
| Central directory size per archive | 64 MiB | No |
| Distinct archives in an extraction batch | 1,024 | No |

Large/suspicious extraction or check requires an explicit `YES`, a native Explorer confirmation, or `--confirm-large` for an already-authorized invocation. Redirected input, quiet mode and saved settings cannot bypass consent. Hard limits are also enforced while reading output data. Read/check/extract support STORE and DEFLATE (including supported WinZip AES versions); other compression methods are rejected rather than decompressed with an unbounded reader. Creation respects the same byte/entry/metadata bounds and validates its staged manifest even without `--verify`.

Each extracted file is written exclusively inside a new staging directory, its streamed size checked and its applicable CRC/AES authentication verified; files are flushed before publishing the completed tree. Actual output budgets and per-member declared size are enforced before writes. This is defensive extraction, not a malware scanner, CPU/memory sandbox, or guarantee against an attacker with write access to the destination. Extract trusted archives only. AES metadata is not authenticated by the ZIP format. Use a fresh controlled destination and leave free space for filesystem overhead.

## Persistent settings and defaults

```sh
zipit settings
zipit settings show
zipit settings path
zipit settings set verify true
zipit settings set reveal true
zipit settings set level 9
zipit settings unset reveal
zipit settings reset
```

| Setting | Built-in default | Meaning |
| --- | --- | --- |
| `share` | `false` | Use the sharing preset for compression. |
| `date` | `false` | Add a timestamp when creating a ZIP. |
| `verify` | `false` | Verify new ZIPs after compression. Extraction always checks CRCs. |
| `copy` | `false` | Copy successful output paths (creation/extraction). |
| `reveal` | `false` | Reveal successful output (creation/extraction). |
| `quiet` | `false` | Suppress normal progress and summary messages. |
| `level` | `6` | DEFLATE compression level, 0-9. |
| `encrypt` | `false` | Request AES password protection when creating archives; passwords are never saved. |

Explicit command-line options override saved preferences, which override the built-in defaults. Use `--no-share`, `--no-date`, `--no-verify`, `--no-copy`, `--no-reveal`, `--no-encrypt`, or `--no-quiet` for a one-off override. Compression-only preferences do not affect inspection or extraction. `--contents`, `--exclude`, `--exclude-from`, `--dry-run`, `--confirm-large`, `--copy-file` and output paths are intentionally per-command. Large-scope confirmation cannot be disabled in persistent settings. To archive a literal folder named `settings`, `explorer`, `doctor`, `backup` or `restore`, prefix the name with `./` or use an absolute path.

Settings are stored per user as JSON: `%LOCALAPPDATA%\zipit\settings.json` on Windows, `~/Library/Application Support/zipit/settings.json` on macOS, or `$XDG_CONFIG_HOME/zipit/settings.json` (default `~/.config/zipit/settings.json`) on Linux. `ZIPIT_CONFIG` can point to a separate settings file. `settings unset KEY` restores one built-in default; `settings reset` restores all. Invalid settings cause operations to fail with a recovery hint rather than silently changing behavior.

## Windows Explorer: ZIP and Extract selections

Opt in once from a terminal after installation:

```powershell
zipit explorer install
zipit explorer status
```

In File Explorer, select one or more files/folders, right-click, then **Send to > zipit - ZIP selection**. On Windows 11, first choose **Show more options** when needed. A single selected item gets its usual archive name; a mixed selection is bundled into one `archive.zip` (with automatic collision numbering) beside the first selected item. Select one or more ZIP files and choose **Send to > zipit - Extract ZIPs** to extract each into its own new folder. All actions respect saved defaults except quiet mode, which is disabled for the completion/error dialog. ZIP actions require the same large-scope confirmation via a native Yes/No dialog (default No); drive/share roots without an explicit output must be handled in the CLI. Choose **Send to > zipit - ZIP selection (password protected)** to force AES creation with a hidden password dialog. Extracting encrypted ZIPs also prompts in a hidden dialog. Re-run `zipit explorer install` after upgrading. Python Tcl/Tk is required for the Explorer progress, confirmation and password dialogs. If the desktop window cannot start, the Explorer action refuses before processing; the terminal remains available. No administrator privileges or global file-association changes are required. The entries are per-user Send To shortcuts, not top-level context-menu verbs. The standard Windows command-line length limit applies to very large selections. Keep the installed Python environment and script available. Re-run `zipit explorer install` if the installation moves.

The progress window reports the current phase (scan, inspection, compression, extraction, verification, publication) and bytes for the current file, rather than pretending to know the time remaining. Press **Cancel** or close the progress window to request cooperative cancellation. Streaming compression, extraction and verification check cancellation at bounded chunk boundaries; directory listing, filesystem calls, flushing and final publication can take longer. The current unpublished stage is cleaned up on a handled cancellation, while completed batch outputs remain. A cancellation requested after successful publication does not undo it. A cancelled password entry stops the remaining batch. No force-kill or automatic deletion of completed outputs is used.

Remove only the zipit-managed shortcuts with `zipit explorer uninstall`. The installer refuses to replace or remove unrelated shortcuts with matching names. The owner confirmed real Windows Explorer menu visibility, compression/extraction, password masking, progress and cancellation on the repaired v1.3 candidate. Command dispatch and shortcut registration also have automated tests. See [VALIDATION.md](VALIDATION.md) for the exact tested scope and remaining evidence.

## Share preset and filters

`--share` is off by built-in default. Enable it explicitly or save the preference with `zipit settings set share true`. It prunes directories named `.git`, `.svn`, `.hg`, `.venv`, `venv`, `node_modules`, `__pycache__`, `.pytest_cache`, `.mypy_cache`, or `.ruff_cache` (case-insensitive), and excludes these filename patterns (case-insensitive):

```text
.env .env.* .npmrc .pypirc .netrc id_rsa id_ed25519
*.pem *.key *.p12 *.pfx *.log *.pyc *.pyo .DS_Store Thumbs.db
```

Some of these files may be legitimate deliverables. To keep any of them, omit `--share` and use your own `--exclude` options. Custom exclusions are case-sensitive shell-style glob patterns matched against both basename and full archive-relative path (use `/` separators). A matching directory and all its descendants are skipped; `--exclude` is repeatable. A trailing `/` is accepted. A directory's name is omitted from the archive-relative path in `--contents` mode. An exclusion count represents items or pruned subtrees, not the number of all descendants. If filters leave no files and exclude at least one item, the command fails rather than quietly creating an empty deliverable.

**Not a secret scanner:** the preset does not inspect file contents or guarantee that credentials, confidential data or unnecessary files are absent. Review the preview/archive before sharing. Normal `zipit` includes hidden files, credentials, existing ZIPs and other readable source contents unless explicitly excluded.

## Reusable exclusion files (v1.3+)

Keep rules in an explicitly selected UTF-8 text file (a UTF-8 BOM is accepted). Use one pattern per line; surrounding whitespace is trimmed, and blank lines and lines beginning with `#` are ignored. There is no automatic discovery, inline comment syntax, negation or Git ignore semantics. Patterns use the same case-sensitive basename and archive-relative path matching as `--exclude`; a matched directory is pruned. Use explicit `--exclude` for a literal leading `#` or edge whitespace. The pattern-file path is relative to the working directory unless absolute. A missing, unreadable, non-regular or invalid UTF-8 file fails before output creation. Multiple files and inline patterns are combined, alongside `--share` if enabled.

```text
# Packaging rules
node_modules/
.venv/
*.log
drafts/
```

```powershell
zipit Project --exclude-from .zipitignore --exclude '*.bak' --dry-run
zipit Project --exclude-from .zipitignore --exclude '*.bak' --verify
```

## Incremental backup and restore (v1.3+)

**This is a manual, local, plaintext file-content backup, not a system image or a filesystem snapshot.** Backup archives and their manifests disclose file data, filenames, absolute source paths, filters and content hashes. Encrypted backup chains are not supported. Ordinary `zipit --encrypt` remains available for independent encrypted ZIPs. If the saved encryption preference is enabled, backup creation and consolidation refuse unless the caller explicitly authorizes plaintext using `--no-encrypt`; this override never changes saved settings. Do not use plaintext backups for information requiring encryption unless suitable protected storage is independently established and authorized.

### Create and extend a chain

Create an existing repository directory on suitable storage, separate from and outside the source tree. A backup accepts exactly one explicit directory. No implicit current directory, automatic latest-snapshot selection, scheduler, retention deletion or cloud synchronization is provided.

```powershell
New-Item -ItemType Directory -Force -Path 'E:\Backups\Project' | Out-Null
$baseline = zipit backup 'D:\Project' --to 'E:\Backups\Project' --quiet
if ($LASTEXITCODE -ne 0) { throw 'Baseline failed' }
# After modifying the source files:
$latest = zipit backup 'D:\Project' --to 'E:\Backups\Project' --previous $baseline --quiet
if ($LASTEXITCODE -ne 0) { throw 'Increment failed' }
zipit restore $latest -o 'D:\Project-restored' --dry-run
if ($LASTEXITCODE -ne 0) { throw 'Restore preview failed' }
zipit restore $latest -o 'D:\Project-restored'
```

Without `--previous`, create a new complete baseline. With `--previous`, validate the explicit snapshot and every predecessor in the same repository, then hash the current included source files using SHA-256. Store only added or changed file data; record the complete current tree and deletions. A rename is a deletion plus an addition. Directory-only changes and an empty resulting tree are supported. A no-change run creates nothing and returns the existing predecessor path (including in quiet mode). Extending an older snapshot explicitly creates a branch; no existing archive is modified. Keep the returned latest path and all its ancestors. Never rename snapshot ZIPs or delete a predecessor while a dependent snapshot is retained.

`backup` accepts `--exclude`, `--exclude-from`, `--share`, `--no-share`, `--level`, `--dry-run`, `--quiet`/`--no-quiet`, `--confirm-large` and `--no-encrypt`. Filters match relative paths *inside* the source directory, as in `--contents`. Reuse exactly the same effective source and filter policy for every increment. A changed filter set or source path requires a fresh baseline rather than silently recording exclusions as deletions. `share`, `level` and `quiet` respect saved defaults; saved encryption is a fail-closed constraint, and other saved creation/desktop preferences do not apply. Backup always verifies before publication. Restore supports `-o`, `--dry-run`, `--quiet`/`--no-quiet` and `--confirm-large`. No clipboard or Explorer side effects occur. A preview reads the source or existing chain but writes nothing; a new snapshot ID is assigned at execution.

### Restore safely

Use `zipit restore SNAPSHOT -o NEW_DIRECTORY`, not ordinary `--extract`: the ordinary extractor exposes snapshot internals, not the reconstructed tree. The output must not exist, its parent must exist, and it must be outside the repository. Every ancestor must retain its original filename beside the selected snapshot. The tool validates all manifests, predecessor relationships, payload paths, ZIP streams and content hashes, including data superseded by later increments. It reconstructs the selected full tree from the most recent verified payload for each file in a sibling staging directory. Deleted paths are simply absent from the new tree; the source, old backups and existing destinations are never deleted or overwritten. Only after successful verification is the completed directory published without replacing another writer's output. The ordinary no-clobber filesystem restrictions still apply. Use `--dry-run` for a read-only chain verification; it is not a promise about future free space. Independently inspect restored files and retain at least one verified full baseline.

### Inspect and consolidate snapshots (v1.5 development candidate)

Use the explicitly selected repository and snapshot paths; there is no implicit latest selection. In the preceding PowerShell example, `$baseline` and `$latest` are exact paths returned by successful backup creation.

```powershell
zipit backup list 'E:\Backups\Project'
zipit backup check $latest
zipit backup diff $baseline $latest
zipit backup consolidate $latest --to 'E:\Backups\Project' --dry-run
$consolidated = zipit backup consolidate $latest --to 'E:\Backups\Project' --quiet
if ($LASTEXITCODE -ne 0) { throw 'Consolidation failed' }
zipit backup check $consolidated
```

`list` scans one directory, checks snapshot-shaped filenames, manifests, member inventories and chain transitions, and reports `METADATA_VALID`, `INVALID` or `INCOMPLETE`. It does **not** verify file payload hashes. `check` reads and verifies every predecessor, including obsolete payloads. `diff` verifies both complete chains, requires identical stored source/filter scope, reports added, modified and removed paths plus unchanged counts, and treats renames as removal/addition. Differences are not errors. All three are read-only; with `--quiet` their reports go to stderr, not a new output path. Invalid/incomplete listings exit 1; successful inspection or preview exits 0.

Consolidation streams the verified selected logical state directly into a unique sibling ZIP stage, without consulting the original source tree or creating a temporary restored directory. Its schema-1 manifest has no parent or baseline reference and stores all current file payloads. The result is independently restorable; original snapshots are not changed or pruned. The destination repository must already exist; select it explicitly. Saved encryption must be compatible with plaintext or explicitly overridden using `--no-encrypt`. The command accepts `--level`, `--dry-run`, `--confirm-large` and quiet controls. Preview verifies the input chain, but assigns the output ID at execution. Do not treat a preview as an immutable source freeze. Quiet successful publication returns one absolute snapshot path. Recheck/restore the new baseline independently before relying on it.

The new commands refuse redirected paths and parent-directory components, Windows UNC/device and drive-relative syntax, and Windows drives reported as remote. Native Windows drive and junction behavior requires actual host acceptance; this is not a guarantee of detecting every remote mount or concurrent redirect. Each invocation shares bounded metadata and verification work across distinct archives, including branches: at most 1024 unique archive attempts, 250,000 directory entries enumerated, 100 GiB declared archive bytes, 250,000 entries/nodes, 32 MiB aggregate manifests and 64 MiB aggregate central directories, with the existing per-chain/per-archive caps. Consolidation additionally charges the new baseline against the aggregate work budget and verifies it before no-overwrite publication. Keep sources and repositories quiescent; checks do not defend against hostile concurrent writers. Large-work consent does not override hard limits. For a literal source directory named `list`, `check`, `diff` or `consolidate`, use `./NAME` or an absolute path with the original backup command.

### Format, safety and limits

- Each `snapshot-<sha256>.zip` contains a canonical UTF-8 `manifest.json` (schema 1, stored uncompressed) and `data/<relative path>` entries for changed file bytes. The filename hashes the manifest, which contains each file's SHA-256, full tree, source scope, exclusion policy, predecessor and baseline IDs. Manifest and payload publish together as a single ZIP. There is no mutable index or separate metadata transaction. IDs and hashes detect inconsistency and accidental corruption, not malicious replacement of an entire chain; they are not signatures or proof of provenance.
- The backup scanner rejects links/junctions and unsafe paths using the common entry policy. Namespace and file identities are rechecked before publication. Stop source writes while taking a backup: this does not guarantee a consistent view of databases, active applications, permissions, ACLs, timestamps, alternate data streams, hard links, or open/locked files. It preserves file contents and relative directory structure, including empty directories.
- Broad source scopes and large reads require per-invocation consent, including chain validation or restore at 5 GiB, 50,000 entries/nodes or 1000:1 expansion. `--confirm-large` cannot waive hard limits. In addition to the ordinary 100 GiB / 250,000-entry and 64 MiB ZIP central-directory limits, chains are limited to 128 snapshots, 16 MiB per manifest and 32 MiB aggregate manifest bytes. The 100 GiB and 250,000-entry budgets apply to the combined chain (including metadata), and to each full source or restore state; the restore materialization pass has its own bounded read budget. An increment that would exceed a chain budget requires a new full baseline. Creating and validating increments can read the entire historical chain and current source; this saves archive storage, not necessarily time or I/O.
- No automatic pruning. Handled failures do not publish an incomplete snapshot or restore; cleanup is attempted. Snapshot and restore stages may remain after forced process termination; report and inspect them rather than automatically deleting them. Keep the repository and destination on trusted storage with sufficient space; do not treat a writable directory shared with hostile processes as a secure backup vault. The owner validated a two-snapshot backup and hash-checked restore on F: using the repaired Windows candidate; other storage types and native Linux/macOS remain unverified.

## Feedback and reliability

- Terminal progress by completed entries (not bytes); a large single file may take time between updates. Redirected output receives the final summary rather than progress animation.
- Success shows the absolute ZIP path, file and entry counts, exclusions, original and archive sizes, space saved (which may be negative), and elapsed time.
- Standard DEFLATE compression (built-in level 6, configurable 0-9), ZIP64 support, explicit empty directories, and original relative structure. Optional AES-256 encryption for ordinary ZIPs. Explicit incremental backups use the separate plaintext snapshot format described above.
- Existing output is never overwritten. Scans sources before staging, checks source file identity before/after reading, validates portable paths and publishes with no-clobber semantics. Rejects unsupported symbolic links, junctions and conflicting archive names; excluded subtrees are not traversed. Broad and large selections require explicit per-command approval. Windows drive/share roots require an explicit destination outside the selected roots; the POSIX filesystem root remains unsupported. Do not modify source files during compression; identity checks are not a concurrent filesystem snapshot.
- Attempts to delete its own incomplete staging paths after handled errors or interruption; reports residual stages on subsequent writes. Exit codes: 0 success, 1 input/compression error, 2 invalid syntax. Verification failures also return 1. A failed clipboard or file-manager action does not invalidate the ZIP; the output path remains available. On headless systems, omit `--copy`, `--copy-file` and `--reveal`.

## Agent Skill packaging (v1.4+)

Install the optional `skill` extra in the test environment. The Standard and Studio profiles use the same bounded YAML, resource-reference and archive integrity checks.

```text
zipit skill check ./my-skill
zipit skill check ./my-skill.skill
zipit skill pack ./my-skill --dry-run
zipit skill pack ./my-skill
zipit skill pack ./my-skill --format zip
zipit skill pack ./my-skill --profile studio
```

A source directory must have the exact `SKILL.md` entrypoint and a matching metadata slug. Standard preserves legitimate resource files and blocks disallowed development/cache/credential-like paths. Studio additionally requires a linked, nonempty `references/framework.md`, excludes defined development material, and reports omissions. Both validate recognized single-line literal Markdown links, definitions and root resource code spans; dynamic, HTML and multiline dependencies are not exhaustively checked. The profiles do not perform a secret-content scan or execute Skill instructions.

Both formats are ZIP containers with one slug-named top-level directory. Default format is `.skill`; `--format zip` selects `.zip`. Packing is plaintext-only and refuses saved encryption unless `--no-encrypt` is explicit. Existing outputs are never overwritten. A dry run makes no output archive. The writer verifies the staged archive against the source inventory and SHA-256 hashes before publication. Archive checking never silently filters entries. A missing or unsupported YAML backend fails explicitly without installing packages. Host-specific ChatGPT and Claude profiles are deferred; packaging does not prove host import or behavioral acceptance. See the [implementation contract](docs/v1.4-spec.md) for the exact boundaries.

## Diagnostics

```powershell
zipit doctor
```

Shows the running version, distribution name (`ziptit`), Python executable, module path, filesystem PATH candidates, settings validity, optional AES and Skill backend availability and Windows shortcut status. On Windows, stale managed shortcut targets/arguments are reported; missing optional shortcuts are not an error. Shell aliases and functions are outside the PATH scan; use `Get-Command zipit -All` in PowerShell to verify precedence. The diagnostic is read-only, does not print settings values, and never repairs or installs anything. Exit 1 indicates invalid settings, a missing backend required by saved encryption settings, or a failed/stale shortcut check; absence of an optional feature or multiple PATH locations is reported without claiming that an installation is broken. The command reports Tcl/Tk importability, not actual desktop behavior. Do not interpret it as a security audit or a guarantee that all features work.

## Troubleshooting

| Problem | Resolution |
| --- | --- |
| Command not found | Check PATH, open a new terminal, or run the Python file directly. |
| Python not found | Install Python 3.8+ and ensure `py -3` or `python`/`python3` works. |
| No matching input | Check path, quoting, current directory and wildcard. |
| Broad or large archive requires approval | Review the source and destination. Type `YES` in an interactive terminal or use `--confirm-large` for a deliberate unattended command. |
| Drive/share root needs an explicit output | Specify `-o` outside the selected roots, or select a smaller directory. |
| Output already exists | Choose another `-o` path or let automatic numbering work. |
| Conflicting entry names | Archive the common parent or select distinct names. |
| No files remain after exclusions | Preview and narrow your filters or omit the share preset. |
| Unsupported link or permission error | Select the actual readable source and writable destination. |
| File manager does not open | Use the absolute archive path shown on success. |
| Clipboard copy fails | Copy the displayed path manually, or install a supported clipboard utility and use a desktop session. |
| Verification fails | Check storage health and free space; stop changing the source files and retry. |

## Password protection (optional)

Install the reviewed backend in the same Python environment used by zipit. For pipx:

```sh
pipx inject ziptit pyzipper==0.4.0
```

For the retained, unvalidated manual Windows installer, the optional AES switch is:

```powershell
.\install.ps1 -Encryption
```

For a manual Python installation on Linux/macOS, use the interpreter running zipit:

```sh
python3 -m pip install pyzipper==0.4.0
```

Use a virtual environment where the operating system manages the system Python installation. The backend is pinned to the reviewed version because [CVE-2026-44722](https://github.com/advisories/GHSA-crqm-m339-7m2p) affects earlier versions.

```sh
zipit --encrypt Project
zipit --encrypt --share --date --copy
zipit --check Project.zip
zipit --extract Project.zip
```

New archives require a nonblank passphrase of at least 12 characters, entered twice via a hidden prompt. Use a long, unique passphrase and transmit it separately. `--encrypt` always performs read-back AES authentication, even with `--no-verify`; missing dependencies, cancellation, password mismatch, or verification failure abort creation. No weak or unencrypted fallback is allowed. No password CLI option or password setting exists. Passwords cannot be guaranteed to be erased from Python process memory.

Creation uses WinZip AES-256 AE-2. **File names and ZIP metadata remain visible.** AES support does not establish whole-archive provenance or authenticate filenames. Existing supported AES archives can be listed without a password, inspected with `--dry-run`, or checked/extracted by prompting for a password (up to three initial attempts per archive). ZipCrypto and unsupported AES compression methods are rejected. Some native archive tools do not support AES ZIPs; use a compatible tool such as 7-Zip. The strict Windows v1.4 validator passed with the reviewed AES backend and independent 7-Zip. The earlier v1.3 owner-reported desktop password masking, short-password refusal, encryption and extraction results remain historical evidence, not fresh v1.4 manual-installer or desktop acceptance. Extract only trusted archives into a controlled location; interruption or cleanup failure can leave plaintext files in a staging directory.

`zipit settings set encrypt true` enables an encryption prompt by default; `--no-encrypt` overrides this preference for one compression operation. Ordinary unencrypted ZIP operations continue to use the standard library. See [ROADMAP.md](ROADMAP.md) for the release criteria and status.

## Agent integration

The portable [zipit Agent Skill v2.2.0](skills/zipit/SKILL.md) guides shell-capable agents in using the installed CLI, including v1.4+ Standard/Studio packaging and the new v1.5 backup lifecycle namespace. It preserves version-aware capability negotiation, authorization, confidentiality and truthful result framing. It adds the MIT notice and a dedicated Skill packaging reference. Export it with `zipit skill pack ./skills/zipit --profile studio --format zip`; select a fresh destination outside the source, confirm plaintext intent and inspect the preview first. The development trigger fixture is excluded by Studio. The historical v2.0.1 source is preserved byte-for-byte in [tests/fixtures/zipit-v2.0.1/zipit](tests/fixtures/zipit-v2.0.1/zipit) and the original review commit. Earlier independent Antigravity evidence applies to v2.0.1 only. The exact v2.1.0 source is also preserved in [tests/fixtures/zipit-v2.1.0/zipit](tests/fixtures/zipit-v2.1.0/zipit). Version 2.2.0 passed structural validation, self-packaging and frozen-fixture regression in development; its 48 expected trigger labels are not executed activation results. Independent explicit-application acceptance remains pending. Version 2.1.0 passed structural checks, self-packaging, targeted development CLI checks and all eight independent explicit-application cases in the supplied Antigravity Windows report. These cases include actual operations and observed refusal/plan-change decisions; automatic activation is not established. The Skill does not grant shell/filesystem access, install itself, or prove host import or activation. ChatGPT consumer integration and host-specific packaging profiles remain deferred. See [v1.4 validation](docs/v1.4-validation.md).

## Development

```sh
python -m unittest discover -s tests -v
```

Ordinary ZIP operations use only the Python standard library. The full regression suite requires the pinned AES and Skill backends; interoperability additionally needs 7-Zip. No GitHub Actions dependency. The strict release validator requires both backends and 7-Zip, runs at least 262 tests, and rejects unexpected skips. The audited v1.5 development regression passed all 248 runnable tests with 14 environment-dependent skips; the strict native Windows gate has not been run. The previous v1.4 strict Windows and manual-installer scope evidence remains historical. On Windows:

```powershell
if (Get-Command py -ErrorAction SilentlyContinue) {
    py -3 -m venv .venv
} else {
    python -m venv .venv
}
if ($LASTEXITCODE -ne 0) { throw "Virtual environment creation failed." }
$python = ".\.venv\Scripts\python.exe"
& $python -m pip install ".[encryption,skill]"
if ($LASTEXITCODE -ne 0) { throw "Optional backend installation failed." }
$env:Path = "$env:ProgramFiles\7-Zip;$env:Path"
& $python validate_release.py
if ($LASTEXITCODE -ne 0) { throw "Release validation failed." }
```

On other platforms install 7-Zip on PATH and use a Python virtual environment with `pip install ".[encryption,skill]"`; then run `python validate_release.py`. Record OS/Python/backend versions, exact candidate, and full test results. Windows is the immediate acceptance platform; Linux/macOS native validation is deferred. The bounded reader uses CPython zipfile internals and the exact reviewed AES backend; validate on each Python/platform combination before claiming support. Native Explorer selection, progress/cancellation, extraction confirmation, password and completion dialogs and actual ZIP clipboard paste have historical v1.3 owner-reported Windows acceptance separate from automated regression. Fresh native desktop and manual installer execution are not established by v1.4 pip acceptance. Mapped/network storage remains outside the accepted scope. Tests use small fixtures and lowered resource thresholds rather than creating huge archives.

## License

The original application, Agent Skill and associated repository documentation are licensed under the [MIT License](LICENSE), copyright (c) 2026 Oussema HOUES. Include the copyright and license notice in distributed copies. The inspected wheel, Python source distribution and portable Skill archive contain the exact MIT notice (see [v1.4 validation](docs/v1.4-validation.md)); include it in separately distributed manual-copy bundles as well. Optional third-party dependencies retain their respective licenses.
