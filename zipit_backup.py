"""Explicit, local, content-addressed plaintext incremental ZIP snapshots.

Use the caller's zipit core (including when run as a standalone script). No
implicit repository discovery, destructive restore, pruning, or secret input.
"""
import argparse
import contextlib
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile
import zipfile

SCHEMA = 1
MAX_MANIFEST = 16 * 1024 ** 2
MAX_CHAIN_MANIFESTS = 32 * 1024 ** 2
MAX_CHAIN = 128
MANIFEST = 'manifest.json'
PREFIX = 'data/'
HEX = re.compile(r'[0-9a-f]{64}\Z')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def valid_id(value):
    return isinstance(value, str) and HEX.fullmatch(value) is not None


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'),
                      allow_nan=False).encode('utf-8')


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'Duplicate snapshot manifest key: {key!r}')
        result[key] = value
    return result


def filename(identity):
    if not valid_id(identity):
        raise ValueError('Invalid snapshot identity')
    return 'snapshot-' + identity + '.zip'


def snapshot_id(path):
    name = path.name
    if not name.startswith('snapshot-') or not name.endswith('.zip'):
        raise ValueError('Use an unrenamed snapshot-<sha256>.zip file.')
    identity = name[9:-4]
    if not valid_id(identity):
        raise ValueError('Invalid snapshot filename identity')
    return identity


def inside(child, parent):
    return child == parent or parent in child.parents


def regular_path(core, value, category):
    path = Path(value).expanduser().absolute()
    if core.kind(path) != category:
        raise ValueError(f'Expected {category}: {path}')
    return path.resolve(strict=True)


def validate_manifest(core, raw, identity):
    if len(raw) > MAX_MANIFEST or digest(raw) != identity:
        raise ValueError('Snapshot manifest size or identity mismatch')
    try:
        doc = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_object)
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise ValueError(f'Invalid snapshot manifest: {exc}') from None
    if not isinstance(doc, dict) or set(doc) != {
            'schema', 'created_utc', 'scope', 'baseline', 'parent', 'entries', 'payload', 'deleted'}:
        raise ValueError('Unsupported snapshot manifest structure')
    if type(doc['schema']) is not int or doc['schema'] != SCHEMA:
        raise ValueError('Unsupported snapshot schema version')
    if canonical(doc) != raw:
        raise ValueError('Snapshot manifest is not in canonical form')
    try:
        created = datetime.fromisoformat(doc['created_utc'])
        if created.utcoffset() != timezone.utc.utcoffset(created):
            raise ValueError('Not UTC')
    except (TypeError, ValueError):
        raise ValueError('Invalid snapshot timestamp') from None
    if (doc['parent'] is None) != (doc['baseline'] is None):
        raise ValueError('Invalid snapshot parent/baseline references')
    if doc['parent'] is not None and not (valid_id(doc['parent']) and valid_id(doc['baseline'])):
        raise ValueError('Invalid snapshot chain reference')
    scope = doc['scope']
    if (not isinstance(scope, dict) or set(scope) != {'source', 'share', 'patterns'} or
            not isinstance(scope['source'], str) or not scope['source'] or
            type(scope['share']) is not bool or not isinstance(scope['patterns'], list) or
            any(not isinstance(p, str) for p in scope['patterns']) or
            scope['patterns'] != sorted(set(scope['patterns']))):
        raise ValueError('Invalid snapshot scope')
    entries = doc['entries']
    if not isinstance(entries, list):
        raise ValueError('Invalid snapshot entries')
    core.enforce_read_limits(0, len(entries))
    logical = core.EntryPolicy(core.MAX_READ_ENTRIES)
    transport = core.EntryPolicy(core.MAX_READ_ENTRIES)
    transport.add(MANIFEST, False)
    mapping = {}
    total = 0
    for item in entries:
        if not isinstance(item, dict) or not isinstance(item.get('path'), str):
            raise ValueError('Invalid snapshot entry')
        path = item['path']
        directory = item.get('kind') == 'dir'
        if directory:
            if set(item) != {'path', 'kind'}:
                raise ValueError('Invalid snapshot directory record')
        elif (set(item) != {'path', 'kind', 'size', 'sha256'} or item.get('kind') != 'file' or
              type(item['size']) is not int or item['size'] < 0 or not valid_id(item['sha256'])):
            raise ValueError('Invalid snapshot file record')
        else:
            total += item['size']
            core.enforce_read_limits(total, len(entries))
        # Directory records use unadorned paths; add() checks portable components.
        if path.endswith('/'):
            raise ValueError('Snapshot entry must not end in a slash')
        logical.add(path, directory)
        transport.add(PREFIX + path, directory)
        if core.staging_name(path.rsplit('/', 1)[-1]):
            raise ValueError('Snapshot contains a staging path')
        mapping[path] = item
    if list(mapping) != sorted(mapping):
        raise ValueError('Snapshot entries must be sorted')
    for path in mapping:
        parent, sep, _ = path.rpartition('/')
        if sep and (parent not in mapping or mapping[parent]['kind'] != 'dir'):
            raise ValueError(f'Missing explicit snapshot parent: {path!r}')
    for key in ('payload', 'deleted'):
        values = doc[key]
        if (not isinstance(values, list) or len(values) > core.MAX_READ_ENTRIES or
                any(not isinstance(p, str) for p in values) or values != sorted(set(values))):
            raise ValueError(f'Invalid snapshot {key} records')
    if any(p not in mapping or mapping[p]['kind'] != 'file' for p in doc['payload']):
        raise ValueError('Payload does not match snapshot files')
    if any(p in mapping for p in doc['deleted']):
        raise ValueError('Deleted path remains in snapshot')
    return doc, mapping, total


def delta(before, after):
    payload = sorted(p for p, item in after.items() if item['kind'] == 'file' and before.get(p) != item)
    deleted = sorted(set(before) - set(after))
    return payload, deleted


class HashSink:
    def __init__(self, stream=None):
        self.hash = hashlib.sha256()
        self.stream = stream

    def write(self, data):
        self.hash.update(data)
        if self.stream is not None:
            self.stream.write(data)


def inspect_snapshot(core, path, identity, expected_source=None, ledger=None):
    stamp = core.source_identity(path)
    if expected_source is not None and expected_source != stamp:
        raise ValueError(f'Snapshot changed: {path}')
    with path.open('rb') as raw:
        if core.file_identity(os.fstat(raw.fileno())) != stamp:
            raise ValueError('Snapshot changed while opening')
        if ledger is not None:
            end = zipfile._EndRecData(raw)
            if not end:
                raise zipfile.BadZipFile('Missing ZIP end record')
            ledger.charge(central=end[zipfile._ECD_SIZE])
        with core.bounded_zip(raw) as archive:
            if ledger is not None:
                # Charge attempted archive metadata even when later validation fails.
                infos = archive.infolist()
                ledger.charge(sum(i.file_size for i in infos), len(infos))
            total, count, nodes, ratio, encrypted, _ = core.archive_summary(archive, extract=True)
            if ledger is not None:
                ledger.charge(count=max(0, nodes - count), ratio=ratio)
            if encrypted:
                raise ValueError('Encrypted backup chains are not supported')
            infos = archive.infolist()
            if (not infos or infos[0].filename != MANIFEST or infos[0].file_size > MAX_MANIFEST or
                    infos[0].compress_type != zipfile.ZIP_STORED):
                raise ValueError('Missing, oversized or non-STORE snapshot manifest')
            if ledger is not None:
                ledger.charge(manifests=infos[0].file_size)
            buf = io.BytesIO()
            core.read_entry(archive, infos[0], buf)
            raw_manifest = buf.getvalue()
            doc, mapping, logical_bytes = validate_manifest(core, raw_manifest, identity)
            if ledger is not None:
                ledger.charge(count=max(0, len(mapping) - max(count, nodes)))
            expected = [(MANIFEST, len(raw_manifest))] + [
                (PREFIX + p, mapping[p]['size']) for p in doc['payload']]
            if [(i.filename, i.file_size) for i in infos] != expected:
                raise ValueError('Snapshot ZIP payload differs from manifest')
        if core.file_identity(os.fstat(raw.fileno())) != stamp:
            raise ValueError('Snapshot changed while inspecting')
    core.check_source(path, stamp)
    return dict(path=path, id=identity, stamp=stamp, doc=doc, mapping=mapping,
                logical_bytes=logical_bytes, total=total, count=max(count, nodes, len(mapping)),
                ratio=ratio, manifest_bytes=len(raw_manifest))


def confirm_work(core, guard, total, entries, ratio, detail):
    core.enforce_read_limits(total, entries)
    if total >= core.LARGE_BYTES or entries >= core.LARGE_ENTRIES or ratio >= core.LARGE_RATIO:
        guard.confirm(f'Large backup/restore work: {core.human_size(total)}, {entries:,} entries, '
                      f'max expansion ratio {ratio:.1f}:1. {detail}')


def validate_transition(record, previous, baseline):
    doc, mapping = record['doc'], record['mapping']
    before = previous['mapping'] if previous is not None else {}
    if previous is not None and (doc['parent'] != previous['id'] or doc['baseline'] != baseline['id'] or
                                 doc['scope'] != baseline['doc']['scope']):
        raise ValueError('Snapshot chain has incompatible scope or predecessor/baseline identity')
    if previous is None and (doc['parent'] is not None or doc['baseline'] is not None):
        raise ValueError('Expected an independent baseline')
    if (doc['payload'], doc['deleted']) != delta(before, mapping):
        raise ValueError('Snapshot delta does not match predecessor')
    if previous is not None and before == mapping:
        raise ValueError('Unexpected empty incremental snapshot')


def chain(core, path, guard):
    """Read bounded manifests, then validate transitions and all payload bytes."""
    reverse, seen = [], set()
    repository = path.parent
    identity = snapshot_id(path)
    totals = [0, 0, 0]
    while identity is not None:
        if identity in seen or len(reverse) >= MAX_CHAIN:
            raise ValueError('Snapshot chain cycle or hard chain-length limit exceeded')
        seen.add(identity)
        current = repository / filename(identity)
        if core.kind(current) != 'file':
            raise ValueError(f'Invalid predecessor file: {current}')
        record = inspect_snapshot(core, current, identity)
        totals[0] += record['total']
        totals[1] += record['count']
        totals[2] += record['manifest_bytes']
        if totals[2] > MAX_CHAIN_MANIFESTS:
            raise ValueError('Hard aggregate snapshot manifest limit exceeded')
        confirm_work(core, guard, totals[0], totals[1], record['ratio'],
                     f'Validate snapshot chain in {repository}.')
        reverse.append(record)
        identity = record['doc']['parent']
    records = list(reversed(reverse))
    origins = {}
    for i, record in enumerate(records):
        doc, mapping = record['doc'], record['mapping']
        validate_transition(record, records[i - 1] if i else None, records[0])
        origins = {p: r for p, r in origins.items() if p in mapping and mapping[p]['kind'] == 'file'}
        for p in doc['payload']:
            origins[p] = record
    budget = core.ReadBudget()
    for record in records:
        verify_payload(core, record, budget)
    return records, origins, totals


def verify_payload(core, record, budget, destinations=None):
    """Read all requested file data, independently check SHA-256 and ZIP streams."""
    path, stamp = record['path'], record['stamp']
    core.check_source(path, stamp)
    with path.open('rb') as raw:
        if core.file_identity(os.fstat(raw.fileno())) != stamp:
            raise ValueError('Snapshot changed while opening')
        with core.bounded_zip(raw) as archive:
            # Re-read the actual manifest, not just the previous file metadata.
            info = archive.getinfo(MANIFEST)
            if info.file_size != record['manifest_bytes']:
                raise ValueError('Snapshot manifest changed')
            buf = io.BytesIO()
            core.read_entry(archive, info, buf, budget=budget)
            if digest(buf.getvalue()) != record['id']:
                raise ValueError('Snapshot manifest identity changed')
            for p in record['doc']['payload']:
                if destinations is not None and p not in destinations:
                    continue
                item = record['mapping'][p]
                info = archive.getinfo(PREFIX + p)
                if info.file_size != item['size']:
                    raise ValueError('Snapshot payload size changed')
                core.desktop.checkpoint(f'Verifying snapshot file: {p}')
                if destinations is None:
                    sink = HashSink()
                    core.read_entry(archive, info, sink, budget=budget)
                else:
                    with destinations[p].open('xb') as stream:
                        sink = HashSink(stream)
                        core.read_entry(archive, info, sink, budget=budget)
                        stream.flush()
                        os.fsync(stream.fileno())
                if sink.hash.hexdigest() != item['sha256']:
                    raise ValueError(f'Snapshot content hash mismatch: {p!r}')
        if core.file_identity(os.fstat(raw.fileno())) != stamp:
            raise ValueError('Snapshot changed while reading')
    core.check_source(path, stamp)


def scan(core, source, scope, guard, target):
    snapshots = {}
    root_stamp = core.source_identity(source)
    entries, skipped = core.manifest([source], contents=True, share=scope['share'],
        patterns=scope['patterns'], on_progress=lambda total, count: guard.during_scan(total, count, target),
        snapshots=snapshots, allow_empty=True)
    mapping, paths = {}, {}
    for path, name, size in entries:
        p = name.rstrip('/')
        if name.endswith('/'):
            mapping[p] = {'path': p, 'kind': 'dir'}
        else:
            mapping[p] = {'path': p, 'kind': 'file', 'size': size,
                          'sha256': hash_source(core, path, snapshots[path])}
        paths[p] = path
    return mapping, paths, snapshots, root_stamp, skipped


def hash_source(core, path, stamp, output=None):
    core.check_source(path, stamp)
    h, count = hashlib.sha256(), 0
    with path.open('rb') as stream:
        if core.file_identity(os.fstat(stream.fileno())) != stamp:
            raise ValueError(f'Source changed while opening: {path}')
        while True:
            core.desktop.checkpoint(f'Hashing: {path.name}', count, stamp[3])
            chunk = stream.read(1024 * 1024)
            if not chunk:
                break
            count += len(chunk)
            if count > stamp[3]:
                raise ValueError(f'Source grew while reading: {path}')
            h.update(chunk)
            if output is not None:
                output.write(chunk)
        if count != stamp[3] or core.file_identity(os.fstat(stream.fileno())) != stamp:
            raise ValueError(f'Source changed while reading: {path}')
    core.check_source(path, stamp)
    return h.hexdigest()


def recheck_source(core, source, scope, snapshots, root_stamp):
    # Re-scan namespace to detect additions/removals; stat comparisons detect
    # ordinary concurrent changes. Not a filesystem-consistent snapshot.
    core.check_source(source, root_stamp)
    again = {}
    core.manifest([source], contents=True, share=scope['share'], patterns=scope['patterns'],
                  snapshots=again, allow_empty=True)
    if again != snapshots:
        raise ValueError('Source tree changed during backup; stop source writes and retry')
    core.check_source(source, root_stamp)


def backup(core, args, guard):
    source = regular_path(core, args.source, 'dir')
    repository = regular_path(core, args.to, 'dir')
    if inside(repository, source) or inside(source, repository):
        raise ValueError('Source and backup repository must be separate, non-overlapping directories')
    if core.volume_root(source) and not source.drive:
        raise ValueError('Archiving the entire POSIX filesystem root is not supported')
    guard.before_scan([source], repository)
    scope = {'source': os.path.normcase(str(source)), 'share': args.share,
             'patterns': sorted(set(core.exclusion_patterns(args.exclude, args.exclude_from)))}
    records, totals, before = [], [0, 0, 0], {}
    if args.previous is not None:
        previous = regular_path(core, args.previous, 'file')
        if previous.parent != repository:
            raise ValueError('Previous snapshot must be inside the selected backup repository')
        records, _, totals = chain(core, previous, guard)
        if records[-1]['doc']['scope'] != scope:
            raise ValueError('Source scope or exclusion policy changed; start a new baseline without --previous')
        before = records[-1]['mapping']
    mapping, paths, stamps, root_stamp, skipped = scan(core, source, scope, guard, repository)
    payload, deleted = delta(before, mapping)
    if records and before == mapping:
        recheck_source(core, source, scope, stamps, root_stamp)
        for old in records:
            core.check_source(old['path'], old['stamp'])
        print(records[-1]['path'] if args.quiet and not args.dry_run else
              f'No changes; existing snapshot: {records[-1]["path"]}')
        return 0
    if len(records) >= MAX_CHAIN:
        raise ValueError('Hard snapshot chain-length limit reached; start a new full baseline')
    doc = dict(schema=SCHEMA, created_utc=datetime.now(timezone.utc).isoformat(), scope=scope,
               baseline=records[0]['id'] if records else None, parent=records[-1]['id'] if records else None,
               entries=[mapping[p] for p in sorted(mapping)], payload=payload, deleted=deleted)
    raw_manifest = canonical(doc)
    identity = digest(raw_manifest)
    _, _, logical_size = validate_manifest(core, raw_manifest, identity)
    target = repository / filename(identity)
    new_size = len(raw_manifest) + sum(mapping[p]['size'] for p in payload)
    # Charge all logical manifest entries and archive members conservatively.
    new_count = max(len(mapping), 1 + len(payload) + len({a for p in payload for a in parents(p)}))
    if totals[2] + len(raw_manifest) > MAX_CHAIN_MANIFESTS:
        raise ValueError('Hard aggregate manifest limit reached; start a new full baseline')
    confirm_work(core, guard, totals[0] + new_size, totals[1] + new_count, 0,
                 f'Create snapshot in {repository}.')
    if core.exists(target):
        raise ValueError(f'Snapshot already exists: {target}')
    if args.dry_run:
        print(f'Would create {"increment" if records else "baseline"} in: {repository} (ID assigned at execution)')
        for p in payload:
            print(f'  + {p!r}')
        for p in sorted(mapping):
            if mapping[p]['kind'] == 'dir' and before.get(p) != mapping[p]:
                print(f'  + {p!r} (directory)')
        for p in deleted:
            print(f'  - {p!r} (snapshot deletion record only)')
        print(f'Files to store: {len(payload)} | Deleted paths: {len(deleted)} | '
              f'Complete tree: {len(mapping)} entries, {core.human_size(logical_size)} | Excluded: {len(skipped)}')
        return 0
    # Allow for DEFLATE expansion, per-entry headers, and the central directory.
    # This remains a preflight estimate; filesystem write failures are handled
    # by staging cleanup, not a promise about concurrent free space.
    overhead = sum(256 + 2 * len((PREFIX + p).encode('utf-8')) for p in payload)
    if new_size + overhead + max(1024 * 1024, new_size // 100) > shutil.disk_usage(repository).free:
        raise OSError('Not enough free space for the estimated snapshot stage')
    stage = None
    try:
        core.warn_staging(repository)
        with tempfile.NamedTemporaryFile(mode='w+b', prefix='.zipit-stage-', suffix='.partial',
                                         dir=repository, delete=False) as raw:
            stage = Path(raw.name)
            with zipfile.ZipFile(raw, 'w', compression=zipfile.ZIP_DEFLATED,
                                 compresslevel=args.level, allowZip64=True) as archive:
                archive.writestr(MANIFEST, raw_manifest, compress_type=zipfile.ZIP_STORED)
                for p in payload:
                    info = zipfile.ZipInfo(PREFIX + p)
                    info.file_size = mapping[p]['size']
                    info.compress_type = zipfile.ZIP_DEFLATED
                    info._compresslevel = args.level
                    with archive.open(info, 'w', force_zip64=info.file_size >= (1 << 31) - 1) as out:
                        actual = hash_source(core, paths[p], stamps[paths[p]], out)
                    if actual != mapping[p]['sha256']:
                        raise ValueError(f'Source content changed during backup: {p!r}')
            raw.flush()
            os.fsync(raw.fileno())
        record = inspect_snapshot(core, stage, identity)
        if totals[0] + record['total'] > core.MAX_READ_BYTES or totals[1] + record['count'] > core.MAX_READ_ENTRIES:
            raise ValueError('Snapshot would exceed aggregate chain resource limits')
        confirm_work(core, guard, totals[0] + record['total'], totals[1] + record['count'],
                     record['ratio'], f'Publish snapshot in {repository}.')
        verify_payload(core, record, core.ReadBudget())
        recheck_source(core, source, scope, stamps, root_stamp)
        for old in records:
            core.check_source(old['path'], old['stamp'])
        core.desktop.checkpoint('Publishing verified backup')
        core.publish_noreplace(stage, target)
        stage = None
    finally:
        core.cleanup_stage(stage)
    print(target if args.quiet else f'Created verified {"increment" if records else "baseline"}: {target}\n'
          f'Files stored: {len(payload)} | Deleted paths: {len(deleted)} | Tree: {len(mapping)} entries')
    return 0


def parents(path):
    # Transport includes a common data directory and implicit parent nodes.
    parts = (PREFIX + path).split('/')
    for i in range(1, len(parts)):
        yield '/'.join(parts[:i])


def restore(core, args, guard):
    selected = regular_path(core, args.snapshot, 'file')
    target = Path(args.output).expanduser().absolute()
    target = target.parent.resolve(strict=True) / target.name
    if inside(target, selected.parent) or inside(selected.parent, target):
        raise ValueError('Restore destination must be outside the snapshot repository')
    if core.exists(target):
        raise ValueError(f'Restore destination already exists: {target}')
    records, origins, totals = chain(core, selected, guard)
    mapping = records[-1]['mapping']
    size = records[-1]['logical_bytes']
    confirm_work(core, guard, size, len(mapping), 0, f'Restore to {target}.')
    if args.dry_run:
        print(f'Would restore verified snapshot chain ({len(records)} archives) to: {target}')
        print(f'Entries: {len(mapping)} | Uncompressed: {core.human_size(size)}')
        return 0
    if size > shutil.disk_usage(target.parent).free:
        raise OSError('Not enough free space for restored snapshot')
    stage = None
    try:
        core.warn_staging(target.parent)
        stage = Path(tempfile.mkdtemp(prefix='.zipit-stage-', suffix='.partial', dir=target.parent))
        by_snapshot = {}
        for p, item in mapping.items():
            core.desktop.checkpoint()
            path = stage.joinpath(*p.split('/'))
            if item['kind'] == 'dir':
                path.mkdir(parents=True, exist_ok=True)
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                by_snapshot.setdefault(origins[p]['id'], {})[p] = path
        budget = core.ReadBudget()
        for record in records:
            if record['id'] in by_snapshot:
                verify_payload(core, record, budget, by_snapshot[record['id']])
        for record in records:
            core.check_source(record['path'], record['stamp'])
        core.desktop.checkpoint('Publishing restored snapshot')
        core.publish_noreplace(stage, target, directory=True)
        stage = None
    finally:
        core.cleanup_stage(stage, directory=True)
    print(target if args.quiet else f'Restored verified snapshot: {target}\n'
          f'Chain: {len(records)} archives | Entries: {len(mapping)} | Data: {core.human_size(size)}')
    return 0


LIFECYCLE = ('list', 'check', 'diff', 'consolidate')


class LifecycleStop(ValueError):
    """Invocation-wide refusal, never a per-snapshot listing error."""


def local_drive(path):
    if path.drive and (len(path.drive) != 2 or not path.drive[0].isascii() or
                       not path.drive[0].isalpha() or path.drive[1] != ':' or not path.is_absolute()):
        raise ValueError('Select a local absolute drive path, not UNC, device or drive-relative syntax')


def lifecycle_path(value, category):
    path = Path(value)
    local_drive(path)
    path = path.expanduser().absolute()
    local_drive(path)
    if os.name == 'nt':
        import ctypes
        drive_type = ctypes.windll.kernel32.GetDriveTypeW
        drive_type.argtypes = [ctypes.c_wchar_p]
        drive_type.restype = ctypes.c_uint
        if drive_type(str(path.anchor)) == 4:  # DRIVE_REMOTE
            raise ValueError('Network drives are outside the local lifecycle scope')
    if '..' in path.parts:
        raise ValueError('Select a path without parent-directory components')
    current = Path(path.anchor)
    for part in (*path.parts[1:], None):
        info = current.lstat()
        if (stat.S_ISLNK(info.st_mode) or getattr(info, 'st_reparse_tag', 0) or
                getattr(info, 'st_file_attributes', 0) & 0x400):
            raise ValueError('Symbolic link or reparse point: ' + ascii(str(current)))
        expected = category if part is None else 'dir'
        if not (stat.S_ISDIR(info.st_mode) if expected == 'dir' else stat.S_ISREG(info.st_mode)):
            raise ValueError('Expected regular ' + expected + ': ' + ascii(str(current)))
        if part is not None:
            current /= part
    resolved = path.resolve(strict=True)
    if resolved != path or (category == 'file' and resolved.name != path.name):
        raise ValueError('Selected path differs from its resolved path')
    return resolved


def frame_output(path):
    value = str(path)
    if any(ord(c) < 32 or ord(c) == 127 or c in '\x85\u2028\u2029' for c in value):
        raise ValueError('Output path cannot be safely framed')
    value.encode(getattr(sys.stdout, 'encoding', None) or 'utf-8')


class LifecycleLedger:
    """Bound distinct archive attempts, cached metadata and aggregate work."""
    def __init__(self, core, guard):
        self.core, self.guard = core, guard
        self.total = self.count = self.manifests = self.central = self.scanned = 0
        self.records, self.errors, self.valid, self.transition_errors = {}, {}, {}, {}
        self.attempted, self.verified = set(), set()
        self.budget = core.ReadBudget()
        self.allowed = None

    def limits(self, total=0, count=0, manifests=0, central=0, ratio=0):
        if self.manifests + manifests > MAX_CHAIN_MANIFESTS:
            raise LifecycleStop('Hard aggregate lifecycle manifest limit exceeded')
        if self.central + central > self.core.MAX_CENTRAL_BYTES or central < 0:
            raise LifecycleStop('Hard aggregate lifecycle central directory limit exceeded')
        try:
            confirm_work(self.core, self.guard, self.total + total, self.count + count,
                         ratio, 'Validate explicitly selected snapshot data.')
        except ValueError as exc:
            raise LifecycleStop(str(exc)) from None

    def charge(self, total=0, count=0, manifests=0, central=0, ratio=0):
        self.limits(total, count, manifests, central, ratio)
        self.total += total
        self.count += count
        self.manifests += manifests
        self.central += central

    def scan(self, repository):
        self.guard.before_scan([repository], repository)
        with os.scandir(repository) as entries:
            for entry in entries:
                self.core.desktop.checkpoint()
                self.scanned += 1
                self.core.enforce_read_limits(0, self.scanned)
                self.guard.during_scan(0, self.scanned, repository)
                yield entry.name

    def load(self, path):
        if path in self.records:
            return self.records[path]
        if path in self.errors:
            missing, message = self.errors[path]
            raise (FileNotFoundError if missing else ValueError)(message)
        self.attempted.add(path)
        if len(self.attempted) > self.core.MAX_BATCH_ARCHIVES:
            raise LifecycleStop('Hard lifecycle archive count exceeded')
        try:
            identity = snapshot_id(path)
            if self.allowed is not None and path not in self.allowed:
                raise FileNotFoundError('Missing predecessor: ' + ascii(path.name))
            selected = lifecycle_path(path, 'file')
            if selected.name != filename(identity):
                raise ValueError('Snapshot filename differs from identity')
            record = inspect_snapshot(self.core, selected, identity, ledger=self)
        except (LifecycleStop, self.core.ResourceLimitError, self.core.OperationCancelled):
            raise
        except (OSError, ValueError, zipfile.BadZipFile, RuntimeError, OverflowError) as exc:
            self.errors[path] = (isinstance(exc, FileNotFoundError), str(exc))
            raise
        self.records[path] = record
        return record

    def resolve(self, path):
        reverse, seen = [], set()
        current = path
        while current is not None:
            if current in seen or len(reverse) >= MAX_CHAIN:
                raise LifecycleStop('Snapshot cycle or hard chain-length limit exceeded')
            seen.add(current)
            record = self.load(current)
            reverse.append(record)
            parent = record['doc']['parent']
            current = path.parent / filename(parent) if parent is not None else None
        records = list(reversed(reverse))
        for i, record in enumerate(records):
            key = record['path']
            if key in self.transition_errors:
                raise ValueError(self.transition_errors[key])
            if key not in self.valid:
                try:
                    validate_transition(record, records[i - 1] if i else None, records[0])
                except ValueError as exc:
                    self.transition_errors[key] = str(exc)
                    raise
                self.valid[key] = i + 1
        return records

    def verify(self, records):
        for record in records:
            path = record['path']
            if path not in self.verified:
                lifecycle_path(path, 'file')
                verify_payload(self.core, record, self.budget)
                self.verified.add(path)

    def recheck(self):
        for record in self.records.values():
            lifecycle_path(record['path'], 'file')
            self.core.check_source(record['path'], record['stamp'])


def list_snapshots(core, ledger, repository, stream):
    repository = lifecycle_path(repository, 'dir')
    stamp = core.file_identity(repository.lstat())
    paths = []
    for name in ledger.scan(repository):
        if name.casefold().startswith('snapshot-') and name.casefold().endswith('.zip'):
            paths.append(repository / name)
            if len(paths) > core.MAX_BATCH_ARCHIVES:
                raise LifecycleStop('Hard lifecycle archive count exceeded')
    ledger.allowed = set(paths)
    rows, invalid = [], 0
    for path in sorted(paths, key=lambda p: p.name):
        try:
            records = ledger.resolve(path)
            rec = records[-1]
            doc = rec['doc']
            rows.append('METADATA_VALID {} | UTC={} | parent={} | baseline={} | depth={} | entries={} | bytes={}'.format(
                rec['id'], ascii(doc['created_utc']), doc['parent'], doc['baseline'] or rec['id'],
                len(records), len(rec['mapping']), rec['logical_bytes']))
        except (LifecycleStop, core.ResourceLimitError, core.OperationCancelled):
            raise
        except (OSError, ValueError, zipfile.BadZipFile, RuntimeError, OverflowError) as exc:
            invalid += 1
            status = 'INCOMPLETE' if isinstance(exc, FileNotFoundError) else 'INVALID'
            rows.append(status + ' ' + ascii(path.name) + ': ' + ascii(str(exc)))
    ledger.recheck()
    lifecycle_path(repository, 'dir')
    if core.file_identity(repository.lstat()) != stamp:
        raise ValueError('Repository changed during listing')
    print('Metadata only; file payload hashes NOT VERIFIED.', file=stream)
    for row in rows:
        print(row, file=stream)
    print('Snapshots: {} | Metadata-valid: {} | Invalid/incomplete: {}'.format(
        len(paths), len(paths) - invalid, invalid), file=stream)
    return int(bool(invalid))


def report_diff(before, after, stream):
    counts = dict(ADDED=0, MODIFIED=0, REMOVED=0, UNCHANGED=0)
    for path in sorted(set(before) | set(after)):
        if path not in before:
            state = 'ADDED'
        elif path not in after:
            state = 'REMOVED'
        elif before[path] != after[path]:
            state = 'MODIFIED'
        else:
            state = 'UNCHANGED'
        counts[state] += 1
        if state != 'UNCHANGED':
            print(state + ' ' + ascii(path), file=stream)
    print(' | '.join('{}: {}'.format(k, v) for k, v in counts.items()), file=stream)


def full_origins(records):
    origins = {}
    for record in records:
        mapping = record['mapping']
        origins = {p: r for p, r in origins.items() if p in mapping and mapping[p]['kind'] == 'file'}
        for p in record['doc']['payload']:
            origins[p] = record
    return origins


def consolidate(core, ledger, records, args, saved):
    repository = lifecycle_path(args.to, 'dir')
    ledger.guard.before_scan([repository], repository)
    parent_stamp = core.source_identity(repository)
    selected = records[-1]
    mapping = selected['mapping']
    origins = full_origins(records)
    payload = sorted(origins)
    doc = dict(schema=SCHEMA, created_utc=datetime.now(timezone.utc).isoformat(),
               scope=selected['doc']['scope'], parent=None, baseline=None,
               entries=[mapping[p] for p in sorted(mapping)], payload=payload, deleted=[])
    manifest = canonical(doc)
    identity = digest(manifest)
    validate_manifest(core, manifest, identity)
    target = repository / filename(identity)
    frame_output(target)
    new_size = len(manifest) + selected['logical_bytes']
    new_count = max(len(mapping), 1 + len(payload) + len({a for p in payload for a in parents(p)}))
    central = 46 + len(MANIFEST) + 28 + sum(46 + len((PREFIX + p).encode('utf-8')) + 28 for p in payload)
    ledger.limits(new_size, new_count, len(manifest), central)
    ledger.recheck()
    if args.dry_run:
        print('Would consolidate {} into {} (ID assigned at execution)'.format(selected['id'], ascii(str(repository))))
        print('Full independent baseline: {} entries, {} files, {} bytes'.format(len(mapping), len(payload), selected['logical_bytes']))
        return 0
    if core.exists(target):
        raise ValueError('Snapshot already exists; no overwrite')
    overhead = sum(256 + 2 * len((PREFIX + p).encode('utf-8')) for p in payload)
    if new_size + overhead + max(1024 * 1024, new_size // 100) > shutil.disk_usage(repository).free:
        raise OSError('Not enough free space for estimated consolidation stage')
    warned = 0
    for name in ledger.scan(repository):
        if core.staging_name(name) and warned < 3:
            print('Existing stage (do not remove blindly): ' + ascii(name), file=sys.stderr)
            warned += 1
    stage = None
    owned = None
    try:
        lifecycle_path(repository, 'dir')
        core.check_source(repository, parent_stamp)
        with tempfile.NamedTemporaryFile(mode='w+b', prefix='.zipit-stage-', suffix='.partial',
                                         dir=repository, delete=False) as raw:
            stage = Path(raw.name)
            info = os.fstat(raw.fileno())
            owned = (info.st_dev, info.st_ino)
            if not info.st_ino:
                raise ValueError('Stage file identity unavailable')
            with contextlib.ExitStack() as stack:
                opened = {}
                streams = {}
                central_read = 0
                budget = core.ReadBudget()
                needed = {r['path'] for r in origins.values()}
                for record in records:
                    if record['path'] not in needed:
                        continue
                    path = record['path']
                    lifecycle_path(path, 'file')
                    core.check_source(path, record['stamp'])
                    source = stack.enter_context(path.open('rb'))
                    if core.file_identity(os.fstat(source.fileno())) != record['stamp']:
                        raise ValueError('Snapshot changed before consolidation read')
                    end = zipfile._EndRecData(source)
                    if not end or end[zipfile._ECD_SIZE] < 0:
                        raise ValueError('Invalid source central directory')
                    central_read += end[zipfile._ECD_SIZE]
                    if central_read > core.MAX_CENTRAL_BYTES:
                        raise LifecycleStop('Hard aggregate open central directory limit exceeded')
                    archive = stack.enter_context(core.bounded_zip(source))
                    buf = io.BytesIO()
                    mi = archive.getinfo(MANIFEST)
                    if mi.file_size != record['manifest_bytes']:
                        raise ValueError('Source manifest size changed')
                    core.read_entry(archive, mi, buf, budget=budget)
                    if digest(buf.getvalue()) != record['id']:
                        raise ValueError('Source manifest changed')
                    opened[path], streams[path] = archive, source
                with zipfile.ZipFile(raw, 'w', compression=zipfile.ZIP_DEFLATED,
                                     compresslevel=args.level, allowZip64=True) as out:
                    out.writestr(MANIFEST, manifest, compress_type=zipfile.ZIP_STORED)
                    for p in payload:
                        origin = origins[p]
                        archive = opened[origin['path']]
                        item = mapping[p]
                        member = archive.getinfo(PREFIX + p)
                        if member.file_size != item['size']:
                            raise ValueError('Source payload size changed')
                        entry = zipfile.ZipInfo(PREFIX + p)
                        entry.file_size = item['size']
                        entry.compress_type = zipfile.ZIP_DEFLATED
                        entry._compresslevel = args.level
                        with out.open(entry, 'w', force_zip64=entry.file_size >= (1 << 31) - 1) as dest:
                            sink = HashSink(dest)
                            core.read_entry(archive, member, sink, budget=budget)
                        if sink.hash.hexdigest() != item['sha256']:
                            raise ValueError('Source payload changed: ' + ascii(p))
                for record in records:
                    if record['path'] in streams and core.file_identity(os.fstat(streams[record['path']].fileno())) != record['stamp']:
                        raise ValueError('Snapshot changed during consolidation read')
            raw.flush()
            os.fsync(raw.fileno())
        lifecycle_path(stage, 'file')
        if core.source_identity(stage)[:2] != owned:
            raise ValueError('Stage identity changed before verification')
        staged = inspect_snapshot(core, stage, identity, ledger=ledger)
        if staged['stamp'][:2] != owned:
            raise ValueError('Stage identity changed before verification')
        if staged['doc'] != doc or staged['mapping'] != mapping:
            raise ValueError('Consolidated snapshot differs from selected logical state')
        validate_transition(staged, None, staged)
        verify_payload(core, staged, core.ReadBudget())
        core.desktop.checkpoint('Publishing verified independent baseline')
        ledger.recheck()
        lifecycle_path(repository, 'dir')
        core.check_source(repository, parent_stamp)
        lifecycle_path(stage, 'file')
        core.check_source(stage, staged['stamp'])
        if core.load_settings() != saved:
            raise ValueError('Settings changed during consolidation')
        core.publish_noreplace(stage, target)
        stage = None
    finally:
        if stage is not None:
            try:
                lifecycle_path(repository, 'dir')
                core.check_source(repository, parent_stamp)
                info = stage.lstat()
                if (not stat.S_ISREG(info.st_mode) or not info.st_ino or
                        (info.st_dev, info.st_ino) != owned or getattr(info, 'st_reparse_tag', 0) or
                        getattr(info, 'st_file_attributes', 0) & 0x400):
                    raise ValueError('Stage identity changed; preserve for inspection')
                core.cleanup_stage(stage)
            except FileNotFoundError:
                pass
            except (OSError, ValueError) as exc:
                print('Consolidation cleanup blocked: ' + ascii(str(exc)), file=sys.stderr)
    print(target if args.quiet else 'Created verified independent baseline: ' + ascii(str(target)))
    return 0


def lifecycle_command(core, operation, argv, confirmation_prompt):
    parser = argparse.ArgumentParser(prog='zipit backup ' + operation)
    parser.add_argument('repository' if operation == 'list' else 'snapshot')
    if operation == 'diff':
        parser.add_argument('after')
    if operation == 'consolidate':
        parser.add_argument('--to', required=True, metavar='DIRECTORY')
        parser.add_argument('--level', type=int, choices=range(10))
        parser.add_argument('--dry-run', action='store_true')
        parser.add_argument('--no-encrypt', action='store_true')
    parser.add_argument('--confirm-large', action='store_true')
    quiet = parser.add_mutually_exclusive_group()
    quiet.add_argument('-q', '--quiet', action='store_true', default=None)
    quiet.add_argument('--no-quiet', dest='quiet', action='store_false', default=None)
    args = parser.parse_args(argv)
    try:
        saved = core.load_settings()
        if args.quiet is None:
            args.quiet = saved.get('quiet', core.DEFAULTS['quiet'])
        stream = sys.stderr if args.quiet else sys.stdout
        if operation == 'consolidate':
            if saved.get('encrypt', False) and not args.no_encrypt:
                raise ValueError('Backup chains are plaintext; explicit --no-encrypt required by saved encryption preference')
            if args.level is None:
                args.level = saved.get('level', core.DEFAULTS['level'])
            print('Backup snapshots are plaintext; manifests expose paths and content hashes.', file=sys.stderr)
        ledger = LifecycleLedger(core, core.ArchiveScopeGuard(args.confirm_large, confirmation_prompt))
        if operation == 'list':
            return list_snapshots(core, ledger, args.repository, stream)
        selected = lifecycle_path(args.snapshot, 'file')
        other = lifecycle_path(args.after, 'file') if operation == 'diff' else None
        if operation == 'consolidate':
            lifecycle_path(args.to, 'dir')
        records = ledger.resolve(selected)
        after = ledger.resolve(other) if other is not None else None
        ledger.verify(records)
        if after is not None:
            ledger.verify(after)
            if records[-1]['doc']['scope'] != after[-1]['doc']['scope']:
                raise ValueError('Snapshot source/filter scopes differ')
        ledger.recheck()
        if operation == 'consolidate':
            return consolidate(core, ledger, records, args, saved)
        if operation == 'diff':
            print('Verified snapshot states: {} -> {}'.format(records[-1]['id'], after[-1]['id']), file=stream)
            report_diff(records[-1]['mapping'], after[-1]['mapping'], stream)
        else:
            print('Verified snapshot: {} | Chain: {} archives | Entries: {} | Bytes: {}'.format(
                records[-1]['id'], len(records), len(records[-1]['mapping']), records[-1]['logical_bytes']), file=stream)
        return 0
    except (Exception, KeyboardInterrupt) as exc:
        print('zipit: ' + ascii(str(exc) or 'Interrupted'), file=sys.stderr)
        return 1


def command(core, mode, argv, confirmation_prompt=None):
    if mode == 'backup' and argv and argv[0] in LIFECYCLE:
        return lifecycle_command(core, argv[0], argv[1:], confirmation_prompt)
    parser = argparse.ArgumentParser(prog='zipit ' + mode,
        description='Create a verified plaintext backup snapshot. Lifecycle: backup list/check/diff/consolidate --help. Use ./NAME for literal reserved source names.' if mode == 'backup' else
                    'Validate a snapshot chain and restore its contents into a new directory.')
    if mode == 'backup':
        parser.add_argument('source', help='One directory, explicit path')
        parser.add_argument('--to', required=True, metavar='DIRECTORY', help='Existing separate backup repository')
        parser.add_argument('--previous', metavar='SNAPSHOT', help='Explicit predecessor in the repository; omit for a new baseline')
        share = parser.add_mutually_exclusive_group()
        share.add_argument('--share', action='store_true', default=None)
        share.add_argument('--no-share', dest='share', action='store_false', default=None)
        parser.add_argument('--exclude', action='append', default=[], metavar='GLOB')
        parser.add_argument('--exclude-from', action='append', default=[], metavar='FILE')
        parser.add_argument('--level', type=int, choices=range(10))
        parser.add_argument('--no-encrypt', action='store_true', help='Explicitly authorize plaintext if encryption is a saved preference')
    else:
        parser.add_argument('snapshot', help='Unrenamed snapshot ZIP; predecessors must be beside it')
        parser.add_argument('-o', '--output', required=True, help='New directory outside the repository')
    parser.add_argument('--dry-run', action='store_true', help='Validate and preview; no writes')
    parser.add_argument('--confirm-large', action='store_true', help='Explicit consent for this invocation; hard budgets remain')
    quiet = parser.add_mutually_exclusive_group()
    quiet.add_argument('-q', '--quiet', action='store_true', default=None)
    quiet.add_argument('--no-quiet', dest='quiet', action='store_false', default=None)
    args = parser.parse_args(argv)
    try:
        saved = core.load_settings()
        if args.quiet is None:
            args.quiet = saved.get('quiet', core.DEFAULTS['quiet'])
        if mode == 'backup':
            if saved.get('encrypt', False) and not args.no_encrypt:
                raise ValueError('Backup chains are plaintext. Saved encryption preference prevents backup; '
                                 'use --no-encrypt only if plaintext is explicitly intended.')
            if args.share is None:
                args.share = saved.get('share', core.DEFAULTS['share'])
            if args.level is None:
                args.level = saved.get('level', core.DEFAULTS['level'])
            print('Backup snapshots are plaintext; manifests expose paths and content hashes.', file=sys.stderr)
        guard = core.ArchiveScopeGuard(args.confirm_large, confirmation_prompt)
        return backup(core, args, guard) if mode == 'backup' else restore(core, args, guard)
    except (Exception, KeyboardInterrupt) as exc:
        print(f'zipit: {exc or "Interrupted"}', file=sys.stderr)
        return 1
