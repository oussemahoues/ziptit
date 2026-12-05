#!/usr/bin/env python3
"""Create a ZIP of the current folder or selected files and folders."""
import argparse
import glob
import os
from pathlib import Path
import stat
import sys
import zipfile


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
            kind(path)  # Reject direct links before resolving the path.
            path = path.resolve(strict=True)
            if not path.name:
                raise ValueError(f'Archiving a filesystem root is not supported: {path}')
            if path not in seen:
                sources.append(path)
                seen.add(path)
    return sources


def destination(sources, output):
    if output is not None:
        path = Path(output).expanduser()
        if path.suffix.lower() != '.zip':
            path = path.with_name(path.name + '.zip')
        path = path.absolute()
        if exists(path):
            raise ValueError(f'Output already exists: {path}. Choose another name.')
        return path.parent.resolve(strict=True) / path.name
    if len(sources) == 1:
        item = sources[0]
        # A file keeps its original extension, e.g. report.pdf.zip.
        base = item.parent / item.name
    else:
        base = Path.cwd() / 'archive'
    candidate = base.with_name(base.name + '.zip')
    number = 2
    while exists(candidate):
        candidate = base.with_name(f'{base.name}-{number}.zip')
        number += 1
    return candidate


def manifest(sources):
    entries = []
    names = {}

    def add(path, arcname):
        # Catch conflicting top-level names and overlapping archive paths.
        key = arcname.rstrip('/')
        previous = names.get(key)
        if previous is not None:
            if previous == path:
                return
            raise ValueError(f'Conflicting ZIP entry {key!r}: {previous} and {path}')
        names[key] = path
        entries.append((path, arcname))

    for source in sources:
        # Iterative traversal; directories (including empty ones) are explicit entries.
        stack = [(source, source.name)]
        while stack:
            path, arcname = stack.pop()
            if kind(path) == 'dir':
                add(path, arcname + '/')
                children = sorted(path.iterdir(), key=lambda p: p.name, reverse=True)
                stack.extend((child, arcname + '/' + child.name) for child in children)
            else:
                add(path, arcname)
    return entries


def main():
    parser = argparse.ArgumentParser(
        prog='zipit',
        description='ZIP the current folder, or any specified files and folders.',
        epilog='Examples: zipit | zipit myfolder | zipit a.txt b.pdf -o bundle.zip',
    )
    parser.add_argument('paths', nargs='*', help='Files or folders (default: current folder)')
    parser.add_argument('-o', '--output', metavar='ZIP', help='Output ZIP path; must not exist')
    args = parser.parse_intermixed_args()
    created = False
    target = None
    try:
        sources = sources_from(args.paths)
        target = destination(sources, args.output)
        # Scan before opening output so a new ZIP inside an input folder cannot include itself.
        entries = manifest(sources)
        with target.open('xb') as raw:
            created = True
            with zipfile.ZipFile(raw, 'w', compression=zipfile.ZIP_DEFLATED,
                                 compresslevel=6, allowZip64=True,
                                 strict_timestamps=False) as archive:
                for path, name in entries:
                    kind(path)
                    archive.write(path, name)
        print(f'Created: {target}')
        print(f'Entries: {len(entries)} | Size: {target.stat().st_size:,} bytes')
        return 0
    except (OSError, ValueError, RuntimeError, zipfile.BadZipFile, KeyboardInterrupt) as exc:
        if created and target is not None:
            try:
                target.unlink()
            except OSError as cleanup:
                print(f'Could not remove incomplete ZIP: {cleanup}', file=sys.stderr)
        print(f'zipit: {exc or "Interrupted"}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
