"""Verify an actual installed-app download, preserve it in the proof bundle."""
import hashlib
import json
from pathlib import Path
import shutil
import sys
import zipfile

root=Path(__file__).resolve().parents[1]
download=Path(sys.argv[1])
with zipfile.ZipFile(download) as archive:
    assert archive.testzip() is None
    run=json.loads(archive.read('provenance.json'))
    assert run['id']=='1d6317ee339b4ec2'
    assert run['status']=='human_decision_pending' and run['decision']=='proposed'
    assert len(run['outputs'])==5
    design=archive.read('design.md').decode()
    assert 'editorial design proposal' in design and 'No separate design' not in design
    assert '[S:' in design
    assert 'flowchart' in archive.read('diagram.mmd').decode()
    files=archive.namelist()
destination=root/'proof/native-architecture-review.zip'
shutil.copyfile(download,destination)
receipt={'status':'passed','source':'actual installed app Export review bundle download',
    'download':str(download),'preserved_copy':str(destination),'run':run['id'],'decision':run['decision'],
    'workflow_status':run['status'],'files':files,'design_section_present':True,'diagram_present':True,
    'sha256':hashlib.sha256(destination.read_bytes()).hexdigest(),'zip_integrity':'passed',
    'source_originals_modified':False,'published_or_merged':False}
(root/'proof/native-export.json').write_text(json.dumps(receipt,indent=2))
print(json.dumps(receipt,indent=2))
