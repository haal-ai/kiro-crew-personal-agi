"""Commit history of an installed Kiro Crew application, as lifecycle evidence.

An application's own git log records what changed and when. The history is read
from the app's local source checkout (read-only git log, no network) and saved as
dated evidence chunks, so a lifecycle history can cite real dates.
"""
import json
import os
import re
import subprocess
from pathlib import Path

CHUNK = 25          # commits per evidence item, counted from the oldest
MAX_COMMITS = 1500
KIND = 'repository_history'


def _norm(value):
    return re.sub(r'[^a-z0-9]', '', str(value or '').casefold())


def crew_home(store):
    env = os.environ.get('KIROCREW_HOME')
    if env:
        return Path(env)
    # <crew>/apps/<app>/data/<account>/hub.sqlite3
    path = Path(store.path).resolve()
    return path.parents[4] if len(path.parents) > 4 else Path.home() / '.kiro' / 'crew'


def _checkouts(home):
    """Local git checkouts: installer sources plus repos one group deep under ~/workspace."""
    for root in (Path(home) / 'app-sources', Path.home() / 'workspace'):
        if not root.is_dir():
            continue
        for entry in root.iterdir():
            if (entry / '.git').exists():
                yield entry
            elif entry.is_dir() and not entry.name.startswith('.') and root.name == 'workspace':
                try:
                    yield from (sub for sub in entry.iterdir() if (sub / '.git').exists())
                except OSError:
                    continue


def find_repositories(home, name):
    """Return (display name, checkouts) for the app named *name*: one checkout per repository."""
    wanted = _norm(name)
    if not wanted:
        return None, []
    names = {wanted}
    display = name
    apps = Path(home) / 'apps'
    if apps.is_dir():
        for manifest in apps.glob('*/app.json'):
            try:
                meta = json.loads(manifest.read_text())
            except (OSError, ValueError):
                continue
            ids = {_norm(meta.get('name')), _norm(meta.get('displayName')), _norm(manifest.parent.name)}
            if wanted in ids:
                names |= {n for n in ids if len(n) >= 4}
                display = meta.get('displayName') or name
                break
    rank = {'next': 0, 'main': 1, 'master': 1, 'latest': 2}
    best = {}
    for checkout in _checkouts(home):
        repo, _, branch = checkout.name.partition('@')
        if any(_norm(repo).endswith(n) for n in names):
            key = (rank.get(branch, 3), checkout.name)
            if repo not in best or key < best[repo][0]:
                best[repo] = (key, checkout)
    return display, [c for _, c in sorted(best.values(), key=lambda x: x[0][1])]


def read_log(checkout):
    """Oldest-first list of (date, sha, subject); empty when git is unavailable."""
    try:
        result = subprocess.run(['git', '--no-optional-locks', '-C', str(checkout), 'log', '--date=short',
                                 '--pretty=format:%ad%x09%H%x09%s', '-n', str(MAX_COMMITS)],
                                capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return []
    if result.returncode:
        return []
    rows = [line.split('\t', 2) for line in result.stdout.splitlines()]
    return [tuple(r) for r in reversed(rows) if len(r) == 3]


def history_items(app, display, checkout, commits):
    """Chunk commits oldest-first so earlier chunks keep a stable identity."""
    repo = checkout.name.partition('@')[0]
    items = []
    for start in range(0, len(commits), CHUNK):
        part = commits[start:start + CHUNK]
        first, last = part[0][0], part[-1][0]
        text = '\n'.join(f'{d}  {s}' for d, _, s in part)
        items.append({'key': f'git:{repo}:{start // CHUNK:04d}', 'kind': KIND,
                      'title': f'Git history · {display} · {first} to {last}',
                      'text': f'Commits to the {display} source repository ({repo}), oldest first:\n' + text,
                      'revision': part[-1][1], 'url': '',
                      'origin': {'source_type': 'git_history', 'app': app, 'source_id': repo,
                                 'source_timestamp': last, 'git_revision': part[-1][1]}})
    return items


def capture_history(store, brain, app):
    """Capture the app's git history; returns the captured item keys (may be empty)."""
    display, checkouts = find_repositories(crew_home(store), app)
    items = [i for c in checkouts for i in history_items(app, display, c, read_log(c))]
    if items:
        brain.capture({'items': items})
    return [i['key'] for i in items]
