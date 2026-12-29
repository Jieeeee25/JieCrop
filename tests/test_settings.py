import os,sys,unittest,tempfile,copy
from pathlib import Path
from unittest.mock import Mock,patch
sys.path.insert(0,os.environ.get("JIECROP_TEST_ROOT",str(Path(__file__).resolve().parents[1])))
import mirror_settings as cfg
import JieMirror as m
from PySide6.QtGui import QKeySequence,QFontDatabase
from PySide6.QtTest import QTest
app=m.QApplication.instance() or m.QApplication([])
app.setQuitOnLastWindowClosed(False)
if not QFontDatabase.families():
    for n in ("msyh.ttc","msyhbd.ttc","segoeui.ttf"):
        p=Path(os.environ["WINDIR"])/"Fonts"/n
        if p.exists():QFontDatabase.addApplicationFont(str(p))
class SettingsTests(unittest.TestCase):
    def controller(self):
        calls=[]
        reg=Mock(side_effect=lambda ident,mods,key:(calls.append(("register",ident,mods,key)),True)[1])
        unreg=Mock(side_effect=lambda ident:calls.append(("unregister",ident)))
        h=cfg.HotkeyRegistration(reg,unreg)
        h.commit(h.prepare(cfg.DEFAULTS["hotkey"]))
        return h,calls,reg,unreg
    def test_hotkey_parse_and_mapping(self):
        self.assertEqual(cfg.hotkey_parts(cfg.parse_hotkey_text("Ctrl+Alt+J")),(0x4003,74))
        self.assertEqual(cfg.hotkey_parts(cfg.parse_hotkey_text("Meta+Shift+F9")),(0x400c,0x78))
        self.assertEqual(cfg.hotkey_parts(cfg.parse_hotkey_text("F8")),(0x4000,0x77))
        for bad in ("J","Ctrl+F12","Ctrl+Alt+J, Ctrl+K","Ctrl+Ctrl+J",""):
            with self.subTest(bad=bad),self.assertRaises(ValueError):cfg.parse_hotkey_text(bad)
    def test_persistent_manual_mode_fractional_delay(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"settings.json"
            original={**cfg.DEFAULTS,"auto_park":False,"auto_park_delay_seconds":2.5,"hotkey":cfg.parse_hotkey_text("Ctrl+Shift+K"),"custom":7}
            cfg.save_settings(p,original)
            saved=cfg.load_settings(p)
            self.assertFalse(saved["auto_park"])
            self.assertEqual(saved["auto_park_delay_seconds"],2.5)
            self.assertEqual(cfg.hotkey_label(saved["hotkey"]),"Ctrl+Shift+K")
            self.assertEqual(saved["custom"],7)
            self.assertFalse(p.with_name(p.name+".tmp").exists())
    def test_hotkey_two_phase_and_conflict_preserves_original(self):
        h,calls,reg,unreg=self.controller()
        old=h.current.copy()
        reg.side_effect=lambda *a:False
        with self.assertRaises(ValueError):h.prepare(cfg.parse_hotkey_text("Ctrl+Shift+K"))
        self.assertEqual(h.current,old);unreg.assert_not_called()
        reg.side_effect=lambda *a:True
        token=h.prepare(cfg.parse_hotkey_text("Ctrl+Shift+K"))
        self.assertEqual(h.current,old);unreg.assert_not_called();h.rollback(token)
        unreg.assert_called_once_with(2);self.assertEqual(h.current,old)
        token=h.prepare(cfg.parse_hotkey_text("Ctrl+Shift+K"));h.commit(token)
        self.assertEqual(h.current_id,2);self.assertEqual(cfg.hotkey_label(h.current),"Ctrl+Shift+K")
        self.assertEqual(unreg.call_args_list[-1].args,(1,))
    def test_actual_host_applies_manual_mode_and_delay_to_existing_sources(self):
        h,calls,reg,unreg=self.controller();host=Mock();host.hotkeys=h
        src=Mock();src.auto_park=m.AutoParkDelay(5);src.auto_park.due(0,enabled=True,cropped=True,focused=False,parked=False,ready=True);host.sources={1:src}
        with tempfile.TemporaryDirectory() as t,patch.object(m,"CONFIG",copy.deepcopy(cfg.DEFAULTS)),patch.object(m,"SETTINGS_PATH",Path(t)/"settings.json"):
            m.Host.apply_settings(host,{**m.CONFIG,"auto_park":False,"auto_park_delay_seconds":8.5,"hotkey":cfg.parse_hotkey_text("Ctrl+Shift+K")})
            self.assertFalse(m.CONFIG["auto_park"]);self.assertEqual(src.auto_park.seconds,8.5)
            self.assertIsNone(src.auto_park.inactive_since)
            self.assertFalse(src.auto_park.due(99,enabled=False,cropped=True,focused=False,parked=False,ready=True))
            self.assertEqual(cfg.load_settings(m.SETTINGS_PATH)["auto_park_delay_seconds"],8.5)
            self.assertEqual(cfg.hotkey_label(h.current),"Ctrl+Shift+K")
            invalid={**m.CONFIG,"hotkey":cfg.parse_hotkey_text("Ctrl+Alt+U")}
            reg.side_effect=lambda *args:False
            with self.assertRaises(ValueError):m.Host.apply_settings(host,invalid)
            self.assertEqual(cfg.hotkey_label(m.CONFIG["hotkey"]),"Ctrl+Shift+K")
    def test_write_failure_keeps_old_hotkey_and_config(self):
        h,calls,reg,unreg=self.controller();host=Mock();host.hotkeys=h;host.sources={}
        with patch.object(m,"CONFIG",copy.deepcopy(cfg.DEFAULTS)),patch.object(m,"save_settings",side_effect=OSError("disk")):
            with self.assertRaises(OSError):m.Host.apply_settings(host,{**m.CONFIG,"hotkey":cfg.parse_hotkey_text("Ctrl+Shift+K")})
            self.assertEqual(cfg.hotkey_label(h.current),"Ctrl+Alt+J")
            self.assertEqual(cfg.hotkey_label(m.CONFIG["hotkey"]),"Ctrl+Alt+J")
            unreg.assert_called_once_with(2)
    def test_qt_settings_dialog_values_and_submission(self):
        host=Mock()
        with patch.object(m,"CONFIG",copy.deepcopy(cfg.DEFAULTS)):
            dlg=m.SettingsDialog(host);dlg.show();QTest.qWait(30)
            try:
                self.assertTrue(dlg.delay.isEnabled())
                dlg.delay.setValue(12.5)
                dlg.mode.setCurrentIndex(1);self.assertFalse(dlg.delay.isEnabled())
                dlg.shortcut.setKeySequence(QKeySequence("Ctrl+Shift+K"))
                dlg.submit()
                saved=host.apply_settings.call_args.args[0]
                self.assertFalse(saved["auto_park"]);self.assertEqual(saved["auto_park_delay_seconds"],12.5)
                self.assertEqual(cfg.hotkey_label(saved["hotkey"]),"Ctrl+Shift+K")
            finally:dlg.close()
if __name__=="__main__":unittest.main(verbosity=2)