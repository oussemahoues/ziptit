#!/usr/bin/env python3
"""Create a ZIP of the current folder or selected files and folders."""
import argparse
import base64
import contextlib
from datetime import datetime
import fnmatch
import getpass
import glob
import io
from importlib import metadata
import json
import os
from pathlib import Path
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import time
import unicodedata
import warnings
import zipfile
import zlib

VERSION = '1.1.0'
AES_BACKEND_VERSION = '0.4.0'
LARGE_BYTES = 5 * 1024 ** 3
LARGE_ENTRIES = 50_000
WINDOWS_SYSTEM_CONTAINERS = ('Windows', 'Users', 'Program Files', 'Program Files (x86)',
                             'ProgramData', 'Recovery', '$Recycle.Bin', 'System Volume Information')
AES_WARNING = ('AES encrypts file data, not filenames or other ZIP metadata. '
               'Use a long, unique passphrase and share it separately.')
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
            if path not in seen:
                sources.append(path)
                seen.add(path)
    return sources


def volume_root(path):
    return path.parent == path


def root_archive_name(path):
    """A portable archive entry for a Windows drive or UNC share root."""
    if path.name:
        return path.name
    if path.drive:
        parts = path.drive.replace('\\', '/').strip('/').split('/')
        if len(parts) == 1 and parts[0].endswith(':'):
            return 'drive-' + parts[0][:-1]
        return 'share-' + '-'.join(parts)
    return 'filesystem-root'


def protected_paths():
    """Known broad locations, matched by path rather than arbitrary folder name."""
    home = Path.home().resolve()
    candidates = {home: 'entire home/profile directory', home.parent: 'profile parent directory'}
    if sys.platform == 'win32':
        # Check environment-defined locations as well as conventional system-drive paths.
        drive = Path(os.environ.get('SystemDrive') or home.anchor).anchor or home.anchor
        if drive:
            for name in WINDOWS_SYSTEM_CONTAINERS:
                candidates[Path(drive) / name] = 'system or profile container'
        for name in ('SystemRoot', 'WINDIR', 'ProgramFiles', 'ProgramFiles(x86)',
                     'ProgramW6432', 'ProgramData', 'APPDATA', 'LOCALAPPDATA', 'PUBLIC'):
            value = os.environ.get(name)
            if value:
                candidates[Path(value)] = 'system or application-data directory'
        candidates[home / 'AppData'] = 'application-data directory'
    else:
        for name in ('/home', '/root', '/usr', '/var', '/etc', '/opt', '/bin', '/sbin',
                     '/lib', '/lib64', '/boot', '/dev', '/proc', '/sys', '/run', '/mnt',
                     '/media', '/Users', '/System', '/Library', '/Applications',
                     '/private', '/Volumes', '/Network'):
            candidates[Path(name)] = 'system or storage container'
        candidates[home / 'Library'] = 'application-data directory'
        candidates[home / '.cache'] = 'user cache directory'
        candidates[home / '.local' / 'share'] = 'user application-data directory'
    resolved = {}
    for path, reason in candidates.items():
        try:
            resolved[path.resolve()] = reason
        except (OSError, RuntimeError):
            resolved[path.absolute()] = reason
    return resolved


def broad_sources(sources):
    protected = protected_paths()
    found = []
    for source in sources:
        if volume_root(source):
            reason = 'drive, share or filesystem root'
        elif source in protected:
            reason = protected[source]
        elif (sys.platform == 'win32' and volume_root(source.parent) and
              source.name.casefold() in {name.casefold() for name in WINDOWS_SYSTEM_CONTAINERS}):
            reason = 'system or profile container'
        elif os.path.ismount(str(source)):
            reason = 'mounted filesystem root'
        else:
            continue
        found.append((source, reason))
    return found


def terminal_confirmation(message):
    # Never accept piped/redirected input as consent; scripts must use the
    # invocation-only flag. Prompts and warnings stay off machine-readable stdout.
    if sys.stdin is None or not sys.stdin.isatty():
        raise ValueError(message + '\nInteractive confirmation unavailable. '
                         'Use --confirm-large only if you intentionally selected this scope.')
    print(message, file=sys.stderr)
    print('Type YES to continue (anything else cancels): ', end='', file=sys.stderr, flush=True)
    try:
        return input().strip() == 'YES'
    except (EOFError, KeyboardInterrupt):
        return False


def gui_confirmation(message):
    # Native dialog works for pythonw and requires no Tcl/Tk dependency.
    import ctypes
    # MB_YESNO | MB_ICONWARNING | MB_DEFBUTTON2 (No) | MB_SETFOREGROUND.
    return ctypes.windll.user32.MessageBoxW(None, message + '\n\nContinue?',
                                            'zipit - Confirm broad archive', 0x00010134) == 6


class ArchiveScopeGuard:
    """Require fresh, explicit approval before a broad scan or large write."""
    def __init__(self, approved=False, prompt=None):
        self.approved = approved
        self.prompt = prompt or terminal_confirmation

    def confirm(self, message):
        if self.approved:
            return
        if not self.prompt(message):
            raise ValueError('Archive cancelled; no output was created.')
        self.approved = True

    def before_scan(self, sources, target):
        broad = broad_sources(sources)
        if broad:
            details = '\n'.join(f'  {path} ({reason})' for path, reason in broad)
            self.confirm('Broad archive selection detected:\n' + details +
                         f'\nOutput: {target}\nThis may scan a large tree and include private '
                         'or system files. Continue only if you intend this scope.')

    def during_scan(self, total, count, target):
        if not self.approved and (total >= LARGE_BYTES or count >= LARGE_ENTRIES):
            self.confirm(f'Large archive selection detected while scanning: at least '
                         f'{human_size(total)} and {count:,} entries.\nOutput: {target}\n'
                         'Continue scanning and creating this archive only if intended.')


def destination(sources, output, dated=False):
    roots = [source for source in sources if volume_root(source)]
    if any(not root.drive for root in roots):
        raise ValueError('Archiving the entire POSIX filesystem root is not supported. Select a specific directory.')
    if roots and output is None:
        raise ValueError('Drive/share root selected. Choose an explicit -o ZIP destination outside all selected roots; '
                         'the broad selection also requires confirmation.')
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
    target = candidate.parent.resolve(strict=True) / candidate.name
    if any(root == target or root in target.parents for root in roots):
        raise ValueError('A drive/share-root archive must be written outside every selected root.')
    return target


def excluded(path, name, share, patterns):
    if any(fnmatch.fnmatchcase(value, pattern.rstrip('/'))
           for pattern in patterns for value in (path.name, name)):
        return True
    if not share:
        return False
    lower = path.name.lower()
    return ((lower in SHARE_DIRS and path.is_dir()) or
            any(fnmatch.fnmatchcase(lower, pattern) for pattern in SHARE_FILES))


def manifest(sources, contents=False, share=False, patterns=(), on_progress=None):
    entries, skipped, names = [], [], {}
    total = 0
    if contents and (len(sources) != 1 or kind(sources[0]) != 'dir'):
        raise ValueError('--contents requires exactly one directory')
    for source in sources:
        roots = ([(p, p.name) for p in sorted(source.iterdir(), reverse=True)]
                 if contents else [(source, root_archive_name(source))])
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
            total += size
            if on_progress is not None:
                on_progress(total, len(entries))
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


def aes_backend():
    """Load only the reviewed optional backend; never downgrade encryption."""
    try:
        if metadata.version('pyzipper') != AES_BACKEND_VERSION:
            raise ImportError('Unsupported backend version')
        import pyzipper
        return pyzipper
    except (ImportError, metadata.PackageNotFoundError):
        raise RuntimeError(
            'AES support requires pyzipper==0.4.0 in the zipit Python environment. '
            'Install the encryption extra or run the documented backend install command.'
        ) from None


def aes_details(info):
    """Inspect the raw standard-library central directory, before invoking the backend."""
    encrypted = bool(info.flag_bits & 1)
    if not encrypted and info.compress_type != 99:
        return None
    if not encrypted or info.compress_type != 99 or info.flag_bits & 0x2040:
        raise ValueError('Unsupported ZIP encryption; only WinZip AES is supported (not ZipCrypto).')
    extra, fields = info.extra, []
    while extra:
        if len(extra) < 4:
            raise zipfile.BadZipFile('Malformed ZIP extra data')
        tag, length = struct.unpack_from('<HH', extra)
        if length > len(extra) - 4:
            raise zipfile.BadZipFile('Malformed ZIP extra data')
        if tag == 0x9901:
            fields.append(extra[4:4 + length])
        extra = extra[4 + length:]
    if len(fields) != 1 or len(fields[0]) != 7:
        raise zipfile.BadZipFile('Invalid WinZip AES metadata')
    version, vendor, strength, method = struct.unpack('<H2sBH', fields[0])
    if version not in (1, 2) or vendor != b'AE' or strength not in (1, 2, 3):
        raise ValueError('Unsupported WinZip AES metadata')
    # Limit AES input to commonly interoperable STORE and DEFLATE methods.
    if method not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
        raise ValueError('Unsupported compression method in AES ZIP; use STORE or DEFLATE.')
    if version == 2 and info.CRC:
        raise zipfile.BadZipFile('AE-2 entry has a nonzero plaintext CRC')
    if info.compress_size < (8, 12, 16)[strength - 1] + 12:
        raise zipfile.BadZipFile('Truncated AES entry')
    return version, strength


def terminal_password(prompt):
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', getpass.GetPassWarning)
            return getpass.getpass(prompt + ': ')
    except (getpass.GetPassWarning, EOFError, OSError, KeyboardInterrupt):
        raise ValueError('Hidden password entry cancelled or unavailable; use an interactive terminal.') from None


def gui_password(prompt):
    try:
        import tkinter as tk
        from tkinter import simpledialog
        root = tk.Tk()
        try:
            root.withdraw()
            root.attributes('-topmost', True)
            value = simpledialog.askstring('zipit - password', prompt, show='*', parent=root)
        finally:
            root.destroy()
    except Exception:
        raise ValueError('Secure password dialog unavailable; install Python Tcl/Tk or use a terminal.') from None
    if value is None:
        raise ValueError('Password entry cancelled.')
    return value


def new_password(prompt):
    first = prompt('New passphrase (at least 12 characters)')
    if not isinstance(first, str) or len(first) < 12 or not first.strip():
        raise ValueError('Use a nonblank passphrase of at least 12 characters.')
    if first != prompt('Confirm passphrase'):
        raise ValueError('Passphrases do not match; no archive created.')
    return first.encode('utf-8')


def aes_reader(stack, source, raw_infos, password=None, prompt=None):
    """Open the same file descriptor with pyzipper and match the raw manifest."""
    backend = aes_backend()
    source.seek(0)
    archive = stack.enter_context(backend.AESZipFile(source, 'r'))
    infos = archive.infolist()
    signature = lambda members: [(i.filename, i.file_size, i.compress_size, i.flag_bits) for i in members]
    if signature(infos) != signature(raw_infos):
        raise zipfile.BadZipFile('AES backend and ZIP directory disagree')
    first = next(i for i in infos if i.flag_bits & 1)
    if password is not None:
        archive.setpassword(password)
        return archive, infos
    for attempt in range(3):
        label = 'ZIP passphrase' if not attempt else 'Incorrect passphrase; try again'
        text = prompt(label)
        if not isinstance(text, str) or not text:
            raise ValueError('Password entry cancelled or empty.')
        archive.setpassword(text.encode('utf-8'))
        try:
            # The short password verifier permits early retry only; HMAC is checked
            # by fully reading every entry, including empty files, later.
            with archive.open(first):
                pass
            return archive, infos
        except RuntimeError as exc:
            if not str(exc).startswith('Bad password for file'):
                raise
    raise ValueError('Incorrect passphrase after three attempts.')


def verify_encrypted_archive(target, entries, password):
    """Mandatory read-back authentication and fail-closed creation policy."""
    expected = [(name, size) for _, name, size in entries]
    with contextlib.ExitStack() as stack:
        raw = stack.enter_context(target.open('rb'))
        standard = stack.enter_context(zipfile.ZipFile(raw, 'r'))
        infos = standard.infolist()
        if [(i.filename, i.file_size) for i in infos] != expected:
            raise zipfile.BadZipFile('Encrypted ZIP manifest differs from scanned inputs')
        for info in infos:
            details = aes_details(info)
            if (not info.is_dir() or details is not None) and details != (2, 3):
                raise zipfile.BadZipFile('AES-256 AE-2 required for every file entry')
        archive, decoded = aes_reader(stack, raw, infos, password=password)
        for info in decoded:
            read_entry(archive, info)


def archive_plan(archive, allow_encrypted=False):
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
                (info.external_attr & 0x400) or (info.flag_bits & 1 and not allow_encrypted) or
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
    target, created, encrypted = None, False, False
    try:
        source = Path(args.list_zip or args.check_zip or args.extract_zip).expanduser().absolute()
        if kind(source) != 'file':
            raise ValueError('Select a regular ZIP file')
        source = source.resolve(strict=True)
        with contextlib.ExitStack() as stack:
            raw = stack.enter_context(source.open('rb'))
            standard = stack.enter_context(zipfile.ZipFile(raw, 'r'))
            infos = standard.infolist()
            archive = standard
            total = sum(info.file_size for info in infos)
            if args.list_zip:
                print(f'Archive: {source}')
                for info in infos:
                    print(f'{human_size(info.file_size):>12}  {info.filename!r}')
                print(f'Entries: {len(infos)} | Uncompressed: {human_size(total)}')
                if any(i.flag_bits & 1 or i.compress_type == 99 for i in infos):
                    print('Encrypted entries present; listing does not authenticate file data.')
                return 0
            encrypted = any(aes_details(i) is not None for i in infos)
            # Validate all entries, even after finding the first encrypted entry.
            for info in infos:
                aes_details(info)
            if args.check_zip:
                if encrypted:
                    archive, infos = aes_reader(stack, raw, infos, prompt=args.password_prompt)
                for info in infos:
                    read_entry(archive, info)
                print(source if args.quiet else f'ZIP verified: {source} ({len(infos)} entries)')
                return 0
            plan = archive_plan(standard, allow_encrypted=encrypted)
            target = extraction_target(source, args.output)
            if args.dry_run:
                print(f'Would extract to: {target}')
                for info, _ in plan:
                    print(f'  + {info.filename!r}')
                print(f'Entries: {len(plan)} | Uncompressed: {human_size(total)}')
                return 0
            if total > shutil.disk_usage(target.parent).free:
                raise OSError('Not enough free disk space for the declared uncompressed size')
            if encrypted:
                archive, decoded = aes_reader(stack, raw, infos, prompt=args.password_prompt)
                plan = [(info, parts) for info, (_, parts) in zip(decoded, plan)]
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
            print(f'Entries: {len(plan)} | Uncompressed: {human_size(total)} | '
                  + ('AES authentication and applicable CRCs checked' if encrypted else 'CRCs checked'))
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


DEFAULTS = dict(share=False, date=False, verify=False, copy=False, reveal=False, quiet=False, level=6, encrypt=False)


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
    """Manage owned, per-user Send To shortcuts; no shell verbs per item."""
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
$items = @(@{Name='zipit - ZIP selection.lnk'; Mode='--explorer-zip'}, @{Name='zipit - Extract ZIPs.lnk'; Mode='--explorer-extract'}, @{Name='zipit - ZIP selection (password protected).lnk'; Mode='--explorer-encrypt'})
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
                argv = (['--no-quiet', '--extract', paths[0], '--', *paths[1:]]
                        if mode == '--explorer-extract' else
                        ['--no-quiet', *(['--encrypt'] if mode == '--explorer-encrypt' else []), '--', *paths])
                code = main(argv, password_prompt=gui_password if sys.platform == 'win32' else terminal_password,
                            confirmation_prompt=gui_confirmation if sys.platform == 'win32' else terminal_confirmation)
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


def main(argv=None, *, password_prompt=None, confirmation_prompt=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == 'settings':
        return settings_command(argv[1:])
    if argv and argv[0] == 'explorer':
        return explorer_command(argv[1:])
    if argv and argv[0] in ('--explorer-zip', '--explorer-extract', '--explorer-encrypt'):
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
    parser.add_argument('--confirm-large', action='store_true',
                        help='Authorize broad/large compression for this invocation only (otherwise confirm protected paths, 5 GiB or 50,000 entries)')
    parser.add_argument('--verify', action='store_true', default=None, help='Read back ZIP entries and check sizes and CRCs')
    parser.add_argument('--copy', action='store_true', default=None, help='Copy the absolute ZIP path to the system clipboard')
    parser.add_argument('-q', '--quiet', action='store_true', default=None, help='Print only the archive path on success; keep warnings and errors on stderr')
    parser.add_argument('--encrypt', action='store_true', default=None, help='Create AES-256 encrypted ZIP; securely prompt for passphrase')
    parser.add_argument('--level', type=int, choices=range(10), help='Compression level 0-9 (built-in: 6)')
    for key in DEFAULTS:
        if key != 'level':
            parser.add_argument('--no-' + key, dest=key, action='store_false', default=None,
                                help='Override the saved ' + key + ' preference')
    parser.add_argument('--version', action='version', version=f'%(prog)s {VERSION}')
    args = parser.parse_intermixed_args(argv)
    args.password_prompt = password_prompt or terminal_password
    archive_mode = any(x is not None for x in (args.list_zip, args.check_zip, args.extract_zip))
    if archive_mode:
        if args.share or args.exclude or args.contents or args.date or args.verify or args.encrypt or args.confirm_large or args.level is not None:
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
    created, target, password = False, None, None
    interactive = sys.stderr.isatty() and not args.quiet
    start = time.monotonic()
    try:
        sources = sources_from(args.paths)
        target = destination(sources, args.output, args.date)
        guard = ArchiveScopeGuard(args.confirm_large, confirmation_prompt)
        guard.before_scan(sources, target)
        if interactive:
            print('Scanning inputs...', file=sys.stderr)
        entries, skipped = manifest(sources, args.contents, args.share, args.exclude,
                                    on_progress=lambda total, count: guard.during_scan(total, count, target))
        total = sum(size for _, _, size in entries)
        count = sum(not name.endswith('/') for _, name, _ in entries)
        if args.dry_run:
            print(f'Would create: {target}' + (' (AES-256)' if args.encrypt else ''))
            for _, name, _ in entries:
                print(f'  + {name}')
            for name in skipped:
                print(f'  - {name}')
            print(f'Files: {count} | Excluded items/subtrees: {len(skipped)} | Input: {human_size(total)}')
            return 0
        factory = zipfile.ZipFile
        if args.encrypt:
            if count == 0:
                raise ValueError('Encrypted ZIP requires at least one file, not only directories.')
            backend = aes_backend()
            print(AES_WARNING, file=sys.stderr)
            password = new_password(args.password_prompt)
            factory = backend.AESZipFile
        with target.open('xb') as raw:
            created = True
            with factory(raw, 'w', compression=zipfile.ZIP_DEFLATED,
                         compresslevel=args.level, allowZip64=True, strict_timestamps=False) as archive:
                if args.encrypt:
                    archive.setpassword(password)
                    archive.setencryption(backend.WZ_AES, nbits=256, force_wz_aes_version=2)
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
        if args.encrypt or args.verify:
            if interactive:
                print('Verifying ZIP...', file=sys.stderr)
            if args.encrypt:
                verify_encrypted_archive(target, entries, password)
            else:
                verify_archive(target, entries)
        result = target.stat().st_size
    except (Exception, KeyboardInterrupt) as exc:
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
        if args.encrypt:
            print('AES-256 AE-2 ZIP verified: entry names, sizes and authentication codes.')
        elif args.verify:
            print('ZIP verified: entry names, sizes and CRCs.')
    if args.share:
        print('Share preset used; review the archive before sending. Not a secret scanner.',
              file=sys.stderr if args.quiet else sys.stdout)
    post_actions(target, args, 'ZIP created')
    return 0


if __name__ == '__main__':
    sys.exit(main())
