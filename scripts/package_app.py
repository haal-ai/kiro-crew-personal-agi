"""Build source-only archives; local evidence and runtime data stay local."""
import hashlib
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
ROOT_FILES = {'app.json', 'README.md', '.gitignore', 'AGENTS.md'}
FOLDERS = ('agents', 'backend', 'ui', 'docs', 'tests', 'scripts')
EXTENSIONS = {'.py', '.mjs', '.js', '.json', '.md', '.svg', '.css', '.html', '.sh', '.txt'}
EXCLUDED = {'data', 'node_modules', '__pycache__', '.git', 'proof', 'test-results', 'release'}

def package():
    manifest = json.loads((ROOT / 'app.json').read_text())
    files = [ROOT / n for n in sorted(ROOT_FILES) if (ROOT / n).is_file()]
    for folder in FOLDERS:
        files.extend(p for p in (ROOT / folder).rglob('*') if p.is_file()
                     and p.suffix in EXTENSIONS and not set(p.relative_to(ROOT).parts) & EXCLUDED)
    if any(p.is_symlink() for p in files):
        raise ValueError('Source packages must not contain symlinks')
    output = ROOT / 'release'
    output.mkdir(exist_ok=True)
    target = output / ('personal-agi-' + manifest['version'] + '.zip')
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as archive:
        for file in sorted(files):
            archive.write(file, file.relative_to(ROOT))
    with zipfile.ZipFile(target) as archive:
        if archive.testzip() is not None:
            raise ValueError('Archive integrity check failed')
    receipt = {'file': target.name, 'files': len(files), 'bytes': target.stat().st_size,
               'sha256': hashlib.sha256(target.read_bytes()).hexdigest(),
               'runtime_data_included': False, 'local_verification_artifacts_included': False}
    (output / 'package.json').write_text(json.dumps(receipt, indent=2) + '\n')
    print(json.dumps(receipt, indent=2))

if __name__ == '__main__':
    package()
