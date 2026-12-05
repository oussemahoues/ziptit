#!/usr/bin/env python3
"""Create a ZIP of the current folder or selected files and folders."""
import argparse
import base64
import contextlib
from datetime import datetime
import fnmatch
import glob
import io
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unicodedata
import zipfile
import zlib

VERSION = '1.0.0'
SHARE_DIRS = {'.git', '.svn', '.hg', '.venv', 'venv', 'node_modules', '__pycache__',
              '.pytest_cache', '.mypy_cache', '.ruff_cache'}
SHARE_FILES = ('.env', '.env.*', '.npmrc', '.pypirc', '.netrc', 'id_rsa', 'id_ed25519',
               '*.pem', '*.key', '*.p12', '*.pfx', '*.log', '*.pyc', '*.pyo',
               '.ds_store', 'thumbs.db')


def exists(path):
    return os.path.lexists(str(path))


def kind(path):
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_reparse_tag', 0) == 0xA0000003:
        raise ValueError(f'Symbolic links and directory junctions are not supported: {path}')
    if stat.S_ISDIR(info.st_mode):
        return 'dir'
    if stat.S_ISREG(info.st_mode):
        return 'file'
    raise ValueError(f'Not a regular file or directory: {path}')


def sources_from(args):
    sources = []
    seen = set()
    for arg in args or ['.']:
        value = os.path.expanduser(arg)
        paths = [value] if exists(value) else sorted(glob.glob(value))
        if not paths:
            raise ValueError(f'No matching file or folder: {arg}')
        for raw in paths:
            path = Path(raw).absolute()
            kind(path)
            path = path.resolve(strict=True)
            if not path.name:
                raise ValueError(f'Archiving a filesystem root is not supported: {path}')
            if path not in seen:
                sources.append(path)
                seen.add(path)
    return sources


def destination(sources, output, dated=False):
    suffix = '.zip'
    if output is not None:
        path = Path(output).expanduser().absolute()
        if path.suffix.lower() != '.zip':
            path = path.with_name(path.name + '.zip')
        suffix = path.suffix
        base = path.with_suffix('')
    elif len(sources) == 1:
        base = sources[0]
    else:
        base = Path.cwd() / 'archive'
    if dated:
        base = base.with_name(base.name + '_' + datetime.now().strftime('%Y-%m-%d_%H%M%S'))
    candidate = base.with_name(base.name + suffix)
    if output is not None and exists(candidate):
        raise ValueError(f'Output already exists: {candidate}. Choose another name.')
    number = 2
    while exists(candidate):
        candidate = base.with_name(f'{base.name}-{number}{suffix}')
        number += 1
    return candidate.parent.resolve(strict=True) / candidate.name


def excluded(path, name, share, patterns):
    if any(fnmatch.fnmatchcase(value, pattern.rstrip('/'))
           for pattern in patterns for value in (path.name, name)):
        return True
    if not share:
        return False
    lower = path.name.lower()
    return ((lower in SHARE_DIRS and path.is_dir()) or
            any(fnmatch.fnmatchcase(lower, pattern) for pattern in SHARE_FILES))


def manifest(sources, contents=False, share=False, patterns=()):
    entries, skipped, names = [], [], {}
    if contents and (len(sources) != 1 or kind(sources[0]) != 'dir'):
        raise ValueError('--contents requires exactly one directory')
    for source in sources:
        roots = ([(p, p.name) for p in sorted(source.iterdir(), reverse=True)]
                 if contents else [(source, source.name)])
        stack = roots
        while stack:
            path, name = stack.pop()
            if excluded(path, name, share, patterns):
                skipped.append(name)
                continue
            category = kind(path)
            previous = names.get(name)
            if previous is not None:
                if previous == path:
                    continue
                raise ValueError(f'Conflicting ZIP entry {name!r}: {previous} and {path}')
            names[name] = path
            size = path.stat().st_size if category == 'file' else 0
            entries.append((path, name + '/' if category == 'dir' else name, size))
            if category == 'dir':
                children = sorted(path.iterdir(), key=lambda p: p.name, reverse=True)
                stack.extend((child, name + '/' + child.name) for child in children)
    if (not entries or not any(not name.endswith('/') for _, name, _ in entries)) and skipped:
        raise ValueError('No files remain after exclusions. Review your filters.')
    return entries, skipped


def human_size(n):
    value = float(n)
    for unit in ('B', 'KiB', 'MiB', 'GiB', 'TiB'):
        if value < 1024 or unit == 'TiB':
            return f'{value:.1f} {unit}' if unit != 'B' else f'{n:,} B'
        value /= 1024


def reveal(target):
    if sys.platform == 'win32':
        command = ['explorer.exe', '/select,' + str(target)]
    elif sys.platform == 'darwin':
        command = ['open', '-R', str(target)]
    else:
        command = ['xdg-open', str(target.parent)]
    subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def verify_archive(target, entries):
    """Check the ZIP manifest and read every entry to verify its CRC."""
    expected = [(name, size) for _, name, size in entries]
    with zipfile.ZipFile(target, 'r') as archive:
        actual = [(info.filename, info.file_size) for info in archive.infolist()]
        if actual != expected:
            raise zipfile.BadZipFile('ZIP entries or sizes differ from the scanned inputs')
        bad = archive.testzip()
        if bad is not None:
            raise zipfile.BadZipFile(f'ZIP integrity check failed for {bad}')


def copy_path(target):
    """Copy a path as plain text, without a shell or runtime Python dependencies."""
    payload = str(target).encode('utf-8')
    commands = []
    if sys.platform == 'win32':
        # Base64 keeps arbitrary path characters out of PowerShell source syntax.
        encoded = base64.b64encode(payload).decode('ascii')
        script = ("$ErrorActionPreference = 'Stop'; Set-Clipboard -Value "
                  "([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('" + encoded + "')))")
        ps = base64.b64encode(script.encode('utf-16-le')).decode('ascii')
        for exe in ('powershell.exe', 'pwsh.exe'):
            commands.append(([exe, '-NoProfile', '-NonInteractive', '-EncodedCommand', ps], b''))
    elif sys.platform == 'darwin':
        commands.append((['pbcopy'], payload))
    elif sys.platform.startswith('linux'):
        if os.environ.get('WAYLAND_DISPLAY'):
            commands.append((['wl-copy', '--type', 'text/plain;charset=utf-8'], payload))
        if os.environ.get('DISPLAY'):
            commands.extend([(['xclip', '-selection', 'clipboard'], payload),
                             (['xsel', '--clipboard', '--input'], payload)])
    failures = []
    for command, data in commands:
        if not shutil.which(command[0]):
            continue
        try:
            subprocess.run(command, input=data, check=True, timeout=10,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        except (OSError, subprocess.SubprocessError) as exc:
            failures.append(f'{command[0]}: {exc.__class__.__name__}')
    detail = '; '.join(failures) or 'no supported clipboard utility or desktop session found'
    raise RuntimeError(f'{detail}. Copy the archive path manually.')


def archive_plan(archive):
    """Validate portable, relative extraction paths and conflicting entries."""
    reserved = {'con', 'prn', 'aux', 'nul', 'conin$', 'conout$'}
    reserved.update(prefix + n for prefix in ('com', 'lpt') for n in '123456789\u00b9\u00b2\u00b3')
    nodes, explicit, plan = {}, set(), []
    for info in archive.infolist():
        name = info.filename
        directory = info.is_dir()
        parts = name.rstrip('/').split('/')
        mode = stat.S_IFMT(info.external_attr >> 16) if info.create_system == 3 else 0
        if (info.orig_filename != name or '\\' in name or
                (directory and name.endswith('//')) or
                mode not in (0, stat.S_IFDIR if directory else stat.S_IFREG) or
                (info.external_attr & 0x400) or info.flag_bits & 1 or
                (directory and (info.file_size or info.CRC))):
            raise ValueError(f'Unsupported ZIP entry: {name!r}')
        for part in parts:
            if (not part or part in ('.', '..') or part.endswith((' ', '.')) or
                    any(ord(c) < 32 or c in '<>:"|?*' for c in part) or
                    part.split('.')[0].rstrip(' ').casefold() in reserved):
                raise ValueError(f'Unsafe ZIP entry: {name!r}')
        key = tuple(unicodedata.normalize('NFC', p).casefold() for p in parts)
        if key in explicit:
            raise ValueError(f'Duplicate or conflicting ZIP entry: {name!r}')
        explicit.add(key)
        for i in range(1, len(parts) + 1):
            prefix = key[:i]
            value = (tuple(parts[:i]), directory or i < len(parts))
            if prefix in nodes and nodes[prefix] != value:
                raise ValueError(f'Conflicting ZIP paths: {name!r}')
            nodes[prefix] = value
        plan.append((info, parts))
    return plan


def read_entry(archive, info, output=None):
    """Read through EOF so zipfile validates CRC; also check the actual byte count."""
    count = 0
    with archive.open(info) as source:
        while True:
            chunk = source.read(1024 * 1024)
            if not chunk:
                break
            count += len(chunk)
            if count > info.file_size:
                raise zipfile.BadZipFile(f'Unexpected size: {info.filename!r}')
            if output is not None:
                output.write(chunk)
    if count != info.file_size:
        raise zipfile.BadZipFile(f'Unexpected size: {info.filename!r}')


def extraction_target(source, output):
    if output is not None:
        candidate = Path(output).expanduser().absolute()
        if exists(candidate):
            raise ValueError(f'Destination already exists: {candidate}')
    else:
        base = source.with_name(source.stem)
        candidate, number = base, 2
        while exists(candidate):
            candidate = base.with_name(f'{base.name}-{number}')
            number += 1
    return candidate.parent.resolve(strict=True) / candidate.name


def post_actions(target, args, description):
    if args.copy:
        try:
            copy_path(target)
            if not args.quiet:
                print('Archive path copied to clipboard.' if args.extract_zip is None else 'Result path copied to clipboard.')
        except (OSError, ValueError, RuntimeError) as exc:
            print(f'{description}, but clipboard copy failed: {exc}', file=sys.stderr)
    if args.reveal:
        try:
            reveal(target)
            if not args.quiet:
                print('File manager requested.')
        except OSError as exc:
            print(f'{description}, but could not open file manager: {exc}', file=sys.stderr)


def archive_command(args, results=None):
    target, created = None, False
    try:
        source = Path(args.list_zip or args.check_zip or args.extract_zip).expanduser().absolute()
        if kind(source) != 'file':
            raise ValueError('Select a regular ZIP file')
        source = source.resolve(strict=True)
        with zipfile.ZipFile(source, 'r') as archive:
            infos = archive.infolist()
            total = sum(info.file_size for info in infos)
            if args.list_zip:
                print(f'Archive: {source}')
                for info in infos:
                    print(f'{human_size(info.file_size):>12}  {info.filename!r}')
                print(f'Entries: {len(infos)} | Uncompressed: {human_size(total)}')
                return 0
            if args.check_zip:
                for info in infos:
                    read_entry(archive, info)
                print(source if args.quiet else f'ZIP verified: {source} ({len(infos)} entries)')
                return 0
            plan = archive_plan(archive)
            target = extraction_target(source, args.output)
            if args.dry_run:
                print(f'Would extract to: {target}')
                for info, _ in plan:
                    print(f'  + {info.filename!r}')
                print(f'Entries: {len(plan)} | Uncompressed: {human_size(total)}')
                return 0
            if total > shutil.disk_usage(target.parent).free:
                raise OSError('Not enough free disk space for the declared uncompressed size')
            target.mkdir(mode=0o700)
            created = True
            for info, parts in plan:
                path = target.joinpath(*parts)
                if info.is_dir():
                    path.mkdir(parents=True, exist_ok=True)
                    read_entry(archive, info)
                else:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    with path.open('xb') as output:
                        read_entry(archive, info, output)
        if args.quiet:
            print(target)
        else:
            print(f'Extracted: {target}')
            print(f'Entries: {len(plan)} | Uncompressed: {human_size(total)} | CRCs checked')
    except (Exception, KeyboardInterrupt) as exc:
        if created:
            try:
                shutil.rmtree(target)
            except OSError as cleanup:
                print(f'Could not remove incomplete extraction: {cleanup}', file=sys.stderr)
        print(f'zipit: {exc or "Interrupted"}', file=sys.stderr)
        return 1
    if results is not None:
        results.append(target)
    else:
        post_actions(target, args, 'Extraction completed')
    return 0


DEFAULTS = dict(share=False, date=False, verify=False, copy=False, reveal=False, quiet=False, level=6)


def config_path():
    override = os.environ.get('ZIPIT_CONFIG')
    if override:
        return Path(override).expanduser().absolute()
    if sys.platform == 'win32':
        base = Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData' / 'Local')
    elif sys.platform == 'darwin':
        base = Path.home() / 'Library' / 'Application Support'
    else:
        base = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config')
    return base / 'zipit' / 'settings.json'


def valid_setting(key, value):
    if key not in DEFAULTS:
        raise ValueError(f'Unknown setting: {key}')
    if key == 'level':
        if type(value) is not int or not 0 <= value <= 9:
            raise ValueError('level must be an integer from 0 to 9')
    elif type(value) is not bool:
        raise ValueError(f'{key} must be true or false')
    return value


def load_settings():
    path = config_path()
    try:
        with path.open(encoding='utf-8') as stream:
            saved = json.load(stream)
    except FileNotFoundError:
        return {}
    if not isinstance(saved, dict):
        raise ValueError(f'Invalid settings object: {path}')
    for key, value in saved.items():
        valid_setting(key, value)
    return saved


def save_settings(saved):
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    name = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                         prefix='.zipit-', delete=False) as stream:
            name = stream.name
            json.dump(saved, stream, indent=2, sort_keys=True)
            stream.write('\n')
        os.replace(name, path)
    finally:
        if name and os.path.exists(name):
            os.unlink(name)


def settings_command(argv):
    parser = argparse.ArgumentParser(prog='zipit settings', description='Manage saved defaults.')
    actions = parser.add_subparsers(dest='action')
    actions.add_parser('show', help='Show effective, saved and built-in defaults')
    actions.add_parser('path', help='Show the settings file path')
    set_parser = actions.add_parser('set', help='Save a preference')
    set_parser.add_argument('key', choices=DEFAULTS)
    set_parser.add_argument('value')
    unset = actions.add_parser('unset', help='Restore one built-in default')
    unset.add_argument('key', choices=DEFAULTS)
    actions.add_parser('reset', help='Restore all built-in defaults')
    args = parser.parse_args(argv)
    try:
        if args.action == 'path':
            print(config_path())
            return 0
        if args.action == 'reset':
            save_settings({})
            print('Restored all built-in defaults.')
            return 0
        saved = load_settings()
        if args.action == 'set':
            value = json.loads(args.value.lower())
            saved[args.key] = valid_setting(args.key, value)
            save_settings(saved)
            print(f'{args.key} = {json.dumps(value)}')
        elif args.action == 'unset':
            saved.pop(args.key, None)
            save_settings(saved)
            print(f'{args.key} = {json.dumps(DEFAULTS[args.key])} (default)')
        else:
            print(f'Settings: {config_path()}')
            print(f'{"Setting":<12}{"Effective":<12}{"Built-in":<12}Source')
            for key, default in DEFAULTS.items():
                print(f'{key:<12}{json.dumps(saved.get(key, default)):<12}'
                      f'{json.dumps(default):<12}{"saved" if key in saved else "default"}')
        return 0
    except (OSError, ValueError) as exc:
        print(f'zipit: {exc}. Use zipit settings reset to restore defaults.', file=sys.stderr)
        return 1


def explorer_script(action):
    """Manage two owned, per-user Send To shortcuts; no shell verbs per item."""
    script_path = str(Path(__file__).resolve())
    interpreter = Path(sys.executable).absolute()
    windowless = interpreter.with_name('pythonw.exe')
    if windowless.is_file():
        interpreter = windowless
    data = base64.b64encode(json.dumps(dict(action=action, target=str(interpreter),
                                           script=script_path)).encode('utf-8')).decode('ascii')
    return ("$d = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('" + data + "')) | ConvertFrom-Json\n" + r'''
$ErrorActionPreference = 'Stop'
$folder = [Environment]::GetFolderPath('SendTo')
if (-not $folder -or -not (Test-Path -LiteralPath $folder -PathType Container)) { throw 'Send To folder is unavailable.' }
$w = New-Object -ComObject WScript.Shell
$marker = 'zipit managed Send To shortcut'
$items = @(@{Name='zipit - ZIP selection.lnk'; Mode='--explorer-zip'}, @{Name='zipit - Extract ZIPs.lnk'; Mode='--explorer-extract'})
foreach ($item in $items) {
    $p = Join-Path $folder $item.Name
    if (Test-Path -LiteralPath $p) {
        $s = $w.CreateShortcut($p)
        if ($s.Description -ne $marker) { throw "Refusing to modify an unrelated shortcut: $p" }
    }
}
foreach ($item in $items) {
    $p = Join-Path $folder $item.Name
    if ($d.action -eq 'install') {
        $s = $w.CreateShortcut($p)
        $s.TargetPath = $d.target
        $s.Arguments = '"' + $d.script + '" ' + $item.Mode
        $s.Description = $marker
        $s.Save()
        Write-Output "Installed: $p"
    } elseif ($d.action -eq 'uninstall') {
        if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p; Write-Output "Removed: $p" }
    } else {
        if (Test-Path -LiteralPath $p) { Write-Output "Installed: $p" } else { Write-Output "Not installed: $p" }
    }
}
''')


def explorer_command(argv):
    parser = argparse.ArgumentParser(prog='zipit explorer', description='Manage Windows Explorer Send To actions.')
    parser.add_argument('action', choices=('install', 'uninstall', 'status'))
    args = parser.parse_args(argv)
    if sys.platform != 'win32':
        print('zipit: Explorer integration is available on Windows only.', file=sys.stderr)
        return 1
    try:
        script = explorer_script(args.action)
        encoded = base64.b64encode(script.encode('utf-16-le')).decode('ascii')
        proc = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded],
                              check=False, timeout=30)
        return 0 if proc.returncode == 0 else 1
    except (OSError, subprocess.SubprocessError) as exc:
        print(f'zipit: Could not manage Explorer shortcuts: {exc}', file=sys.stderr)
        return 1


def explorer_selection(mode, paths):
    """Explorer forwards a whole selection to one process, not through cmd.exe."""
    out, err = io.StringIO(), io.StringIO()
    code = 1
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            if not paths:
                raise ValueError('No Explorer selection was supplied')
            if any(not Path(p).is_absolute() for p in paths):
                raise ValueError('Explorer must supply absolute paths')
            old_cwd = Path.cwd()
            try:
                os.chdir(Path(paths[0]).parent)
                argv = (['--no-quiet', '--', *paths] if mode == '--explorer-zip' else
                        ['--no-quiet', '--extract', paths[0], '--', *paths[1:]])
                code = main(argv)
            finally:
                os.chdir(old_cwd)
        except (Exception, KeyboardInterrupt, SystemExit) as exc:
            print(f'zipit: {exc or "Interrupted"}', file=sys.stderr)
    message = (out.getvalue() + '\n' + err.getvalue()).strip() or 'Done.'
    if sys.platform == 'win32':
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, message[:6000], 'zipit', 0x10 if code else 0x40)
    else:
        print(message, file=sys.stderr if code else sys.stdout)
    return code


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == 'settings':
        return settings_command(argv[1:])
    if argv and argv[0] == 'explorer':
        return explorer_command(argv[1:])
    if argv and argv[0] in ('--explorer-zip', '--explorer-extract'):
        return explorer_selection(argv[0], argv[1:])
    parser = argparse.ArgumentParser(
        prog='zipit', description='Create, inspect, verify or extract ZIP archives.',
        epilog='Examples: zipit | zipit --extract a.zip b.zip | zipit settings | zipit explorer install')
    parser.add_argument('paths', nargs='*', help='Files or folders (default: current folder); additional ZIPs with --extract')
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--list', dest='list_zip', metavar='ZIP', help='List archive entries without extracting')
    modes.add_argument('--check', dest='check_zip', metavar='ZIP', help='Read an existing archive and check CRCs and sizes')
    modes.add_argument('--extract', dest='extract_zip', metavar='ZIP', help='Extract into a new directory, without overwriting')
    parser.add_argument('-o', '--output', metavar='PATH', help='Output ZIP or extraction directory; must not exist')
    parser.add_argument('--share', action='store_true', default=None, help='Exclude common clutter and sensitive filenames (not a security scan)')
    parser.add_argument('--exclude', action='append', default=[], metavar='GLOB', help='Exclude matching archive paths or basenames; repeatable')
    parser.add_argument('--contents', action='store_true', help='Archive one directory without its outer folder')
    parser.add_argument('--date', action='store_true', default=None, help='Append local date and time to output name')
    parser.add_argument('--reveal', action='store_true', default=None, help='Reveal archive in file manager after creation')
    parser.add_argument('--dry-run', action='store_true', help='Preview archive and exclusions; write nothing')
    parser.add_argument('--verify', action='store_true', default=None, help='Read back ZIP entries and check sizes and CRCs')
    parser.add_argument('--copy', action='store_true', default=None, help='Copy the absolute ZIP path to the system clipboard')
    parser.add_argument('-q', '--quiet', action='store_true', default=None, help='Print only the archive path on success; keep warnings and errors on stderr')
    parser.add_argument('--level', type=int, choices=range(10), help='Compression level 0-9 (built-in: 6)')
    for key in DEFAULTS:
        if key != 'level':
            parser.add_argument('--no-' + key, dest=key, action='store_false', default=None,
                                help='Override the saved ' + key + ' preference')
    parser.add_argument('--version', action='version', version=f'%(prog)s {VERSION}')
    args = parser.parse_intermixed_args(argv)
    archive_mode = any(x is not None for x in (args.list_zip, args.check_zip, args.extract_zip))
    if archive_mode:
        if args.share or args.exclude or args.contents or args.date or args.verify or args.level is not None:
            parser.error('Archive operations cannot be combined with compression options')
        if args.extract_zip is None and (args.paths or args.output is not None or args.copy or args.reveal or args.dry_run):
            parser.error('Extra inputs, -o, --copy, --reveal and --dry-run require compression or --extract')
        if not (args.list_zip or args.check_zip or args.extract_zip):
            parser.error('Archive path must not be empty')
        if args.extract_zip is not None and args.paths and args.output is not None:
            parser.error('-o requires exactly one archive when extracting')
    try:
        saved = load_settings()
    except (OSError, ValueError) as exc:
        print(f'zipit: Invalid settings: {exc}. Run zipit settings reset.', file=sys.stderr)
        return 1
    for key, default in DEFAULTS.items():
        if getattr(args, key) is None:
            setattr(args, key, saved.get(key, default))
    if archive_mode:
        if args.extract_zip is None or not args.paths:
            return archive_command(args)
        results, failed, seen = [], False, set()
        for raw in [args.extract_zip] + args.paths:
            identity = os.path.normcase(os.path.abspath(os.path.expanduser(raw)))
            if identity in seen:
                continue
            seen.add(identity)
            args.extract_zip = raw
            failed = bool(archive_command(args, results)) or failed
        if results and args.copy:
            try:
                copy_path('\n'.join(map(str, results)))
                if not args.quiet:
                    print('Extracted folder paths copied to clipboard.')
            except (OSError, ValueError, RuntimeError) as exc:
                print(f'Extraction completed, but clipboard copy failed: {exc}', file=sys.stderr)
        if results and args.reveal:
            try:
                reveal(results[0])
                if not args.quiet:
                    print('File manager requested for first extracted folder.')
            except OSError as exc:
                print(f'Extraction completed, but could not open file manager: {exc}', file=sys.stderr)
        return int(failed)
    created, target = False, None
    interactive = sys.stderr.isatty() and not args.quiet
    start = time.monotonic()
    try:
        sources = sources_from(args.paths)
        target = destination(sources, args.output, args.date)
        if interactive:
            print('Scanning inputs...', file=sys.stderr)
        entries, skipped = manifest(sources, args.contents, args.share, args.exclude)
        total = sum(size for _, _, size in entries)
        count = sum(not name.endswith('/') for _, name, _ in entries)
        if args.dry_run:
            print(f'Would create: {target}')
            for _, name, _ in entries:
                print(f'  + {name}')
            for name in skipped:
                print(f'  - {name}')
            print(f'Files: {count} | Excluded items/subtrees: {len(skipped)} | Input: {human_size(total)}')
            return 0
        with target.open('xb') as raw:
            created = True
            with zipfile.ZipFile(raw, 'w', compression=zipfile.ZIP_DEFLATED,
                                 compresslevel=args.level, allowZip64=True, strict_timestamps=False) as archive:
                last = 0.0
                for i, (path, name, _) in enumerate(entries, 1):
                    kind(path)
                    archive.write(path, name)
                    now = time.monotonic()
                    if interactive and (now - last >= 0.2 or i == len(entries)):
                        print(f'\rCompressing: {i}/{len(entries)} entries ({100*i//len(entries)}%)', end='', file=sys.stderr, flush=True)
                        last = now
        if interactive and entries:
            print(file=sys.stderr)
        if args.verify:
            if interactive:
                print('Verifying ZIP...', file=sys.stderr)
            verify_archive(target, entries)
        result = target.stat().st_size
    except (OSError, ValueError, RuntimeError, EOFError, zlib.error, zipfile.BadZipFile, KeyboardInterrupt) as exc:
        if created and target is not None:
            try:
                target.unlink()
            except OSError as cleanup:
                print(f'Could not remove incomplete ZIP: {cleanup}', file=sys.stderr)
        print(f'\nzipit: {exc or "Interrupted"}', file=sys.stderr)
        return 1
    if args.quiet:
        print(target)
    else:
        print(f'Created: {target}')
        print(f'Files: {count} | Entries: {len(entries)} | Excluded items/subtrees: {len(skipped)}')
        saved = f' | Space saved: {100*(1-result/total):.1f}%' if total else ''
        print(f'Input: {human_size(total)} | ZIP: {human_size(result)}{saved} | Elapsed: {time.monotonic()-start:.2f}s')
        if args.verify:
            print('ZIP verified: entry names, sizes and CRCs.')
    if args.share:
        print('Share preset used; review the archive before sending. Not a secret scanner.',
              file=sys.stderr if args.quiet else sys.stdout)
    post_actions(target, args, 'ZIP created')
    return 0


if __name__ == '__main__':
    sys.exit(main())
