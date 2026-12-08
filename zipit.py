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

import zipit_desktop as desktop
from zipit_desktop import OperationCancelled, copy_files

VERSION = '1.5.0'
AES_BACKEND_VERSION = '0.4.0'
LARGE_BYTES = 5 * 1024 ** 3
LARGE_ENTRIES = 50_000
# Extraction/check consent is separate from these non-bypassable resource limits.
MAX_READ_BYTES = 100 * 1024 ** 3
MAX_READ_ENTRIES = 250_000
MAX_CENTRAL_BYTES = 64 * 1024 ** 2
MAX_BATCH_ARCHIVES = 1024
LARGE_RATIO = 1000
MAX_ENTRY_DEPTH = 64
MAX_ENTRY_BYTES = 4096
MAX_COMPONENT_BYTES = 255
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


def publish_noreplace(staged, target, directory=False):
    """Publish a sibling stage without clobbering a concurrent writer.

    Windows rename is no-replace. POSIX file hard links are no-replace;
    directory publication needs a native exclusive rename (no unsafe fallback).
    """
    if os.name == 'nt':
        os.rename(staged, target)
        return
    if not directory:
        os.link(staged, target)
        try:
            staged.unlink()
        except OSError as exc:
            print(f'ZIP published, but staging alias remains: {staged}: {exc}', file=sys.stderr)
        return
    import ctypes
    libc = ctypes.CDLL(None, use_errno=True)
    src, dst = os.fsencode(staged), os.fsencode(target)
    if sys.platform.startswith('linux') and hasattr(libc, 'renameat2'):
        rename = libc.renameat2
        rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
        rename.restype = ctypes.c_int
        result = rename(-100, src, -100, dst, 1)  # AT_FDCWD, RENAME_NOREPLACE
    elif sys.platform == 'darwin' and hasattr(libc, 'renamex_np'):
        rename = libc.renamex_np
        rename.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
        rename.restype = ctypes.c_int
        result = rename(src, dst, 0x4)  # RENAME_EXCL
    else:
        raise OSError('Safe no-overwrite directory publication is unavailable on this host.')
    if result != 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), str(target))


class OutputPlan:
    """Stable base name with collision-safe numbering at publication time."""
    def __init__(self, base, suffix, explicit):
        self.base = base.parent.resolve(strict=True) / base.name
        self.suffix = suffix
        self.explicit = explicit
        self.number = 1

    def candidate(self):
        tail = '' if self.number == 1 else f'-{self.number}'
        return self.base.with_name(self.base.name + tail + self.suffix)

    def choose(self):
        while exists(self.candidate()):
            if self.explicit:
                raise ValueError(f'Output already exists: {self.candidate()}. Choose another name.')
            self.number += 1
        return self.candidate()

    def publish(self, staged, directory=False):
        while True:
            desktop.checkpoint('Publishing completed output')
            target = self.choose()
            try:
                publish_noreplace(staged, target, directory)
                return target
            except FileExistsError:
                if self.explicit:
                    raise
                self.number += 1
            except OSError as exc:
                # Some Windows/filesystem implementations report an existing
                # target as an access error rather than EEXIST. Never replace it.
                if not self.explicit and exists(target):
                    self.number += 1
                    continue
                raise OSError(f'Safe publication failed for {target}: {exc}') from exc


def destination(sources, output, dated=False, *, plan=False):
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
    output_plan = OutputPlan(base, suffix, output is not None)
    target = output_plan.choose()
    if any(root == target or root in target.parents for root in roots):
        raise ValueError('A drive/share-root archive must be written outside every selected root.')
    return output_plan if plan else target


def staging_name(name):
    return name.casefold().startswith('.zipit-stage-') and name.casefold().endswith('.partial')


def warn_staging(parent):
    # Do not delete another process's stage, even if it looks abandoned.
    # A hard kill cannot run cleanup; report possible residuals on the next write.
    found = 0
    with os.scandir(parent) as entries:
        for entry in entries:
            if staging_name(entry.name):
                print(f'Existing staging path (active or interrupted; do not remove blindly): {entry.path}', file=sys.stderr)
                found += 1
                if found == 3:
                    print('Additional staging paths may exist.', file=sys.stderr)
                    break


def cleanup_stage(staged, directory=False):
    if staged is None:
        return
    try:
        if directory:
            shutil.rmtree(staged)
        else:
            staged.unlink()
    except FileNotFoundError:
        pass
    except OSError as exc:
        print(f'Could not remove incomplete staging path {staged}: {exc}', file=sys.stderr)


class ResourceLimitError(ValueError):
    pass


class EntryPolicy:
    """Shared portable path policy for both archive creation and extraction."""
    reserved = {'con', 'prn', 'aux', 'nul', 'conin$', 'conout$'} | {
        prefix + n for prefix in ('com', 'lpt') for n in '123456789\u00b9\u00b2\u00b3'}

    def __init__(self, node_limit=None):
        self.nodes, self.explicit = {}, set()
        self.node_limit = node_limit

    def add(self, name, directory):
        parts = name[:-1].split('/') if directory and name.endswith('/') else name.split('/')
        if ('\\' in name or len(parts) > MAX_ENTRY_DEPTH or
                len(name.encode('utf-8')) > MAX_ENTRY_BYTES):
            raise ValueError(f'Unsafe or excessively deep ZIP entry: {name!r}')
        for part in parts:
            if (not part or part in ('.', '..') or part.endswith((' ', '.')) or
                    len(part.encode('utf-8')) > MAX_COMPONENT_BYTES or
                    any(ord(c) < 32 or c in '<>:"|?*' for c in part) or
                    part.split('.')[0].rstrip(' ').casefold() in self.reserved):
                raise ValueError(f'Unsafe ZIP entry: {name!r}')
        parent = 0
        for index, part in enumerate(parts):
            key = (parent, unicodedata.normalize('NFC', unicodedata.normalize('NFC', part).casefold()))
            is_dir = directory or index < len(parts) - 1
            node = self.nodes.get(key)
            if node is None:
                node = (len(self.nodes) + 1, part, is_dir)
                self.nodes[key] = node
                if self.node_limit is not None and len(self.nodes) > self.node_limit:
                    raise ResourceLimitError('Hard extraction node limit exceeded (including implicit directories).')
            elif node[1:] != (part, is_dir):
                raise ValueError(f'Conflicting ZIP paths: {name!r}')
            parent = node[0]
        if parent in self.explicit:
            raise ValueError(f'Duplicate or conflicting ZIP entry: {name!r}')
        self.explicit.add(parent)
        return parts


def file_identity(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_size,
            info.st_mtime_ns, info.st_ctime_ns)


def windows_file_identity(path, before):
    """Bind a regular path to an open handle, using comparable metadata.

    On CPython 3.12+ Windows, lstat reports creation time as st_ctime,
    while fstat can report metadata change time. Path-based modes may also
    include extension-derived executable bits. Compare path observations
    with path observations, and use fstat for all regular-file stamps.
    Never fall back to size/time-only identity when a file ID is unavailable.
    """
    def path_matches_handle(info, opened):
        return (stat.S_ISREG(info.st_mode) and stat.S_ISREG(opened.st_mode)
                and info.st_ino != 0 and opened.st_ino != 0
                and os.path.samestat(info, opened)
                and info.st_size == opened.st_size
                and info.st_mtime_ns == opened.st_mtime_ns)

    if not stat.S_ISREG(before.st_mode):
        raise ValueError(f'Source is no longer a regular file: {path}')
    with path.open('rb') as stream:
        opened = os.fstat(stream.fileno())
        after = path.lstat()
        if (file_identity(before) != file_identity(after)
                or not path_matches_handle(before, opened)
                or not path_matches_handle(after, opened)
                or kind(path) != 'file' or path.resolve(strict=True) != path
                or file_identity(os.fstat(stream.fileno())) != file_identity(opened)):
            raise ValueError(f'Source changed while measuring identity or file identity unavailable: {path}')
        return file_identity(opened)


def source_identity(path):
    category = kind(path)
    if path.resolve(strict=True) != path:
        raise ValueError(f'Source path changed during operation: {path}')
    info = path.lstat()
    if category == 'file':
        if os.name == 'nt':
            return windows_file_identity(path, info)
        return file_identity(info)
    return (info.st_dev, info.st_ino, info.st_mode)


def check_source(path, expected):
    if source_identity(path) != expected:
        raise ValueError(f'Source changed during operation: {path}')

def excluded(path, name, share, patterns):
    if any(fnmatch.fnmatchcase(value, pattern.rstrip('/'))
           for pattern in patterns for value in (path.name, name)):
        return True
    if not share:
        return False
    lower = path.name.lower()
    return ((lower in SHARE_DIRS and path.is_dir()) or
            any(fnmatch.fnmatchcase(lower, pattern) for pattern in SHARE_FILES))


def exclusion_patterns(patterns, files):
    """Read explicit UTF-8 pattern files before any archive output is created."""
    result = list(patterns)
    for filename in files:
        path = Path(filename).expanduser()
        try:
            if kind(path) != 'file':
                raise ValueError('Expected a regular file')
            with path.open('r', encoding='utf-8-sig') as stream:
                for line in stream:
                    pattern = line.strip()
                    if pattern and not pattern.startswith('#'):
                        result.append(pattern)
        except (OSError, UnicodeError, ValueError) as exc:
            raise ValueError(f'Cannot read exclusion file {path}: {exc}') from None
    return result


def manifest(sources, contents=False, share=False, patterns=(), on_progress=None, snapshots=None, allow_empty=False):
    entries, skipped, names = [], [], {}
    policy = EntryPolicy(MAX_READ_ENTRIES)
    total = 0
    if contents and (len(sources) != 1 or kind(sources[0]) != 'dir'):
        raise ValueError('--contents requires exactly one directory')
    for source in sources:
        roots = ([(p, p.name) for p in sorted(source.iterdir(), reverse=True)]
                 if contents else [(source, root_archive_name(source))])
        stack = roots
        while stack:
            desktop.checkpoint()
            path, name = stack.pop()
            if excluded(path, name, share, patterns):
                skipped.append(name)
                continue
            if staging_name(path.name):
                raise ValueError(f'Staging path cannot be archived: {path}. Inspect/recover it or exclude it explicitly.')
            category = kind(path)
            previous = names.get(name)
            if previous is not None:
                if previous == path:
                    continue
                raise ValueError(f'Conflicting ZIP entry {name!r}: {previous} and {path}')
            names[name] = path
            entry_name = name + '/' if category == 'dir' else name
            policy.add(entry_name, category == 'dir')
            identity = source_identity(path)
            size = identity[3] if category == 'file' else 0
            if snapshots is not None:
                snapshots[path] = identity
            entries.append((path, entry_name, size))
            total += size
            enforce_read_limits(total, len(entries))
            desktop.checkpoint(f'Scanning inputs: {len(entries):,} entries')
            if on_progress is not None:
                on_progress(total, len(entries))
            if category == 'dir':
                children = sorted(path.iterdir(), key=lambda p: p.name, reverse=True)
                stack.extend((child, name + '/' + child.name) for child in children)
    if not allow_empty and (not entries or not any(not name.endswith('/') for _, name, _ in entries)) and skipped:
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
        if desktop.active() is None:
            bad = archive.testzip()
            if bad is not None:
                raise zipfile.BadZipFile(f'ZIP integrity check failed for {bad}')
        else:
            for i, info in enumerate(archive.infolist(), 1):
                desktop.checkpoint(f'Verifying archive: entry {i}/{len(entries)}', 0, info.file_size)
                read_entry(archive, info)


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
    overhead = (8, 12, 16)[strength - 1] + 12
    if info.compress_size < overhead:
        raise zipfile.BadZipFile('Truncated AES entry')
    if method == zipfile.ZIP_STORED and info.compress_size - overhead != info.file_size:
        raise zipfile.BadZipFile('AES STORE entry sizes disagree')
    return version, strength


def terminal_password(prompt):
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', getpass.GetPassWarning)
            return getpass.getpass(prompt + ': ')
    except (getpass.GetPassWarning, EOFError, OSError, KeyboardInterrupt):
        raise OperationCancelled('Hidden password entry cancelled or unavailable; use an interactive terminal.') from None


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
            raise OperationCancelled('Password entry cancelled or empty.')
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
        for i, info in enumerate(decoded, 1):
            desktop.checkpoint(f'Authenticating archive: entry {i}/{len(decoded)}', 0, info.file_size)
            read_entry(archive, info)


def archive_plan(archive, allow_encrypted=False, *, policy=None):
    """Validate portable relative extraction paths and conflicting entries."""
    policy = policy if policy is not None else EntryPolicy(MAX_READ_ENTRIES)
    plan = []
    for info in archive.infolist():
        desktop.checkpoint()
        name = info.filename
        directory = info.is_dir()
        mode = stat.S_IFMT(info.external_attr >> 16) if info.create_system == 3 else 0
        if (info.orig_filename != name or
                mode not in (0, stat.S_IFDIR if directory else stat.S_IFREG) or
                (info.external_attr & 0x400) or (info.flag_bits & 1 and not allow_encrypted) or
                (directory and (info.file_size or info.CRC))):
            raise ValueError(f'Unsupported ZIP entry: {name!r}')
        plan.append((info, policy.add(name, directory)))
    return plan


def bounded_zip(raw):
    """Bound central-directory allocation and real record count before ZipFile.

    Use the stdlib's ZIP64-aware EOCD parser, then independently walk fixed-size
    central headers. Do not trust the declared member count or allocate the full
    directory until its size and actual record count have been checked.
    """
    end = zipfile._EndRecData(raw)
    if not end:
        raise zipfile.BadZipFile('Missing ZIP end record')
    size = end[zipfile._ECD_SIZE]
    count = end[zipfile._ECD_ENTRIES_TOTAL]
    if size > MAX_CENTRAL_BYTES or count > MAX_READ_ENTRIES:
        raise ResourceLimitError('Hard ZIP metadata limit exceeded.')
    start = end[zipfile._ECD_LOCATION] - size
    if end[zipfile._ECD_SIGNATURE] == zipfile.stringEndArchive64:
        start -= zipfile.sizeEndCentDir64 + zipfile.sizeEndCentDir64Locator
    if start < 0 or size < 0:
        raise zipfile.BadZipFile('Invalid central directory bounds')
    if end[zipfile._ECD_DISK_NUMBER] or end[zipfile._ECD_DISK_START]:
        raise zipfile.BadZipFile('Multi-disk ZIPs are not supported')
    raw.seek(start)
    remaining, actual = size, 0
    while remaining:
        desktop.checkpoint()
        header = raw.read(zipfile.sizeCentralDir)
        if len(header) != zipfile.sizeCentralDir or remaining < len(header):
            raise zipfile.BadZipFile('Truncated central directory')
        record = struct.unpack(zipfile.structCentralDir, header)
        if record[zipfile._CD_SIGNATURE] != zipfile.stringCentralDir:
            raise zipfile.BadZipFile('Invalid central directory record')
        extra = sum(record[i] for i in (zipfile._CD_FILENAME_LENGTH,
                    zipfile._CD_EXTRA_FIELD_LENGTH, zipfile._CD_COMMENT_LENGTH))
        remaining -= len(header) + extra
        actual += 1
        if remaining < 0:
            raise zipfile.BadZipFile('Truncated central directory record')
        if actual > MAX_READ_ENTRIES:
            raise ResourceLimitError('Hard ZIP entry count exceeded.')
        raw.seek(extra, os.SEEK_CUR)
    if actual != count:
        raise zipfile.BadZipFile('Declared and actual ZIP entry counts differ')
    raw.seek(0)
    return zipfile.ZipFile(raw, 'r')


def archive_summary(archive, extract=False):
    infos = archive.infolist()
    total = sum(info.file_size for info in infos)
    count = len(infos)
    enforce_read_limits(total, count)
    encrypted = False
    for info in infos:
        desktop.checkpoint()
        details = aes_details(info)
        if details is not None:
            encrypted = True
        else:
            # BZIP2/LZMA readers can expand a compressed chunk without an
            # output cap. Limit check/extract to bounded, interoperable methods.
            if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                raise ValueError(f'Unsupported compression method for bounded ZIP reading: {info.filename!r}. Use STORE or DEFLATE.')
            if info.compress_type == zipfile.ZIP_STORED and info.compress_size != info.file_size:
                raise zipfile.BadZipFile(f'STORE entry sizes disagree: {info.filename!r}')

    policy = EntryPolicy(MAX_READ_ENTRIES)
    plan = archive_plan(archive, encrypted, policy=policy) if extract else None
    nodes = len(policy.nodes) if extract else count
    compressed = sum(info.compress_size for info in infos)
    ratio = max([total / max(1, compressed)] +
                [info.file_size / max(1, info.compress_size) for info in infos])
    return total, count, nodes, ratio, encrypted, plan


def enforce_read_limits(total, entries):
    if total > MAX_READ_BYTES or entries > MAX_READ_ENTRIES:
        raise ResourceLimitError(f'Hard archive read limit exceeded: {human_size(total)}, {entries:,} entries/nodes. '
                                 f'Limits: {human_size(MAX_READ_BYTES)}, {MAX_READ_ENTRIES:,}. Approval cannot override them.')


class ReadBudget:
    """One actual-byte/entry budget for the entire check/extraction invocation."""
    def __init__(self):
        self.bytes = 0
        self.entries = 0

    def entry(self):
        self.entries += 1
        enforce_read_limits(self.bytes, self.entries)

    def consume(self, size):
        self.bytes += size
        enforce_read_limits(self.bytes, self.entries)

def read_entry(archive, info, output=None, budget=None):
    """Read through EOF, verify returned byte count and charge before writing."""
    count = 0
    if budget is not None:
        budget.entry()
    with archive.open(info) as source:
        # The stdlib and pinned AES backend both truncate returned data at the
        # declared file size. Allow one extra byte to expose understated sizes.
        # Preserve EOF/CRC/HMAC processing; never change cryptographic state.
        reader_type = getattr(archive, 'zipextfile_cls', zipfile.ZipExtFile)
        if not isinstance(source, reader_type) or not hasattr(source, '_left'):
            raise zipfile.BadZipFile('Unsupported bounded ZIP reader implementation')
        source._left = info.file_size + 1
        while True:
            desktop.checkpoint()
            chunk = source.read(min(1024 * 1024, info.file_size - count + 1))
            if not chunk:
                break
            count += len(chunk)
            if budget is not None:
                budget.consume(len(chunk))
            if count > info.file_size:
                raise zipfile.BadZipFile(f'Unexpected size: {info.filename!r}')
            if output is not None:
                output.write(chunk)
            desktop.checkpoint(done=count, total=info.file_size)
        if (source._compress_left != 0 or not source._eof or
                (info.compress_type == zipfile.ZIP_DEFLATED and
                 (not source._decompressor.eof or source._decompressor.unused_data or
                  source._decompressor.unconsumed_tail))):
            raise zipfile.BadZipFile(f'Incomplete or inconsistent compressed stream: {info.filename!r}')
    if count != info.file_size:
        raise zipfile.BadZipFile(f'Unexpected size: {info.filename!r}')


def validate_staged_manifest(target, entries, encrypted):
    """Even without --verify, do not publish a ZIP we would refuse to extract."""
    expected = [(name, size) for _, name, size in entries]
    with target.open('rb') as raw, bounded_zip(raw) as archive:
        _, _, _, _, actual_encrypted, _ = archive_summary(archive, extract=True)
        if [(i.filename, i.file_size) for i in archive.infolist()] != expected:
            raise zipfile.BadZipFile('ZIP entries or sizes differ from the scanned inputs')
        if actual_encrypted != encrypted:
            raise zipfile.BadZipFile('ZIP encryption state differs from the requested mode')


def extraction_target(source, output, *, plan=False):
    base = Path(output).expanduser().absolute() if output is not None else source.with_name(source.stem)
    result = OutputPlan(base, '', output is not None)
    target = result.choose()
    return result if plan else target


def preflight_archive(raw_path, args):
    path = Path(raw_path).expanduser().absolute()
    if kind(path) != 'file':
        raise ValueError('Select a regular ZIP file')
    path = path.resolve(strict=True)
    with path.open('rb') as raw:
        identity = file_identity(os.fstat(raw.fileno()))
        with bounded_zip(raw) as archive:
            total, count, nodes, ratio, encrypted, _ = archive_summary(archive, args.extract_zip is not None)
        if file_identity(os.fstat(raw.fileno())) != identity:
            raise ValueError(f'Archive changed during preflight: {path}')
    output_plan = extraction_target(path, args.output, plan=True) if args.extract_zip is not None else None
    return path, identity, total, count, nodes, ratio, encrypted, output_plan


def preflight_batch(args, confirmation_prompt):
    """Inspect every distinct input before writes, passwords or post-actions."""
    raw_paths = [args.extract_zip, *args.paths] if args.extract_zip is not None else [args.check_zip]
    records, seen, failed, volumes = [], set(), False, {}
    total = entries = 0
    ratio = 0.0
    for index, raw_path in enumerate(raw_paths, 1):
        desktop.checkpoint(f'Inspecting archive {index}/{len(raw_paths)}')
        key = os.path.normcase(os.path.abspath(os.path.expanduser(raw_path)))
        if key in seen:
            continue
        seen.add(key)
        if len(seen) > MAX_BATCH_ARCHIVES:
            raise ResourceLimitError(f'Hard batch limit exceeded: {MAX_BATCH_ARCHIVES:,} distinct archives.')
        try:
            item = preflight_archive(raw_path, args)
        except (ResourceLimitError, OperationCancelled):
            raise  # Hard limits and cancellation stop the whole invocation.
        except Exception as exc:
            print(f'zipit: {raw_path}: {exc}', file=sys.stderr)
            failed = True
            continue
        path, _, size, count, nodes, expansion, _, output_plan = item
        total += size
        entries += max(count, nodes)
        ratio = max(ratio, expansion)
        enforce_read_limits(total, entries)
        if output_plan is not None and not args.dry_run:
            parent = output_plan.base.parent
            dev = parent.stat().st_dev
            free = shutil.disk_usage(parent).free
            used, available = volumes.get(dev, (0, free))
            volumes[dev] = (used + size, min(free, available))
        records.append(item)
    if any(used > free for used, free in volumes.values()):
        raise OSError('Not enough free disk space for the combined declared extraction size.')
    if records and (total >= LARGE_BYTES or entries >= LARGE_ENTRIES or ratio >= LARGE_RATIO):
        verb = 'extraction' if args.extract_zip is not None else 'archive check'
        guard = ArchiveScopeGuard(args.confirm_large, confirmation_prompt)
        guard.confirm(f'Large or unusually compressed {verb} selection: {len(records)} archive(s), '
                      f'{human_size(total)}, {entries:,} entries/nodes, maximum expansion {ratio:.1f}:1.\n'
                      'Continue only for the intended, trusted archive(s). Hard limits still apply.')
    return records, failed

def post_actions(target, args, description):
    if args.copy_file:
        copy_published_files([target], args, description)
    elif args.copy:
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


def copy_published_files(paths, args, description):
    try:
        copy_files(paths)
        if not args.quiet:
            print('Published output copied to Windows file clipboard.')
    except (OSError, ValueError, RuntimeError) as exc:
        print(f'{description}, but file clipboard copy failed: {exc}', file=sys.stderr)


def archive_command(args, results=None, record=None, budget=None):
    target, staged, encrypted = None, None, False
    try:
        source = record[0] if record is not None else Path(args.list_zip).expanduser().absolute()
        if kind(source) != 'file':
            raise ValueError('Select a regular ZIP file')
        source = source.resolve(strict=True)
        with contextlib.ExitStack() as stack:
            raw = stack.enter_context(source.open('rb'))
            if record is not None and file_identity(os.fstat(raw.fileno())) != record[1]:
                raise ValueError(f'Archive changed after preflight: {source}')
            standard = stack.enter_context(bounded_zip(raw))
            infos = standard.infolist()
            archive = standard
            if args.list_zip:
                total = sum(info.file_size for info in infos)
                print(f'Archive: {source}')
                for info in infos:
                    print(f'{human_size(info.file_size):>12}  {info.filename!r}')
                print(f'Entries: {len(infos)} | Uncompressed: {human_size(total)}')
                if any(i.flag_bits & 1 or i.compress_type == 99 for i in infos):
                    print('Encrypted entries present; listing does not authenticate file data.')
                return 0
            total, count, nodes, ratio, encrypted, plan = archive_summary(standard, args.extract_zip is not None)
            if (total, count, nodes, ratio, encrypted) != record[2:7]:
                raise ValueError(f'Archive metadata changed after preflight: {source}')
            if args.check_zip:
                if encrypted:
                    archive, infos = aes_reader(stack, raw, infos, prompt=args.password_prompt)
                for i, info in enumerate(infos, 1):
                    desktop.checkpoint(f'Checking archive: entry {i}/{len(infos)}', 0, info.file_size)
                    read_entry(archive, info, budget=budget)
                if file_identity(os.fstat(raw.fileno())) != record[1]:
                    raise ValueError(f'Archive changed during check: {source}')
                print(source if args.quiet else f'ZIP verified: {source} ({len(infos)} entries)')
                return 0
            output_plan = record[7]
            target = output_plan.choose()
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
            desktop.checkpoint('Preparing extraction stage')
            warn_staging(target.parent)
            staged = Path(tempfile.mkdtemp(prefix='.zipit-stage-', suffix='.partial', dir=target.parent))
            for i, (info, parts) in enumerate(plan, 1):
                desktop.checkpoint(f'Extracting {source.name}: entry {i}/{len(plan)}', 0, info.file_size)
                path = staged.joinpath(*parts)
                if info.is_dir():
                    path.mkdir(parents=True, exist_ok=True)
                    read_entry(archive, info, budget=budget)
                else:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    with path.open('xb') as output:
                        read_entry(archive, info, output, budget=budget)
                        output.flush()
                        os.fsync(output.fileno())
            if file_identity(os.fstat(raw.fileno())) != record[1]:
                raise ValueError(f'Archive changed during extraction: {source}')
        target = output_plan.publish(staged, directory=True)
        staged = None
        if args.quiet:
            print(target)
        else:
            print(f'Extracted: {target}')
            print(f'Entries: {len(plan)} | Uncompressed: {human_size(total)} | '
                  + ('AES authentication and applicable CRCs checked' if encrypted else 'CRCs checked'))
    except (Exception, KeyboardInterrupt) as exc:
        cleanup_stage(staged, directory=True)
        print(f'zipit: {exc or "Interrupted"}', file=sys.stderr)
        # Internal stop signal; main preserves previously published folders and
        # maps cancellation or a runtime hard-budget failure to exit code 1.
        return 3 if isinstance(exc, (OperationCancelled, KeyboardInterrupt, ResourceLimitError)) else 1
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
$stale = $false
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
        if (Test-Path -LiteralPath $p) {
            $s = $w.CreateShortcut($p)
            $expected = '"' + $d.script + '" ' + $item.Mode
            if ($s.TargetPath -ne $d.target -or $s.Arguments -cne $expected -or -not (Test-Path -LiteralPath $s.TargetPath -PathType Leaf)) {
                Write-Output "Stale: $p"
                $stale = $true
            } else { Write-Output "Installed: $p" }
        } else { Write-Output "Not installed (optional): $p" }
    }
}
if ($stale) { exit 1 }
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
    """Explorer forwards the whole selection; GUI owns prompts and cancellation."""
    out, err = io.StringIO(), io.StringIO()
    def operation(password_prompt, confirmation_prompt):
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
                    return main(argv, password_prompt=password_prompt,
                                confirmation_prompt=confirmation_prompt)
                finally:
                    os.chdir(old_cwd)
            except (Exception, KeyboardInterrupt, SystemExit) as exc:
                print(f'zipit: {exc or "Interrupted"}', file=sys.stderr)
                return 1
    try:
        if sys.platform == 'win32':
            code = desktop.run_progress(operation)
        else:
            code = operation(terminal_password, terminal_confirmation)
    except (Exception, KeyboardInterrupt) as exc:
        err.write(f'zipit: {exc or "Interrupted"}')
        code = 1
    message = (out.getvalue() + '\n' + err.getvalue()).strip() or ('Operation failed.' if code else 'Done.')
    if sys.platform == 'win32':
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, message[:6000], 'zipit', 0x10 if code else 0x40)
    else:
        print(message, file=sys.stderr if code else sys.stdout)
    return code


def doctor_command(argv):
    """Read-only diagnostics; no network, repair, secret values or installation."""
    parser = argparse.ArgumentParser(prog='zipit doctor', description='Inspect this installation without changing it.')
    parser.parse_args(argv)
    print(f'zipit {VERSION} | package: ziptit')
    print(f'Python: {sys.version.split()[0]} ({sys.executable})')
    print(f'Platform: {sys.platform} | module: {Path(__file__).resolve()}')
    candidates = desktop.command_candidates('zipit')
    print('PATH candidates (filesystem only; shell aliases are not checked):')
    for path in candidates:
        print(f'  {path}')
    if not candidates:
        print('  Not found on PATH; direct Python invocation may still work.')
    elif len(candidates) > 1:
        print('  WARNING: multiple command locations; check which your shell resolves.')
    failed = False
    saved = {}
    print(f'Settings path: {config_path()}')
    try:
        saved = load_settings()
        print('Settings: valid' if saved else 'Settings: built-in defaults')
    except (OSError, ValueError):
        print('Settings: INVALID or unreadable; inspect locally. No values displayed.')
        failed = True
    try:
        aes_backend()
        print(f'AES backend: pyzipper {AES_BACKEND_VERSION} (importable)')
    except RuntimeError:
        print(f'AES backend: unavailable or unsupported (optional; requires pyzipper {AES_BACKEND_VERSION})')
        if saved.get('encrypt'):
            print('  ERROR: encryption is enabled in settings but the backend is unavailable.')
            failed = True
    import zipit_skill
    try:
        zipit_skill.yaml_backend()
        print(f'Skill YAML backend: PyYAML {zipit_skill.YAML_VERSION} (importable)')
    except zipit_skill.SkillError:
        print(f'Skill YAML backend: unavailable or unsupported (optional; requires PyYAML {zipit_skill.YAML_VERSION})')
    if sys.platform == 'win32':
        try:
            import tkinter  # Import only: not a desktop availability claim.
            print('Tcl/Tk: importable; actual desktop not tested')
        except (ImportError, OSError):
            print('Tcl/Tk: unavailable; Explorer progress and password windows require it.')
        print('Explorer shortcuts:')
        if explorer_command(['status']):
            print('  WARNING: shortcut status failed or a managed shortcut is stale.')
            failed = True
    else:
        print('Explorer integration: Windows only')
    return int(failed)


def write_with_progress(archive, path, name, expected, index, total):
    """Keep the standard write path for CLI; stream desktop files in bounded chunks."""
    if desktop.active() is None or name.endswith('/'):
        archive.write(path, name)
        return
    info_cls = getattr(archive, 'zipinfo_cls', zipfile.ZipInfo)
    info = info_cls.from_file(path, name, strict_timestamps=False)
    info.compress_type = archive.compression
    info._compresslevel = archive.compresslevel
    count = 0
    with path.open('rb') as source:
        if file_identity(os.fstat(source.fileno())) != expected:
            raise ValueError(f'Source changed before opening: {path}')
        with archive.open(info, 'w', force_zip64=info.file_size >= (1 << 31) - 1) as output:
            while True:
                desktop.checkpoint(f'Compressing: entry {index}/{total}', count, info.file_size)
                chunk = source.read(1024 * 1024)
                if not chunk:
                    break
                count += len(chunk)
                if count > expected[3]:
                    raise ValueError(f'Source grew while reading: {path}')
                output.write(chunk)
        if count != expected[3] or file_identity(os.fstat(source.fileno())) != expected:
            raise ValueError(f'Source changed while reading: {path}')
    desktop.checkpoint(f'Compressing: entry {index}/{total}', count, info.file_size)


def main(argv=None, *, password_prompt=None, confirmation_prompt=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == 'settings':
        return settings_command(argv[1:])
    if argv and argv[0] == 'explorer':
        return explorer_command(argv[1:])
    if argv and argv[0] in ('backup', 'restore'):
        import zipit_backup
        return zipit_backup.command(sys.modules[__name__], argv[0], argv[1:], confirmation_prompt)
    if argv and argv[0] == 'skill':
        import zipit_skill
        return zipit_skill.command(sys.modules[__name__], argv[1:], confirmation_prompt)
    if argv and argv[0] == 'doctor':
        return doctor_command(argv[1:])
    if argv and argv[0] in ('--explorer-zip', '--explorer-extract', '--explorer-encrypt'):
        return explorer_selection(argv[0], argv[1:])
    parser = argparse.ArgumentParser(
        prog='zipit', formatter_class=argparse.RawDescriptionHelpFormatter,
        description='Everyday ZIP companion.\n\nCommon workflows:\n'
                    '  zipit                       Archive the current folder\n'
                    '  zipit Project --verify      Package and verify\n'
                    '  zipit Project --encrypt     Password-protect\n'
                    '  zipit --extract a.zip b.zip Unpack into new folders\n'
                    '  zipit settings              Inspect saved preferences\n'
                    '  zipit doctor                Diagnose the installation\n'
                    '  zipit backup --help         Create or inspect incremental snapshots\n'
                    '  zipit restore --help        Restore a verified snapshot\n'
                    '  zipit skill --help          Check or package an Agent Skill',
        epilog='Windows Explorer: zipit explorer install. Paths named settings, explorer, doctor, backup, restore or skill: prefix ./ or use an absolute path.')
    parser.add_argument('paths', nargs='*', help='Files or folders (default: current folder); additional ZIPs with --extract')
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--list', dest='list_zip', metavar='ZIP', help='List archive entries without extracting')
    modes.add_argument('--check', dest='check_zip', metavar='ZIP', help='Read an existing archive and check CRCs and sizes')
    modes.add_argument('--extract', dest='extract_zip', metavar='ZIP', help='Extract into a new directory, without overwriting')
    parser.add_argument('-o', '--output', metavar='PATH', help='Output ZIP or extraction directory; must not exist')
    parser.add_argument('--share', action='store_true', default=None, help='Exclude common clutter and sensitive filenames (not a security scan)')
    parser.add_argument('--exclude', action='append', default=[], metavar='GLOB', help='Exclude matching archive paths or basenames; repeatable')
    parser.add_argument('--exclude-from', action='append', default=[], metavar='FILE', help='Read UTF-8 exclusion patterns from a file; repeatable')
    parser.add_argument('--contents', action='store_true', help='Archive one directory without its outer folder')
    parser.add_argument('--date', action='store_true', default=None, help='Append local date and time to output name')
    parser.add_argument('--reveal', action='store_true', default=None, help='Reveal archive in file manager after creation')
    parser.add_argument('--dry-run', action='store_true', help='Preview archive and exclusions; write nothing')
    parser.add_argument('--confirm-large', action='store_true',
                         help='Authorize broad/large compression, extraction or check for this invocation only; hard read limits remain')
    parser.add_argument('--verify', action='store_true', default=None, help='Read back ZIP entries and check sizes and CRCs')
    clip = parser.add_mutually_exclusive_group()
    clip.add_argument('--copy', action='store_true', default=None, help='Copy the absolute output path as text')
    clip.add_argument('--copy-file', action='store_true', help='Copy published files/folders as Windows file-drop items (one invocation)')
    parser.add_argument('-q', '--quiet', action='store_true', default=None, help='Print only the archive path on success; keep warnings and errors on stderr')
    parser.add_argument('--encrypt', action='store_true', default=None, help='Create AES-256 encrypted ZIP; securely prompt for passphrase')
    parser.add_argument('--level', type=int, choices=range(10), help='Compression level 0-9 (built-in: 6)')
    overrides = parser.add_argument_group('One-off saved preference overrides')
    for key in DEFAULTS:
        if key != 'level':
            overrides.add_argument('--no-' + key, dest=key, action='store_false', default=None,
                                help='Override the saved ' + key + ' preference')
    parser.add_argument('--version', action='version', version=f'%(prog)s {VERSION}')
    args = parser.parse_intermixed_args(argv)
    args.password_prompt = password_prompt or terminal_password
    if args.copy_file and sys.platform != 'win32':
        parser.error('--copy-file requires a Windows desktop session')
    archive_mode = any(x is not None for x in (args.list_zip, args.check_zip, args.extract_zip))
    if archive_mode:
        if args.share or args.exclude or args.exclude_from or args.contents or args.date or args.verify or args.encrypt or args.level is not None:
            parser.error('Archive operations cannot be combined with compression options')
        if args.extract_zip is None and (args.paths or args.output is not None or args.copy or args.copy_file or args.reveal or args.dry_run):
            parser.error('Extra inputs, -o, --copy, --reveal and --dry-run require compression or --extract')
        if args.list_zip is not None and args.confirm_large:
            parser.error('--confirm-large does not apply to metadata-only listing')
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
    if args.copy_file:
        args.copy = False  # Explicit file-drop action overrides saved path-copy.
    if archive_mode:
        if args.list_zip is not None:
            return int(bool(archive_command(args)))
        try:
            records, failed = preflight_batch(args, confirmation_prompt)
        except (Exception, KeyboardInterrupt) as exc:
            print(f'zipit: {exc or "Interrupted"}', file=sys.stderr)
            return 1
        results, budget = [], ReadBudget()
        for record in records:
            code = archive_command(args, results, record, budget)
            failed = bool(code) or failed
            if code == 3:
                break
        if results and args.copy_file:
            copy_published_files(results, args, 'Extraction completed')
        elif results and args.copy:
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
    staged, target, password = None, None, None
    interactive = sys.stderr.isatty() and not args.quiet
    start = time.monotonic()
    try:
        args.exclude = exclusion_patterns(args.exclude, args.exclude_from)
        desktop.checkpoint('Resolving selected paths')
        sources = sources_from(args.paths)
        output_plan = destination(sources, args.output, args.date, plan=True)
        target = output_plan.choose()
        guard = ArchiveScopeGuard(args.confirm_large, confirmation_prompt)
        guard.before_scan(sources, target)
        if interactive:
            print('Scanning inputs...', file=sys.stderr)
        snapshots = {}
        entries, skipped = manifest(sources, args.contents, args.share, args.exclude,
                                    on_progress=lambda total, count: guard.during_scan(total, count, target),
                                    snapshots=snapshots)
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
        desktop.checkpoint('Preparing archive stage')
        warn_staging(target.parent)
        with tempfile.NamedTemporaryFile(mode='w+b', prefix='.zipit-stage-', suffix='.partial',
                                         dir=target.parent, delete=False) as raw:
            staged = Path(raw.name)
            with factory(raw, 'w', compression=zipfile.ZIP_DEFLATED,
                         compresslevel=args.level, allowZip64=True, strict_timestamps=False) as archive:
                if args.encrypt:
                    archive.setpassword(password)
                    archive.setencryption(backend.WZ_AES, nbits=256, force_wz_aes_version=2)
                last = 0.0
                for i, (path, name, size) in enumerate(entries, 1):
                    desktop.checkpoint(f'Compressing: entry {i}/{len(entries)}', 0, size)
                    check_source(path, snapshots[path])
                    write_with_progress(archive, path, name, snapshots[path], i, len(entries))
                    check_source(path, snapshots[path])
                    now = time.monotonic()
                    if interactive and (now - last >= 0.2 or i == len(entries)):
                        print(f'\rCompressing: {i}/{len(entries)} entries ({100*i//len(entries)}%)', end='', file=sys.stderr, flush=True)
                        last = now
            raw.flush()
            os.fsync(raw.fileno())
        if interactive and entries:
            print(file=sys.stderr)
        desktop.checkpoint('Checking staged archive manifest')
        validate_staged_manifest(staged, entries, args.encrypt)
        if args.encrypt or args.verify:
            desktop.checkpoint('Verifying completed archive')
            if interactive:
                print('Verifying ZIP...', file=sys.stderr)
            if args.encrypt:
                verify_encrypted_archive(staged, entries, password)
            else:
                verify_archive(staged, entries)
        result = staged.stat().st_size
        target = output_plan.publish(staged)
        staged = None
    except (Exception, KeyboardInterrupt) as exc:
        cleanup_stage(staged)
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
