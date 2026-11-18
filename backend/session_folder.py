"""File the app's AI sessions into one sidebar folder instead of the top of the list.

The app owns its worker sessions, so it may set their sidebar folder. An existing
folder is reused by name (the first name found); if none exists, a top-level
"Personal AGI sessions" folder is created, owned by the app. Filing is best effort:
a failure is logged and never stops the AI work.
"""
import logging

logger = logging.getLogger(__name__)

FOLDER_NAMES = ('Personal AGI sessions', 'Brain app sessions')


def _find(state, names):
    folders = list(getattr(state, '_folders', None) or [])
    for name in names:
        match = next((f for f in folders if f.get('name') == name and not f.get('deleted')), None)
        if match:
            return match
    return None


async def file_session(state, slot, app, names=FOLDER_NAMES):
    """Put *slot* in the app's session folder; returns the folder id or ''."""
    try:
        folder = _find(state, names)
        if folder is None:
            from kiro_crew.dashboard.chat_folders_records import create_folder_record
            folder = await create_folder_record(state, name=names[0], request_app=app, refuse_duplicate_name=True)
        if getattr(slot, 'folder_id', '') == folder['id']:
            return folder['id']
        from kiro_crew.dashboard.chat_persistence_parts.save_transaction import save_slot_off_loop
        slot.folder_id = folder['id']
        slot._folder_changed = True
        await save_slot_off_loop(state, slot, force=True)
        state.push_slots_update()
        return folder['id']
    except Exception:  # never block the AI turn on sidebar filing
        logger.warning('Could not file the Personal AGI session in its folder', exc_info=True)
        return ''
