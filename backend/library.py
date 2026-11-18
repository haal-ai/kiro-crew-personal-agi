"""Relationship/provenance metadata over selected native material, not a second Knowledge engine."""
import json
import re
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit
from .store import now, uid

LIBRARY_SECTIONS = ('Explore','Connect','Ask','Consolidate','Reuse','Revisit','Clean up','Maintenance','Expose')

def question_coverage(value):
    """Keep connector status and source anchors, never feed transcript bodies."""
    fields=('artifacts','knowledge','memory','codeWork','conversations','audiovisual','truncated','feed','web','sourceId','originalUrl','folder','fileName')
    result={k:value[k] for k in fields if k in value and isinstance(value[k],(str,bool,int,type(None)))}
    if isinstance(value.get('feedReferences'),list):
        allowed=('id','sourceType','nativeId','kind','title','url','version','date','updated','scope','revision','evidenceLevel')
        result['feedReferences']=[{k:r[k] for k in allowed if k in r} for r in value['feedReferences'][:20] if isinstance(r,dict)]
    return result


class Library:
    def __init__(self, store): self.store=store

    def reference(self, data):
        """Explicitly accepted discovery reference; never readable source evidence."""
        ref=data.get('reference')
        if not isinstance(ref,dict): raise ValueError('Choose a discovery reference')
        url=str(ref.get('url',''))
        parsed=urlsplit(url)
        local=not parsed.scheme and not parsed.netloc and re.fullmatch(r'/(?:chat|artifacts/[A-Za-z0-9_-]+|presentation-forge)',parsed.path)
        remote=parsed.scheme in ('http','https') and parsed.hostname and not parsed.username and not parsed.password
        if not (local or remote) or '\\' in url or any(ord(c)<32 for c in url) or len(url)>2000:
            raise ValueError('Use an original Crew reference or an HTTP source link')
        key=str(ref.get('key',''))[:300]
        if not key: raise ValueError('Reference needs an identity')
        with self.store.db() as db:
            subject=self.store._get(db,'subject',data['id'])
            refs=subject.get('references',[])
            if data.get('remove'):
                refs=[r for r in refs if r['key']!=key]
            else:
                value={'key':key,'title':str(ref.get('title',''))[:200],'url':url,
                       'reason':str(ref.get('reason',''))[:2000],'kind':str(ref.get('sourceType','reference'))[:80],
                       'evidence_level':'reference_only_content_not_read','accepted':now()}
                refs=[r for r in refs if r['key']!=key]+[value]
                if len(refs)>100: raise ValueError('Topic reference limit reached')
            subject.update(references=refs,updated=now())
            return self.store._put(db,'subject',subject)

    def question(self,data):
        slot=str(data.get('slot',''))
        if not slot.startswith('personal-hub-question-') or not slot.replace('-','').isalnum() or len(slot)>150:
            raise ValueError('Invalid app-owned question conversation')
        with self.store.db() as db:
            refs=data.get('sources',[])[:12]
            for ref in refs:
                source=self.store._get(db,'source',ref['id'])
                if not self.store.citation_current(db,source,ref):raise ValueError('Question evidence changed; refresh before sending')
            record={'id':slot,'slot':slot,'subject_id':str(data.get('subject_id',''))[:100],
                'subject':str(data.get('subject',''))[:200],'question':str(data.get('question',''))[:1000],
                'template':str(data.get('template',''))[:100],'sources':refs,
                'coverage':question_coverage(data.get('coverage',{})),'created':now(),'state':'native_conversation_requested',
                'answer_location':'native_conversation_only','private':True}
            return self.store._put(db,'daily_question',record)

    def input(self,data=None):
        with self.store.db() as db:
            row=db.execute("SELECT body FROM settings WHERE id='library-input'").fetchone()
            prior=json.loads(row[0]) if row else {}
            if data is not None:
                clean={k:str(data.get(k,prior.get(k,'')))[:20000] for k in ('query','job','note')}
                if 'repository_scope' in prior: clean['repository_scope']=prior['repository_scope']
                if 'ui_navigation' in prior: clean['ui_navigation']=prior['ui_navigation']
                if 'repository_scope' in data:
                    scope=data['repository_scope']
                    if not isinstance(scope,dict) or set(scope)!={'version','selected_ids','excluded_ids'} or type(scope.get('version')) is not int or scope['version']!=1:
                        raise ValueError('repository_scope requires version1, selected_ids and excluded_ids')
                    value={'version':1}
                    for key,limit in (('selected_ids',5),('excluded_ids',200)):
                        ids=scope.get(key)
                        if not isinstance(ids,list) or len(ids)>limit or any(not isinstance(id,str) or re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,199}',id) is None for id in ids):
                            raise ValueError('repository_scope '+key+' requires at most '+str(limit)+' plain IDs (1–200 characters)')
                        value[key]=list(dict.fromkeys(ids))
                    if set(value['selected_ids']) & set(value['excluded_ids']):
                        raise ValueError('A repository cannot be both selected and excluded')
                    clean['repository_scope']=value
                if 'ui_navigation' in data:
                    navigation=data['ui_navigation']
                    if (not isinstance(navigation,dict)
                            or set(navigation)!={'version','section','subject_id','repository_query'}
                            or type(navigation.get('version')) is not int or navigation['version']!=1):
                        raise ValueError('ui_navigation requires version1, section, subject_id and repository_query')
                    section=navigation['section']
                    if not isinstance(section,str) or section not in LIBRARY_SECTIONS:
                        raise ValueError('ui_navigation section must be a current library section')
                    subject=navigation['subject_id']
                    if not isinstance(subject,str) or (subject and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,199}',subject) is None):
                        raise ValueError('ui_navigation subject_id must be empty or a plain ID (1–200 characters)')
                    if subject: self.store._get(db,'subject',subject)
                    query=navigation['repository_query']
                    if not isinstance(query,str) or len(query)>300 or any(c in query for c in '\r\n\v\f\x1c\x1d\x1e\x85\u2028\u2029\0'):
                        raise ValueError('ui_navigation repository_query must be empty or a single line of at most 300 characters')
                    clean['ui_navigation']={'version':1,'section':section,'subject_id':subject,'repository_query':query}
                db.execute("INSERT OR REPLACE INTO settings VALUES('library-input',?)",(json.dumps(clean),))
                return clean
            return prior

    def save(self, data):
        title=str(data.get('title','')).strip()[:200]
        if not title: raise ValueError('Give the subject a name')
        with self.store.db() as db:
            prior=self.store._get(db,'subject',data['id']) if data.get('id') else None
            ids=list(dict.fromkeys(data.get('sources',prior['sources'] if prior else [])))
            for id in ids:
                if self.store._get(db,'source',id)['withdrawn'] and id not in (prior['sources'] if prior else []):
                    raise ValueError('Withdrawn material cannot be newly linked')
            review=str(data.get('review_date',prior.get('review_date','') if prior else ''))
            if review: date.fromisoformat(review)
            subject={**(prior or {}),'id':prior['id'] if prior else uid(),'title':title,
                'purpose':str(data.get('purpose',prior.get('purpose','') if prior else ''))[:4000],
                'sources':ids,'review_date':review,'updated':now(),'private':True}
            scope=data.get('scope',subject.get('scope','personal'))
            if scope not in ('personal','project'):raise ValueError('Choose personal or project scope; global/sibling Memory is never selected')
            subject.update(scope=scope,project=str(data.get('project',subject.get('project','')))[:200])
            subject.setdefault('created',now())
            removed=set(prior['sources'] if prior else [])-set(ids)
            if removed:
                for run in self.store._list(db,'run'):
                    if run.get('subject_id')==subject['id'] and any(c['id'] in removed for c in run['sources']):
                        run.update(stale=True,status='needs_refresh',invalidated='Material unlinked from subject')
                        self.store._put(db,'run',run)
            self.store._put(db,'subject',subject)
            return subject

    def relate(self, data):
        with self.store.db() as db:
            a=self.store._get(db,'subject',data['from']);b=self.store._get(db,'subject',data['to'])
            if a['id']==b['id']:raise ValueError('Choose another subject')
            text=str(data.get('reason','')).strip()
            if not text:raise ValueError('Explain why these subjects are related')
            refs=data.get('citations',[])
            if not refs:raise ValueError('A relationship needs selected source evidence')
            for ref in refs:
                if ref['id'] not in a['sources']+b['sources']:raise ValueError('Relationship citation must belong to either subject')
                source=self.store._get(db,'source',ref['id'])
                if not self.store.citation_current(db,source,ref):raise ValueError('Use current active evidence')
                observations=[x for run in sorted(self.store._list(db,'exploration-run'),key=lambda r:r['created']) for x in run.get('sources',[]) if x.get('source_id')==ref['id']]
                if observations and (observations[-1].get('status') in ('missing','inaccessible','error') or observations[-1].get('linked_change')=='changed'):
                    raise ValueError('Refresh this source anchor/access before creating a supported relationship; access failure is not proof false')
            relation={'id':uid(),'from':a['id'],'to':b['id'],'reason':text[:4000],
                'citations':refs,'state':'proposed','created':now(),
                'relation_type':str(data.get('relation_type','related'))[:80],
                'scope':a.get('scope','personal'),'last_checked':now(),
                'provenance':{'source_anchors':refs,'origin_run':str(data.get('origin_run',''))[:150],
                              'verification':'current app-source anchors checked; not truth certification'}}
            return self.store._put(db,'relation',relation)

    def review_relation(self, id, action, rationale=''):
        from .relation_review import review_relation
        return review_relation(self.store, id, action, rationale)

    def view(self, query='', include_archived=False):
        state=self.store.state()
        with self.store.db() as db:
            subjects=self.store._list(db,'subject');relations=self.store._list(db,'relation')
            overlays={v['id']:v for v in self.store._list(db,'maintenance-visibility')}
            history=self.store._list(db,'maintenance-history')
            questions=self.store._list(db,'daily_question')
            exploration_configs={r['id']:r for r in self.store._list(db,'exploration-config')}
            explorations=self.store._list(db,'exploration-run')
            equivalents=self.store._list(db,'source-equivalence')
            from .topic_knowledge import TopicKnowledge
            knowledge=TopicKnowledge(self.store)
            knowledge_summaries={subject['id']:knowledge.summary(db,subject) for subject in subjects}
            for question in questions:
                clean=question_coverage(question.get('coverage',{}))
                if clean!=question.get('coverage',{}):
                    question['coverage']=clean
                    self.store._put(db,'daily_question',question)
        def archived(kind, record):return bool(overlays.get(kind+':'+record['id'],{}).get('archived'))
        archived_items=[{'kind':kind,'record':record,'archived':True}
                        for kind,records in (('subject',subjects),('relation',relations),('run',state['runs']),('proposal',state['proposals']))
                        for record in records if archived(kind,record)]
        def visible(kind, records):
            return [{**record,'archived':archived(kind,record)} for record in records
                    if include_archived or not archived(kind,record)]
        subjects=visible('subject',subjects);relations=visible('relation',relations)
        state['runs']=visible('run',state['runs']);state['proposals']=visible('proposal',state['proposals'])
        sources={s['id']:s for s in state['sources']}
        anchor_checks={}
        for observation_run in sorted(explorations,key=lambda r:r['created']):
            for observation in observation_run.get('sources',[]):
                if observation.get('source_id'):anchor_checks[observation['source_id']]=observation
        def current(ref):
            s=sources.get(ref['id'])
            check=anchor_checks.get(ref['id'])
            accessible=not check or check.get('status') in ('present','unknown') and check.get('linked_change') not in ('changed','missing','inaccessible','error')
            equivalent=bool(s and any(e['source_id']==s['id'] and e['from_version']==ref['version'] and e['to_version']==len(s['versions']) and e['hash']==s['versions'][-1]['hash'] for e in equivalents))
            available=bool(s and type(ref.get('version')) is int and 1<=ref['version']<=len(s['versions']) and s['versions'][ref['version']-1].get('snapshot_available',True) and s['versions'][-1].get('snapshot_available',True))
            return bool(s and available and not s['withdrawn'] and (ref['version']==len(s['versions']) or equivalent) and accessible)
        result=[]
        for subject in subjects:
            linked=[sources[i] for i in subject['sources'] if i in sources]
            runs=[r for r in state['runs'] if r.get('subject_id')==subject['id'] or any(c['id'] in subject['sources'] for c in r['sources'])]
            runs=[r if all(current(c) for c in r['sources']) else {**r,'stale':True,'status':'needs_refresh','invalidated':'Source revision/access requires verification; no claim was proven false'} for r in runs]
            runs=[{**r,'evidence_assessments':[e for e in equivalents if any(c['id']==e['source_id'] and c['version']==e['from_version'] for c in r['sources'])]} for r in runs]
            runs.sort(key=lambda r:r['updated'],reverse=True)
            propositions=[p for p in state['proposals'] if any(c['id'] in subject['sources'] for c in p['citations'])]
            edges=[{**r,'review_state':r['state'],'state':r['state'] if all(current(c) for c in r['citations']) else 'needs_refresh'} for r in relations if subject['id'] in (r['from'],r['to'])]
            syntheses=[r for r in runs if r['workflow']['id']=='consolidate' and r.get('subject_id')==subject['id'] and r['outputs']]
            adopted=next((r for r in syntheses if r['decision']=='approved' and not r['stale']),None)
            cues=[]
            for r in runs:
                if r['stale']:cues.append({'kind':'source_changed','reason':r.get('invalidated','Source changed')+' — '+r['workflow']['name'],'run':r['id'],'citations':r['sources']})
            for r in edges:
                if r['state']=='needs_refresh':cues.append({'kind':'relation_changed','reason':'Relationship evidence changed: '+r['reason'],'citations':r['citations']})
            for p in propositions:
                if p['state']!='superseded' and p['category'] in ('question','conflict'):
                    cues.append({'kind':p['category'],'reason':p['text'],'citations':p['citations']})
            if subject.get('review_date') and subject['review_date']<=date.today().isoformat():
                cues.append({'kind':'requested_review','reason':'Your requested review date: '+subject['review_date'],'citations':[]})
            if any(s['withdrawn'] for s in linked):cues.append({'kind':'removed','reason':'A linked source was withdrawn; it is excluded from future synthesis','citations':[]})
            tracked=exploration_configs.get(subject['id'],{})
            subject_explorations=sorted([r for r in explorations if r['subject_id']==subject['id'] and r.get('mode','explore')!='cleaning'],key=lambda r:r['created'],reverse=True)
            latest=subject_explorations[0] if subject_explorations else None
            if latest:
                for delta in latest.get('diff',[]):
                    if delta['change'] in ('changed_anchor','missing','inaccessible','error'):
                        cues.append({'kind':'tracked_'+delta['change'],'reason':delta['key']+' — '+delta['change']+' observed; anchor/access status is not truth certification','citations':[]})
            if tracked.get('track'):
                due=(datetime.fromisoformat(latest['created']).date()+timedelta(days=tracked.get('interval_days',7))) if latest else date.today()
                if due<=date.today():cues.append({'kind':'tracked_review','reason':'Your chosen subject review is due '+due.isoformat()+'; manual refresh available, native scheduling inactive','citations':[]})
            item={**subject,'materials':linked,'runs':runs,'propositions':propositions,'relations':edges,
                'knowledge_summary':knowledge_summaries[subject['id']],
                'exploration':{'tracking':tracked,'latest':latest},
                'syntheses':syntheses,'understanding':adopted,'revisit':cues,
                'evidence_levels':{'linked':len(linked),'text_extracted':sum(bool(s['versions'][-1]['text'].strip()) for s in linked if not s['withdrawn']),
                    'analysed':len({c['id'] for r in runs if not r['stale'] and r['outputs'] for c in r['sources']})}}
            # Search across subject, source text, people/actions, explanations and outputs.
            if not query.strip() or query.casefold() in json.dumps(item,ensure_ascii=False).casefold(): result.append(item)
        questions=[{**q,'needs_refresh':any(not current(c) for c in q.get('sources',[]))} for q in questions]
        questions.sort(key=lambda q:q['created'],reverse=True)
        return {'subjects':result,'sources':state['sources'],'workflows':state['workflows'],'runs':state['runs'],'daily_questions':questions,
                'archived_items':archived_items,'archive_history':history}

    def reviewed(self, id):
        with self.store.db() as db:
            s=self.store._get(db,'subject',id);s['reviewed_on']=now();s.setdefault('review_history',[]).append(s['reviewed_on'])
            return self.store._put(db,'subject',s)

    def native_output(self,data):
        with self.store.db() as db:
            subject=self.store._get(db,'subject',data['id'])
            subject.setdefault('native_exports',[]).append({'slug':str(data['slug'])[:200],
                'version':data.get('version'),'created':now(),'runs':data.get('runs',[])})
            return self.store._put(db,'subject',subject)

    def export(self, data):
        s=next((s for s in self.view()['subjects'] if s['id']==data['id']),None)
        if not s:raise ValueError('Unknown subject')
        # Exposure is explicit per output; memory excerpts are excluded entirely.
        chosen=set(data.get('runs',[]));out=[f"# {s['title']}","Private review export — nothing published.",s['purpose']]
        sources={m['id']:m for m in s['materials']}
        for r in s['runs']:
            if r['id'] not in chosen:continue
            if r['stale'] or not r['outputs']:raise ValueError('Stale/empty output cannot be exposed')
            if any(sources.get(c['id'],{}).get('kind')=='memory_excerpt' for c in r['sources']):
                raise ValueError('Private memory-derived output is excluded from exposure; prepare an output from shareable selected sources')
            out += [f"## {r['workflow']['name']} · {r['updated']} · {r['decision']}",r['outputs'][-1]['text']]
            out += ['### Selected source references']
            for c in r['sources']:
                m=sources[c['id']];v=m['versions'][c['version']-1]
                url=('/api/knowledge/items/'+str(v['native_id'])) if m['kind']=='knowledge_excerpt' and v.get('native_id') else v.get('url') or 'user-supplied note'
                out.append(f"- [S:{m['id']}@{c['version']}] {m['title']} — {url}; captured {v['captured']}")
        return {'name':s['title'],'content':'\n\n'.join(out),'private':True,'published':False}
