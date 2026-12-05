# zipit

A small, dependency-free ZIP command for everyday packaging. Run `zipit` inside a directory to archive it, or pass files and folders. Version 0.3.0.

## Install

Requires Python 3.8 or later. No third-party runtime packages or external ZIP programs.

### Recommended: pipx (Windows, Linux, macOS)

With Python, Git and pipx installed:

```sh
pipx install git+https://github.com/oussemahoues/ziptit.git
zipit --version
```

If the command is not on PATH, run `pipx ensurepath` and open a new terminal. Update with `pipx upgrade ziptit`; remove with `pipx uninstall ziptit`.

### Windows: no pipx required

Clone the repository or download and extract its ZIP. In PowerShell inside the extracted directory:

```powershell
.\install.ps1
```

The installer copies `zipit.py` and `zipit.cmd` into `$HOME\bin` and adds that directory to your user PATH without requiring administrator privileges. It updates a prior manual installation in that location. If PowerShell blocks the script, inspect it first and use the manual commands below rather than weakening system-wide execution policy. Choose one installation method to avoid duplicate commands.

```powershell
$bin = Join-Path $HOME 'bin'
New-Item -ItemType Directory -Force -Path $bin | Out-Null
Copy-Item .\zipit.py, .\zipit.cmd -Destination $bin
$userPath = [Environment]::GetEnvironmentVariable('Path','User')
if (($userPath -split ';') -notcontains $bin) {
    [Environment]::SetEnvironmentVariable('Path', ("$userPath;$bin").Trim(';'), 'User')
}
$env:Path = "$bin;$env:Path"
zipit --help
```

The launcher uses `py -3` if available, otherwise `python`. To uninstall, remove `$HOME\bin\zipit.py` and `$HOME\bin\zipit.cmd`; keep the PATH entry if it contains other tools.

### Linux/macOS: manual installation

```sh
mkdir -p "$HOME/.local/bin"
cp zipit.py "$HOME/.local/bin/zipit"
chmod +x "$HOME/.local/bin/zipit"
export PATH="$HOME/.local/bin:$PATH"
zipit --help
```

Add the export to your shell startup file (`~/.bashrc` or `~/.zshrc`) for future sessions. Remove with `rm "$HOME/.local/bin/zipit"`. Alternatively, run `python3 /path/to/zipit.py` without installing.

## Usage

```text
zipit [paths ...] [options]
```

| Command | Result |
| --- | --- |
| `zipit` or `zipit .` | Archive the current directory beside it. |
| `zipit Project` | Archive a selected directory. |
| `zipit report.pdf` | Create `report.pdf.zip`. |
| `zipit a.pdf b.txt Project` | Bundle mixed inputs into `archive.zip`. |
| `zipit "*.pdf"` | Match files using a wildcard. |
| `zipit "My Project"` | Handle paths with spaces. |
| `zipit -o backup.zip` | Set the output name/path. |
| `zipit --share` | Opt into a sharing exclusion preset. |
| `zipit --exclude "*.bak" --exclude "drafts"` | Exclude custom patterns. |
| `zipit --contents` | Omit the enclosing directory (one folder only). |
| `zipit --date` | Append local date/time, e.g. `Project_2026-12-05_120700.zip`. |
| `zipit --reveal` | Request File Explorer/Finder or open the containing directory on Linux. |
| `zipit --share --dry-run` | Preview included/excluded paths and destination without writing. |
| `zipit --share --date --reveal` | Create a timestamped sharing archive and locate it. |
| `zipit --verify` | Read the finished archive and check its entries, sizes and CRCs. |
| `zipit --copy` | Copy the absolute ZIP path as plain text to the clipboard. |
| `zipit -q` or `zipit --quiet` | Print only the absolute ZIP path on successful creation. |
| `zipit --share --verify --copy` | Create a filtered archive, verify it, and copy its path. |
| `zipit --version` | Show installed version. |
| `zipit --help` or `zipit -h` | Show all options. |

Quote paths with spaces and glob patterns for consistent shell behavior. Use `./-filename` for names starting with a hyphen. Options can be combined; `--dry-run` always displays the preview and suppresses creation, verification, clipboard copy and reveal (even with `--quiet`). `--contents` requires exactly one directory; nested directory structures are preserved.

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

## Where the ZIP goes

| Input | Default output |
| --- | --- |
| Current directory / one directory | Beside the directory, named `Folder.zip`. |
| Single file | Beside the file, named `file.ext.zip`. |
| Multiple inputs | `archive.zip` in the current working directory. |
| `-o PATH` | The explicit path relative to the working directory (or absolute). |

The normal archive retains each source's outer name. With `--contents`, entries start inside the source folder. `-o` appends `.zip` if needed; its parent must exist. `--date` also applies to custom output names. Automatic names get `-2`, `-3`, etc. if needed; explicit output names must not already exist. Original files are not modified. A newly created ZIP is never included in itself; older archives in a selected directory are included unless excluded.

## Share preset and filters

`--share` is opt-in, never the default. It prunes directories named `.git`, `.svn`, `.hg`, `.venv`, `venv`, `node_modules`, `__pycache__`, `.pytest_cache`, `.mypy_cache`, or `.ruff_cache` (case-insensitive), and excludes these filename patterns (case-insensitive):

```text
.env .env.* .npmrc .pypirc .netrc id_rsa id_ed25519
*.pem *.key *.p12 *.pfx *.log *.pyc *.pyo .DS_Store Thumbs.db
```

Some of these files may be legitimate deliverables. To keep any of them, omit `--share` and use your own `--exclude` options. Custom exclusions are case-sensitive shell-style glob patterns matched against both basename and full archive-relative path (use `/` separators). A matching directory and all its descendants are skipped; `--exclude` is repeatable. A trailing `/` is accepted. A directory's name is omitted from the archive-relative path in `--contents` mode. An exclusion count represents items or pruned subtrees, not the number of all descendants. If filters leave no files and exclude at least one item, the command fails rather than quietly creating an empty deliverable.

**Not a secret scanner:** the preset does not inspect file contents or guarantee that credentials, confidential data or unnecessary files are absent. Review the preview/archive before sharing. Normal `zipit` includes hidden files, credentials, existing ZIPs and other readable source contents unless explicitly excluded.

## Feedback and reliability

- Terminal progress by completed entries (not bytes); a large single file may take time between updates. Redirected output receives the final summary rather than progress animation.
- Success shows the absolute ZIP path, file and entry counts, exclusions, original and archive sizes, space saved (which may be negative), and elapsed time.
- Standard DEFLATE compression at level 6, ZIP64 support, explicit empty directories, and original relative structure. No encryption or incremental backups.
- Existing output is never overwritten. Scans sources before opening the output exclusively. Rejects unsupported symbolic links, junctions and conflicting archive names; excluded subtrees are not traversed. Does not support filesystem roots. Do not modify source files during compression.
- Attempts to delete incomplete archives after handled errors or interruption. Exit codes: 0 success, 1 input/compression error, 2 invalid syntax. Verification failures also return 1. A failed clipboard or file-manager action does not invalidate the ZIP; the output path remains available. On headless systems, omit `--copy` and `--reveal`.

## Troubleshooting

| Problem | Resolution |
| --- | --- |
| Command not found | Check PATH, open a new terminal, or run the Python file directly. |
| Python not found | Install Python 3.8+ and ensure `py -3` or `python`/`python3` works. |
| No matching input | Check path, quoting, current directory and wildcard. |
| Output already exists | Choose another `-o` path or let automatic numbering work. |
| Conflicting entry names | Archive the common parent or select distinct names. |
| No files remain after exclusions | Preview and narrow your filters or omit the share preset. |
| Unsupported link or permission error | Select the actual readable source and writable destination. |
| File manager does not open | Use the absolute archive path shown on success. |
| Clipboard copy fails | Copy the displayed path manually, or install a supported clipboard utility and use a desktop session. |
| Verification fails | Check storage health and free space; stop changing the source files and retry. |

## Development

```sh
python -m unittest discover -s tests -v
```

The tests use only the Python standard library. GitHub Actions is configured for Linux, Windows and macOS, including Python 3.8 compatibility and installed CLI smoke tests. Clipboard and file-manager dispatch are mock-tested; interactive desktop behavior requires native validation.
