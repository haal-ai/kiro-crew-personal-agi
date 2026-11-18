import copy
import tempfile
import unittest
from datetime import datetime,timedelta,timezone
from backend.brain_recovery import BrainRecovery
from backend.maintenance import Maintenance
from backend.sleep_accounting import power_events,repair_sleep_accounting,sleep_intervals
from backend.store import Store


class SleepAccountingTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.store=Store(self.tmp.name);self.at=datetime(2026,11,6,20,tzinfo=timezone.utc)
        self.clock=[self.at];self.m=Maintenance(self.store,lambda:self.clock[0])
        self.recovery=BrainRecovery(self.store,None);self.key='personal-hub-brain-sleep-test'
        self.recovery.prepare(self.key,'Exact bounded evidence')
        claim=self.m.claim_brain(self.key,self.key);self.recovery.claimed(self.key,claim);self.recovery.launched(self.key)
        self.events=[{'time':(self.at+timedelta(seconds=s)).isoformat(),'event':e} for s,e in [(60,'Sleep'),(3500,'DarkWake')]]

    def settle(self,**kw):
        self.clock[0]+=timedelta(seconds=3600)
        self.m.finish(self.key,confirmed_stopped=True,**kw);self.recovery.settled(self.key)

    def test_preview_apply_and_repeat_preserve_limits_and_attempt_count(self):
        self.settle();before=self.m.state()
        preview=repair_sleep_accounting(self.store,self.events)
        self.assertEqual(preview['credited_seconds'],3440)
        self.assertEqual(self.m.state(),before)
        fixed=repair_sleep_accounting(self.store,self.events,apply=True)
        self.assertEqual(fixed['credited_seconds'],3440)
        self.assertEqual(self.m.state()['days']['dreaming']['charged_seconds'],160)
        self.assertEqual(self.m.state()['days']['dreaming']['steps'],1)
        self.assertEqual(self.m.settings(),before['settings'])
        self.assertEqual(repair_sleep_accounting(self.store,self.events,apply=True)['credited_seconds'],0)
        with self.store.read() as db:self.assertEqual(len(self.store._list(db,'maintenance-time-correction')),1)

    def test_active_or_inexact_or_awake_accounted_turns_are_never_credited(self):
        self.assertEqual(repair_sleep_accounting(self.store,self.events,apply=True)['credited_seconds'],0)
        self.settle()
        with self.store.db() as db:
            turn=self.store._get(db,'brain-turn',self.key);turn['prompt']='Changed evidence';self.store._put(db,'brain-turn',turn)
        self.assertEqual(repair_sleep_accounting(self.store,self.events,apply=True)['credited_seconds'],0)
        with self.store.db() as db:
            turn['prompt']='Exact bounded evidence';self.store._put(db,'brain-turn',turn)
            lease=self.store._get(db,'maintenance-lease',self.key);lease['accounting_basis']='awake_elapsed';self.store._put(db,'maintenance-lease',lease)
        self.assertEqual(repair_sleep_accounting(self.store,self.events,apply=True)['credited_seconds'],0)

    def test_invalid_or_open_sleep_evidence_cannot_create_a_credit(self):
        self.settle()
        self.assertEqual(repair_sleep_accounting(self.store,self.events[:1])['credited_seconds'],0)
        for bad in (self.events[::-1],self.events+self.events[-1:], [{'time':'2026-11-06T20:00:00','event':'Sleep'}]):
            with self.assertRaises(ValueError):repair_sleep_accounting(self.store,bad,apply=True)
        self.assertEqual(self.m.state()['days']['dreaming']['charged_seconds'],3600)

    def test_parser_ignores_wake_requests_and_handles_timezones(self):
        text='''2026-11-06 21:01:00 +0100 Sleep Entering Sleep state due to Idle Sleep
2026-11-06 21:01:00 +0100 Wake Requests [process=bad should not count]
2026-11-06 21:58:20 +0100 DarkWake DarkWake from Normal Sleep
2026-11-06 22:00:00 +0100 Wake Requests [not an actual wake]'''
        events=power_events(text);self.assertEqual(len(events),2)
        a,b=sleep_intervals(events)[0];self.assertEqual((b-a).total_seconds(),3440)

    def test_initialization_credit_preserves_same_bank_limit_cursor_and_daily_ledger(self):
        self.settle()
        from backend.initialization import Initialization
        bank=Initialization(self.store);run=bank.start('sleep-init',14400)
        ident=run['id'];key='personal-hub-brain-initial-sleep'
        bank.update(ident,capture_complete=True,cursor={'phase':'done','checkpoint':7})
        self.recovery.prepare(key,'Exact initialization evidence')
        claim=self.m.claim_initialization(key,key,ident)
        self.recovery.claimed(key,claim);self.recovery.launched(key)
        start=self.clock[0];self.clock[0]+=timedelta(seconds=3600)
        self.m.finish(key,confirmed_stopped=True);self.recovery.settled(key)
        events=[{'time':(start+timedelta(seconds=s)).isoformat(),'event':e} for s,e in [(60,'Sleep'),(3500,'Wake')]]
        daily=self.m.state()['days']['dreaming']
        result=repair_sleep_accounting(self.store,events,apply=True)
        self.assertEqual(result['credited_seconds'],3440)
        fixed=bank.get(ident);self.assertEqual(fixed['budget_seconds'],14400)
        self.assertEqual(fixed['charged_seconds'],160);self.assertEqual(fixed['steps'],1)
        self.assertEqual(fixed['cursor']['checkpoint'],7)
        self.assertEqual(self.m.state()['days']['dreaming'],daily)
