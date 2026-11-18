"""Verify real UI downloads and apply their complete repository patch in scratch Git."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

root=Path(__file__).resolve().parents[1]
review,repository=map(Path,sys.argv[1:3])
with zipfile.ZipFile(review) as z:
    assert z.testzip() is None
    run=json.loads(z.read('provenance.json'))
    assert run['id']=='9b5c1e7e0071406b'
    assert run['status']=='human_decision_pending' and run['decision']=='proposed'
    assert len(run['outputs'])==6 and len(run['reviews'])==2
    assert len({r['review_context_hash'] for r in run['reviews']})==1
    assert {r['model_provenance']['observed_model'] for r in run['reviews']}=={'gpt-6.1-sol[low]','gpt-6-luna[low]'}
    assert '[S:' in z.read('design.md').decode() and 'No separate design' not in z.read('design.md').decode()
    assert 'flowchart' in z.read('diagram.mmd').decode()
with zipfile.ZipFile(repository) as z:
    assert z.testzip() is None
    plan=json.loads(z.read('plan.json'))
    assert plan['run']==run['id'] and plan['repository']=='https://github.com/example/review-target'
    assert plan['status']=='prepared_not_requested' and plan['pr'] is None
    files={n:z.read(n) for n in z.namelist() if n.startswith('docs/')}
    assert len(files)==4
    assert {Path(n).name for n in files}=={'ADR.md','design.md','diagram.mmd','provenance.json'}
    with tempfile.TemporaryDirectory() as temp:
        folder=Path(temp);patch=folder/'bundle.patch';patch.write_bytes(z.read('bundle.patch'))
        subprocess.run(['git','init','-q',temp],check=True)
        subprocess.run(['git','-C',temp,'apply','--check',str(patch)],check=True,capture_output=True)
        subprocess.run(['git','-C',temp,'apply',str(patch)],check=True,capture_output=True)
        for name,content in files.items():assert (folder/name).read_bytes()==content
receipts=[]
for source,name in ((review,'native-v011-review.zip'),(repository,'native-v011-repository.zip')):
    dest=root/'proof'/name;shutil.copyfile(source,dest)
    receipts.append({'source':str(source),'preserved_copy':str(dest),'sha256':hashlib.sha256(dest.read_bytes()).hexdigest()})
receipt={'status':'passed','run':run['id'],'decision':run['decision'],'stage_count':6,'review_count':2,
    'actual_ui_downloads':receipts,'repository_target':plan['repository'],
    'repository_target_kind':'Nonpublishing fixture only; no real user destination selected',
    'patch_applied_in_scratch_git':True,'exact_four_file_bytes_match':True,
    'native_pr_request_sent':False,'actual_pr_created':False,'merged':False}
(root/'proof/native-repository-bundle.json').write_text(json.dumps(receipt,indent=2))
print(json.dumps(receipt,indent=2))
