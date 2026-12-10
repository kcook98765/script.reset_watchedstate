import importlib
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from lib.maintenance_history import Journal
from lib.maintenance_rpc import RPCError


class EngineTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.base = Path(d.name)
        settings = dict(active=True, dryrun=True, mediascope=2, numberofdays=21,
                        auto_enabled=True, auto_defer_playback=True, auto_startup=True,
                        auto_delay=30, auto_interval_hours=24, auto_notify=False,
                        auto_write_policy="", history_days=90, history_mb=50,
                        preventdialog=True)
        self.settings = settings
        self.addon = SimpleNamespace(
            getAddonInfo=lambda key: str(self.base) if key == "profile" else "Fixture",
            getLocalizedString=lambda key: "{} {} {} {} {} {} {}" if key == 32081 else
                {32002:"{}",32006:"{} {}",32004:"{} {} {}",32016:"{}",32070:"{} of {}; {} remaining",
                 32073:"{} {} {} {}"}.get(key,"Fixture"),
            getSettingBool=settings.__getitem__,getSettingInt=settings.__getitem__,
            getSettingString=settings.__getitem__,setSettingString=settings.__setitem__)
        self.dialog = Mock()
        self.dialog.yesno.return_value = True
        self.player = Mock()
        self.player.isPlaying.return_value = False
        self.monitor = Mock()
        self.monitor.abortRequested.return_value=False
        gui = SimpleNamespace(Dialog=lambda:self.dialog,DialogProgress=Mock(),
                              DialogProgressBG=Mock())
        gui.DialogProgress.return_value.iscanceled.return_value=False
        self.gui=gui
        modules = patch.dict(sys.modules, {
            "xbmc":SimpleNamespace(Monitor=lambda:self.monitor,Player=lambda:self.player,log=Mock(),
                                   LOGERROR=4,LOGWARNING=3),
            "xbmcaddon":SimpleNamespace(Addon=lambda _:self.addon),
            "xbmcgui":gui,
            "xbmcvfs":SimpleNamespace(translatePath=lambda x:x)})
        modules.start()
        self.addCleanup(modules.stop)
        self.mod = importlib.reload(importlib.import_module("lib.maintenance_app"))
        self.item=dict(kind="movie",id=5,label="Fixture movie",title="Fixture movie",file="smb://owner:p@nas/a.mkv",
                       uniqueid={},playcount=2,lastplayed="2010-01-01 00:00:00")
        collector=patch.object(self.mod.remote,"collect",return_value=[self.item])
        self.collect=collector.start()
        self.addCleanup(collector.stop)
        current=patch.object(self.mod.remote,"get_current",side_effect=[
            self.item, dict(self.item,playcount=0,lastplayed="")])
        self.current=current.start()
        self.addCleanup(current.stop)
        reset=patch.object(self.mod.remote,"reset")
        self.write=reset.start()
        self.addCleanup(reset.stop)

    def journal(self):
        return Journal(self.base / "maintenance-history.sqlite3")

    def permit(self):
        self.settings["dryrun"]=False
        self.settings["auto_write_policy"]=self.mod.fingerprint((2,21))

    def test_global_preview_all_modes(self):
        for trigger,bg in (("manual",False),("manual",True),("startup",True),("scheduled",True)):
            self.assertEqual(self.mod.run(trigger, bg),"completed")
        self.write.assert_not_called()
        self.current.assert_not_called()
        self.assertEqual([r["trigger"] for r in self.journal().list_runs()],
                         ["scheduled","startup","manual","manual"])
        self.assertEqual(self.dialog.textviewer.call_count,2)

    def test_live_automatic_status_and_preflight_without_library_access(self):
        status = lambda: self.mod.automatic_status(self.addon)
        self.assertEqual(status(), "dry_run")
        self.assertTrue(self.mod.automatic_ready(self.addon))
        self.settings["active"] = False
        self.assertEqual(status(), "inactive")
        self.settings.update(active=True, auto_enabled=False)
        self.assertEqual(status(), "disabled")
        self.settings.update(auto_enabled=True, mediascope=3)
        self.assertEqual(status(), "invalid")
        self.settings.update(mediascope=2, dryrun=False)
        self.assertEqual(status(), "needs_approval")
        self.assertFalse(self.mod.automatic_ready(self.addon))
        self.permit()
        self.assertEqual(status(), "approved")
        self.player.isPlaying.return_value = True
        self.assertEqual(status(), "playback")
        self.collect.assert_not_called()
        self.write.assert_not_called()
        self.dialog.assert_not_called()

    def test_menu_exposes_missing_approval_without_running(self):
        self.settings["dryrun"] = False
        self.dialog.select.return_value = 8
        self.dialog.yesnocustom.return_value = 0
        self.addon.getLocalizedString = str
        self.mod.main(["menu"])
        self.dialog.yesnocustom.assert_called_once_with("32101", "32142", "32143",
                                                       nolabel="32137", yeslabel="32138")
        self.dialog.yesno.assert_not_called()
        self.assertEqual(self.settings["auto_write_policy"], "")
        self.write.assert_not_called()
        self.assertFalse(list(self.base.iterdir()))
        self.collect.assert_not_called()

    def test_status_action_requires_separate_confirmation(self):
        self.settings["dryrun"] = False
        self.dialog.yesnocustom.return_value = 1
        self.dialog.yesno.return_value = False
        self.mod.main(["automatic_status"])
        self.assertEqual(self.dialog.yesno.call_count, 1)
        self.assertEqual(self.settings["auto_write_policy"], "")
        self.dialog.yesno.reset_mock()
        self.dialog.yesno.return_value = True
        self.mod.main(["automatic_status"])
        self.assertEqual(self.dialog.yesno.call_count, 1)
        self.assertTrue(self.mod.automatic_ready(self.addon))
        self.assertFalse(list(self.base.iterdir()))
        self.write.assert_not_called()

    def test_status_action_rejects_changed_filter(self):
        self.settings["dryrun"] = False
        def choose(*_, **__):
            self.settings["numberofdays"] = 145
            return True
        self.dialog.yesnocustom.side_effect = lambda *a, **kw: int(choose(*a, **kw))
        self.mod.main(["automatic_status"])
        self.dialog.yesnocustom.assert_called_once()
        self.dialog.yesno.assert_not_called()
        self.dialog.ok.assert_called_once()
        self.assertEqual(self.settings["auto_write_policy"], "")
        self.write.assert_not_called()

    def test_status_details_remain_read_only(self):
        self.settings["dryrun"] = False
        self.dialog.yesnocustom.side_effect = [2, 0]
        self.mod.main(["automatic_status"])
        self.dialog.textviewer.assert_called_once()
        self.dialog.yesno.assert_not_called()
        self.assertFalse(self.mod.automatic_ready(self.addon))

    def test_no_status_approval_button_for_preview_or_approved_mode(self):
        self.mod.main(["automatic_status"])
        self.permit()
        self.mod.main(["automatic_status"])
        self.dialog.yesno.assert_not_called()
        self.assertEqual(self.dialog.textviewer.call_count, 2)
        self.write.assert_not_called()

    def test_automatic_approval_is_explicit_reusable_and_does_not_run(self):
        self.settings.update(dryrun=False,mediascope=1,numberofdays=145)
        self.addon.getLocalizedString = lambda n: {32134:"Saved {} {}",32508:"Episodes"}.get(n, str(n))
        self.mod.main(["authorize"])
        self.dialog.yesno.assert_called_once()
        self.dialog.ok.assert_called_once_with("Fixture", "Saved Episodes 145")
        self.assertTrue(self.mod.automatic_ready(self.addon))
        self.assertTrue(self.mod.automatic_ready(self.addon))
        self.settings["numberofdays"]=120
        self.assertFalse(self.mod.automatic_ready(self.addon))
        self.write.assert_not_called()
        self.assertFalse(list(self.base.iterdir()))

    def test_approval_cancel_and_change_during_confirmation_fail_closed(self):
        self.settings["dryrun"]=False
        self.dialog.yesno.return_value=False
        self.mod.main(["authorize"])
        self.assertFalse(self.mod.automatic_ready(self.addon))
        self.dialog.ok.assert_not_called()
        def change(*_):
            self.settings["numberofdays"]=23
            return True
        self.dialog.yesno.side_effect=change
        self.mod.main(["authorize"])
        self.dialog.ok.assert_called_once()
        self.assertFalse(self.mod.automatic_ready(self.addon))
        self.write.assert_not_called()

    def test_history_distinguishes_applied_age_from_reset_count(self):
        self.addon.getLocalizedString = lambda key: {
            32078:"{} {} {} {}",32081:"{} cutoff {} matched {} reset {} skipped {} failed {} unverified {}",
            32139:"History does not undo",32508:"TV episodes only"}.get(key,str(key))
        j=self.journal()
        j.finish(j.start("scheduled",False,["episode"],60),"completed")
        self.mod.show_history(j,self.dialog,self.addon.getLocalizedString,last_only=True)
        content=self.dialog.textviewer.call_args.args[1]
        self.assertIn("TV episodes only cutoff 60 matched 0 reset 0",content)
        self.assertIn("History does not undo",content)

    def test_automatic_playback_after_a_write_consumes_attempt(self):
        self.permit()
        self.collect.return_value = [self.item, dict(self.item, id=6)]
        self.write.side_effect = lambda _: setattr(self.player.isPlaying, "return_value", True)
        self.assertEqual(self.mod.run("startup"), "interrupted")
        self.write.assert_called_once_with(self.item)
        self.assertEqual(self.journal().list_runs()[0]["status"], "interrupted")

    def test_manual_write_records_pending_before_rpc_and_observes_after(self):
        self.settings["dryrun"]=False
        def inspect(_):
            j=self.journal()
            row=j.list_items(j.list_runs()[0]["run_id"])[0]
            self.assertEqual(row["status"],"pending")
            self.assertNotIn("owner:p",str(row))
        self.write.side_effect=inspect
        self.assertEqual(self.mod.run(),"completed")
        self.dialog.yesno.assert_called_once()
        self.write.assert_called_once_with(self.item)
        self.assertEqual(self.journal().list_runs()[0]["success"],1)

    def test_policy_change_revokes_previous_authorization(self):
        self.permit()
        self.settings["numberofdays"]=22
        self.assertEqual(self.mod.run("startup"),"blocked")
        self.assertEqual(self.settings["auto_write_policy"],"unset")
        self.write.assert_not_called()

    def test_automatic_defers_with_playback(self):
        self.permit()
        self.player.isPlaying.return_value=True
        self.assertEqual(self.mod.run("scheduled"),"deferred")
        self.write.assert_not_called()
        self.dialog.assert_not_called()

    def test_scope_change_after_confirmation_or_dryrun_blocks_write(self):
        self.settings["dryrun"]=False
        def change(*_):
            self.settings["dryrun"]=True
            return True
        self.dialog.yesno.side_effect=change
        self.assertEqual(self.mod.run(),"cancelled")
        self.write.assert_not_called()

    def test_confirmed_change_skips_replayed_media(self):
        self.settings["dryrun"]=False
        self.current.side_effect=None
        self.current.return_value=dict(self.item,playcount=3)
        self.assertEqual(self.mod.run(),"completed")
        self.assertEqual(self.journal().list_runs()[0]["skipped"],1)
        self.write.assert_not_called()

    def test_ambiguous_write_is_never_replayed_or_marked_success(self):
        self.permit()
        self.write.side_effect=RPCError("ambiguous acknowledgement")
        self.assertEqual(self.mod.run("startup"),"partial")
        self.write.assert_called_once()
        self.assertEqual(self.journal().list_runs()[0]["uncertain"],1)

    def test_parallel_run_fails_closed(self):
        with self.mod.lease(self.base) as acquired:
            self.assertTrue(acquired)
            self.assertEqual(self.mod.run(),"busy")
        self.collect.assert_not_called()

    def test_journal_error_before_write_fails_closed(self):
        self.settings["dryrun"]=False
        with patch.object(Journal,"add",side_effect=OSError("disk failure")):
            self.assertEqual(self.mod.run(),"failed")
        self.write.assert_not_called()
