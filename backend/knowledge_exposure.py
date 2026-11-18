"""Same-account, selected read-only projection. Not external consumer access."""
import json
from .portable_knowledge import PortableKnowledge, INDEX_STATUS, MAX_BYTES, MAX_RECORDS, canonical, ids, strict_keys, projection, unresolved_history


class KnowledgeExposure:
    def __init__(self,store): self.store=store; self.portable=PortableKnowledge(store)

    def _config(self,db):
        row=db.execute("SELECT body FROM settings WHERE id='knowledge-exposure'").fetchone()
        return json.loads(row[0]) if row else {'version':1,'enabled':False,'subject_ids':[],'run_ids':[]}

    def status(self):
        with self.store.db() as db:
            return {**self._config(db),'collection_id':self.portable.collection(db),
                    'native_derived_index':INDEX_STATUS,'access':'authenticated_same_account_only'}

    def configure(self,data):
        strict_keys(data,{'version','enabled','subject_ids','run_ids'})
        if set(data)!={'version','enabled','subject_ids','run_ids'} or type(data['version']) is not int or data['version']!=1 or type(data['enabled']) is not bool:
            raise ValueError('Exposure requires version1, enabled and explicit subject_ids/run_ids')
        subjects=ids(data['subject_ids']); runs=ids(data['run_ids'])
        with self.store.db() as db:
            for id in subjects: self.store._get(db,'subject',id)
            for id in runs:
                run=self.store._get(db,'run',id)
                if run.get('subject_id') and run['subject_id'] not in subjects: raise ValueError('Selected run must belong to a selected subject')
            db.execute("INSERT OR REPLACE INTO settings VALUES('knowledge-exposure',?)",(json.dumps(data),))
            return {**data,'collection_id':self.portable.collection(db)}

    def read(self):
        with self.store.db() as db:
            config=self._config(db)
            if not config['enabled']: raise ValueError('Knowledge exposure is disabled')
            records=[]; sources={}; allowed=[]; withheld=[]
            def archived(kind,id):
                row=db.execute("SELECT body FROM records WHERE kind='maintenance-visibility' AND id=?",(kind+':'+id,)).fetchone()
                return bool(row and json.loads(row[0]).get('archived'))
            def current(ref):
                source=self.store._get(db,'source',ref['id'])
                return source.get('kind')!='memory_excerpt' and self.store.citation_current(db,source,ref)
            for id in config['subject_ids']:
                subject=self.store._get(db,'subject',id)
                # Subjects may contain free text derived from linked evidence.
                if archived('subject',id) or any(not current({'id':s,'version':len(self.store._get(db,'source',s)['versions'])}) for s in subject['sources']):
                    withheld.append({'kind':'subject','id':id,'reason':'archived_or_unavailable_private_evidence'}); continue
                allowed.append(id)
                # Do not disclose unselected output/history/connector metadata.
                records.append({'kind':'subject','body':{k:subject[k] for k in ('id','title','purpose','scope','project') if k in subject}})
            for id in config['run_ids']:
                run=self.store._get(db,'run',id)
                if (run.get('subject_id') and run['subject_id'] not in allowed) or archived('run',id) or run.get('stale') or not run.get('outputs') or run.get('decision')!='approved' or not all(current(r) for r in run['sources']):
                    withheld.append({'kind':'run','id':id,'reason':'not_current_approved_selected_output'}); continue
                records.append({'kind':'run','body':projection('run',run)})
                for ref in run['sources']:
                    source=self.store._get(db,'source',ref['id'])
                    sources[source['id']]=projection('source',source,False)
            for relation in self.store._list(db,'relation'):
                if relation['from'] not in allowed or relation['to'] not in allowed: continue
                if relation.get('state')!='accepted':
                    withheld.append({'kind':'relation','id':relation['id'],'reason':'relation_not_accepted'}); continue
                if archived('relation',relation['id']) or not all(current(c) for c in relation['citations']): continue
                records.append({'kind':'relation','body':projection('relation',relation)})
                for ref in relation['citations']:
                    source=self.store._get(db,'source',ref['id']); sources[source['id']]=projection('source',source,False)
            result={'collection_id':self.portable.collection(db),'records':records,'sources':list(sources.values()),
                    'coverage':{'withheld':withheld,'originals_fetched':False,'native_knowledge_queried':False,'access':'authenticated_same_account_only',
                                'unresolved_historical_references':unresolved_history({(r['kind'],r['body']['id']):r['body'] for r in records})}}
            if len(records)+len(sources)>MAX_RECORDS or len(canonical(result))>MAX_BYTES: raise ValueError('Exposure exceeds bound; narrow selection')
            return result
