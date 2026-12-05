#!/usr/bin/env python3
"""Create a ZIP of the current folder or selected files and folders."""
import argparse
import base64
from datetime import datetime
import fnmatch
import glob
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import time
import zipfile
import zlib

VERSION = '0.3.0'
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


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog='zipit', description='ZIP the current folder, or selected files and folders.',
        epilog='Examples: zipit | zipit Project --share --dry-run | zipit a.txt b.pdf -o bundle.zip')
    parser.add_argument('paths', nargs='*', help='Files or folders (default: current folder)')
    parser.add_argument('-o', '--output', metavar='ZIP', help='Output ZIP path; must not exist')
    parser.add_argument('--share', action='store_true', help='Exclude common clutter and sensitive filenames (not a security scan)')
    parser.add_argument('--exclude', action='append', default=[], metavar='GLOB', help='Exclude matching archive paths or basenames; repeatable')
    parser.add_argument('--contents', action='store_true', help='Archive one directory without its outer folder')
    parser.add_argument('--date', action='store_true', help='Append local date and time to output name')
    parser.add_argument('--reveal', action='store_true', help='Reveal archive in file manager after creation')
    parser.add_argument('--dry-run', action='store_true', help='Preview archive and exclusions; write nothing')
    parser.add_argument('--verify', action='store_true', help='Read back ZIP entries and check sizes and CRCs')
    parser.add_argument('--copy', action='store_true', help='Copy the absolute ZIP path to the system clipboard')
    parser.add_argument('-q', '--quiet', action='store_true', help='Print only the archive path on success; keep warnings and errors on stderr')
    parser.add_argument('--version', action='version', version=f'%(prog)s {VERSION}')
    args = parser.parse_intermixed_args(argv)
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
                                 compresslevel=6, allowZip64=True, strict_timestamps=False) as archive:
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
    if args.copy:
        try:
            copy_path(target)
            if not args.quiet:
                print('Archive path copied to clipboard.')
        except (OSError, ValueError, RuntimeError) as exc:
            print(f'ZIP created, but clipboard copy failed: {exc}', file=sys.stderr)
    if args.reveal:
        try:
            reveal(target)
            if not args.quiet:
                print('File manager requested.')
        except OSError as exc:
            print(f'ZIP created, but could not open file manager: {exc}', file=sys.stderr)
    return 0


if __name__ == '__main__':
    sys.exit(main())
