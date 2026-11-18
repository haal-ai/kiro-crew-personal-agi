import contextlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

SPEC = importlib.util.spec_from_file_location('package_app_fixture', Path(__file__).parents[1] / 'scripts/package_app.py')
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class SourcePackagePrivacyTests(unittest.TestCase):
    def test_archive_excludes_local_proof_databases_runtime_and_unlisted_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'app.json').write_text(json.dumps({'version': '0.0.0'}))
            for name in ('backend/code.py', 'backend/data/private.json', 'proof/transcript.txt',
                         'test-results/session.json', 'backend/cache.sqlite3', '.env', 'private.txt'):
                file = root / name
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text('fixture-only')
            previous = MODULE.ROOT
            try:
                MODULE.ROOT = root
                with contextlib.redirect_stdout(io.StringIO()):
                    MODULE.package()
            finally:
                MODULE.ROOT = previous
            with zipfile.ZipFile(root / 'release/personal-agi-0.0.0.zip') as archive:
                self.assertEqual(set(archive.namelist()), {'app.json', 'backend/code.py'})

    def test_external_file_symlink_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'app.json').write_text(json.dumps({'version': '0.0.0'}))
            (root / 'backend').mkdir()
            target = root / 'outside.txt'
            target.write_text('not-source')
            (root / 'backend/linked.py').symlink_to(target)
            previous = MODULE.ROOT
            try:
                MODULE.ROOT = root
                with self.assertRaisesRegex(ValueError, 'symlinks'):
                    MODULE.package()
            finally:
                MODULE.ROOT = previous
