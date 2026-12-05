"""Explicit, local, content-addressed plaintext incremental ZIP snapshots.

Use the caller's zipit core (including when run as a standalone script). No
implicit repository discovery, destructive restore, pruning, or secret input.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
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


def inspect_snapshot(core, path, identity, expected_source=None):
    stamp = core.source_identity(path)
    if expected_source is not None and expected_source != stamp:
        raise ValueError(f'Snapshot changed: {path}')
    with path.open('rb') as raw:
        if core.file_identity(os.fstat(raw.fileno())) != stamp:
            raise ValueError('Snapshot changed while opening')
        with core.bounded_zip(raw) as archive:
            total, count, nodes, ratio, encrypted, _ = core.archive_summary(archive, extract=True)
            if encrypted:
                raise ValueError('Encrypted backup chains are not supported')
            infos = archive.infolist()
            if (not infos or infos[0].filename != MANIFEST or infos[0].file_size > MAX_MANIFEST or
                    infos[0].compress_type != zipfile.ZIP_STORED):
                raise ValueError('Missing, oversized or non-STORE snapshot manifest')
            buf = io.BytesIO()
            core.read_entry(archive, infos[0], buf)
            raw_manifest = buf.getvalue()
            doc, mapping, logical_bytes = validate_manifest(core, raw_manifest, identity)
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
    before, origins = {}, {}
    for i, record in enumerate(records):
        doc, mapping = record['doc'], record['mapping']
        if i and (doc['parent'] != records[i-1]['id'] or doc['baseline'] != records[0]['id'] or
                  doc['scope'] != records[0]['doc']['scope']):
            raise ValueError('Snapshot chain has incompatible scope or predecessor/baseline identity')
        if (doc['payload'], doc['deleted']) != delta(before, mapping):
            raise ValueError('Snapshot delta does not match predecessor')
        if i and before == mapping:
            raise ValueError('Unexpected empty incremental snapshot')
        origins = {p: r for p, r in origins.items() if p in mapping and mapping[p]['kind'] == 'file'}
        for p in doc['payload']:
            origins[p] = record
        before = mapping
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


def command(core, mode, argv, confirmation_prompt=None):
    parser = argparse.ArgumentParser(prog='zipit ' + mode,
        description='Create a verified plaintext backup snapshot.' if mode == 'backup' else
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
