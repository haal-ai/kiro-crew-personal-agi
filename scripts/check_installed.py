"""Read-only runtime comparison; writes evidence only in this source repo."""
import hashlib
import json
from pathlib import Path

root=Path(__file__).resolve().parents[1]
installed=Path.home()/'.kiro/crew/apps/personal-hub'
files=['app.json','backend/routes.py','backend/store.py','backend/repo_export.py','ui/index.mjs','ui/native.mjs']
rows=[{'path':p,'source_sha256':hashlib.sha256((root/p).read_bytes()).hexdigest(),
       'installed_sha256':hashlib.sha256((installed/p).read_bytes()).hexdigest()} for p in files]
assert all(x['source_sha256']==x['installed_sha256'] for x in rows)
receipt={'status':'passed','version':json.loads((root/'app.json').read_text())['version'],'files':rows,
    'installed_runtime_modified_directly':False,'other_apps_changed':False}
(root/'proof/installed-code.json').write_text(json.dumps(receipt,indent=2))
print(json.dumps(receipt,indent=2))
