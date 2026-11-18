"""Versioned personal knowledge graph over app-owned snapshots.

This module never calls a model, reads Crew databases, runs generators or changes
original source files. Model output is untrusted and accepted only against exact
frozen evidence. Relevance scores describe proposed relationships, not truth.
"""
from __future__ import annotations
import copy
import hashlib
from html.parser import HTMLParser
import json
import math
import os
from pathlib import Path
import re
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo
import zipfile
from xml.etree import ElementTree
from .store import now, uid
from .evidence_inventory import evidence_counts, initiative_counts
from .artifact_locations import prepare_locations

DEFAULTS = {
    'enabled': True, 'artifacts': True, 'sessions': True, 'memories': True, 'folders': [],
    'daily_enabled': True, 'daily_time': '02:00', 'timezone': 'Europe/Paris',
    'max_items_per_run': 40, 'provider': 'native', 'model': '',
    'native_cursor': {'artifacts': 0, 'sessions': 0},
    'memory_cursor': {'store_name': '', 'offset': 0, 'refresh_offset': 0, 'pages': {}},
    'dreaming': True, 'cleaning': True,
    'focus_supporting': False, 'excluded_artifacts': [], 'economical': False,
}
ITEM = 'brain-item'; CLUSTER = 'brain-cluster'; LINK = 'brain-link'
LINK_TYPES = frozenset(('related', 'related_to', 'supports', 'contradicts', 'depends_on',
                        'extends', 'applies_to', 'same_project', 'same_entity', 'derived_from'))
TEXT_EXTENSIONS = {'.md', '.markdown', '.txt', '.rst', '.html', '.htm', '.json', '.csv'}
OFFICE_EXTENSIONS = {'.docx', '.pptx'}
EXCLUDED_DIRS = {'node_modules', 'vendor', 'build', 'dist', '__pycache__', 'secrets',
                 'credentials', 'keychains', 'cache', 'caches', 'logs'}
SENSITIVE_NAME = re.compile(r'(^|[_. -])(secrets?|credentials?|passwords?|cookies?|auth[_-]?tokens?)([_. -]|$)', re.I)
COUNTS = ('new', 'updated', 'unchanged', 'archived', 'clusters', 'links')
GENERATED_SESSION_KEY = re.compile(r'^session:(?:dashboard[:_])?personal-hub-(?:brain|maint)-[A-Za-z0-9_-]+$')


def _hash(value):
    raw = value if isinstance(value, str) else json.dumps(value, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def _text(value, name, limit, *, required=False):
    if not isinstance(value, str) or len(value) > limit or '\0' in value:
        raise ValueError(f'{name} must be text of at most {limit} characters')
    if required and not value.strip(): raise ValueError(f'{name} is required')
    return value.strip()


def _strings(value, name, limit=500):
    if not isinstance(value, list) or len(value) > limit or any(not isinstance(x, str) or not x or len(x)>200 for x in value):
        raise ValueError(f'{name} must contain bounded plain identifiers')
    if len(value) != len(set(value)): raise ValueError(f'{name} contains duplicate identifiers')
    return value


def _url(value):
    value = _text(value or '', 'Source URL', 3000)
    if not value: return ''
    p = urlsplit(value)
    if '\\' in value or any(ord(c)<32 for c in value): raise ValueError('Invalid source URL')
    if (not p.scheme and value.startswith('/') and not value.startswith('//')) or (p.scheme in ('http','https') and p.hostname and not p.username and not p.password): return value
    raise ValueError('Source URL must be an HTTP URL or a Crew path')


class _PlainHTML(HTMLParser):
    def __init__(self): super().__init__(convert_charrefs=True); self.hidden=0; self.parts=[]
    def handle_starttag(self, tag, attrs):
        if tag in ('script','style','noscript','template'): self.hidden += 1
        if tag in ('p','div','br','h1','h2','h3','li','tr'): self.parts.append('\n')
    def handle_endtag(self, tag):
        if tag in ('script','style','noscript','template') and self.hidden: self.hidden -= 1
    def handle_data(self, data):
        if not self.hidden: self.parts.append(data)


def readable_html(value):
    parser=_PlainHTML(); parser.feed(value)
    return re.sub(r'\n[ \t]*\n+', '\n\n', ''.join(parser.parts)).strip()


def _origin(value):
    if value is None: return {}
    if not isinstance(value, dict) or len(json.dumps(value, default=str)) > 12000:
        raise ValueError('Source origin must be a bounded metadata object')
    # Keep generator and registry handles as provenance, never runnable commands.
    allowed=('app','registry_id','generation_url','session_id','artifact_slug','path','folder',
             'native_id','source_id','source_type','source_timestamp','legacy_source_id','title',
             'generator','registry','collection_id','truncated','access_checked',
             'source_version','source_hash','native_id','slug','artifact_version','source_app',
             'captured','local_updated','coverage','evidence_level','media_type',
             'origin_session','native_source_uri','source_url','excerpt_hash','git_revision',
             'working_tree_modified','excerpt_start','excerpt_end','memory_store','memory_kind',
             'memory_record_id','memory_revision','memory_conflicts','owner_member','source_session','source_key',
             'memory_derived','lineage','source_ref','derived_from','supporting_material')
    clean={k:v for k,v in value.items() if k in allowed and isinstance(v,(str,int,float,bool,type(None)))}
    if any(isinstance(v,float) and not math.isfinite(v) for v in clean.values()):raise ValueError('Source metadata must use finite values')
    for field,limit in (('memory_store',200),('memory_record_id',512)):
        if field in clean and (not isinstance(clean[field],str) or not 1<=len(clean[field])<=limit or any(ord(c)<32 or ord(c)==127 for c in clean[field])):raise ValueError('Memory provenance must use bounded opaque identifiers')
    lineage=value.get('lineage')
    if isinstance(lineage,(list,dict)):
        encoded=json.dumps(lineage,ensure_ascii=False,allow_nan=False,separators=(',',':'))
        if len(encoded)>4000:raise ValueError('Memory lineage must be bounded provenance')
        clean['lineage']=encoded
    elif isinstance(lineage,str) and len(lineage)>4000:raise ValueError('Memory lineage must be bounded provenance')
    registry=value.get('registry')
    if isinstance(registry,dict):
        clean['registry']={k:v for k,v in registry.items() if k in ('app_id','app','id','job_id','jobId','file','output_file','url','revision','version','updated','updated_at')
                           and isinstance(v,(str,int,bool,type(None)))}
    return clean


class Brain:
    def __init__(self, store): self.store=store

    def _setting(self, db, key, default=None):
        row=db.execute('SELECT body FROM settings WHERE id=?',('brain-'+key,)).fetchone()
        return json.loads(row[0]) if row else copy.deepcopy(default)

    def _save(self, db, key, value):
        db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',('brain-'+key,json.dumps(value)))
        return value

    def _config(self, db): return {**copy.deepcopy(DEFAULTS), **self._setting(db,'config',{})}

    def configuration(self):
        """Read source and model choices without loading saved knowledge bodies."""
        with self.store.read() as db:
            return self._config(db)

    def configure(self, patch):
        if not isinstance(patch,dict) or set(patch)-set(DEFAULTS): raise ValueError('Unknown knowledge configuration field')
        with self.store.db() as db:
            config=self._config(db)
            for key,value in patch.items():
                if key in ('enabled','artifacts','sessions','memories','daily_enabled','dreaming','cleaning','focus_supporting','economical'):
                    if type(value) is not bool: raise ValueError(key+' must be boolean')
                elif key=='max_items_per_run':
                    if type(value) is not int or not 1<=value<=200: raise ValueError('Choose 1–200 items per run')
                elif key=='daily_time':
                    if not isinstance(value,str) or not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',value): raise ValueError('Use HH:MM for daily time')
                elif key=='timezone':
                    value=_text(value,'Timezone',100,required=True)
                    try: ZoneInfo(value)
                    except (ValueError,KeyError) as exc: raise ValueError('Use a known IANA timezone') from exc
                elif key=='provider':
                    if value not in ('native','local'): raise ValueError('Choose native or local inference')
                elif key=='model': value=_text(value,'Model',200)
                elif key=='excluded_artifacts':value=_strings(value,'Excluded artifact identifiers',1000)
                elif key=='native_cursor':
                    if not isinstance(value,dict) or set(value)-{'artifacts','sessions'} or any(type(n) is not int or not 0<=n<=10000000 for n in value.values()): raise ValueError('Native pagination cursors must be nonnegative integers')
                    value={**config.get('native_cursor',{}),**value}
                elif key=='memory_cursor':
                    if not isinstance(value,dict) or set(value)-{'store_name','offset','refresh_offset','pages'}:raise ValueError('Unknown native memory pagination field')
                    for field,n in value.items():
                        if field=='store_name':
                            if not isinstance(n,str) or len(n)>200 or any(ord(c)<32 or ord(c)==127 for c in n):raise ValueError('Memory store must be a bounded opaque name')
                        elif field=='pages':
                            if not isinstance(n,dict) or len(n)>200:raise ValueError('Track at most 200 memory store pages')
                            for name,page in n.items():
                                if not isinstance(name,str) or not 1<=len(name)<=200 or any(ord(c)<32 or ord(c)==127 for c in name):raise ValueError('Memory store must be a bounded opaque name')
                                if not isinstance(page,dict) or set(page)-{'offset','refresh_offset'} or any(type(offset) is not int or not 0<=offset<=10000000 for offset in page.values()):raise ValueError('Memory store page offsets must be nonnegative integers')
                        elif type(n) is not int or not 0<=n<=10000000:raise ValueError('Memory pagination offsets must be nonnegative integers')
                    value={**DEFAULTS['memory_cursor'],**config.get('memory_cursor',{}),**value}
                elif key=='folders':
                    if not isinstance(value,list) or len(value)>20: raise ValueError('Choose at most 20 folders')
                    roots=[]
                    for raw in value:
                        path=raw.get('path') if isinstance(raw,dict) else raw
                        if not isinstance(path,str) or not Path(path).expanduser().is_absolute(): raise ValueError('Choose an absolute folder path')
                        p=Path(path).expanduser()
                        if p.is_symlink() or not p.is_dir(): raise ValueError('Chosen folder is unavailable or a symlink')
                        resolved=p.resolve()
                        if resolved in (Path('/'),Path.home(),Path('/Users'),Path('/System'),Path('/Library'),Path('/private')) or any(x.startswith('.') or x.casefold() in EXCLUDED_DIRS for x in resolved.parts[1:]): raise ValueError('Choose a specific non-sensitive document folder')
                        if any(part.is_symlink() for part in (p,*p.parents)): raise ValueError('Folder path must not traverse symlinks')
                        if str(resolved) not in roots: roots.append(str(resolved))
                    value=roots
                config[key]=value
            self._save(db,'config',config)
            if not config['memories']:
                self._archive_items(db,[item for item in self.store._list(db,ITEM) if self._native_memory(item)],'Native memory source is switched off')
            return config

    @staticmethod
    def _native_memory(item):
        return item.get('origin',{}).get('source_type')=='native_memory'

    @staticmethod
    def _generated_session(item):
        return item.get('kind')=='session' and bool(GENERATED_SESSION_KEY.fullmatch(item.get('key','')))

    def _source_allowed(self, item, config):
        from .source_focus import exclusion_reason
        return not exclusion_reason(item,config) and not self._generated_session(item) and (config['memories'] or not self._native_memory(item))

    def _archive_items(self, db, items, reason):
        """Withdraw only derivative snapshots, inside the caller's transaction."""
        at=now();pending=self._setting(db,'pending',{});archived=[]
        for prior in items:
            if prior.get('status')=='archived':continue
            row=copy.deepcopy(prior)
            value={k:row.get(k) for k in ('key','title','kind','url','revision','origin')}
            value.update(text=row['versions'][-1].get('text',''),status='archived')
            value['hash']=_hash(value['text']);value['fingerprint']=_hash(value)
            version={k:v for k,v in value.items() if k not in ('key','title','kind','status')}
            version.update(version=len(row['versions'])+1,captured=at)
            row.update({k:v for k,v in value.items() if k!='text'})
            row.update(updated=at,last_seen=at,cluster_ids=[],scope_archived_reason=reason)
            row['versions'].append(version);self.store._put(db,ITEM,row)
            pending[row['id']]='archived';archived.append(row)
        ids={row['id'] for row in archived}
        if ids:
            for cluster in self.store._list(db,CLUSTER):
                if ids.intersection(cluster.get('item_ids',[])):
                    cluster.update(item_ids=[i for i in cluster['item_ids'] if i not in ids],status='needs_refresh',stale_reason=reason,updated=at)
                    self.store._put(db,CLUSTER,cluster)
            for link in self.store._list(db,LINK):
                if ids.intersection(link.get('evidence_ids',[])):
                    link.update(status='needs_refresh',stale_reason=reason,invalidated_at=at,updated=at)
                    self.store._put(db,LINK,link)
            self._save(db,'pending',pending)
        return {'items':[self._public_item(row) for row in archived],
                'counts':{k:len(archived) if k=='archived' else 0 for k in COUNTS},'coverage':[]}

    def reconcile_memory_scope(self):
        with self.store.db() as db:
            selected=[] if self._config(db)['memories'] else [item for item in self.store._list(db,ITEM) if self._native_memory(item)]
            return self._archive_items(db,selected,'Native memory source is switched off')

    def reconcile_generated_sources(self):
        with self.store.db() as db:
            return self._archive_items(db,[item for item in self.store._list(db,ITEM) if self._generated_session(item)],'Automatic knowledge-processing sessions are excluded as self-generated sources')

    def set_runtime(self, patch):
        if not isinstance(patch,dict) or len(json.dumps(patch,default=str))>50000: raise ValueError('Invalid runtime update')
        with self.store.db() as db:
            value={**self._setting(db,'runtime',{}),**patch};self._save(db,'runtime',value);return value

    @staticmethod
    def _public_item(item):
        latest=item['versions'][-1] if item.get('versions') else {}
        text=latest.get('text','')
        return {k:v for k,v in item.items() if k!='versions'} | {
            'version_count':len(item.get('versions',[])), 'excerpt':text[:500],
            'text':text[:2400], 'text_truncated':len(text)>2400}

    def state(self):
        with self.store.read() as db:
            items=self.store._list(db,ITEM); config=self._config(db)
            clusters=self.store._list(db,CLUSTER); links=self.store._list(db,LINK)
            current={item['id']:item for item in items}
            questions=[]
            for saved in self.store._list(db,'brain-question')[:100]:
                question=copy.deepcopy(saved)
                outdated=[]
                for ref in question.get('citations',[]):
                    ident=ref.get('id') if isinstance(ref,dict) else ref
                    item=current.get(ident)
                    if (not item or item.get('status')=='archived' or not self._source_allowed(item,config) or not isinstance(ref,dict)
                            or ref.get('fingerprint')!=item.get('fingerprint')
                            or ref.get('revision')!=item.get('revision')):
                        outdated.append(ident)
                question['evidence_current']=not outdated
                if outdated:
                    question['historical_status']=saved.get('status','completed')
                    question['status']='needs_refresh'
                    question['outdated_evidence_ids']=list(dict.fromkeys(outdated))
                    warning='Supporting sources changed; ask again to refresh this answer.'
                    question['gaps']=list(dict.fromkeys([*question.get('gaps',[]),warning]))
                questions.append(question)
            # An invalidated relationship remains auditable, but is not a current edge.
            public=[]
            for item in items:
                view=self._public_item(item)
                if config.get('economical'):
                    from .knowledge_quality import assess
                    view['quality']=assess(item)
                if not self._source_allowed(item,config):
                    view.update(status='archived',cluster_ids=[],excluded_from_analysis=True)
                public.append(view)
            from .knowledge_domains import domain_view,KIND as DOMAIN_KIND
            from .knowledge_quality import overview
            if config.get('economical'):
                useful={i['id'] for i in public if i.get('status')!='archived' and i.get('quality',{}).get('organize',True)}
                shown={c['id'] for c in clusters if useful.intersection(c.get('item_ids',[]))}
                shown.update(c.get('parent_id') for c in clusters if c['id'] in shown and c.get('parent_id'))
                clusters=[{**c,'navigation_hidden':c['id'] not in shown} for c in clusters]
            initiatives=self.store._list(db,'initiative')
            return {'config':config,'items':public,'domains':domain_view(clusters,self.store._list(db,DOMAIN_KIND)),
                    'evidence_counts':evidence_counts(
                        [i if self._source_allowed(i,config) else {**i,'status':'archived'} for i in items], clusters),
                    'initiatives':initiatives,
                    'initiative_status':initiative_counts(initiatives,self.store._list(db,'initiative-folder'),
                                                          self.store._list(db,'initiative-mapping'),clusters),
                    'quality':{**overview(public,clusters),'prepared':self._setting(db,'knowledge-preparation',{})},
                    'clusters':clusters,'links':links,
                    'reports':self.store._list(db,'brain-report')[:90],
                    'questions':questions,
                    'coverage':self._setting(db,'coverage',[]),
                    'runtime':{'status':'idle','phase':'Ready to gather knowledge',
                        'scope_notes':['Native artifact and session access uses the authenticated app. Daily background processing can work on captured snapshots; native refresh requires an authorized connection.'],
                        **self._setting(db,'runtime',{})}}

    def capture(self, data):
        if not isinstance(data,dict) or not isinstance(data.get('items',[]),list) or len(data.get('items',[]))>500: raise ValueError('Capture at most 500 items per request')
        locations=prepare_locations(data)
        coverage=data.get('coverage',[])
        if not isinstance(coverage,list) or len(coverage)>100 or len(json.dumps(coverage,default=str))>100000: raise ValueError('Invalid capture coverage')
        prepared=[]
        for raw in data.get('items',[]):
            if not isinstance(raw,dict): raise ValueError('Knowledge items must be objects')
            key=_text(raw.get('key',''),'Source identity',500,required=True)
            status=raw.get('status','active')
            if status not in ('active','stale','archived','withdrawn','missing'): raise ValueError('Invalid source status')
            text=raw.get('text','')
            if not isinstance(text,str) or len(text)>200000 or '\0' in text: raise ValueError('Source text exceeds bounded text capture')
            if raw.get('format')=='html' or raw.get('media_type')=='html': text=readable_html(text)
            revision=raw.get('revision')
            if not isinstance(revision,(str,int,type(None))) or isinstance(revision,bool): raise ValueError('Source revision must be a version string or integer')
            item={'key':key,'title':_text(raw.get('title') or 'Untitled knowledge','Source title',300),
                  'kind':_text(raw.get('kind') or 'note','Source kind',80), 'url':_url(raw.get('url','')),
                  'revision':revision,'origin':_origin(raw.get('origin',{})), 'text':text,
                  'status':'archived' if status in ('archived','withdrawn','missing') else 'active'}
            if self._native_memory(item):item['kind']='memory'
            item['hash']=_hash(text);item['fingerprint']=_hash({k:v for k,v in item.items() if k not in ('fingerprint',)})
            prepared.append(item)
        if len({p['key'] for p in prepared}) != len(prepared): raise ValueError('Duplicate source identities in one capture')
        counts={k:0 for k in COUNTS}; touched=[]; at=now();ignored=0;locations_updated=0;locations_skipped=0
        with self.store.db() as db:
            config=self._config(db)
            withdrawn=self._archive_items(db,[item for item in self.store._list(db,ITEM) if not self._source_allowed(item,config)],'Source is outside the current knowledge scope')
            counts.update(withdrawn['counts']);touched.extend(withdrawn['items'])
            pending=self._setting(db,'pending',{})
            for value in prepared:
                ident='bi_'+_hash(value['key'])[:24]
                try: prior=self.store._get(db,ITEM,ident)
                except ValueError: prior=None
                if value['status']!='archived' and (not self._source_allowed(value,config) or (prior and not self._source_allowed(prior,config))):
                    ignored+=1;continue
                if prior and prior.get('fingerprint')==value['fingerprint']:
                    counts['unchanged']+=1; touched.append(self._public_item(prior))
                    pending.setdefault(ident,'unchanged');continue
                archived=value['status']=='archived'
                change='archived' if archived else 'updated' if prior else 'new'
                row=copy.deepcopy(prior) if prior else {'id':ident,'created':at,'versions':[],'cluster_ids':[]}
                version={k:v for k,v in value.items() if k not in ('key','title','kind','status')}
                version.update(version=len(row['versions'])+1,captured=at)
                row.update({k:v for k,v in value.items() if k!='text'})
                row.update(updated=at,last_seen=at,status='archived' if archived else 'stale' if prior else 'active')
                if not archived:row.pop('scope_archived_reason',None)
                row['versions'].append(version)
                if archived:row['cluster_ids']=[]
                self.store._put(db,ITEM,row); touched.append(self._public_item(row));counts[change]+=1
                if pending.get(ident)!='new' or archived: pending[ident]=change
                for cluster in self.store._list(db,CLUSTER):
                    if ident in cluster.get('item_ids',[]):
                        cluster['status']='needs_refresh';cluster['stale_reason']='Source revision changed or was withdrawn'
                        if archived: cluster['item_ids']=[i for i in cluster['item_ids'] if i!=ident]
                        self.store._put(db,CLUSTER,cluster)
                for link in self.store._list(db,LINK):
                    if ident in link.get('evidence_ids',[]):
                        link.update(status='needs_refresh',invalidated_at=at,stale_reason='Supporting source revision changed or was withdrawn')
                        self.store._put(db,LINK,link)
            self._save(db,'pending',pending)
            relocated={}
            for patch in locations:
                ident='bi_'+_hash(patch['key'])[:24]
                try:row=self.store._get(db,ITEM,ident)
                except ValueError:
                    locations_skipped+=1;continue
                if (row.get('kind')!='artifact' or row.get('status')=='archived' or not self._source_allowed(row,config)
                        or str(row.get('revision') or '')!=patch['revision']):
                    locations_skipped+=1;continue
                if row.get('location')==patch['location']:continue
                row['location']=patch['location']
                row.setdefault('location_history',[]).append({'observed_at':at,'location':patch['location']})
                self.store._put(db,ITEM,row);relocated[ident]=row;locations_updated+=1
            if relocated:
                touched=[self._public_item(relocated[v['id']]) if v['id'] in relocated else v for v in touched]
            if locations_skipped:
                coverage=[{**c,'status':'partial','conflicts':locations_skipped,
                           'detail':'Some library positions changed during capture. Refresh sources again.'}
                          if c.get('source')=='Artifact folders' else c for c in coverage]
            if coverage:
                def coverage_key(c):
                    return (str(c.get('source',c.get('kind','unknown'))),str(c.get('path',''))) if isinstance(c,dict) else ('unknown',str(c))
                merged={coverage_key(c):c for c in self._setting(db,'coverage',[])}
                merged.update({coverage_key(c):{**c,'observed_at':at} for c in coverage if isinstance(c,dict)})
                self._save(db,'coverage',list(merged.values())[-100:])
        return {'items':touched,'counts':counts,'coverage':coverage,'ignored':ignored,
                'locations_updated':locations_updated,'locations_skipped':locations_skipped}

    def import_existing(self):
        """Bring current app-owned snapshots forward, retaining their provenance."""
        from .brain_legacy import existing_snapshots
        generated=self.reconcile_generated_sources();memory=self.reconcile_memory_scope()
        batch=existing_snapshots(self.store)
        current_ids={i.get('origin',{}).get('legacy_source_id') for i in batch}
        with self.store.db() as db:prior_items=self.store._list(db,ITEM)
        by_key={x['key']:x for x in prior_items}
        # A current native/browser capture supersedes a saved legacy snapshot.
        # Migration must never roll a live source back on the next daily run.
        batch=[item for item in batch if item['key'] not in by_key
               or by_key[item['key']].get('origin',{}).get('legacy_source_id')]
        # Only this adapter's own imports are withdrawn when an old selection is
        # no longer current. Browser captures and independent files are untouched.
        for prior in prior_items:
            legacy=prior.get('origin',{}).get('legacy_source_id')
            if legacy and legacy not in current_ids and prior.get('status')!='archived':
                batch.append({k:prior.get(k) for k in ('key','title','kind','url','revision','origin')} |
                             {'text':prior['versions'][-1]['text'],'status':'archived'})
        counts={k:generated['counts'][k]+memory['counts'][k] for k in COUNTS}
        for start in range(0,len(batch),500):
            result=self.capture({'items':batch[start:start+500]})
            for k in counts:counts[k]+=result['counts'][k]
        return {'counts':counts,'items':len(batch)}

    def model_input(self, limit=40, *, include_current=False, max_characters=48000, item_ids=None):
        if type(limit) is not int or not 1<=limit<=200:raise ValueError('Choose 1–200 model input items')
        if type(max_characters) is not int or not 400<=max_characters<=1_000_000:raise ValueError('Choose a bounded model text allowance')
        with self.store.read() as db: rows=self.store._list(db,ITEM);config=self._config(db)
        candidates=[x for x in rows if x['status']!='archived' and self._source_allowed(x,config) and x['versions'][-1].get('text','').strip()
                    and (include_current or x.get('analyzed_fingerprint')!=x.get('fingerprint'))
                    and (item_ids is None or x['id'] in item_ids)]
        if config.get('economical'):
            from .knowledge_quality import eligible
            candidates=[x for x in candidates if eligible(x)]
        candidates.sort(key=lambda x:(x.get('analyzed_at',''),x['created'],x['id']))
        if config.get('economical'):
            from .knowledge_quality import coherent_candidates
            with self.store.read() as db:clusters=self.store._list(db,CLUSTER)
            candidates=coherent_candidates(candidates,clusters)
        selected=[];remaining=max_characters
        for row in candidates[:limit]:
            text=row['versions'][-1]['text']; take=min(6000,max(400,remaining//max(1,min(limit,len(candidates))-len(selected))))
            if remaining<400:break
            excerpt=text[:take];remaining-=len(excerpt)
            selected.append({k:row.get(k) for k in ('id','key','title','kind','url','revision','hash','fingerprint','origin','cluster_ids')} |
                            {'text':excerpt,'truncated':len(excerpt)<len(text),'characters_available':len(text)})
        return selected

    def apply_analysis(self, result, input_items):
        """Validate, then transactionally merge a semantic batch into the graph."""
        if not isinstance(result,dict) or not isinstance(input_items,list) or not input_items or len(input_items)>200 or any(not isinstance(x,dict) or not isinstance(x.get('id'),str) for x in input_items): raise ValueError('Analysis requires frozen input evidence')
        if len({x.get('id') for x in input_items})!=len(input_items):raise ValueError('Duplicate frozen input identifiers')
        raw_clusters=result.get('clusters',[]);raw_links=result.get('links',[])
        if not isinstance(raw_clusters,list) or len(raw_clusters)>200 or not isinstance(raw_links,list) or len(raw_links)>500:raise ValueError('Analysis graph exceeds bounded size')
        summary=_text(result.get('summary',''),'Analysis summary',12000)
        gaps=result.get('gaps',[])
        if not isinstance(gaps,list) or len(gaps)>100 or any(not isinstance(g,str) or len(g)>3000 for g in gaps):raise ValueError('Invalid analysis gaps')
        batch_ids={x['id'] for x in input_items};at=now();counts={k:0 for k in COUNTS}
        with self.store.db() as db:
            items={x['id']:x for x in self.store._list(db,ITEM)}
            config=self._config(db)
            for frozen in input_items:
                current=items.get(frozen['id'])
                if not current or current['status']=='archived' or not self._source_allowed(current,config) or current.get('fingerprint')!=frozen.get('fingerprint') or current.get('hash')!=frozen.get('hash'):
                    raise ValueError('Source evidence changed; capture and analyze current revisions')
            old_clusters={x['key']:x for x in self.store._list(db,CLUSTER)}
            all_clusters=copy.deepcopy(old_clusters);updates={};covered=set();assigned={}
            dispositions=result.get('dispositions',[])
            if not isinstance(dispositions,list) or len(dispositions)>len(input_items):raise ValueError('Invalid content dispositions')
            frozen_by_id={i['id']:i for i in input_items};decisions={}
            dropped_dispositions=0;dropped_conflicts=0
            for decision in dispositions:
              try:
                if not isinstance(decision,dict):raise ValueError('Disposition must be an object')
                ident=decision.get('id');role=decision.get('role')
                if ident not in batch_ids or ident in decisions:raise ValueError('Disposition requires one exact supplied ID')
                if role not in ('history','preference','incidental','uncertain'):raise ValueError('Invalid semantic content role')
                reason=_text(decision.get('reason',''),'Content reason',1000,required=True)
                quote=_text(decision.get('quote',''),'Source quote',300,required=True)
                if quote not in frozen_by_id[ident].get('text',''):raise ValueError('Disposition quote is absent from supplied evidence')
                if role=='incidental' and (frozen_by_id[ident].get('truncated') or frozen_by_id[ident].get('origin',{}).get('truncated')):raise ValueError('Cannot archive an incompletely assessed source')
                decisions[ident]={'role':role,'reason':reason,'quote':quote,'fingerprint':items[ident]['fingerprint'],'at':at}
                covered.add(ident)
              except ValueError:
                # Never repaired or guessed: the item simply stays pending.
                dropped_dispositions+=1
            if dropped_dispositions:gaps=[*gaps,f'{dropped_dispositions} content tag(s) were dropped because their quote or ID did not match; those items stay pending.']
            for raw in raw_clusters:
                if not isinstance(raw,dict):raise ValueError('Clusters must be objects')
                key=_text(raw.get('key',''),'Cluster key',120,required=True)
                if key in updates:raise ValueError('Duplicate cluster key')
                parent=raw.get('parent_key')
                if parent is not None:parent=_text(parent,'Parent cluster key',120,required=True)
                ids=_strings(raw.get('item_ids',[]),'Cluster evidence',200)
                if not ids or set(ids)-batch_ids:raise ValueError('Cluster requires evidence from this frozen analysis batch')
                conflict=set(ids)&set(decisions)
                if conflict:
                    # The AI both grouped an item as knowledge and tagged it as
                    # context-only. Keep it as knowledge; drop only the tag.
                    for ident in conflict:decisions.pop(ident,None)
                    dropped_conflicts+=len(conflict)
                covered.update(ids)
                assigned[key]=ids
                prior=old_clusters.get(key,{})
                subject_type=raw.get('subject_type',prior.get('subject_type','unclassified'))
                if subject_type not in ('technical','process','research','strategy','philosophy','operations','mixed','unclassified'):
                    raise ValueError('Unknown cluster subject type')
                value={**prior,'id':prior.get('id') or 'bc_'+_hash(key)[:24],'key':key,
                       'title':_text(raw.get('title',''),'Cluster title',200,required=True),
                       'summary':_text(raw.get('summary',''),'Cluster summary',12000),
                       'subject_type':subject_type,
                       'parent_key':parent,'status':'active','score_meaning':'Proposed semantic grouping; not factual verification'}
                updates[key]=value;all_clusters[key]=value
            if dropped_conflicts:gaps=[*gaps,f"{dropped_conflicts} item(s) were both grouped and tagged; they were kept as knowledge."]
            # An omitted input remains pending, keeping its old assignments until
            # the model actually reclassifies it. This also keeps both directions
            # of item/cluster membership consistent across partial responses.
            for key,value in updates.items():
                prior=old_clusters.get(key,{})
                value['item_ids']=list(dict.fromkeys([x for x in prior.get('item_ids',[]) if x not in covered and items.get(x,{}).get('status')!='archived']+assigned[key]))
                if any(items[i].get('analyzed_fingerprint')!=items[i].get('fingerprint') for i in value['item_ids'] if i not in covered):
                    value.update(status='needs_refresh',stale_reason='Some source revisions still await semantic analysis')
                else:value.pop('stale_reason',None)
                # Every summary change keeps the preceding semantic description.
                comparable=lambda x:{k:x.get(k) for k in ('title','summary','subject_type','parent_key','item_ids','status')}
                if comparable(value)!=comparable(prior):
                    value['history']=[*prior.get('history',[]),{k:prior.get(k) for k in ('title','summary','subject_type','parent_key','item_ids','updated')} ] if prior else []
                    value['updated']=at;value.setdefault('created',at);counts['clusters']+=1
                else:value['updated']=prior.get('updated',at)
            # Remove reclassified batch membership from old clusters omitted by the model.
            for key,prior in old_clusters.items():
                if key in updates:continue
                members=[x for x in prior.get('item_ids',[]) if x not in covered]
                if members!=prior.get('item_ids',[]):
                    value={**prior,'item_ids':members,'updated':at,'status':'needs_refresh',
                           'history':[*prior.get('history',[]),{k:prior.get(k) for k in ('title','summary','subject_type','parent_key','item_ids','updated')}],
                           'stale_reason':'Batch evidence was assigned to other clusters'}
                    updates[key]=value;all_clusters[key]=value;counts['clusters']+=1
            for key,c in all_clusters.items():
                parent=c.get('parent_key')
                if parent is not None and parent not in all_clusters:raise ValueError('Unknown parent cluster')
                seen={key};depth=1
                while parent is not None:
                    if parent in seen:raise ValueError('Cluster hierarchy contains a cycle')
                    seen.add(parent);depth+=1
                    if depth>2:raise ValueError('Clusters support only two levels: clusters and subclusters')
                    parent=all_clusters[parent].get('parent_key')
            for c in all_clusters.values():c['parent_id']=all_clusters[c['parent_key']]['id'] if c.get('parent_key') else None
            links=[];seen_links=set();dropped_links=0
            # A proposed connection is optional. One that fails its evidence
            # checks is dropped and reported; it never fails the whole pass and
            # is never repaired, remapped or invented. Clusters stay strict.
            for raw in raw_links:
              try:
                if not isinstance(raw,dict):raise ValueError('Cross-links must be objects')
                a=raw.get('from_key');b=raw.get('to_key');kind=raw.get('type','related')
                if not isinstance(a,str) or not isinstance(b,str) or not isinstance(kind,str):raise ValueError('Relationship keys and type must be text')
                if a not in all_clusters or b not in all_clusters or a==b:raise ValueError('Cross-link endpoints must be distinct known clusters')
                if kind not in LINK_TYPES:raise ValueError('Unknown cross-cluster relationship type')
                score=raw.get('score')
                if isinstance(score,bool) or not isinstance(score,(float,int)) or not math.isfinite(score) or not 0<=score<=1:raise ValueError('Relationship relevance score must be between 0 and 1')
                evidence=_strings(raw.get('evidence_ids',[]),'Relationship evidence',200)
                if not evidence or set(evidence)-batch_ids:raise ValueError('Relationship needs evidence from this exact frozen batch')
                if set(evidence)-set(all_clusters[a]['item_ids']+all_clusters[b]['item_ids']):raise ValueError('Relationship evidence must support its endpoint clusters')
                ident='bl_'+_hash([all_clusters[a]['id'],all_clusters[b]['id'],kind])[:24]
                if ident in seen_links:raise ValueError('Duplicate cross-cluster relationship')
                seen_links.add(ident)
                links.append({'id':ident,'from_id':all_clusters[a]['id'],'to_id':all_clusters[b]['id'],
                              'from_key':a,'to_key':b,'type':kind,'score':float(score),
                              'reason':_text(raw.get('reason',''),'Relationship explanation',4000,required=True),
                              'evidence_ids':evidence,'evidence_hashes':{i:items[i]['fingerprint'] for i in evidence},
                              'status':'active','score_meaning':'Semantic relationship relevance, not probability of factual truth'})
              except ValueError:
                dropped_links+=1
            if dropped_links:gaps=[*gaps,f'{dropped_links} proposed connection(s) were dropped because their evidence did not support both subjects.']
            old_links={x['id']:x for x in self.store._list(db,LINK)}
            # Retain previous links not touched by this batch. Replaced evidence links
            # remain available as stale history rather than silently disappearing.
            for ident,old in old_links.items():
                if ident not in seen_links and set(old.get('evidence_ids',[])) & covered and old.get('status')=='active':
                    value={**old,'status':'needs_refresh','stale_reason':'This analysis did not renew the relationship','updated':at}
                    self.store._put(db,LINK,value)
            for link in links:
                prior=old_links.get(link['id'],{})
                comparable=lambda x:{k:v for k,v in x.items() if k not in ('created','updated','history','invalidated_at','stale_reason')}
                if comparable(link)!=comparable(prior):
                    link['history']=[*prior.get('history',[]),{k:prior.get(k) for k in ('score','reason','evidence_ids','evidence_hashes','updated')}] if prior else []
                    link['updated']=at;link['created']=prior.get('created',at);counts['links']+=1
                else:link={**prior,**link}
                self.store._put(db,LINK,link)
            for c in updates.values():
                c['parent_id']=all_clusters[c['parent_key']]['id'] if c.get('parent_key') else None
                self.store._put(db,CLUSTER,c)
            for ident in covered:
                item=items[ident];item['cluster_ids']=[c['id'] for c in all_clusters.values() if ident in c.get('item_ids',[])]
                if ident in decisions:item['semantic_disposition']=decisions[ident]
                item.update(status='active',analyzed_at=at,analyzed_fingerprint=item['fingerprint']);self.store._put(db,ITEM,item)
            useless=[items[i] for i,d in decisions.items() if d['role']=='incidental']
            if useless:self._archive_items(db,useless,'AI assessed complete supplied content as incidental; original retained')
            omitted=batch_ids-covered
            if omitted:gaps=[*gaps,f'{len(omitted)} supplied items were not assigned to a cluster and remain pending analysis.']
            pending_graph=self._setting(db,'pending-graph',{'clusters':0,'links':0})
            for k in pending_graph:pending_graph[k]+=counts[k]
            self._save(db,'pending-graph',pending_graph)
        return {'counts':counts,'summary':summary,'gaps':gaps,'covered_ids':sorted(covered),
                'clusters':list(updates.values()),'links':links}

    def report(self, summary='', counts=None, gaps=None, status='completed', **extra):
        # Persisted capture and graph deltas are authoritative. Caller counters
        # are validated for compatibility, but cannot manufacture improvements.
        with self.store.db() as db:
            pending=self._setting(db,'pending',{});graph=self._setting(db,'pending-graph',{})
            actual={k:sum(v==k for v in pending.values()) for k in COUNTS}
            actual.update({k:int(graph.get(k,0)) for k in ('clusters','links')})
            if counts is not None:
                if not isinstance(counts,dict) or any(k not in COUNTS or type(v) is not int or v<0 for k,v in counts.items()):raise ValueError('Report counts must be computed nonnegative deltas')
            value={'id':uid(),'at':now(),'status':_text(status,'Report status',60),
                   'summary':_text(summary,'Report summary',12000),'counts':actual,
                   'gaps':[str(x)[:3000] for x in (gaps or [])[:100]],
                   'coverage':self._setting(db,'coverage',[]),**{k:v for k,v in extra.items() if k in ('mode','model','provider','duration_seconds')}}
            self.store._put(db,'brain-report',value)
            if status in ('completed','partial'):
                self._save(db,'pending',{});self._save(db,'pending-graph',{'clusters':0,'links':0})
            return value

    def save_question(self, question='', answer='', citations=None, gaps=None, status='completed', id=None, **extra):
        if isinstance(question,dict):
            values=question;return self.save_question(**values)
        question=_text(question,'Question',4000,required=True);answer=_text(answer,'Answer',40000)
        refs=citations or []
        if not isinstance(refs,list) or len(refs)>100:raise ValueError('Invalid answer citations')
        with self.store.db() as db:
            items={x['id']:x for x in self.store._list(db,ITEM)}; normalized=[]
            config=self._config(db)
            for ref in refs:
                ident=ref.get('id') if isinstance(ref,dict) else ref
                current=items.get(ident)
                if not current or current['status']=='archived' or not self._source_allowed(current,config):raise ValueError('Answer cites unknown or withdrawn evidence')
                if isinstance(ref,dict) and ref.get('fingerprint',current['fingerprint'])!=current['fingerprint']:raise ValueError('Answer evidence changed')
                if isinstance(ref,dict) and 'revision' in ref and ref['revision']!=current['revision']:raise ValueError('Answer evidence revision changed')
                normalized.append({'id':ident,'title':current['title'],'url':current.get('url',''),
                                   'revision':current['revision'],'fingerprint':current['fingerprint']})
            ident=_text(id or uid(),'Question identity',200,required=True)
            value={'id':ident,'at':now(),'question':question,'answer':answer,'citations':normalized,
                   'gaps':[str(x)[:3000] for x in (gaps or [])[:100]],'status':_text(status,'Question status',60),
                   **{k:v for k,v in extra.items() if k in ('model','provider','error','coverage','follows')}}
            # Sources worth opening: known, readable evidence only, at most three.
            recommended=[]
            for rec in (extra.get('recommended') or [])[:3]:
                current=items.get(rec.get('id') if isinstance(rec,dict) else None)
                if current and current['status']!='archived' and self._source_allowed(current,config) and rec['id'] not in {r['id'] for r in recommended}:
                    recommended.append({'id':rec['id'],'title':current['title'],'url':current.get('url',''),'kind':current.get('kind',''),'why':str(rec.get('why') or '')[:240]})
            if recommended: value['recommended']=recommended
            return self.store._put(db,'brain-question',value)

    def clean(self):
        """Refresh derivative validity only; never delete or merge originals.

        Stable capture identities already prevent duplicate records. Equal bodies
        from different original documents are not evidence of duplication.
        """
        warnings=[];at=now()
        generated=self.reconcile_generated_sources();memory=self.reconcile_memory_scope()
        with self.store.db() as db:
            items={x['id']:x for x in self.store._list(db,ITEM)}
            for link in self.store._list(db,LINK):
                invalid=[i for i in link.get('evidence_ids',[]) if i not in items
                         or items[i].get('status')=='archived'
                         or link.get('evidence_hashes',{}).get(i)!=items[i].get('fingerprint')]
                if invalid and link.get('status')=='active':
                    link.update(status='needs_refresh',updated=at,invalidated_at=at,
                                stale_reason='Cleaning found missing, withdrawn or revised supporting evidence')
                    self.store._put(db,LINK,link)
                if invalid:warnings.append('A relationship needs renewed source evidence: '+link['id'])
            for item in items.values():
                if item.get('status')=='stale':warnings.append('Source revision is waiting for semantic refresh: '+item['title'])
                if item.get('origin',{}).get('generation_url') or item.get('origin',{}).get('registry_id'):
                    warnings.append('Generated material retains its original registry; regeneration remains with its source application: '+item['title'])
            contradictory=[l for l in self.store._list(db,LINK) if l.get('type')=='contradicts' and l.get('status')=='active']
            if contradictory:warnings.append('Contradictory evidence is retained for review; no side was automatically treated as true.')
        return {'archived':generated['counts']['archived']+memory['counts']['archived'],'warnings':warnings[:100],
                'cleaning_scope':'Derived validity, selected source scope and exact capture identities only; original files and distinct user documents were retained.'}

    @staticmethod
    def _file_text(path, max_bytes):
        size=path.stat().st_size
        if size>max_bytes:raise ValueError('File exceeds this scan byte limit')
        if path.suffix.casefold() in OFFICE_EXTENSIONS:
            pieces=[];expanded=0
            with zipfile.ZipFile(path) as z:
                names=sorted(n for n in z.namelist() if n=='word/document.xml' or re.fullmatch(r'ppt/(slides|notesSlides)/[^/]+\.xml',n))
                for name in names[:500]:
                    info=z.getinfo(name);expanded+=info.file_size
                    if expanded>2000000:raise ValueError('Office document exceeds bounded text extraction')
                    root=ElementTree.fromstring(z.read(name));pieces.extend(x.text or '' for x in root.iter() if x.tag.rsplit('}',1)[-1]=='t')
            return '\n'.join(pieces)[:200000],size
        raw=path.read_bytes()
        if b'\0' in raw:raise ValueError('Binary document is not readable text')
        text=raw.decode('utf-8-sig')
        if path.suffix.casefold() in ('.html','.htm'):text=readable_html(text)
        return text[:200000],size

    def scan_folders(self, max_files=None, max_bytes=8_388_608):
        """Capture a bounded page from explicitly chosen roots; resume next page.

        Listing caps and the cursor are reported. A missing/unreadable file is a
        coverage gap, never permission to delete an original or infer it is false.
        """
        with self.store.db() as db:
            config=self._config(db);cursors=self._setting(db,'folder-cursors',{})
            root_index=self._setting(db,'folder-root-index',0)
        limit=max_files or config['max_items_per_run']
        if type(limit) is not int or not 1<=limit<=500 or type(max_bytes) is not int or not 1<=max_bytes<=32_000_000:raise ValueError('Invalid folder scan bounds')
        captured=[];coverage=[];budget=max_bytes
        roots=config['folders']
        if roots:
            root_index=int(root_index)%len(roots)
            roots=roots[root_index:]+roots[:root_index]
        for root in roots:
            base=Path(root);candidates=[];excluded=0;walked=0;listing_limited=False;errors=[]
            if not base.is_dir() or base.is_symlink() or str(base.resolve())!=root:
                coverage.append({'source':'folder','path':root,'status':'unavailable','error':'Configured folder is missing, inaccessible or became a symlink'});continue
            def failed(error):errors.append(str(error)[:400])
            for directory,dirs,files in os.walk(base,followlinks=False,onerror=failed):
                relative=Path(directory).relative_to(base)
                dirs[:]=sorted(d for d in dirs if not d.startswith('.') and d.casefold() not in EXCLUDED_DIRS and not (Path(directory)/d).is_symlink()) if len(relative.parts)<12 else []
                for name in sorted(files):
                    walked+=1;p=Path(directory)/name
                    if walked>10000:listing_limited=True;break
                    if name.startswith('.') or SENSITIVE_NAME.search(name) or p.is_symlink() or p.suffix.casefold() not in TEXT_EXTENSIONS|OFFICE_EXTENSIONS:excluded+=1;continue
                    candidates.append(p)
                    if len(candidates)>=5000:listing_limited=True;break
                if listing_limited:break
            candidates.sort(key=lambda p:str(p.relative_to(base)))
            cursor=cursors.get(root,'');after=[p for p in candidates if str(p.relative_to(base))>cursor]
            if not after:after=candidates;cursor=''
            visited=0;last=cursor;file_errors=[]
            for p in after:
                if len(captured)>=limit or budget<=0:break
                relative=str(p.relative_to(base));last=relative;visited+=1
                try:
                    if p.is_symlink() or not p.resolve().is_relative_to(base.resolve()):raise ValueError('File no longer belongs to the selected folder')
                    text,size=self._file_text(p,min(budget,2_000_000));budget-=size
                    captured.append({'key':'file:'+str(p),'title':relative,'kind':'file','text':text,
                                     'revision':str(p.stat().st_mtime_ns),'url':'',
                                     'origin':{'path':str(p),'folder':root,'source_type':'selected_folder','truncated':len(text)>=200000}})
                except (OSError,UnicodeError,ValueError,zipfile.BadZipFile,ElementTree.ParseError) as exc:
                    file_errors.append({'path':relative,'error':str(exc)[:400]})
                if visited>=limit:break
            remaining=max(0,len(after)-visited)
            cursors[root]=last if remaining else ''
            coverage.append({'source':'folder','path':root,'status':'partial' if remaining or listing_limited or errors or file_errors else 'ready',
                             'read':sum(x['origin']['folder']==root for x in captured),'remaining':remaining,
                             'excluded':excluded,'listing_limited':listing_limited,'errors':errors[:10]+file_errors[:10],
                             'cursor':cursors[root],'byte_budget_remaining':budget})
        result=self.capture({'items':captured,'coverage':coverage})
        with self.store.db() as db:
            self._save(db,'folder-cursors',cursors)
            if roots:self._save(db,'folder-root-index',(root_index+1)%len(roots))
        return result
