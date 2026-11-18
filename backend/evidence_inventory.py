"""Shared topic eligibility and unambiguous source counts. No source mutation."""
import os
import re
import json
from functools import lru_cache
from pathlib import Path

META = re.compile(r"cluster|consolidat|knowledge organi|evidence-grounded|Maintainer|cycle \d|nothing_to_do|"
                  r"monitor_update|auto-nudge|(?:owner|user|requester) (requested|supplied|asked)|^\[?\d{4}-\d\d-\d\d", re.I)


@lru_cache(maxsize=8)
def _file_labels(filename, modified, size):
    """Cache parsed private settings until the file changes; never write them."""
    try:
        settings = json.loads(Path(filename).read_text())
        labels = settings.get('personal_agi', {}).get('legacy_metadata_labels', [])
        if (not isinstance(labels, list) or len(labels) > 20
                or any(not isinstance(label, str) or not label.strip() or len(label) > 100 for label in labels)):
            raise ValueError('Invalid labels')
        return tuple(label.strip() for label in labels)
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        raise ValueError('Private metadata settings could not be read. Keep existing source scope until configuration is repaired.') from exc


def private_metadata_labels():
    filename = os.environ.get('KIRO_CREW_PRIVATE_CONFIG')
    path = Path(filename).expanduser() if filename else Path.home() / '.config' / 'kiro-crew' / 'private-integrations.json'
    try:
        stat = path.stat()
    except FileNotFoundError:
        labels = ()
    else:
        labels = _file_labels(str(path), stat.st_mtime_ns, stat.st_size)
    return (*labels, *(label.strip() for label in os.environ.get('PERSONAL_AGI_META_LABELS', '').split(',')[:20]
                      if label.strip() and len(label.strip()) <= 100))


def metadata_memory(text):
    """Keep private legacy owner labels in runtime configuration, not source."""
    excerpt = text[:400]
    if META.search(excerpt):
        return True
    return any(re.search(r'\b' + re.escape(label.strip()) + r' (requested|supplied|asked)\b', excerpt, re.I)
               for label in private_metadata_labels())


def topic_role(item):
    text = (item.get('versions') or [{}])[-1].get('text', '') or ''
    if item.get('status') == 'archived' or not text.strip():
        return None
    if item.get('kind') in ('artifact', 'repository_excerpt'):
        return 'document'
    if (item.get('kind') == 'memory' and (item.get('origin') or {}).get('memory_kind') in ('fact', 'directive')
            and not metadata_memory(text)):
        return 'lesson'
    return None


def evidence_counts(items, clusters):
    active = {i['id'] for i in items if i.get('status') != 'archived'}
    eligible = {i['id'] for i in items if topic_role(i)}
    used = {i for c in clusters if c.get('source') == 'topic-pages' and c.get('status') != 'archived'
            for i in c.get('item_ids', [])} & active
    native = [i for i in items if i['id'] in active and i.get('kind') == 'artifact' and i.get('key', '').startswith('artifact:')]
    return {'stored': len(items), 'active': len(active), 'archived': len(items) - len(active),
            'artifact_locations_total': len(native),
            'artifact_locations_known': sum(isinstance((i.get('location') or {}).get('lineage'), list) for i in native),
            'topics_needing_refresh': sum(c.get('source') == 'topic-pages' and c.get('status') == 'needs_refresh' for c in clusters),
            'in_topics': len(used), 'eligible_for_topics': len(eligible),
            'eligible_not_in_topics': len(eligible - used),
            'other_active': len(active - eligible),
            'documents_in_topics': sum(i['id'] in used and topic_role(i) == 'document' for i in items),
            'lessons_in_topics': sum(i['id'] in used and topic_role(i) == 'lesson' for i in items)}


def initiative_counts(initiatives, folders, proposals, clusters):
    """Report saved associations separately from unapproved suggestions."""
    current = [i for i in initiatives if i.get('status') != 'archived']
    topics = {c['id'] for c in clusters if c.get('status') != 'archived'}
    folder_owners = {i['id'] for i in current
                     if any(f.get('all_initiatives') or i['id'] in f.get('initiative_ids', []) for f in folders)}
    topic_owners = {i['id'] for i in current if topics.intersection(i.get('topic_ids', []))}
    return {'total': len(current), 'draft': sum(i.get('status') == 'draft' for i in current),
            'topic_links': sum(len(topics.intersection(i.get('topic_ids', []))) for i in current),
            'folder_links': sum(len([i for i in current if f.get('all_initiatives') or i['id'] in f.get('initiative_ids', [])])
                                for f in folders),
            'unmapped': len(current) - len(folder_owners | topic_owners),
            'pending': sum(p.get('status') == 'proposed' for p in proposals)}
