"""Library positions are metadata, not changes to captured document evidence."""
import json
import re


def validate_location(value):
    if not isinstance(value, dict) or set(value) != {'folder_id', 'lineage'}:
        raise ValueError('A library position needs a folder ID and its lineage')
    ident, lineage = value['folder_id'], value['lineage']
    if not isinstance(ident, str) or (ident and not re.fullmatch(r'[A-Za-z0-9_-]{1,200}', ident)):
        raise ValueError('Invalid library folder ID')
    if lineage is None:
        return {'folder_id': ident, 'lineage': None}
    if not isinstance(lineage, list) or len(lineage) > 32 or len(json.dumps(lineage)) > 8000:
        raise ValueError('Library folder lineage exceeds its bound')
    clean = []
    for entry in lineage:
        if not isinstance(entry, dict) or set(entry) != {'id', 'name'}:
            raise ValueError('Invalid library folder entry')
        key, name = entry['id'], entry['name']
        if not isinstance(key, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,200}', key):
            raise ValueError('Invalid library ancestor ID')
        if (not isinstance(name, str) or not name.strip() or len(name) > 300
                or any(ord(c) < 32 for c in name)):
            raise ValueError('Invalid library folder name')
        clean.append({'id': key, 'name': name})
    keys = [r['id'] for r in clean]
    if len(keys) != len(set(keys)) or (keys[-1] if keys else '') != ident:
        raise ValueError('Library lineage must end at the current folder without cycles')
    return {'folder_id': ident, 'lineage': clean}


def prepare_locations(data):
    explicit = data.get('locations', [])
    if not isinstance(explicit, list) or len(explicit) > 500:
        raise ValueError('Capture at most 500 library positions per request')
    rows = [*explicit]
    for item in data.get('items', []):
        if isinstance(item, dict) and 'location' in item:
            if item.get('kind') != 'artifact':
                raise ValueError('Library positions belong to native artifacts')
            rows.append({k: item.get(k) for k in ('key', 'revision', 'location')})
    if len(rows) > 500:
        raise ValueError('Capture at most 500 library positions per request')
    clean = []
    for row in rows:
        if (not isinstance(row, dict) or set(row) != {'key', 'revision', 'location'}
                or not isinstance(row['key'], str) or not row['key'].startswith('artifact:')
                or len(row['key']) > 500):
            raise ValueError('Library position must name an existing native artifact')
        revision = row['revision']
        if not isinstance(revision, (str, int)) or isinstance(revision, bool):
            raise ValueError('Library position needs the observed source revision')
        clean.append({'key': row['key'], 'revision': str(revision), 'location': validate_location(row['location'])})
    if len({r['key'] for r in clean}) != len(clean):
        raise ValueError('Duplicate library positions in one capture')
    return clean
