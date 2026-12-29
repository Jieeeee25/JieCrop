import os,sys,json,tempfile,time,unittest
from pathlib import Path
from unittest.mock import Mock,patch
sys.path.insert(0,os.environ.get("JIECROP_TEST_ROOT",str(Path(__file__).resolve().parents[1])))
from mirror_diagnostics import DiagnosticLog,CaptureTrace
import numpy as np
import JieMirror as m
class FakeLog:
    def __init__(self):self.rows=[]
    def emit(self,event,**fields):self.rows.append({"event":event,**fields})
def state(**kwargs):
    v=dict(generation=0,minimized=False,source_visible=True,preview_visible=True,parked=True,
           auto_park=True,broken=False,reconnecting=False,paused=False,rescale=False,control_present=True)
    v.update(kwargs);return v
class DiagnosticsTests(unittest.TestCase):
    def fixture(self):
        log=FakeLog();t=CaptureTrace(10,20,log);t.last_frame=t.last_present=0
        return t,log
    def test_idle_is_not_mistaken_for_confirmed_capture_failure(self):
        t,log=self.fixture();t.observe(11,state(),[])
        self.assertIn("no_capture_frame_10s_static_or_stalled",log.rows[-1]["flags"])
        t.observe(12,state(minimized=True,paused=True),[])
        self.assertIn("source_minimized",log.rows[-1]["flags"])
        self.assertNotIn("no_capture_frame_10s_static_or_stalled",log.rows[-1]["flags"])
    def test_frame_capture_presentation_and_paint_are_distinguished(self):
        t,log=self.fixture();data=np.zeros((32,32,4),dtype=np.uint8)
        t.frame(data,32,32,5);t.frame(data,32,32,5.1)
        self.assertEqual(t.sample_changes,1)
        t.observe(5.2,state(),[])
        self.assertIn("capture_to_presentation_lag",log.rows[-1]["flags"])
        data[:]=255;t.frame(data,32,32,5.3);self.assertEqual(t.sample_changes,2)
        t.present(t.captured,5.3);t.observe(5.4,state(),[dict(visible=True,painted_seq=1,paint_age_s=3)])
        self.assertIn("presentation_to_paint_lag",log.rows[-1]["flags"])
        self.assertNotIn("capture_to_presentation_lag",log.rows[-1]["flags"])
        self.assertNotIn("_sample",log.rows[-1]);self.assertNotIn("pixels",log.rows[-1])
    def test_input_no_frame_then_recovery(self):
        t,log=self.fixture();t.input_sent("click",1)
        t.observe(3.1,state(),[]);t.observe(3.2,state(),[])
        self.assertEqual(sum(r["event"]=="input_without_frame_2s" for r in log.rows),1)
        t.frame(np.zeros((8,8,4),dtype=np.uint8),8,8,3.3);t.observe(3.4,state(),[])
        self.assertTrue(any(r["event"]=="frame_after_input" for r in log.rows))
    def test_watchdog_recovery_and_rotation(self):
        with tempfile.TemporaryDirectory() as tmp:
            log=DiagnosticLog(tmp,max_bytes=700,backups=3);log.start()
            log.heartbeat_at=time.monotonic()-4;time.sleep(.7)
            log.heartbeat("ui_tick_complete");time.sleep(.7)
            for i in range(30):log.emit("rotation_test",number=i)
            log.close();files=list(Path(tmp).glob("mirror-diagnostics.jsonl*"))
            self.assertLessEqual(len(files),4)
            records=[]
            for f in files:records.extend(json.loads(x) for x in f.read_text().splitlines())
            self.assertTrue(any(r["event"]=="app_stop" for r in records))
        with tempfile.TemporaryDirectory() as tmp:
            log=DiagnosticLog(tmp);log.start();log.heartbeat_at=time.monotonic()-4;time.sleep(.7)
            log.heartbeat("ui_tick_complete");time.sleep(.7);log.close()
            events=[json.loads(x)["event"] for x in log.path.read_text().splitlines()]
            self.assertIn("ui_heartbeat_stalled",events);self.assertIn("ui_heartbeat_recovered",events)
    def test_manual_marker_calls_source_snapshot(self):
        host=Mock();source=Mock();source.h=10;host.sources={10:source};host.keep.isChecked.return_value=False
        with patch.object(m,"DIAG") as diag:
            m.Host.mark_diagnostics(host)
            diag.emit.assert_called_once_with("user_reported_stall",source=None)
            source.diagnostic_snapshot.assert_called_once_with(False,force=True)
if __name__=="__main__":unittest.main(verbosity=2)