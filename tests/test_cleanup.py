import copy
import tempfile
import unittest
from datetime import datetime,timezone,timedelta
from backend.store import Store
from backend.library import Library
from backend.cleanup import Cleanup

class CleanupTests(unittest.TestCase):
 def setUp(self):
    self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.s=Store(self.tmp.name);self.lib=Library(self.s)
    self.src=self.s.capture({'key':'original','kind':'artifact','slug':'native-original','artifact_version':3,'text':'Original evidence and completed project status','title':'Keep this original'})
    self.subject=self.lib.save({'title':'Cleanup study','sources':[self.src['id']]})
    self.ref={'id':self.src['id'],'version':1};self.time=datetime.now(timezone.utc);self.c=Cleanup(self.s,clock=lambda:self.time)
    self.a('configure',settings={'max_sources':30,'max_steps':10,'max_seconds':60})
 def a(self,operation,**data):return self.c.action({'subject_id':self.subject['id'],'operation':operation,**data})
 def put(self,kind,record):
    with self.s.db() as db:self.s._put(db,kind,record)
 def proposal(self,id,text='Claim',**extra):
    self.put('proposal',{'id':id,'text':text,'category':'constraint','state':'proposed','citations':[self.ref],**extra})
 def scan(self):
    r=self.a('start')['run']
    return self.a('scan',id=r['id'])['run']
 def test_superseded_conclusion_needs_explicit_linked_replacement(self):
    self.proposal('old',state='superseded');self.proposal('replacement',text='Revised conclusion')
    r=self.scan();old=next(c for c in r['cleanup_candidates'] if c['id']=='old')
    self.assertFalse(old['eligible']);self.assertEqual(old['usage'],'usage unknown')
    r=self.a('evidence',id=r['id'],candidate='proposal:old',evidence={'reason':'superseded','replacement_id':'replacement','review_reason':'Reviewed revised conclusion'})['run']
    old=next(c for c in r['cleanup_candidates'] if c['id']=='old');self.assertTrue(old['eligible']);self.assertEqual(old['classification'],'conclusion_superseded')
    self.assertEqual(old['evidence']['replacement_id'],'replacement')
 def test_exact_archive_restore_persist_and_original_equality(self):
    self.proposal('a');self.proposal('b');before=copy.deepcopy(self.s.state()['sources']);r=self.scan()
    duplicate=next(c for c in r['cleanup_candidates'] if c['eligible'])
    with self.assertRaises(ValueError):self.a('archive',id=r['id'],selected=['source:'+self.src['id']])
    self.a('archive',id=r['id'],selected=[duplicate['key']]);self.c=Cleanup(Store(self.tmp.name),clock=lambda:self.time)
    found=self.a('archived',query='Claim');self.assertEqual(len(found['items']),1);self.assertTrue(found['history'][-1]['at'])
    self.assertEqual(found['history'][-1]['reason'],'duplicate_unreferenced')
    self.a('restore',kind='proposal',item_id=duplicate['id']);self.assertFalse(self.a('archived')['items'])
    self.assertEqual(self.s.state()['sources'],before)
 def test_current_adopted_understanding_and_live_cited_evidence_protected(self):
    self.proposal('cited');self.proposal('copy')
    self.put('run',{'id':'live','subject_id':self.subject['id'],'workflow':{'id':'consolidate','name':'Live understanding'},'decision':'approved','state':'approved','stale':False,'status':'approved','sources':[self.ref],'citations':[{'id':'copy','version':1}],'outputs':[{'text':'Current conclusion'}]})
    r=self.scan();protected={c['id']:c for c in r['cleanup_candidates']}
    self.assertFalse(protected['copy']['eligible']);self.assertIn('citation',protected['copy']['protection'])
    self.assertFalse(protected['live']['eligible']);self.assertIn('adopted',protected['live']['protection'])
 def test_expired_status_requires_dated_current_evidence_and_cannot_expire_fact(self):
    self.proposal('status',text='Project temporarily active',category='action',state='approved');self.proposal('fact',text='Persistent technical evidence')
    r=self.scan();e={'reason':'expired_status','expired':True,'verified_at':self.time.isoformat(),'verification':'Reviewed dated completion note','citations':[self.ref]}
    r=self.a('evidence',id=r['id'],candidate='proposal:status',evidence=e)['run']
    self.assertTrue(next(c for c in r['cleanup_candidates'] if c['id']=='status')['eligible'])
    self.a('archive',id=r['id'],selected=['proposal:status']);self.a('restore',kind='proposal',item_id='status')
    r=self.a('evidence',id=r['id'],candidate='proposal:fact',evidence=e)['run']
    fact=next(c for c in r['cleanup_candidates'] if c['id']=='fact');self.assertFalse(fact['eligible']);self.assertEqual(fact['reason'],'not_temporary_status')
    e['verified_at']=(self.time+timedelta(days=1)).isoformat()
    r=self.a('evidence',id=r['id'],candidate='proposal:status',evidence=e)['run']
    self.assertFalse(next(c for c in r['cleanup_candidates'] if c['id']=='status')['eligible'])
 def test_changed_candidate_blocks_bulk_before_any_archive(self):
    for id in ('a','b','c'):self.proposal(id)
    r=self.scan();eligible=[c for c in r['cleanup_candidates'] if c['eligible']]
    self.proposal(eligible[-1]['id'],text='Changed after preview')
    with self.assertRaises(ValueError):self.a('archive',id=r['id'],selected=[c['key'] for c in eligible])
    self.assertFalse(self.a('archived')['items'])
 def test_old_age_and_missing_usage_do_not_qualify_and_budget_resume_is_retained(self):
    for n in range(7):self.proposal(str(n),text='Distinct claim '+str(n),created='2001-01-01')
    self.a('configure',settings={'max_sources':2,'max_steps':1})
    r=self.scan();self.assertEqual(len(r['sources']),2);self.assertFalse(any(c['eligible'] for c in r['cleanup_candidates']))
    self.assertTrue(all(c['usage']=='usage unknown' for c in r['cleanup_candidates']))
    self.c=Cleanup(Store(self.tmp.name),clock=lambda:self.time)
    self.assertEqual(self.a('view')['runs'][0]['steps_used'],1)
    with self.assertRaises(ValueError):self.a('resume',id=r['id'])
 def test_replacement_revalidated_after_preview(self):
    self.proposal('old',state='superseded');self.proposal('replacement',text='New conclusion')
    r=self.scan();self.a('evidence',id=r['id'],candidate='proposal:old',evidence={'reason':'superseded','replacement_id':'replacement','review_reason':'Reviewed replacement'})
    self.proposal('replacement',text='New conclusion',state='superseded')
    with self.assertRaises(ValueError):self.a('archive',id=r['id'],selected=['proposal:old'])
    self.assertFalse(self.a('archived')['items'])
 def test_local_stop_and_resume_keep_cursor_budget_and_do_not_mark_knowledge_refreshed(self):
    for n in range(7):self.proposal(str(n),text='Scoped claim '+str(n))
    r=self.scan();self.assertEqual(len(r['sources']),5);self.assertEqual(r['steps_used'],1)
    self.a('stop',id=r['id']);self.c=Cleanup(Store(self.tmp.name),clock=lambda:self.time)
    self.a('resume',id=r['id']);r=self.a('scan',id=r['id'])['run']
    self.assertEqual(len(r['sources']),7);self.assertEqual(r['steps_used'],2);self.assertEqual(r['state'],'completed')
    subject=next(s for s in self.lib.view()['subjects'] if s['id']==self.subject['id'])
    self.assertIsNone(subject['exploration']['latest'])
