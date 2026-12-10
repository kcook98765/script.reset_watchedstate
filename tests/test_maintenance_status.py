"""The status screen must only observe scheduling state and journal metadata."""
from datetime import datetime, timezone
import importlib
import json
from pathlib import Path
from types import SimpleNamespace
import sys
import tempfile
from unittest import TestCase
from unittest.mock import patch
from lib.maintenance_history import Journal
from lib.maintenance_scheduler import AttemptState, Schedule, schedule_timing, run_loop

class StatusTests(TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory();self.addCleanup(d.cleanup);self.path=Path(d.name)
        self.values=dict(mediascope=1,numberofdays=145,active=True,auto_enabled=True,auto_startup=True,auto_delay=1,
                         auto_interval_hours=1,auto_defer_playback=True,auto_notify=True)
        self.addon=SimpleNamespace(getSettingInt=self.values.__getitem__,getSettingBool=self.values.__getitem__,
                         getLocalizedString=lambda n:{32114:'ETA:{}',32116:'LAST:{} {} {}',32132:'BLOCKED ETA:{}',32133:'FILTER:{} {}'}.get(n,str(n)))
        self.properties={}
        self.clock=100
        gui=SimpleNamespace(Window=lambda _:SimpleNamespace(
            setProperty=self.properties.__setitem__,getProperty=lambda key:self.properties.get(key,''),
            clearProperty=lambda key:self.properties.pop(key,None)))
        with patch.dict(sys.modules,{'xbmcgui':gui}):
            self.status=importlib.reload(importlib.import_module('lib.maintenance_status'))
        self.observer=self.status.Observer(self.path,lambda:self.clock)
        self.state=AttemptState(self.path/'maintenance-schedule.json')
    def describe(self,n=32108):
        return self.status.describe_status(self.path,self.addon,n,now=lambda:10000,clock=lambda:self.clock)
    def test_fresh_profile_status_does_not_create_files(self):
        self.assertEqual(self.describe(32105),'32105\n\nFILTER:32508 145\n\n32111\n\n32117')
        self.observer.write(98,True,False)
        self.assertEqual(self.describe(32105),'32105\n\nFILTER:32508 145\n\n32131\n\n32117')
        self.assertFalse(list(self.path.iterdir()))
    def test_shared_interval_and_latest_auto_preview_manual_ignored(self):
        self.observer.write(30,False,False)
        self.state.save(9999)
        log=Journal(self.path/'maintenance-history.sqlite3')
        log.finish(log.start('startup',True,['episode'],21),'completed')
        log.finish(log.start('manual',False,['movie'],50),'completed')
        before={p.name:p.read_bytes() for p in self.path.iterdir()}
        expected=self.status.format_time(datetime.fromtimestamp(13599,timezone.utc))
        self.assertIn('ETA:'+expected,self.describe(32108))
        self.assertIn('BLOCKED ETA:'+expected,self.describe(32105))
        self.assertNotIn('BLOCKED ETA:',self.describe(32108))
        self.assertIn('32079 32122',self.describe(32108))
        self.assertIn('32079 32122',self.describe(32105))
        self.assertEqual(before,{p.name:p.read_bytes() for p in self.path.iterdir()})
    def test_due_while_paused_and_different_profile(self):
        self.observer.write(30,False,False);self.state.save(6000)
        self.assertIn('32106\n\nFILTER:32508 145\n\n32131',self.describe(32106))
        self.assertIn('32113',self.describe(32108))
        self.assertNotIn('32131',self.describe(32108))
        self.assertIsNone(self.status.Observer(self.path/'elsewhere',lambda:self.clock).read())
    def test_inactive_status_does_not_promise_a_run(self):
        self.values["active"]=False
        self.observer.write(30,True,False)
        self.assertIn("32110",self.describe(32102))
        self.assertNotIn("32113",self.describe(32102))

    def test_stale_invalid_and_running(self):
        self.observer.write(30,False,True)
        self.assertIn('32112',self.describe())
        self.clock+=46
        self.assertIn('32111',self.describe())
        self.properties[self.observer.key]='[0,100,true,3]'
        self.assertIn('32111',self.describe())
    def test_corrupt_schedule_and_database_report_separately(self):
        self.observer.write(30,False,False)
        self.state.path.write_text('bad')
        (self.path/'maintenance-history.sqlite3').write_bytes(b'invalid')
        self.assertIn('32115\n\n32118',self.describe())
    def test_timing_corresponds_to_startup_guard_and_repeat(self):
        s=Schedule(True,True,1,3600,True,True)
        self.assertEqual(schedule_timing(s,0,None,10000,True),(True,10001,None))
        self.assertEqual(schedule_timing(s,15,9950,10000,True),(False,13550,None))
        self.assertEqual(schedule_timing(s,15,6400,10000,True),(True,10000,'startup'))
        self.assertEqual(schedule_timing(s,15,6400,10000,False),(False,10000,'scheduled'))
    def test_broken_status_observer_cannot_stop_real_scheduler(self):
        count=[0]; calls=[]
        def wait(_):count[0]+=1;return count[0]>=2
        def broken(*_):raise RuntimeError('GUI unavailable')
        run_loop(SimpleNamespace(abortRequested=lambda:False,waitForAbort=wait),
                 lambda:Schedule(True,True,1,3600,True,False),lambda:False,
                 lambda trigger,**kw:calls.append(trigger) or 'completed',
                 self.state,lambda:None,lambda _:None,wall_time=lambda:10000+15*count[0],
                 monotonic=lambda:15*count[0],observe=broken)
        self.assertEqual(calls,['startup'])
