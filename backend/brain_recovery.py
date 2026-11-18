"""Durable evidence for recovering an interrupted, tool-free Brain inference.

Only the exact app-owned turn recorded before dispatch may be reconciled. A
timeout or a missing in-memory task never attests that native work has stopped.
"""
import asyncio
import hashlib
import re

from .maintenance import Maintenance
from .store import now

KIND = 'brain-turn'
PENDING = frozenset(('prepared', 'claimed', 'running', 'fenced'))
TERMINAL = frozenset(('paused', 'stopped', 'completed', 'failed'))


class BrainRecovery:
    def __init__(self, store, transport):
        self.store, self.transport = store, transport
        self.maintenance = Maintenance(store)

    def prepare(self, slot, prompt):
        """Persist exact prompt before opening or claiming a unique owned slot."""
        if not isinstance(slot, str) or not re.fullmatch(r'personal-hub-brain-[A-Za-z0-9_-]{1,100}', slot):
            raise ValueError('A unique Brain-owned slot is required')
        if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 2_000_000:
            raise ValueError('A bounded exact inference prompt is required')
        with self.store.db() as db:
            prior = next((r for r in self.store._list(db, KIND) if r.get('id') == slot), None)
            if prior:
                if prior.get('prompt') != prompt:
                    raise ValueError('Turn identity already has a different exact prompt')
                return self._metadata(prior)
            if any(r.get('status') in PENDING for r in self.store._list(db, KIND)):
                raise ValueError('Recover the previous Brain turn before preparing another')
            value = {'id': slot, 'slot': slot, 'prompt': prompt,
                     'prompt_sha256': hashlib.sha256(prompt.encode()).hexdigest(),
                     'status': 'prepared', 'prepared_at': now(), 'claim_id': None, 'dispatch_possible': False}
            self.store._put(db, KIND, value)
            return self._metadata(value)

    def claimed(self, slot, claim):
        """Bind the actual durable budget claim before dispatching native work."""
        if not isinstance(claim, dict) or claim.get('dispatch') is not True or claim.get('id') != slot or claim.get('slot') != slot:
            raise ValueError('The exact dispatched Brain reservation is required')
        with self.store.db() as db:
            value = self.store._get(db, KIND, slot)
            lease = self.store._get(db, 'maintenance-lease', slot)
            fields = ('id', 'mode', 'slot', 'started', 'deadline', 'reserved_seconds', 'day_id', 'run_id','initialization_id')
            if lease.get('state') != 'active' or lease.get('mode') not in ('dreaming','initialization') or any(lease.get(k) != claim.get(k) for k in fields):
                raise ValueError('Claim does not match the active durable reservation')
            if lease.get('mode')=='initialization':
                from .initialization import KIND as INIT_KIND, TERMINAL as INIT_TERMINAL
                ident=lease.get('initialization_id')
                run=self.store._get(db,INIT_KIND,ident)
                ledger=self.store._get(db,'maintenance-day',lease.get('day_id'))
                if (run.get('status') in INIT_TERMINAL or run.get('id')!=ident or run.get('ledger_id')!='initialization:'+ident
                        or lease.get('run_id')!=ident or lease.get('day_id')!=run.get('ledger_id')
                        or ledger.get('mode')!='initialization' or ledger.get('initialization_id')!=ident
                        or ledger.get('budget_seconds')!=run.get('budget_seconds')):
                    raise ValueError('Initialization claim does not match its durable one-time bank')
            value.update(claim_id=slot, claim={k: lease.get(k) for k in fields},
                         started=lease['started'], deadline=lease['deadline'], status='claimed')
            self.store._put(db, KIND, value)
            return self._metadata(value)

    def launched(self, slot):
        """Mark possible native dispatch before calling transport.launch."""
        with self.store.db() as db:
            value = self.store._get(db, KIND, slot)
            lease = self.store._get(db, 'maintenance-lease', value.get('claim_id'))
            if value.get('status') != 'claimed' or lease.get('state') != 'active' or lease.get('slot') != slot:
                raise ValueError('Launch requires this turn\'s active reservation')
            value.update(status='running', launched_at=now(), dispatch_possible=True)
            self.store._put(db, KIND, value)

    def fenced(self, slot, reason='Native termination is unconfirmed'):
        with self.store.db() as db:
            value = self.store._get(db, KIND, slot)
            value.update(status='fenced', error=str(reason)[:2000], updated=now())
            self.store._put(db, KIND, value)

    def settled(self, slot):
        """After verified ledger settlement; never accepts a caller stop receipt."""
        with self.store.db() as db:
            value = self.store._get(db, KIND, slot)
            if value.get('claim_id'):
                lease = self.store._get(db, 'maintenance-lease', value['claim_id'])
                if lease.get('state') not in TERMINAL or lease.get('slot') != slot:
                    raise ValueError('Unsettled native reservation cannot be cleared')
            elif value.get('dispatch_possible', True):
                raise ValueError('A dispatched turn needs its exact reservation')
            elif any(r.get('slot') == slot and r.get('state') == 'active' for r in self.store._list(db, 'maintenance-lease')):
                raise ValueError('An unbound reservation still needs verified settlement')
            value.update(status='settled', settled_at=now())
            self.store._put(db, KIND, value)
            return self._metadata(value)

    @staticmethod
    def _metadata(value):
        return {k: value[k] for k in ('id', 'slot', 'claim_id', 'status', 'prepared_at', 'started', 'deadline',
                                     'launched_at', 'settled_at', 'prompt_sha256', 'dispatch_possible', 'error') if k in value}

    def metadata(self):
        """Prompt-free pending status suitable for the authenticated user UI."""
        with self.store.read() as db:
            turns = [r for r in self.store._list(db, KIND) if r.get('status') in PENDING]
            leases = [r for r in self.store._list(db, 'maintenance-lease') if r.get('state') == 'active']
        ids = {turn.get('claim_id') for turn in turns}
        unrelated = [{k: lease.get(k) for k in ('id', 'slot', 'mode', 'started', 'deadline')}
                     for lease in leases if lease.get('id') not in ids]
        return {'pending': [self._metadata(value) for value in turns], 'unrelated_active': unrelated,
                'active_reservations': len(leases), 'clear_fence': not turns and not leases}

    def _snapshot(self):
        with self.store.read() as db:
            return [r for r in self.store._list(db, KIND) if r.get('status') in PENDING], {
                r['id']: r for r in self.store._list(db, 'maintenance-lease')}

    async def recover(self, *, allow_known_cancel=False):
        """Call under the runner lock with no live execute task.

        Across process restarts, only transport.reconcile's exact native stop
        receipt permits reconciliation. Same-instance cancellation additionally
        requires the adapter to prove the known task and app owner still match.
        Unrelated legacy reservations stay blocked for Advanced maintenance.
        """
        turns, leases = await asyncio.to_thread(self._snapshot)
        recovered, blocked = [], []
        for turn in turns:
            slot, claim_id = turn['slot'], turn.get('claim_id')
            lease = leases.get(claim_id)
            repair_required = False
            try:
                if hashlib.sha256(turn.get('prompt', '').encode()).hexdigest() != turn.get('prompt_sha256'):
                    raise ValueError('The durable exact prompt digest does not match')
                # Recover a crash between budget reservation and binding its
                # record. No other slot or account reservation may be rebound.
                if not claim_id and slot in leases and leases[slot].get('state') == 'active':
                    await asyncio.to_thread(self.claimed, slot, {**leases[slot], 'dispatch': True})
                    turn['claim_id'] = claim_id = slot
                    lease = leases[slot]
                    turn['started'] = lease['started']
                if not claim_id:
                    inspect = getattr(self.transport, 'inspect', None)
                    if not inspect:
                        raise ValueError('Native idle inspection is unavailable')
                    state = inspect(slot)
                    if state.get('exists') and (not state.get('owner_matches') or state.get('running') or state.get('queue_depth')
                                               or state.get('turn_generation', 0) or state.get('task_present')):
                        raise ValueError('An unreserved slot has native activity requiring inspection')
                elif not lease or lease.get('slot') != slot or lease.get('started') != turn.get('started'):
                    raise ValueError('The exact durable inference reservation is unavailable')
                elif lease.get('state') == 'active':
                    inspect = getattr(self.transport, 'inspect', None)
                    state = inspect(slot) if inspect else {}
                    known = (state.get('owner_matches') and state.get('expected_task_known') and state.get('same_task'))
                    never_dispatched = (turn.get('dispatch_possible') is False and inspect
                                        and (not state.get('exists') or (state.get('owner_matches') and not state.get('running')
                                             and not state.get('queue_depth') and not state.get('turn_generation', 0)
                                             and not state.get('task_present'))))
                    if never_dispatched:
                        await asyncio.to_thread(self.maintenance.finish, claim_id, confirmed_stopped=True, outcome='stopped')
                    else:
                        reader=getattr(self.transport,'reconcile',None)
                        receipt=await reader(slot,turn['prompt'],lease['started']) if reader else None
                        retire=getattr(self.transport,'retire_interrupted',None)
                        if (receipt is None and allow_known_cancel and retire and not known
                                and state.get('exists') and state.get('owner_matches')
                                and not state.get('queue_depth')):
                            receipt=await retire(slot,turn['prompt'],lease['started'])
                        if receipt is not None:
                            trusted_boundary = isinstance(receipt, dict) and (
                                (receipt.get('source'), receipt.get('settlement_source')) in (
                                    ('native_stop_event', 'native_done'),
                                    ('native_owned_slot_close', 'awaited_host_close'),
                                    ('native_wrapper_settlement', 'observed_native_task')))
                            if (not trusted_boundary or receipt.get('confirmed') is not True
                                    or receipt.get('turn_generation') != 1 or receipt.get('prompt_sha256') != turn.get('prompt_sha256')):
                                raise ValueError('Exact owned native termination evidence is unavailable; reservation retained')
                            # Prefer the native terminal timestamp, including when
                            # the same in-memory task is still known after a pause.
                            await asyncio.to_thread(self.maintenance.reconcile_finish, claim_id, receipt)
                        elif allow_known_cancel and known:
                            if not await self.transport.cancel(slot):
                                raise ValueError('The known native task did not confirm termination')
                            await asyncio.to_thread(self.maintenance.finish, claim_id, confirmed_stopped=True, outcome='stopped')
                        elif (allow_known_cancel and inspect and not state.get('exists')
                              and lease.get('mode') in ('initialization', 'dreaming')
                              and lease.get('slot') == slot and lease.get('started') == turn.get('started')):
                            # The owned native slot no longer exists. A gateway restart
                            # tore the worker down, so the task cannot still be running
                            # and will never emit a stop receipt. Settle the exact owned
                            # reservation as a confirmed interruption and keep its charge.
                            await asyncio.to_thread(self.maintenance.finish, claim_id, confirmed_stopped=True, outcome='stopped')
                        else:
                            repair_required = bool(state.get('exists') and state.get('owner_matches')
                                                   and not state.get('running') and not state.get('queue_depth')
                                                   and not state.get('task_present'))
                            raise ValueError('Exact owned native termination evidence is unavailable; reservation retained')
                elif lease.get('state') not in TERMINAL:
                    raise ValueError('Reservation has no verified terminal state')
                # A finished durable lease already records verified completion;
                # this includes a crash after finish but before clearing runtime.
                await self.transport.release(slot)
                await asyncio.to_thread(self.settled, slot)
                recovered.append(slot)
            except Exception as exc:
                await asyncio.to_thread(self.fenced, slot, str(exc))
                blocked.append({'slot': slot, 'reason': str(exc)[:2000], 'repair_required': repair_required})
        metadata = await asyncio.to_thread(self.metadata)
        return {**metadata, 'recovered': recovered, 'blocked': blocked,
                'phase_only': not turns and not metadata['active_reservations']}
