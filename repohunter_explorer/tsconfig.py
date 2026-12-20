"""Read tsconfig/jsconfig alias settings as plain data. Nothing from the target repository is executed.

Only ``compilerOptions.baseUrl`` and ``compilerOptions.paths`` are read, from the nearest
``tsconfig.json`` / ``jsconfig.json`` that covers a source file (its own ``include``/``exclude``/``files``
are honoured where they are plain paths), following relative ``extends`` that stay inside the
repository's tracked files. Comments and trailing commas are tolerated by a small
string-aware scanner; the result is parsed with ``json.loads``.
"""
import json
import posixpath

CONFIG_NAMES = ('tsconfig.json', 'jsconfig.json')
MAX_EXTENDS_DEPTH = 10


def parse_jsonc(text):
    """Parse JSON with // and /* */ comments and trailing commas. Return None if it is not an object."""
    text = text.lstrip('\ufeff')
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if c == '"':
            j = i + 1
            while j < n and text[j] != '"':
                j += 2 if text[j] == '\\' else 1
            out.append(text[i:j + 1])
            i = j + 1
        elif text.startswith('//', i):
            while i < n and text[i] not in '\r\n':
                i += 1
        elif text.startswith('/*', i):
            end = text.find('*/', i + 2)
            i = n if end < 0 else end + 2
            out.append(' ')
        else:
            out.append(c)
            i += 1
    joined = ''.join(out)
    cleaned, i, n = [], 0, len(joined)
    while i < n:  # A comma followed only by whitespace and a closing bracket is a trailing comma.
        c = joined[i]
        if c == '"':
            j = i + 1
            while j < n and joined[j] != '"':
                j += 2 if joined[j] == '\\' else 1
            cleaned.append(joined[i:j + 1])
            i = j + 1
            continue
        if c == ',':
            j = i + 1
            while j < n and joined[j] in ' \t\r\n':
                j += 1
            if j < n and joined[j] in '}]':
                i += 1
                continue
        cleaned.append(c)
        i += 1
    try:
        value = json.loads(''.join(cleaned))
    except (ValueError, RecursionError):
        return None
    return value if isinstance(value, dict) else None


def _join(directory, relative):
    path = posixpath.normpath(posixpath.join(directory, relative))
    return None if path in ('..', '/') or path.startswith(('../', '/')) else path


def _plain(entry):
    """Normalised wildcard-free repository path of an include/exclude entry, or None."""
    entry = posixpath.normpath(entry)
    return None if entry.startswith(('..', '/')) or any(c in entry for c in '*?') else entry


def _under(path, base):
    return base == '.' or path == base or path.startswith(base + '/')


def _covers(options, directory, source):
    """Whether a config's own file selection reaches ``source``. Unknown patterns never exclude."""
    rel = source[len(directory) + 1:] if directory else source
    files = options.get('files')
    if files and any(_plain(f) == rel for f in files):
        return True
    for entry in options.get('exclude') or ():
        stem = entry[:-3] if entry.endswith('/**') else entry[:-5] if entry.endswith('/**/*') else entry
        base = _plain(stem)
        if base is not None and _under(rel, base):
            return False
    include = options.get('include')
    if include is None:
        return not files  # Only `files` listed: nothing else is part of the program.
    for entry in include:
        parts = posixpath.normpath(entry).split('/')
        static = []
        for part in parts:
            if any(c in part for c in '*?'):
                break
            static.append(part)
        base = '/'.join(static) or '.'
        if base.startswith(('..', '/')):
            continue
        if _under(rel, base):
            return True
    return False


class AliasResolver:
    """Resolve alias specifiers to candidate repository paths using the nearest config.

    ``tracked`` is the set of repository-relative paths the explorer may read; ``read(path)``
    returns the text of one of them or None. Neither is consulted outside that set.
    """

    def __init__(self, tracked, read):
        self.tracked, self.read = set(tracked), read
        self.stats = {'used': 0, 'unreadable': 0, 'extends_not_followed': 0}
        self._effective, self._counted = {}, set()

    def _options(self, path, depth, seen):
        """Merged (baseUrl, paths) of one config file, or None when it cannot be read."""
        if path in seen or depth > MAX_EXTENDS_DEPTH or path not in self.tracked:
            return None
        # Cache each ancestor once per root config. Bound broad as well as deep chains.
        if path in self._ancestors:
            return self._ancestors[path]
        if len(self._ancestors) >= 64:
            return None
        self._ancestors[path] = None
        text = self.read(path)
        data = parse_jsonc(text) if text is not None else None
        if data is None:
            return None
        directory = posixpath.dirname(path)
        merged = {'baseUrl': None, 'paths': None, 'paths_dir': directory}
        for key in ('include', 'exclude', 'files'):  # This file's own scope; not inherited.
            value = data.get(key)
            merged[key] = [v for v in value if isinstance(v, str)] if isinstance(value, list) else None
        extends = data.get('extends')
        for parent in extends if isinstance(extends, list) else [extends] if extends else []:
            target = self._extends_path(directory, parent)
            inherited = self._options(target, depth + 1, seen | {path}) if target else None
            if inherited is None:
                self.stats['extends_not_followed'] += 1
                continue
            if inherited['baseUrl'] is not None:
                merged['baseUrl'] = inherited['baseUrl']
            if inherited['paths'] is not None:
                merged['paths'], merged['paths_dir'] = inherited['paths'], inherited['paths_dir']
        options = data.get('compilerOptions')
        options = options if isinstance(options, dict) else {}
        base_url = options.get('baseUrl')
        if isinstance(base_url, str) and '${' not in base_url:
            merged['baseUrl'] = _join(directory, base_url) or None
        paths = options.get('paths')
        if isinstance(paths, dict):
            merged['paths'], merged['paths_dir'] = paths, directory
        self._ancestors[path] = merged
        return merged

    def _extends_path(self, directory, parent):
        if not isinstance(parent, str) or not parent.startswith(('./', '../')):
            return None  # Package extends would need node_modules; they are never followed.
        target = _join(directory, parent)
        if target is None:
            return None
        return target if target in self.tracked else target + '.json' if target + '.json' in self.tracked else None

    def _governing(self, source):
        """Nearest config whose own include/exclude/files cover ``source``, as ``(path, options)``."""
        directory = posixpath.dirname(source)
        while True:
            for name in CONFIG_NAMES:
                path = posixpath.join(directory, name) if directory else name
                if path not in self.tracked:
                    continue
                if path not in self._effective:
                    self._ancestors = {}
                    self._effective[path] = self._options(path, 0, frozenset())
                options = self._effective[path]
                if options is None or _covers(options, directory, source):
                    return path, options
            if not directory:
                return None, None
            directory = posixpath.dirname(directory)

    def _settings(self, source):
        config, effective = self._governing(source)
        if config is not None and config not in self._counted:
            self._counted.add(config)
            if effective is None:
                self.stats['unreadable'] += 1
            elif effective['baseUrl'] is not None or effective['paths']:
                self.stats['used'] += 1
        return effective

    def candidates(self, source, specifier):
        """Return ``(bases, matched)``: ordered groups of base paths and whether a paths pattern matched.

        Each group is one substitution; the caller picks the first group that names an included file,
        which is how the compiler falls through ``paths`` targets. baseUrl is the lookup only when no ``paths`` pattern matched.
        """
        settings = self._settings(source)
        if settings is None or specifier.startswith(('.', '/')):
            return [], False
        groups, matched = [], False
        paths = settings['paths']
        base_url = settings['baseUrl']
        root = base_url if base_url is not None else settings['paths_dir']
        if isinstance(paths, dict):
            best = None
            for pattern, targets in paths.items():
                star = pattern.find('*')
                if pattern.count('*') > 1 or not isinstance(targets, list):
                    continue
                if star < 0:
                    hit, fill, length = pattern == specifier, '', len(specifier) + 1
                else:
                    prefix, suffix = pattern[:star], pattern[star + 1:]
                    hit = (len(specifier) >= len(prefix) + len(suffix)
                           and specifier.startswith(prefix) and specifier.endswith(suffix))
                    fill = specifier[len(prefix):len(specifier) - len(suffix)] if hit else ''
                    length = len(prefix)
                if hit and (best is None or length > best[0]):
                    best = (length, fill, targets)
            if best:
                matched = True
                for target in best[2]:
                    if not isinstance(target, str) or target.count('*') > 1 or '${' in target:
                        continue
                    base = _join(root, target.replace('*', best[1]))
                    if base is not None:
                        groups.append(base)
        if base_url is not None and not matched:  # The compiler does not fall back to baseUrl after a paths match.
            base = _join(base_url, specifier)
            if base is not None:
                groups.append(base)
        return groups, matched
