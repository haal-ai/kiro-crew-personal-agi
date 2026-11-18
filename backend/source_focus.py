"""Opt-in exclusion of supporting material from semantic knowledge snapshots.

Original artifacts, transcripts and saved memories remain with their owners.
Only explicit metadata identity/lineage is used; source prose is never a rule.
"""
import json
import re
from urllib.parse import unquote,urlsplit

INTERNAL=re.compile(r'personal-hub-(?:(?:brain|maint|ask|question)(?:-[A-Za-z0-9_-]+)|[a-f0-9]{12,64}(?:-[A-Za-z0-9_-]+)?)$')


def internal_processing(value,depth=0):
    if depth>3:return False
    if isinstance(value,list):return any(internal_processing(v,depth+1) for v in value[:100])
    if isinstance(value,dict):
        return any(internal_processing(value.get(k),depth+1) for k in ('source_session','session_key','source_ref','derived_from','key'))
    if not isinstance(value,str) or len(value)>2000:return False
    text=unquote(value)
    if text.startswith(('{','[')):
        try:return internal_processing(json.loads(text),depth+1)
        except (ValueError,RecursionError):return False
    if text.startswith(('http://','https://','/api/sessions/')):
        path=urlsplit(text).path
        if not path.startswith('/api/sessions/'):return False
        text=path.removeprefix('/api/sessions/')
    text=re.sub(r'^(?:(?:session|dashboard|consolidation)[:_])+','',text)
    return bool(INTERNAL.fullmatch(text))


def exclusion_reason(item,config):
    if not config.get('focus_supporting',False):return None
    kind=item.get('kind');origin=item.get('origin') or {}
    if kind=='artifact':
        slug=origin.get('artifact_slug') or origin.get('native_id') or str(item.get('key','')).removeprefix('artifact:')
        if slug in config.get('excluded_artifacts',[]):return 'Supporting artifact in the recoverable archive'
        if origin.get('supporting_material')=='ephemeral-task-board':return 'Temporary task-board snapshot'
    if kind=='session' and any(internal_processing(v) for v in (item.get('key'),origin.get('native_id'),origin.get('source_session'))):
        return 'Internal application processing transcript'
    if kind=='memory' and any(internal_processing(origin.get(k)) for k in ('source_session','source_ref','derived_from','lineage')):
        return 'Remembered assertion derived from internal application processing'
    return None
