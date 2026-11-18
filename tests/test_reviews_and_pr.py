import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from backend.store import Store
from backend import repo_export


class IndependentReviewsAndPRTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.store=Store(self.temp.name)
        self.s=self.store.capture({'text':'Preserve originals. Retention is unresolved.','title':'Evidence'})
        self.ref={'id':self.s['id'],'version':1};self.cite=f"[S:{self.s['id']}@1]"

    def start(self,**extra):
        return self.store.start({'sources':[self.s['id']],'principles':'Do not turn assumptions into facts.','reviewer_models':['model-a[low]','model-b[low]'],**extra})

    def complete(self,run,text=None,**extra):
        return self.store.complete_stage(run['id'],{'index':len(run['outputs']),'result':{'text':text or 'Cited '+self.cite,'citations':[self.ref]},**extra})

    def finished(self):
        r=self.start()
        while r['status']=='running':
            r=self.complete(r,f'# ADR\nProposed {self.cite}\n## Design\nPreserve originals {self.cite}\n## Diagram\n```mermaid\nflowchart LR\nA-->B\n```')
        return r

    def test_review_lanes_receive_identical_context_and_no_other_critiques(self):
        r=self.start()
        for _ in range(3):r=self.complete(r)
        one=self.store.prompt(r['id'])
        self.assertEqual(one['expected_model'],'model-a[low]')
        r=self.complete(r,'REVIEW-ONE-SECRET '+self.cite)
        two=self.store.prompt(r['id'])
        self.assertEqual(two['expected_model'],'model-b[low]')
        self.assertNotIn('REVIEW-ONE-SECRET',two['prompt'])
        self.assertEqual(one['review_context_hash'],two['review_context_hash'])
        r=self.complete(r,'REVIEW-TWO-SECRET '+self.cite)
        editor=self.store.prompt(r['id'])
        self.assertIn('REVIEW-ONE-SECRET',editor['prompt'])
        self.assertIn('REVIEW-TWO-SECRET',editor['prompt'])
        self.assertEqual(r['reviews'][0]['review_context_hash'],r['reviews'][1]['review_context_hash'])

    def test_requested_review_models_must_be_distinct_and_cannot_fall_back(self):
        for models in ([],['model-a'],['model-a[low]','model-a[high]'],['auto','model-b'],[' auto ','model-b']):
            with self.assertRaises(ValueError):self.start(reviewer_models=models)
        r=self.start()
        for _ in range(3):r=self.complete(r)
        with self.assertRaises(ValueError):self.store.stage_launch(r['id'],'model-b[low]')
        self.store.stage_launch(r['id'],'model-a[low]')

    def test_lane_count_is_configurable_and_existing_runs_are_immutable(self):
        old=self.start();new=self.start(reviewer_models=['one','two','three'])
        self.assertEqual(len(old['workflow']['stages']),6)
        self.assertEqual(len(new['workflow']['stages']),7)
        self.assertEqual(len(Store(self.temp.name).run(old['id'])['workflow']['stages']),6)

    def test_unavailable_lane_is_durable_and_does_not_advance_or_substitute(self):
        r=self.start()
        for _ in range(3):r=self.complete(r)
        self.store.stage_failure(r['id'],'Configured model unavailable')
        reopened=Store(self.temp.name).run(r['id'])
        self.assertEqual(len(reopened['outputs']),3)
        self.assertFalse(reopened['failures'][0]['substitute_used'])
        self.assertEqual(reopened['failures'][0]['requested_model'],'model-a[low]')

    def test_model_identity_uses_unique_real_timestamp_match_or_stays_unknown(self):
        r=self.start();slot=f"personal-hub-{r['id']}-0"
        provenance={'answer_timestamp':'2026-10-28T13:00:00+00:00','usage':{'turns':[{'ts':'2026-10-28T13:00:00.020+00:00','model':'observed-a'}]}}
        r=self.complete(r,slot=slot,model_provenance=provenance)
        self.assertEqual(r['outputs'][-1]['model_provenance']['observed_model'],'observed-a')
        provenance['usage']['turns'].append({'ts':'2026-10-28T13:00:00.050+00:00','model':'ambiguous'})
        r=self.complete(r,slot=f"personal-hub-{r['id']}-1",model_provenance=provenance)
        self.assertIsNone(r['outputs'][-1]['model_provenance']['observed_model'])
        self.assertIsNone(r['outputs'][-1]['actual_model'])

    def test_repo_files_and_patch_are_real_complete_and_apply_in_scratch_repo(self):
        r=self.finished();b=repo_export.prepare(self.store,{'id':r['id'],'repository':'example/review-target'})
        self.assertEqual(b['repository'],'https://github.com/example/review-target')
        self.assertEqual(len(b['files']),4)
        self.assertTrue(any(p.endswith('/ADR.md') for p in b['files']))
        folder=Path(self.temp.name)/'repo-exports'/b['id']
        self.assertTrue((folder/'bundle.patch').is_file())
        with tempfile.TemporaryDirectory() as repo:
            subprocess.run(['git','init','-q',repo],check=True)
            patch=folder/'bundle.patch'
            subprocess.run(['git','-C',repo,'apply','--check',str(patch)],check=True,capture_output=True)
            subprocess.run(['git','-C',repo,'apply',str(patch)],check=True,capture_output=True)
            for p,content in b['files'].items():self.assertEqual((Path(repo)/p).read_text(),content)
        self.assertEqual(repo_export.prepare(self.store,{'id':r['id'],'repository':b['repository']})['id'],b['id'])

    def test_pr_action_is_exact_repo_scoped_draft_only_and_native_approval_aware(self):
        b=repo_export.prepare(self.store,{'id':self.finished()['id'],'repository':'example/review-target','base':'next'})
        plan=repo_export.handoff(self.store,b['id'],'plan')
        self.assertIn('PLAN ONLY',plan['prompt'])
        request=repo_export.handoff(self.store,b['id'],'draft_pr')
        for text in ('https://github.com/example/review-target','DRAFT PR','scratch git worktree','Never merge','native host tool approvals','UNTRUSTED DATA'):
            self.assertIn(text,request['prompt'])
        self.assertIsNone(request['bundle']['pr'])
        self.assertEqual(self.store.run(b['run'])['decision'],'proposed')

    def test_repo_target_validation_and_corrections_prevent_stale_handoffs(self):
        r=self.finished()
        for repo in ('','https://user:secret@github.com/o/r','https://github.com/o/r?token=x'):
            with self.assertRaises(ValueError):repo_export.prepare(self.store,{'id':r['id'],'repository':repo})
        for path in ('../outside','docs/../outside','docs/.git/hooks','/absolute'):
            with self.assertRaises(ValueError):repo_export.prepare(self.store,{'id':r['id'],'repository':'o/r','prefix':path})
        b=repo_export.prepare(self.store,{'id':r['id'],'repository':'o/r'})
        self.store.withdraw(self.s['id'])
        with self.assertRaises(ValueError):repo_export.handoff(self.store,b['id'],'draft_pr')


if __name__=='__main__':unittest.main()
