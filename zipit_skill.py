"""Bounded, static Agent Skill validation. No Skill content is executed.

Optional YAML backend is loaded only for validation. The pure metadata and
reference layer accepts a selected inventory and bounded document bytes; it
never opens a referenced path or interprets a command from a Skill.
"""
import argparse
from dataclasses import dataclass, field
import fnmatch
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile
import unicodedata
import zipfile
from urllib.parse import unquote, urlsplit

YAML_VERSION = '6.0.3'
MAX_DOCUMENT = 1024 * 1024
MAX_FRONTMATTER = 64 * 1024
MAX_DOCUMENT_TOTAL = 16 * 1024 * 1024
MAX_YAML_NODES = 4096
MAX_YAML_DEPTH = 32
MAX_REFERENCE = 4096
SLUG = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*\Z')
FIELDS = frozenset(('name', 'description', 'license', 'compatibility',
                    'metadata', 'allowed-tools'))
PROFILES = ('standard', 'studio')
DEV_DIRS = frozenset(('.git', '.svn', '.hg', '.venv', 'venv', 'node_modules',
                      '__pycache__', '.pytest_cache', '.mypy_cache', '.ruff_cache',
                      'build', 'dist'))
STUDIO_DIRS = frozenset(('tests', 'evaluations', 'work_orders', 'receipts', 'notebooks'))
STUDIO_FILES = frozenset(('project.json', 'spec.md', 'plan.md', 'agents.md', 'context.md'))
CREDENTIALS = ('.env', '.env.*', '.npmrc', '.pypirc', '.netrc', 'id_rsa',
               'id_ed25519', '*.pem', '*.key', '*.p12', '*.pfx',
               'credentials.json', 'secrets.json')
REFERENCE_ROOTS = ('references/', 'scripts/', 'assets/', 'agents/')


class SkillError(ValueError):
    """Invalid or unsupported Skill structure; no successful result implied."""


def yaml_backend():
    try:
        import yaml
        if (importlib.metadata.version('PyYAML') != YAML_VERSION or
                yaml.__version__ != YAML_VERSION):
            raise ImportError('unsupported PyYAML version')
        return yaml
    except (ImportError, OSError, importlib.metadata.PackageNotFoundError):
        raise SkillError('Skill validation requires PyYAML=={}; install the optional '
                         'ziptit[skill] extra explicitly.'.format(YAML_VERSION)) from None


def parse_yaml(raw, backend):
    """Bound parsing before construction, reject aliases, tags and duplicate keys.

    Parsing events never constructs Python objects. Counting every scalar and
    collection start before SafeLoader construction also bounds deep input and
    large maps. A deliberately strict subset avoids merge/alias ambiguity.
    """
    if len(raw.encode('utf-8')) > MAX_FRONTMATTER:
        raise SkillError('YAML metadata byte limit exceeded')
    yaml = backend
    depth = nodes = documents = 0
    try:
        for event in yaml.parse(raw, Loader=yaml.SafeLoader):
            if isinstance(event, yaml.events.DocumentStartEvent):
                documents += 1
                if documents > 1:
                    raise SkillError('Exactly one YAML document is required')
            if isinstance(event, yaml.events.AliasEvent) or getattr(event, 'anchor', None) is not None:
                raise SkillError('YAML anchors and aliases are not supported')
            if getattr(event, 'tag', None) is not None:
                raise SkillError('Explicit YAML tags are not supported')
            if isinstance(event, (yaml.events.MappingStartEvent, yaml.events.SequenceStartEvent)):
                depth += 1
                nodes += 1
            elif isinstance(event, (yaml.events.MappingEndEvent, yaml.events.SequenceEndEvent)):
                depth -= 1
            elif isinstance(event, yaml.events.ScalarEvent):
                nodes += 1
            if depth > MAX_YAML_DEPTH or nodes > MAX_YAML_NODES:
                raise SkillError('YAML nesting or node limit exceeded')

        class StrictLoader(yaml.SafeLoader):
            def construct_mapping(self, node, deep=False):
                result = {}
                for key_node, value_node in node.value:
                    key = self.construct_object(key_node, deep=deep)
                    if type(key) is not str or key == '<<':
                        raise SkillError('YAML mapping keys must be unique strings; merge keys are forbidden')
                    if key in result:
                        raise SkillError('Duplicate YAML mapping key')
                    result[key] = self.construct_object(value_node, deep=deep)
                return result

        result = yaml.load(raw, Loader=StrictLoader)
    except (yaml.YAMLError, RecursionError, OverflowError, ValueError) as exc:
        if isinstance(exc, SkillError):
            raise
        # Do not echo the YAML parser's source snippet (could contain secrets).
        raise SkillError('Invalid or unsupported YAML metadata') from None
    if type(result) is not dict or documents != 1:
        raise SkillError('YAML metadata must contain one mapping')
    return result


def decode_document(raw):
    if len(raw) > MAX_DOCUMENT:
        raise SkillError('Text document byte limit exceeded')
    try:
        value = raw.decode('utf-8-sig')
    except UnicodeError:
        raise SkillError('Skill documents must be valid UTF-8') from None
    if '\x00' in value:
        raise SkillError('NUL in Skill document')
    return value.replace('\r\n', '\n').replace('\r', '\n')


def valid_slug(name):
    if type(name) is not str or not 1 <= len(name) <= 64 or not SLUG.fullmatch(name):
        raise SkillError('Skill name must be a 1-64 character lowercase ASCII slug')
    return name


def string_field(data, key, maximum=None):
    value = data.get(key)
    if (type(value) is not str or not value.strip() or
            (maximum is not None and len(value) > maximum)):
        raise SkillError('Invalid string metadata field: ' + key)
    return value


def parse_skill(raw, root, backend):
    text = decode_document(raw)
    if not text.startswith('---\n'):
        raise SkillError('SKILL.md must begin with YAML frontmatter')
    lines = text.split('\n')
    end = next((i for i in range(1, len(lines)) if lines[i] == '---'), None)
    if end is None:
        raise SkillError('Missing closing YAML frontmatter delimiter')
    data = parse_yaml('\n'.join(lines[1:end]), backend)
    body = '\n'.join(lines[end + 1:])
    if not body.strip():
        raise SkillError('SKILL.md instructions are empty')
    if set(data) - FIELDS:
        raise SkillError('Unsupported top-level Skill metadata field')
    if valid_slug(data.get('name')) != root:
        raise SkillError('Skill metadata name must match the enclosing directory exactly')
    string_field(data, 'description', 1024)
    for key, maximum in (('license', None), ('compatibility', 500), ('allowed-tools', None)):
        if key in data:
            string_field(data, key, maximum)
    if 'metadata' in data:
        if type(data['metadata']) is not dict or any(type(v) is not str for v in data['metadata'].values()):
            raise SkillError('metadata must be a string-to-string mapping')
    warnings = ['SKILL.md exceeds the recommended 500 lines'] if len(lines) > 500 else []
    return data, body, warnings


def portable_fold(value):
    return unicodedata.normalize('NFC', unicodedata.normalize('NFC', value).casefold())


def inventory_rule(name, directory, profile):
    """Return (action, reason) for one relative entry; prune only Studio rules.

    No path is silently removed from standard. Secret-like filenames block
    even in Studio unless an entire explicit development subtree was pruned.
    The rules are filename policies, not a scan for confidential contents.
    """
    if profile not in PROFILES:
        raise SkillError('Unsupported Skill profile')
    parts = portable_fold(name.rstrip('/')).split('/')
    last = parts[-1]
    if last == 'skill.md' and (name != 'SKILL.md' or directory):
        return 'reject', 'nested-or-miscased-entrypoint'
    if any(fnmatch.fnmatchcase(last, pattern) for pattern in CREDENTIALS):
        return 'reject', 'suspicious-credential-name'
    # Development directories are recognized even when implicit in a ZIP.
    if any(p in DEV_DIRS for p in parts):
        return ('omit' if profile == 'studio' else 'reject'), 'development-directory'
    if profile == 'studio' and (parts[0] in STUDIO_DIRS or
                                 (len(parts) == 1 and last in STUDIO_FILES)):
        return 'omit', 'studio-development-material'
    if last.endswith(('.pyc', '.pyo')) or last in ('.ds_store', 'thumbs.db'):
        return ('omit' if profile == 'studio' else 'reject'), 'generated-cache'
    if last in ('context.md', 'credentials.yaml', 'credentials.yml', 'secrets.yaml', 'secrets.yml'):
        return 'reject', 'private-context-or-credential-name'
    return 'include', ''


def resolve_reference(document, target):
    """Resolve one explicit local reference into a portable relative name.

    HTTP(S) and heading-only references require no local read. Decode once;
    reject encoded traversal out of the root, ambiguous URI or drive paths.
    Exact member spelling is checked by the caller, not by a filesystem probe.
    """
    if len(target) > MAX_REFERENCE:
        raise SkillError('Reference length limit exceeded')
    if not target or target.startswith('#'):
        return None
    if any(ord(c) < 32 or ord(c) == 127 for c in target) or '\\' in target:
        raise SkillError('Unsafe local reference in ' + repr(document))
    # Preserve local path spelling. urlsplit on modern Python strips leading
    # whitespace, which would silently bind an angle-bracket link to a
    # different member. Use it only for explicit URI schemes.
    if re.match(r'^[a-zA-Z][a-zA-Z0-9+.-]*:', target):
        try:
            uri = urlsplit(target)
        except ValueError:
            raise SkillError('Invalid reference URI') from None
        if uri.scheme.lower() in ('http', 'https') and uri.netloc:
            return None
        raise SkillError('Unsupported or absolute reference in ' + repr(document))
    raw_path = target.partition('#')[0]
    if raw_path.startswith('/') or '?' in raw_path:
        raise SkillError('Unsupported or absolute reference in ' + repr(document))
    if re.search(r'%(?![0-9a-fA-F]{2})', raw_path):
        raise SkillError('Malformed percent-encoding in local reference')
    try:
        path = unquote(raw_path, encoding='utf-8', errors='strict')
    except UnicodeError:
        raise SkillError('Invalid UTF-8 in local reference') from None
    if (path.startswith('/') or '\\' in path or ':' in path or '%' in path or
            any(ord(c) < 32 or ord(c) == 127 for c in path)):
        raise SkillError('Unsafe or ambiguous decoded local reference')
    parts = document.split('/')[:-1]
    for part in path.split('/'):
        if part in ('', '.'):
            continue
        if part == '..':
            if not parts:
                raise SkillError('Reference escapes the selected Skill')
            parts.pop()
        else:
            parts.append(part)
    return '/'.join(parts)  # empty means the Skill root directory


FENCE = re.compile(r'^ {0,3}(`{3,}|~{3,})(.*)$')
DEFINITION = re.compile(r'^ {0,3}\[[^\]\n]{1,256}\]:[ \t]*')
BACKTICKS = re.compile(r'`+')


def _destination(line, start, definition=False):
    """Parse a bounded single-line literal destination and optional title."""
    pos = start
    while pos < len(line) and line[pos] in ' \t':
        pos += 1
    if pos < len(line) and line[pos] == '<':
        end = line.find('>', pos + 1, pos + MAX_REFERENCE + 2)
        if end < 0:
            raise SkillError('Unterminated or oversized Markdown link destination')
        target = line[pos + 1:end]
        pos = end + 1
    else:
        first, depth = pos, 0
        while pos < len(line):
            c = line[pos]
            if c == ')' and depth == 0 and not definition:
                break
            if c in ' \t' and depth == 0:
                break
            if c == '(':
                depth += 1
            elif c == ')' and depth:
                depth -= 1
            pos += 1
            if pos - first > MAX_REFERENCE:
                raise SkillError('Markdown link destination limit exceeded')
        if depth:
            raise SkillError('Unbalanced Markdown link destination')
        target = line[first:pos]
    space = pos
    while pos < len(line) and line[pos] in ' \t':
        pos += 1
    if pos > space and pos < len(line) and line[pos] in ('"', "'", '('):
        close = ')' if line[pos] == '(' else line[pos]
        end = pos + 1
        while end < len(line) and line[end] != close:
            end += 2 if line[end] == '\\' else 1
            if end - pos > MAX_REFERENCE:
                raise SkillError('Markdown link title limit exceeded')
        if end >= len(line):
            raise SkillError('Unterminated Markdown link title')
        pos = end + 1
        while pos < len(line) and line[pos] in ' \t':
            pos += 1
    if (definition and pos != len(line)) or (not definition and
            (pos >= len(line) or line[pos] != ')')):
        raise SkillError('Unsupported or malformed single-line Markdown destination')
    return target, pos if definition else pos + 1


def document_references(document, body):
    """Recognize single-line inline links/images, definitions and root path spans.

    Fenced and indented code are examples, not dependency declarations. Do not
    attempt to infer dynamic paths, shell operands, HTML or arbitrary prose.
    """
    fence = None
    for line in body.splitlines():
        match = FENCE.match(line)
        if fence:
            if (match and match.group(1)[0] == fence[0] and
                    len(match.group(1)) >= len(fence) and not match.group(2).strip()):
                fence = None
            continue
        if match:
            fence = match.group(1)
            continue
        if line.startswith(('    ', '\t')):
            continue
        # Pair adjacent equal-length backtick runs in linear time. This
        # intentionally recognizes simple single-line spans, not arbitrary
        # CommonMark nesting; unmatched/dynamic spans are not dependencies.
        runs = list(BACKTICKS.finditer(line))
        pieces = []
        last = i = 0
        while i + 1 < len(runs):
            left, right = runs[i:i + 2]
            if len(left.group()) != len(right.group()):
                i += 1
                continue
            pieces.append(line[last:left.start()])
            pieces.append(' ' * (right.end() - left.start()))
            last = right.end()
            value = line[left.end():right.start()]
            if (document == 'SKILL.md' and value.startswith(REFERENCE_ROOTS) and
                    not any(c in value for c in '*?{}<>$')):
                yield value, 'code-span'
            i += 2
        pieces.append(line[last:])
        masked = ''.join(pieces)
        definition = DEFINITION.match(masked)
        if definition:
            target, _ = _destination(line, definition.end(), definition=True)
            yield target, 'definition'
            continue
        # Scan left-to-right, without repeatedly searching the entire prefix.
        # A bounded destination parser cannot be amplified by overlapping links.
        bracket = False
        i = 0
        while i < len(masked):
            if masked[i] == '\\':
                i += 2
                continue
            if masked[i] == '[':
                bracket = True
            if bracket and masked.startswith('](', i):
                target, i = _destination(line, i + 2)
                yield target, 'link'
                bracket = False
            else:
                i += 1


def validate_inventory(root, inventory, documents, profile, backend):
    """Validate selected relative members, {name: is_directory}, and MD bytes.

    Paths have already passed the caller's portable member/scope policy. The
    inventory includes explicit or inferred directories; documents are bounded
    captured bytes, never arbitrary open callbacks. Return metadata/warnings.
    """
    valid_slug(root)
    if profile not in PROFILES:
        raise SkillError('Unsupported Skill profile')
    if inventory.get('SKILL.md') is not False or 'SKILL.md' not in documents:
        raise SkillError('Exactly one case-exact root SKILL.md file is required')
    if sum(len(raw) for raw in documents.values()) > MAX_DOCUMENT_TOTAL:
        raise SkillError('Aggregate text document byte limit exceeded')
    for name, directory in inventory.items():
        action, reason = inventory_rule(name, directory, profile)
        if action != 'include':
            raise SkillError('Prohibited distribution member {} ({})'.format(repr(name), reason))
        if not directory and name.lower().endswith('.md') and name not in documents:
            raise SkillError('Markdown document was not captured for validation: ' + repr(name))
    metadata, body, warnings = parse_skill(documents['SKILL.md'], root, backend)
    declared_license = metadata.get('license', '')
    if declared_license and (re.match(r'^(license|copying|notice)(?:\.[^/]+)?$', declared_license, re.I) or
                             '/' in declared_license or '\\' in declared_license):
        resolved = resolve_reference('SKILL.md', declared_license)
        if resolved is not None and inventory.get(resolved) is not False:
            raise SkillError('Explicit license file reference is not in selected inventory')
    framework_link = False
    for document, raw in sorted(documents.items()):
        if inventory.get(document) is not False:
            raise SkillError('Document is outside selected file inventory')
        text = body if document == 'SKILL.md' else decode_document(raw)
        for target, syntax in document_references(document, text):
            resolved = resolve_reference(document, target)
            if resolved is None:
                continue
            if resolved and resolved not in inventory:
                raise SkillError('Unresolved local reference in {}: {}'.format(repr(document), repr(resolved)))
            if resolved and unquote(target.partition('#')[0]).endswith('/') and inventory.get(resolved) is not True:
                raise SkillError('Reference requires a directory: ' + repr(resolved))
            if (document == 'SKILL.md' and syntax == 'link' and
                    resolved == 'references/framework.md'):
                framework_link = True
    if profile == 'studio' and (inventory.get('references/framework.md') is not False or not framework_link or
                                not decode_document(documents['references/framework.md']).strip()):
        raise SkillError('Studio profile requires a nonempty references/framework.md explicitly linked by SKILL.md')
    warnings.append('Static reference checking covers recognized literal syntax only; no code execution or secret scan.')
    return metadata, warnings


# Filesystem and ZIP adapters. The core is injected by zipit.main so that
# running zipit.py directly does not import a second copy of the CLI module.
@dataclass(frozen=True)
class Member:
    name: str
    directory: bool
    size: int
    sha256: str = ''
    stamp: tuple = ()


@dataclass
class Plan:
    root: str
    members: list
    documents: dict
    omissions: list
    warnings: list
    root_stamp: tuple = ()
    metadata: dict = field(default_factory=dict)

    @property
    def content(self):
        return [(m.name, m.directory, m.size, m.sha256) for m in self.members]

    @property
    def digest(self):
        encoded = json.dumps(self.content, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        return hashlib.sha256(encoded).hexdigest()

    @property
    def total(self):
        return sum(m.size for m in self.members)


class Capture:
    """Stream a hash and optionally capture one bounded text document."""
    def __init__(self, text=False):
        self.hash = hashlib.sha256()
        self.data = bytearray() if text else None

    def write(self, chunk):
        self.hash.update(chunk)
        if self.data is not None:
            if len(self.data) + len(chunk) > MAX_DOCUMENT:
                raise SkillError('Text document byte limit exceeded')
            self.data.extend(chunk)
        return len(chunk)


def safe_kind(path):
    info = path.lstat()
    if (stat.S_ISLNK(info.st_mode) or getattr(info, 'st_reparse_tag', 0) or
            getattr(info, 'st_file_attributes', 0) & 0x400):
        raise SkillError('Symbolic link or reparse point is not supported: ' + repr(str(path)))
    if stat.S_ISDIR(info.st_mode):
        return 'dir'
    if stat.S_ISREG(info.st_mode):
        return 'file'
    raise SkillError('Non-regular file or directory: ' + repr(str(path)))


def safe_path(value, category=None):
    path = Path(value).expanduser().absolute()
    # Never erase a potentially redirected component by lexical normalization.
    if '..' in path.parts:
        raise SkillError('Select a path without parent-directory components')
    current = Path(path.anchor)
    for part in path.parts[1:]:
        if safe_kind(current) != 'dir':
            raise SkillError('Non-directory path component')
        current /= part
    actual = safe_kind(path)
    if category is not None and actual != category:
        raise SkillError('Expected a regular ' + category)
    resolved = path.resolve(strict=True)
    if resolved != path:
        raise SkillError('Resolved path differs from selected path')
    # On Windows Path equality is case-insensitive. Keep the filesystem's
    # resolved spelling for the case-exact enclosing Skill name check.
    return resolved


def inside(child, parent):
    try:
        child.relative_to(parent)
        return True
    except ValueError:
        return False


def framed_path(path):
    value = str(path)
    if any(ord(c) < 32 or ord(c) == 127 or c in '\x85\u2028\u2029' for c in value):
        raise SkillError('Path cannot be safely framed in CLI output')
    try:
        value.encode(getattr(sys.stdout, 'encoding', None) or 'utf-8', errors='strict')
    except UnicodeError:
        raise SkillError('Path cannot be represented in the current stdout encoding') from None


def capture_source(core, path, stamp, budget, text=False, output=None):
    safe_path(path, 'file')
    core.check_source(path, stamp)
    if text and stamp[3] > MAX_DOCUMENT:
        raise SkillError('Text document byte limit exceeded')
    cap = Capture(text)
    count = 0
    budget.entry()
    with path.open('rb') as source:
        if core.file_identity(os.fstat(source.fileno())) != stamp:
            raise SkillError('Source changed before reading: ' + repr(str(path)))
        while True:
            core.desktop.checkpoint('Reading Skill member', count, stamp[3])
            chunk = source.read(min(1024 * 1024, stamp[3] - count + 1))
            if not chunk:
                break
            count += len(chunk)
            budget.consume(len(chunk))
            if count > stamp[3]:
                raise SkillError('Source grew while reading')
            cap.write(chunk)
            if output is not None:
                output.write(chunk)
        if count != stamp[3] or core.file_identity(os.fstat(source.fileno())) != stamp:
            raise SkillError('Source changed during read: ' + repr(str(path)))
    core.check_source(path, stamp)
    return cap.hash.hexdigest(), bytes(cap.data) if text else None


def source_plan(core, source, profile, backend, guard, target=None):
    """Inventory before reading content. Count every encountered node, even omissions."""
    source = safe_path(source, 'dir')
    framed_path(source)
    valid_slug(source.name)
    guard.before_scan([source], target or 'read-only Skill validation')
    root_stamp = core.source_identity(source)
    directory_stamps = {source: core.file_identity(source.lstat())}
    policy = core.EntryPolicy(core.MAX_READ_ENTRIES)
    # The archive wrapper consumes a node and name bytes too.
    policy.add(source.name + '/', True)
    seen, total = 1, 0
    # Reserve worst-case ZIP64 central extras before staging; the actual
    # completed directory is independently bounded by bounded_zip.
    central_estimate = 46 + len(source.name.encode('utf-8')) + 1 + 28
    if central_estimate > core.MAX_CENTRAL_BYTES:
        raise SkillError('Skill central directory budget exceeded')
    text_total = 0
    selected, omissions = [], []
    pending = [source]
    while pending:
        core.desktop.checkpoint('Inventorying Skill')
        directory = pending.pop()
        safe_path(directory, 'dir')
        with os.scandir(directory) as iterator:
            for item in iterator:
                core.desktop.checkpoint()
                seen += 1
                core.enforce_read_limits(total, seen)
                guard.during_scan(total, seen, target or source)
                path = directory / item.name
                name = path.relative_to(source).as_posix()
                # A known pruned subtree is never opened or followed. For all
                # other candidates, inspect lstat before using size/type.
                info = path.lstat()
                is_dir = stat.S_ISDIR(info.st_mode)
                action, reason = inventory_rule(name, is_dir, profile)
                # Validate names including omitted names to avoid ambiguous
                # preview/selection caused by case-equivalent entries.
                policy.add(source.name + '/' + name + ('/' if is_dir else ''), is_dir)
                if action == 'omit':
                    omissions.append((name, reason))
                    continue
                if action == 'reject':
                    raise SkillError('Prohibited source member {} ({})'.format(repr(name), reason))
                if core.staging_name(path.name):
                    raise SkillError('Staging path cannot be packaged')
                actual = safe_kind(path)
                if (actual == 'dir') != is_dir:
                    raise SkillError('Source type changed during inventory')
                stamp = core.source_identity(path)
                size = 0 if is_dir else stamp[3]
                total += size
                central_estimate += 46 + len((source.name + '/' + name + ('/' if is_dir else '')).encode('utf-8')) + 28
                if central_estimate > core.MAX_CENTRAL_BYTES:
                    raise SkillError('Skill central directory budget exceeded before staging')
                core.enforce_read_limits(total, seen)
                guard.during_scan(total, seen, target or source)
                if not is_dir and name.lower().endswith('.md'):
                    text_total += size
                    if size > MAX_DOCUMENT or text_total > MAX_DOCUMENT_TOTAL:
                        raise SkillError('Text document byte limit exceeded')
                selected.append(Member(name, is_dir, size, stamp=stamp))
                if is_dir:
                    directory_stamps[path] = core.file_identity(path.lstat())
                    pending.append(path)
    if not any(m.name == 'SKILL.md' and not m.directory for m in selected):
        raise SkillError('Missing case-exact root SKILL.md')
    documents, members = {}, []
    budget = core.ReadBudget()
    for member in sorted(selected, key=lambda m: m.name):
        path = source / member.name
        if member.directory:
            core.check_source(path, member.stamp)
            members.append(member)
        else:
            digest, raw = capture_source(core, path, member.stamp, budget,
                                         text=member.name.lower().endswith('.md'))
            if raw is not None:
                documents[member.name] = raw
            members.append(Member(member.name, False, member.size, digest, member.stamp))
    for directory, stamp in directory_stamps.items():
        safe_path(directory, 'dir')
        if core.file_identity(directory.lstat()) != stamp:
            raise SkillError('Source directory changed during inventory')
    core.check_source(source, root_stamp)
    metadata, warnings = validate_inventory(source.name, {m.name: m.directory for m in members},
                                           documents, profile, backend)
    return Plan(source.name, members, documents, sorted(omissions), warnings, root_stamp, metadata)


def archive_plan(core, path, profile, backend, guard, staged=False):
    """Read exact ZIP members and their contents without extracting to disk."""
    path = safe_path(path, 'file')
    framed_path(path)
    if not staged and path.suffix.lower() not in ('.zip', '.skill'):
        raise SkillError('Select a .zip or .skill archive')
    stamp = core.source_identity(path)
    with path.open('rb') as raw:
        if core.file_identity(os.fstat(raw.fileno())) != stamp:
            raise SkillError('Archive changed before opening')
        with core.bounded_zip(raw) as archive:
            total, count, nodes, ratio, encrypted, entries = core.archive_summary(archive, extract=True)
            if encrypted or any(info.flag_bits & 1 for info, _ in entries):
                raise SkillError('Encrypted Skill archives are not supported')
            if total >= core.LARGE_BYTES or nodes >= core.LARGE_ENTRIES or ratio >= core.LARGE_RATIO:
                guard.confirm('Large Skill archive read: {} bytes, {} nodes, ratio {:.1f}.'.format(total, nodes, ratio))
            roots = {parts[0] for _, parts in entries}
            if len(roots) != 1:
                raise SkillError('Archive must contain exactly one Skill root directory')
            root = valid_slug(next(iter(roots)))
            inventory, records, explicit = {}, [], {}
            text_total = 0
            for info, parts in entries:
                directory = info.is_dir()
                if len(parts) == 1:
                    if not directory:
                        raise SkillError('Archive contains a file at its outer root')
                    continue
                name = '/'.join(parts[1:])
                action, reason = inventory_rule(name, directory, profile)
                if action != 'include' or core.staging_name(parts[-1]):
                    raise SkillError('Prohibited archive member {} ({})'.format(repr(name), reason or 'staging-path'))
                inventory[name] = directory
                explicit[name] = info
                for i in range(2, len(parts)):
                    inventory.setdefault('/'.join(parts[1:i]), True)
                if not directory and name.lower().endswith('.md'):
                    text_total += info.file_size
                    if info.file_size > MAX_DOCUMENT or text_total > MAX_DOCUMENT_TOTAL:
                        raise SkillError('Text document byte limit exceeded')
            if inventory.get('SKILL.md') is not False:
                raise SkillError('Missing case-exact root SKILL.md')
            # Read all actual records, including zero-byte directory streams.
            # The inherited bounded reader checks decompression EOF, sizes/CRC.
            budget = core.ReadBudget()
            documents = {}
            for info, parts in entries:
                core.desktop.checkpoint('Verifying Skill archive')
                name = '/'.join(parts[1:])
                directory = info.is_dir()
                cap = Capture(not directory and name.lower().endswith('.md'))
                core.read_entry(archive, info, cap, budget)
                if not name:
                    continue
                if cap.data is not None:
                    documents[name] = bytes(cap.data)
                records.append(Member(name, directory, info.file_size,
                                      '' if directory else cap.hash.hexdigest()))
            # Normalize inferred directories for semantic content comparison;
            # keep actual member inventory separate for staged exactness.
            for name, directory in inventory.items():
                if name not in explicit:
                    records.append(Member(name, True, 0))
            metadata, warnings = validate_inventory(root, inventory, documents, profile, backend)
            actual_names = sorted(info.filename for info, _ in entries)
        if core.file_identity(os.fstat(raw.fileno())) != stamp:
            raise SkillError('Archive changed during read')
    core.check_source(path, stamp)
    return Plan(root, sorted(records, key=lambda m: m.name), documents, [], warnings, metadata=metadata), actual_names


def output_path(core, source, output, fmt):
    if output is None:
        target = source.with_name(source.name + '.' + fmt)
    else:
        target = Path(output).expanduser().absolute()
        if '..' in target.parts:
            raise SkillError('Select an output without parent-directory components')
    framed_path(target)
    parent = safe_path(target.parent, 'dir')
    target = parent / target.name
    core.EntryPolicy().add(target.name, False)
    if target.suffix.lower() != '.' + fmt:
        raise SkillError('Output extension must match selected format')
    if inside(target, source):
        raise SkillError('Skill output must be outside selected source')
    if core.exists(target):
        raise SkillError('Output already exists; choose a fresh destination')
    return target


def report_plan(plan, profile, target=None, preview=False, quiet=False, actual_count=None):
    stream = sys.stderr if quiet and not preview else sys.stdout
    if preview:
        print('Would create: ' + str(target), file=stream)
        print('  + ' + ascii(plan.root + '/'), file=stream)
        for member in plan.members:
            print('  + ' + ascii(plan.root + '/' + member.name + ('/' if member.directory else '')), file=stream)
    for name, reason in plan.omissions:
        print('  - {} ({})'.format(ascii(name), reason), file=stream)
    print('Profile: {} | Skill: {} | Members: {} | Bytes: {}'.format(
        profile, plan.root, len(plan.members) + 1 if actual_count is None else actual_count, plan.total), file=stream)
    if actual_count is not None:
        print('Normalized nodes (including implicit directories): ' + str(len(plan.members) + 1), file=stream)
    print('Content SHA-256: ' + plan.digest, file=stream)
    print('Metadata fields: ' + ', '.join(sorted(plan.metadata)), file=stream)
    if 'license' in plan.metadata:
        value = plan.metadata['license']
        print('License declaration: ' + ascii(value[:160]) + (' (truncated)' if len(value) > 160 else ''), file=stream)
    for warning in plan.warnings:
        print('Warning: ' + warning, file=sys.stderr)


def pack(core, source, target, plan, profile, backend, guard, level, parent_stamp=None, settings_check=None):
    if parent_stamp is None:
        parent_stamp = core.source_identity(target.parent)
    safe_path(target.parent, 'dir')
    core.check_source(target.parent, parent_stamp)
    if core.exists(target):
        raise SkillError('Output already exists; choose a fresh destination')
    overhead = sum(256 + 2 * len(m.name.encode('utf-8')) for m in plan.members)
    if plan.total + overhead + max(1024 * 1024, plan.total // 100) > shutil.disk_usage(target.parent).free:
        raise SkillError('Not enough free space for estimated Skill archive stage')
    stage = None
    try:
        core.warn_staging(target.parent)
        with tempfile.NamedTemporaryFile(mode='w+b', prefix='.zipit-stage-', suffix='.partial',
                                         dir=target.parent, delete=False) as raw:
            stage = Path(raw.name)
            with zipfile.ZipFile(raw, 'w', compression=zipfile.ZIP_DEFLATED,
                                 compresslevel=level, allowZip64=True) as archive:
                # Stable ZIP entry names and bytes, not a promise of bit-identical
                # ZIPs across different Python/zlib versions.
                root_info = zipfile.ZipInfo(plan.root + '/')
                root_info.create_system = 3
                root_info.external_attr = (stat.S_IFDIR | 0o755) << 16 | 0x10
                archive.writestr(root_info, b'')
                budget = core.ReadBudget()
                for member in plan.members:
                    path = source / member.name
                    core.desktop.checkpoint('Packaging Skill member')
                    core.check_source(path, member.stamp)
                    info = zipfile.ZipInfo(plan.root + '/' + member.name + ('/' if member.directory else ''))
                    info.create_system = 3
                    if member.directory:
                        safe_path(path, 'dir')
                        info.external_attr = (stat.S_IFDIR | 0o755) << 16 | 0x10
                        archive.writestr(info, b'')
                    else:
                        info.external_attr = (stat.S_IFREG | (member.stamp[2] & 0o777)) << 16
                        info.file_size = member.size
                        info.compress_type = zipfile.ZIP_DEFLATED
                        info._compresslevel = level
                        with archive.open(info, 'w', force_zip64=member.size >= (1 << 31) - 1) as out:
                            digest, _ = capture_source(core, path, member.stamp, budget, output=out)
                        if digest != member.sha256:
                            raise SkillError('Source content changed during packaging')
            raw.flush()
            os.fsync(raw.fileno())
        stage_stamp = core.source_identity(stage)
        actual, names = archive_plan(core, stage, profile, backend, guard, staged=True)
        expected_names = sorted([plan.root + '/'] + [plan.root + '/' + m.name + ('/' if m.directory else '') for m in plan.members])
        if names != expected_names or actual.root != plan.root or actual.content != plan.content:
            raise SkillError('Staged Skill archive differs from selected inventory or content hashes')
        again = source_plan(core, source, profile, backend, guard, target)
        if (again.content != plan.content or again.omissions != plan.omissions or
                again.root_stamp != plan.root_stamp or again.members != plan.members):
            raise SkillError('Source tree changed after preview; retry with a fresh plan')
        safe_path(target.parent, 'dir')
        core.check_source(target.parent, parent_stamp)
        core.check_source(stage, stage_stamp)
        if settings_check is not None:
            settings_check()
        core.desktop.checkpoint('Publishing verified Skill archive')
        core.publish_noreplace(stage, target)
        stage = None
    finally:
        core.cleanup_stage(stage)
    return target


def command(core, argv, confirmation_prompt=None):
    parser = argparse.ArgumentParser(prog='zipit skill', description='Statically validate or package one Agent Skill (no execution).')
    sub = parser.add_subparsers(dest='mode', required=True)
    check = sub.add_parser('check', help='Read-only source or archive validation')
    check.add_argument('input', metavar='INPUT')
    create = sub.add_parser('pack', help='Validate and publish one verified Skill ZIP')
    create.add_argument('input', metavar='SOURCE')
    create.add_argument('--format', choices=('skill', 'zip'), default='skill')
    create.add_argument('-o', '--output')
    create.add_argument('--dry-run', action='store_true')
    create.add_argument('--no-encrypt', action='store_true', help='Explicitly permit plaintext despite saved encryption')
    create.add_argument('--level', type=int, choices=range(10))
    for cmd in (check, create):
        cmd.add_argument('--profile', choices=PROFILES, default='standard')
        cmd.add_argument('--confirm-large', action='store_true', help='Consent for this invocation; hard limits remain')
        quiet = cmd.add_mutually_exclusive_group()
        quiet.add_argument('-q', '--quiet', action='store_true', default=None)
        quiet.add_argument('--no-quiet', dest='quiet', action='store_false', default=None)
    args = parser.parse_args(argv)
    try:
        backend = yaml_backend()
        saved = core.load_settings()
        quiet = saved.get('quiet', False) if args.quiet is None else args.quiet
        guard = core.ArchiveScopeGuard(args.confirm_large, confirmation_prompt)
        if args.mode == 'check':
            source = safe_path(args.input)
            actual_count = None
            if safe_kind(source) == 'dir':
                plan = source_plan(core, source, args.profile, backend, guard)
            else:
                plan, names = archive_plan(core, source, args.profile, backend, guard)
                actual_count = len(names)
            if not quiet:
                print('Valid Skill structure and checked content: ' + str(source))
            report_plan(plan, args.profile, quiet=quiet, actual_count=actual_count)
            return 0
        if saved.get('encrypt', False) and not args.no_encrypt:
            raise SkillError('Skill packages are plaintext. Saved encryption prevents packaging; '
                             'use --no-encrypt only if plaintext is explicitly intended.')
        source = safe_path(args.input, 'dir')
        target = output_path(core, source, args.output, args.format)
        parent_stamp = core.source_identity(target.parent)
        level = saved.get('level', core.DEFAULTS['level']) if args.level is None else args.level
        print('Skill packaging is plaintext; static checks are not host acceptance or a secret scan.', file=sys.stderr)
        plan = source_plan(core, source, args.profile, backend, guard, target)
        if args.dry_run:
            report_plan(plan, args.profile, target, preview=True, quiet=quiet)
            return 0
        def settings_check():
            current = core.load_settings()
            if any(current.get(k, core.DEFAULTS[k]) != saved.get(k, core.DEFAULTS[k])
                   for k in ('encrypt', 'level', 'quiet')):
                raise SkillError('Relevant saved preferences changed during packaging')
        result = pack(core, source, target, plan, args.profile, backend, guard, level, parent_stamp, settings_check)
        # Never call desktop post-actions or persist ordinary ZIP settings.
        report_plan(plan, args.profile, quiet=quiet)
        print(str(result) if quiet else 'Created verified Skill archive: ' + str(result))
        return 0
    except (Exception, KeyboardInterrupt) as exc:
        print('zipit: ' + (str(exc) or 'Interrupted'), file=sys.stderr)
        return 1
