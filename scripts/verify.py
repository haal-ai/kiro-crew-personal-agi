"""Record real command outcomes. Run with the existing Crew Python interpreter."""
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
commands=[
    [sys.executable,'-m','unittest','discover','-s','tests','-v'],
    ['node','--test','tests/native.test.mjs','tests/progression.test.mjs','tests/crew_sources.test.mjs','tests/knowledge_map.test.mjs','tests/question_templates.test.mjs'],
    ['node','--check','ui/index.mjs'],
    ['node','--check','ui/library.mjs'],
    [sys.executable,'-c','import json; from kiro_crew.apps.manifest import AppManifest; m=AppManifest.from_dict(json.load(open("app.json"))); print(m.name, m.version)']]
results=[]
commands.extend(['node','--check',str(p.relative_to(ROOT))] for p in sorted((ROOT/'ui').glob('*.mjs')))
for cmd in commands:
    started=time.monotonic()
    result=subprocess.run(cmd,cwd=ROOT,capture_output=True,text=True,timeout=60)
    results.append({'command':cmd,'exit_code':result.returncode,'elapsed_seconds':round(time.monotonic()-started,3),'output':result.stdout+result.stderr})
    print(json.dumps({'command':cmd,'exit_code':result.returncode}))
(ROOT/'proof/checks.json').write_text(json.dumps(results,indent=2))
sys.exit(0 if all(r['exit_code']==0 for r in results) else 1)
