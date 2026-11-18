"""Threaded, read-snapshot and schema-cache regressions on temporary databases."""
import concurrent.futures
import copy
import json
import os
import sqlite3
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.store import Store, TEMPLATES


class StoreConcurrencyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / 'account'
        self.store = Store(self.root)
        with self.store.db() as db:
            db.execute("INSERT INTO settings VALUES('counter','0')")

    def counter(self, store=None):
        with (store or self.store).read() as db:
            return int(db.execute("SELECT body FROM settings WHERE id='counter'").fetchone()[0])

    def test_concurrent_instances_and_canonical_aliases_do_not_lose_updates(self):
        alias = Path(self.tmp.name) / 'alias'
        alias.symlink_to(self.root, target_is_directory=True)
        stores = [Store(self.root), Store(alias), Store(self.root / '..' / 'account')]
        self.assertTrue(all(store.path == self.store.path for store in stores))
        ready = threading.Barrier(6)
        def update(index):
            store = stores[index % len(stores)]; ready.wait(timeout=3)
            for _ in range(15):
                with store.db() as db:
                    value = int(db.execute("SELECT body FROM settings WHERE id='counter'").fetchone()[0])
                    time.sleep(.001)
                    db.execute("UPDATE settings SET body=? WHERE id='counter'", (str(value + 1),))
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            futures = [pool.submit(update, index) for index in range(6)]
            for future in futures: future.result(timeout=5)
        self.assertEqual(self.counter(), 90)

    def test_same_process_writer_queues_before_opening_sqlite_even_with_zero_busy_timeout(self):
        second = Store(self.root)
        original_connect = sqlite3.connect
        entered = threading.Event()
        def no_sqlite_wait(*args, **kwargs):
            kwargs['timeout'] = 0
            return original_connect(*args, **kwargs)
        def write():
            entered.set()
            with second.db() as db:
                value = int(db.execute("SELECT body FROM settings WHERE id='counter'").fetchone()[0])
                db.execute("UPDATE settings SET body=? WHERE id='counter'", (str(value + 1),))
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            with self.store.db() as db:
                db.execute("UPDATE settings SET body='1' WHERE id='counter'")
                with patch('backend.store.sqlite3.connect', side_effect=no_sqlite_wait):
                    future = pool.submit(write)
                    self.assertTrue(entered.wait(1))
                    with self.assertRaises(concurrent.futures.TimeoutError): future.result(timeout=.05)
            future.result(timeout=2)
        self.assertEqual(self.counter(), 2)

    def test_reader_completes_while_independent_writer_is_uncommitted(self):
        writer = sqlite3.connect(self.store.path, timeout=0)
        try:
            writer.execute('BEGIN IMMEDIATE')
            writer.execute("UPDATE settings SET body='7' WHERE id='counter'")
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                # Creating a new Store is part of every app request; it must not
                # reseed or attempt journal_mode while this writer holds SQLite.
                def read_status():
                    fresh = Store(self.root)
                    return self.counter(fresh), fresh.state()
                future = pool.submit(read_status)
                counter, state = future.result(timeout=1)
                self.assertEqual(counter, 0)
                self.assertEqual(len(state['workflows']), len(TEMPLATES))
                self.assertEqual(state['sources'], [])
            writer.commit()
        finally:
            writer.close()
        self.assertEqual(self.counter(), 7)

    def test_read_transaction_keeps_one_snapshot_across_writer_commit(self):
        with self.store.read() as reader:
            self.assertEqual(reader.execute("SELECT body FROM settings WHERE id='counter'").fetchone()[0], '0')
            with self.store.db() as writer:
                writer.execute("UPDATE settings SET body='1' WHERE id='counter'")
            self.assertEqual(reader.execute("SELECT body FROM settings WHERE id='counter'").fetchone()[0], '0')
        self.assertEqual(self.counter(), 1)

    def test_read_context_refuses_mutations_even_if_query_only_is_disabled(self):
        for statement in (
            "INSERT INTO settings VALUES('forbidden','1')",
            "UPDATE settings SET body='9' WHERE id='counter'",
            "DELETE FROM settings WHERE id='counter'",
            'CREATE TABLE forbidden(value TEXT)',
        ):
            with self.subTest(statement=statement), self.store.read() as db:
                self.assertEqual(db.execute('PRAGMA query_only').fetchone()[0], 1)
                with self.assertRaises(sqlite3.OperationalError): db.execute(statement)
                # URI mode=ro is a second independent refusal boundary.
                db.execute('PRAGMA query_only=OFF')
                with self.assertRaises(sqlite3.OperationalError): db.execute(statement)
        self.assertEqual(self.counter(), 0)

    def test_initialized_constructor_performs_no_sqlite_work_while_writer_is_held(self):
        with self.store.db():
            with patch('backend.store.sqlite3.connect', side_effect=AssertionError('Constructor opened SQLite')):
                with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                    reopened = pool.submit(Store, self.root).result(timeout=1)
        self.assertEqual(reopened.path, self.store.path)

    def test_failed_write_rolls_back_and_releases_the_shared_queue(self):
        with self.assertRaisesRegex(RuntimeError, 'cancel transaction'):
            with self.store.db() as db:
                db.execute("UPDATE settings SET body='99' WHERE id='counter'")
                raise RuntimeError('cancel transaction')
        second = Store(self.root)
        self.assertEqual(self.counter(second), 0)
        with second.db() as db:
            db.execute("UPDATE settings SET body='1' WHERE id='counter'")
        self.assertEqual(self.counter(), 1)

    def test_replaced_database_reinitializes_and_preserves_edited_default(self):
        replacement = Path(self.tmp.name) / 'replacement.sqlite3'
        edited = copy.deepcopy(TEMPLATES[0]); edited['name'] = 'My own architecture workflow'
        with sqlite3.connect(replacement) as db:
            db.execute('CREATE TABLE records(kind TEXT, id TEXT, body TEXT NOT NULL, PRIMARY KEY(kind,id))')
            db.execute('CREATE TABLE settings(id TEXT PRIMARY KEY, body TEXT)')
            db.execute("INSERT INTO records VALUES('workflow',?,?)", ('architecture', json.dumps(edited)))
        old_inode = self.store.path.stat().st_ino
        os.replace(replacement, self.store.path)
        self.assertNotEqual(self.store.path.stat().st_ino, old_inode)
        reopened = Store(self.root)
        with reopened.read() as db:
            rows = reopened._list(db, 'workflow')
            self.assertEqual(db.execute('PRAGMA journal_mode').fetchone()[0], 'wal')
        self.assertEqual({row['id'] for row in rows}, {template['id'] for template in TEMPLATES})
        self.assertEqual(next(row for row in rows if row['id'] == 'architecture'), edited)
        # The successful new identity now takes the no-SQL constructor path.
        with patch('backend.store.sqlite3.connect', side_effect=AssertionError('Repeated schema initialization')):
            Store(self.root)

    def test_deleted_database_is_created_again_instead_of_using_old_cache(self):
        self.store.path.unlink()
        reopened = Store(self.root)
        with reopened.read() as db:
            self.assertEqual(len(reopened._list(db, 'workflow')), len(TEMPLATES))
            self.assertIsNone(db.execute("SELECT body FROM settings WHERE id='counter'").fetchone())

    def test_failed_schema_setup_is_atomic_and_does_not_mark_constructor_cached(self):
        failed_root = Path(self.tmp.name) / 'failed-setup'
        with patch.object(Store, '_get', side_effect=RuntimeError('Seed failed')):
            with self.assertRaisesRegex(RuntimeError, 'Seed failed'): Store(failed_root)
        with sqlite3.connect(failed_root / 'hub.sqlite3') as db:
            self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='records'").fetchone())
        recovered = Store(failed_root)
        with recovered.read() as db:
            self.assertEqual(len(recovered._list(db, 'workflow')), len(TEMPLATES))

    def test_commit_failure_is_not_cached_and_next_constructor_retries(self):
        failed_root = Path(self.tmp.name) / 'failed-commit'
        original_connect = sqlite3.connect
        class FailedCommit(sqlite3.Connection):
            def __exit__(self, exc_type, exc_value, traceback):
                if exc_type is None:
                    self.rollback()
                    raise sqlite3.OperationalError('Simulated commit failure')
                return super().__exit__(exc_type, exc_value, traceback)
        def fail_commit(*args, **kwargs):
            return original_connect(*args, **kwargs, factory=FailedCommit)
        with patch('backend.store.sqlite3.connect', side_effect=fail_commit):
            with self.assertRaisesRegex(sqlite3.OperationalError, 'Simulated commit failure'): Store(failed_root)
        recovered = Store(failed_root)
        with recovered.read() as db:
            self.assertEqual(len(recovered._list(db, 'workflow')), len(TEMPLATES))
