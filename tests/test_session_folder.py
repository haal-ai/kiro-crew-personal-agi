import sys
import types
import unittest
from types import SimpleNamespace

from backend.session_folder import file_session


class FakeState:
    def __init__(self, folders):
        self._folders = folders; self.pushed = 0
    def push_slots_update(self):
        self.pushed += 1


class SessionFolderTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.saved, self.created = [], []
        async def save(state, slot, force=False):
            self.saved.append((slot.key, slot.folder_id, force))
        async def create(state, *, name, request_app, refuse_duplicate_name):
            folder = {'id': 'new', 'name': name, 'owner_app': request_app}
            state._folders.append(folder); self.created.append(folder); return folder
        mods = {
            'kiro_crew': types.ModuleType('kiro_crew'),
            'kiro_crew.dashboard': types.ModuleType('kiro_crew.dashboard'),
            'kiro_crew.dashboard.chat_persistence_parts': types.ModuleType('p'),
            'kiro_crew.dashboard.chat_persistence_parts.save_transaction': SimpleNamespace(save_slot_off_loop=save),
            'kiro_crew.dashboard.chat_folders_records': SimpleNamespace(create_folder_record=create),
        }
        self.prior = {k: sys.modules.get(k) for k in mods}
        sys.modules.update(mods)
    def tearDown(self):
        for k, v in self.prior.items():
            if v is None: sys.modules.pop(k, None)
            else: sys.modules[k] = v

    async def test_existing_folder_is_reused_by_name(self):
        state = FakeState([{'id': 'f1', 'name': 'Brain app sessions'}])
        slot = SimpleNamespace(key='personal-hub-brain-1', folder_id='')
        self.assertEqual(await file_session(state, slot, 'personal-hub'), 'f1')
        self.assertEqual(self.saved, [('personal-hub-brain-1', 'f1', True)]); self.assertEqual(state.pushed, 1)
        self.assertEqual(self.created, [])

    async def test_missing_folder_is_created_once_for_the_app(self):
        state = FakeState([])
        for n in range(2):
            await file_session(state, SimpleNamespace(key=f's{n}', folder_id=''), 'personal-hub')
        self.assertEqual(len(self.created), 1); self.assertEqual(self.created[0]['owner_app'], 'personal-hub')
        self.assertEqual([f for _, f, _ in self.saved], ['new', 'new'])

    async def test_failure_never_blocks_the_ai_turn(self):
        state = FakeState(None)
        async def broken(*a, **k): raise RuntimeError('store locked')
        sys.modules['kiro_crew.dashboard.chat_folders_records'] = SimpleNamespace(create_folder_record=broken)
        self.assertEqual(await file_session(state, SimpleNamespace(key='s', folder_id=''), 'personal-hub'), '')


if __name__ == '__main__':
    unittest.main()
