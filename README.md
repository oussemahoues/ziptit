# zipit

A lightweight command-line ZIP utility for archiving the current directory, selected files, folders, or a mixture of both. Run `zipit` from any directory after installation.

## Requirements

- Python 3.8 or later.
- Windows (Command Prompt or PowerShell), Linux, or macOS.
- No third-party Python packages or external ZIP programs are required.

## Files

| File | Purpose |
| --- | --- |
| `zipit.py` | Python compression utility. |
| `zipit.cmd` | Windows launcher. Keep it beside `zipit.py`. |
| `README.md` | Installation and usage documentation. |

## Installation

### Windows

1. Save `zipit.py` and `zipit.cmd` in the same folder.
2. Open PowerShell in that folder.
3. Run the following commands to install both files in your personal `bin` directory and add it to your user PATH:

```powershell
$bin = Join-Path $HOME "bin"
New-Item -ItemType Directory -Force -Path $bin | Out-Null
Copy-Item .\zipit.py, .\zipit.cmd -Destination $bin

$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
if (($userPath -split ";") -notcontains $bin) {
    [Environment]::SetEnvironmentVariable(
        "Path", ("$userPath;$bin").Trim(";"), "User"
    )
}
$env:Path = "$bin;$env:Path"
```

4. Verify the installation:

```powershell
zipit --help
```

The launcher tries `py -3` when the Windows Python launcher is available; otherwise it uses `python`. Install Python first if neither command is available. New terminal sessions will use the updated user PATH.

### Linux and macOS

Open a terminal in the directory containing `zipit.py` and run:

```bash
mkdir -p "$HOME/.local/bin"
cp zipit.py "$HOME/.local/bin/zipit"
chmod +x "$HOME/.local/bin/zipit"
export PATH="$HOME/.local/bin:$PATH"
zipit --help
```

To retain the PATH setting in future terminal sessions, add the following line to your shell startup file (for example, `~/.bashrc` for Bash or `~/.zshrc` for interactive Zsh):

```bash
export PATH="$HOME/.local/bin:$PATH"
```

### Run without installing

You can also invoke the script directly:

```bash
python3 /path/to/zipit.py --help
```

On Windows:

```powershell
py -3 "C:\path\to\zipit.py" --help
```

## Usage

```text
zipit [paths ...] [-o ZIP]
zipit --help
```

| Argument | Description |
| --- | --- |
| `paths` | Zero or more file or directory paths. Defaults to the current directory. |
| `-o ZIP`, `--output ZIP` | Custom output file path. Appends `.zip` if omitted. The target must not already exist. |
| `-h`, `--help` | Display built-in help and exit. |

### Examples

| Command | Result |
| --- | --- |
| `zipit` | Archive the current directory. |
| `zipit .` | Same as above. |
| `zipit Project` | Archive the `Project` directory. |
| `zipit report.pdf` | Archive one file as `report.pdf.zip`. |
| `zipit report.pdf notes.txt` | Archive both files as `archive.zip`. |
| `zipit Project report.pdf` | Archive a directory and a file together. |
| `zipit "*.pdf"` | Archive files matching a wildcard pattern. |
| `zipit "My Project"` | Archive a path containing spaces. |
| `zipit -o backup.zip` | Archive the current directory as `backup.zip` inside it. |
| `zipit Project -o release.zip` | Archive `Project` to `release.zip` in the current directory. |
| `zipit -o ../backup.zip` | Archive the current directory to the parent directory. |
| `zipit file.txt -o bundle` | Create `bundle.zip`. |
| `zipit --help` | Show command-line help. |

Use quotes around paths containing spaces. Quoting a wildcard lets `zipit` perform the matching itself, consistently across supported shells. Absolute and relative paths are supported. To pass a filename starting with a hyphen, use a path such as `./-notes.txt`.

### Archive the current directory

For example, if you are working inside `Projects/MyProject`:

```text
Projects/
└── MyProject/
    ├── document.pdf
    └── script.py
```

Run:

```bash
zipit
```

The result is:

```text
Projects/
├── MyProject/
│   ├── document.pdf
│   └── script.py
└── MyProject.zip
```

The archive retains the `MyProject/` directory as its top-level entry. Original files remain unchanged.

## Output location and naming

| Input | Default output |
| --- | --- |
| Current directory | Parent directory, named `<directory>.zip`. |
| One directory | Beside that directory, named `<directory>.zip`. |
| One file | Beside that file, named `<filename-with-extension>.zip`. |
| Multiple distinct inputs | `archive.zip` in the current working directory. |
| Explicit `-o` path | The supplied location, relative to the current directory unless absolute. |

For example, if `Project.zip` already exists, the default naming logic tries `Project-2.zip`, `Project-3.zip`, and so on. An explicitly specified output path is never automatically renamed or overwritten; choose a different name if it already exists.

The parent directory of a custom output path must already exist.

## Compression behavior and safeguards

- Standard ZIP format with DEFLATE compression at level 6 and ZIP64 support for large archives.
- Recursively includes directory contents, hidden files and empty directories when archiving a directory.
- Preserves source names and directory structure inside the archive; absolute source paths are not used as ZIP entry names.
- Scans inputs before opening the output archive, preventing the newly created archive from including itself during normal operation.
- Rejects conflicting archive entry names and unsupported symbolic links or directory junctions encountered during traversal.
- Attempts to remove incomplete output if compression fails or is interrupted.
- Reports the output path, entry count and archive size on success.
- Returns exit status `0` on success, `1` on handled compression or input errors, and normally `2` on invalid command-line syntax.

Existing archives, hidden configuration files, `.git` directories, credentials and other files inside a selected directory are included unless they fall outside the selected inputs. Review the source directory before sharing an archive. There is no exclusion filter, password protection, encryption, or incremental backup mode. Wildcard matching does not necessarily select hidden files; archiving the directory itself includes them. Filesystem roots are not supported. Avoid changing source files while compression is running.

## Help and troubleshooting

Run either of the following at any time:

```bash
zipit --help
zipit -h
```

Built-in help:

```text
usage: zipit [-h] [-o ZIP] [paths ...]

ZIP the current folder, or any specified files and folders.

positional arguments:
  paths             Files or folders (default: current folder)

options:
  -h, --help        show this help message and exit
  -o, --output ZIP  Output ZIP path; must not exist

Examples: zipit | zipit myfolder | zipit a.txt b.pdf -o bundle.zip
```

| Problem | Resolution |
| --- | --- |
| Command not recognized / command not found | Check that the installation directory is on PATH; restart the terminal if necessary. |
| Python not found | Install Python 3.8 or later and make it available on PATH. |
| No matching file or folder | Check the path, spelling, current directory, and wildcard pattern. |
| Output already exists | Choose a different `-o` filename or omit `-o` to use automatic numbering. |
| Conflicting ZIP entry | Archive the common parent directory or choose inputs with distinct archive paths. |
| Symbolic link or directory junction not supported | Select the actual target directory or regular files instead. |
| Permission denied | Select readable source files and a writable output directory. |

## Uninstall

On Windows, remove `zipit.py` and `zipit.cmd` from your personal `bin` directory:

```powershell
Remove-Item (Join-Path $HOME 'bin\zipit.py'), (Join-Path $HOME 'bin\zipit.cmd')
```

On Linux or macOS:

```bash
rm "$HOME/.local/bin/zipit"
```

Keep the personal `bin` directory on PATH if it contains other utilities.
