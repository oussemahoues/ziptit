# Host management and desktop actions

Use only for an explicitly requested host operation. Keep changes separate from archive execution. The distribution/repository name is `ziptit`; the command and Skill name are `zipit`. Requires an authorized shell on the host containing the files. A cloud agent does not gain local PC access by loading the Skill.

## Diagnostics and installation

- Observe `zipit --version`, `zipit --help`, and actual shell resolution. On Windows use `Get-Command zipit -All`; on POSIX use the shell's command lookup. Multiple installations can shadow each other. `zipit doctor` is read-only on 1.2/1.3; reports filesystem PATH candidates (not shell aliases), settings state, optional AES importability and Explorer status. A passing doctor is not a live GUI test.
- Inspect `zipit settings` and `zipit settings path`. `settings set KEY VALUE`, `unset KEY` and `reset` modify preferences; run only on request and confirm read-back. Invalid settings are a blocker; do not reset to make a job pass.
- Install/update only on explicit authorization. For pipx, `pipx upgrade ziptit` updates the installed source; use a reviewed commit/ref when reproducibility matters. An authorized encryption-capable install can use `pipx install --force "ziptit[encryption] @ git+https://github.com/oussemahoues/ziptit.git@main"` (moving branch, verify expected version before use). For existing pipx installation, `pipx inject ziptit pyzipper==0.4.0` supplies the optional backend. Manual Windows installation: inspect the reviewed checkout's `install.ps1`, use `-Encryption` when authorized and verify actual PATH/version. Never run arbitrary retrieved scripts, bypass system policy, or install a candidate as stable without authorization. No dependency downloads merely for a diagnostic.

## Desktop operations

`--copy` copies path text; 1.2/1.3 `--copy-file` copies actual published file/folder references to the Windows file-drop clipboard, not bytes to a network destination. It is invocation-only, Windows desktop only, overrides saved path-copy, and cannot be combined with explicit `--copy`. `--reveal` requests a file manager, not proof a window is visible. Invoke these only when requested. A clipboard or reveal warning does not erase a successfully created archive. Read stderr.

Windows Explorer integration uses managed per-user Send To shortcuts. `zipit explorer status` inspects registration; `zipit explorer install` and `uninstall` change it. Refresh after a moved/upgraded installation when requested. Do not modify file associations or execution policy. Newer versions offer cooperative progress/cancel; actual clipboard paste, shortcut dispatch and hidden dialogs require a native desktop with appropriate Tcl/Tk. Mock dispatch, importability and diagnostic output are not host interaction evidence. If host access is unavailable, supply instructions and mark `NOT_RUN`.
