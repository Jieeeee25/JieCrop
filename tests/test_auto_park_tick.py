import sys, threading, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import JieMirror as m

class Preview:
    crop=True
    interactive=False
    def isVisible(self): return True
    def isMinimized(self): return False
    def setWindowTitle(self,title): pass
    def sync_return_state(self): pass

class TickIntegration(unittest.TestCase):
    def test_actual_tick_only_parks_after_continuous_inactivity(self):
        s=m.Source.__new__(m.Source)
        s.h=10;s.valid=lambda:True;s.views=[Preview()]
        s.original=None;s.restore_at=0;s.auto_park=m.AutoParkDelay(5)
        s.lock=threading.Lock()
        s.latest=s.image=s.control=None;s.arrived=0;s.next_retry=1000
        s.capture_broken=s.reconnecting=False;s.sent_frame=s.sent_at=None
        focused=[False];parked=[]
        s.source_focused=lambda:focused[0]
        def park():
            parked.append(True);s.original=(1,);return True
        s.park=park
        def tick(now,focus=False):
            focused[0]=focus
            with patch.object(m.time,'monotonic',return_value=now):
                s.tick(True)
        with patch.object(m.gui,'IsIconic',return_value=False),patch.object(m,'virtual_work',return_value=(0,0,1000,1000)):
            tick(0);tick(4.9);self.assertEqual(parked,[])
            tick(4.95,True);tick(5);tick(9.9);self.assertEqual(parked,[])
            tick(10);self.assertEqual(len(parked),1)
            tick(20);self.assertEqual(len(parked),1)
        s.original=None;s.auto_park.reset();s.restore_at=0
        with patch.object(m.gui,'IsIconic',return_value=True),patch.object(m,'virtual_work',return_value=None):
            tick(30);tick(40);self.assertEqual(len(parked),1)

if __name__=='__main__': unittest.main(verbosity=2)