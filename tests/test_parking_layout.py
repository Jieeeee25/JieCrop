import unittest,sys
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from parking_layout import park_layout, valid_layout, size
import JieMirror as m
import display_profile as display
WORK=(2560,0,10240,4272)
FULL=(2560,1392)
class PureLayout(unittest.TestCase):
    def test_single_keeps_size(self):
        self.assertEqual(park_layout(WORK,[],(600,400)),[(2560,0,3160,400)])
    def test_nine_full_windows_not_resized_or_repositioned(self):
        result=[]
        for i in range(9):
            old=list(result)
            result=park_layout(WORK,result,FULL)
            self.assertEqual(result[:-1],old)
            self.assertTrue(valid_layout(result,WORK))
            self.assertEqual(size(result[-1]),FULL)
        with self.assertRaises(ValueError):park_layout(WORK,result,FULL)
    def test_cannot_fit_without_resize(self):
        with self.assertRaises(ValueError):park_layout((0,0,2560,1392),[(0,0,2560,1392)],FULL)
    def test_negative_coordinates_and_odd_size(self):
        rect=(-2561,-11,0,1380)
        self.assertTrue(valid_layout(park_layout(rect,[],(1001,301)),rect))
    def test_modes_prefer_large_but_fallback(self):
        from types import SimpleNamespace
        modes=[(2560,1440),(5120,1440),(7680,4320)]
        def enum(_,i):
            if i>=len(modes):raise display.a.error('end')
            return SimpleNamespace(PelsWidth=modes[i][0],PelsHeight=modes[i][1],DisplayFrequency=60)
        with patch.object(display.a,'EnumDisplaySettings',side_effect=enum):
            self.assertEqual(display.canvas_mode('virtual',(2560,1440,60)),(7680,4320))
            modes.pop()
            self.assertEqual(display.canvas_mode('virtual',(2560,1440,60)),(5120,1440))

class ActualPark(unittest.TestCase):
    def setUp(self):
        m._PARKED.clear()
        self.rects={1:(0,0,2560,1392),2:(0,0,2560,1392)}
        self.saved=dict(self.rects)
        self.minimum={}
        self.sources=[]
        for h in (1,2):
            s=m.Source.__new__(m.Source);s.h=h;s.pid=h;s.original=None;s.ended=False
            s.valid=lambda:True;s.rescale=False
            self.sources.append(s)
        def setpos(h,_,x,y,w,ht,flags):
            w=max(w,self.minimum.get(h,0));self.rects[h]=(x,y,x+w,y+ht)
        def placement(h):
            return (0,3,(0,0),(0,0),self.rects[h])
        def setplacement(h,p):
            self.rects[h]=p[4]
        def bounds(h):
            x,y,r,b=self.rects[h];return x,y,r-x,b-y
        mocks={'GetWindowRect':lambda h:self.rects[h], 'GetWindowPlacement':placement,
               'SetWindowPlacement':setplacement,'SetWindowPos':setpos,'IsWindow':lambda h:True,
               'IsIconic':lambda h:False,'ShowWindow':lambda *args:None}
        for k,v in mocks.items():
            p=patch.object(m.gui,k,side_effect=v);p.start();self.addCleanup(p.stop)
        for k,v in {'bounds':bounds,'virtual_work':lambda:WORK,'pid':lambda h:h}.items():
            p=patch.object(m,k,side_effect=v);p.start();self.addCleanup(p.stop)
        self.addCleanup(m._PARKED.clear)
    def test_maximized_not_enlarged_and_restore(self):
        a,b=self.sources
        self.assertTrue(a.park());old=self.rects[1]
        self.assertTrue(b.park())
        self.assertTrue(valid_layout(list(self.rects.values()),WORK))
        self.assertEqual(old,self.rects[1])
        self.assertEqual([size(z) for z in self.rects.values()],[FULL,FULL])
        b.bring_back();a.bring_back()
        self.assertEqual(self.rects,self.saved)
    def test_minimum_size_failure_does_not_move_old_windows(self):
        a,b=self.sources
        self.assertTrue(a.park());old=self.rects[1]
        self.minimum[2]=3000
        with self.assertRaises(ValueError):b.park()
        self.assertEqual(self.rects[1],old)
        self.assertEqual(self.rects[2],self.saved[2])
        self.assertIsNone(b.original)
        self.assertEqual(len(m._PARKED),1)
    def test_no_slot_does_not_resize_or_move_existing(self):
        a,b=self.sources
        with patch.object(m,'virtual_work',return_value=(2560,0,5120,1392)):
            self.assertTrue(a.park());old=self.rects[1]
            with self.assertRaises(ValueError):b.park()
            self.assertEqual(self.rects[1],old)
            self.assertEqual(self.rects[2],self.saved[2])

if __name__=='__main__': unittest.main(verbosity=2)
