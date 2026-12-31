"""Bounded, metadata-only diagnostics for the WGC -> preview pipeline."""
import datetime
import hashlib
import json
import os
from pathlib import Path
import queue
import threading
import time
import uuid

class DiagnosticLog:
    def __init__(self, directory, max_bytes=2*1024*1024, backups=3):
        self.directory=Path(directory);self.path=self.directory/'mirror-diagnostics.jsonl'
        self.max_bytes=max_bytes;self.backups=backups
        self.session=uuid.uuid4().hex[:12]
        self.queue=queue.Queue(maxsize=1024)
        self.running=False;self.thread=None;self.heartbeat_at=time.monotonic()
        self.stage='startup';self.dropped=0
        self.stalled=False
    def heartbeat(self,stage):
        self.stage=stage;self.heartbeat_at=time.monotonic()
    def emit(self,event,**fields):
        if not self.running:return
        # Callers pass only typed operational metadata; never serialize frames or text.
        row={'time':datetime.datetime.now().astimezone().isoformat(timespec='milliseconds'),
             'session':self.session,'event':event,**fields}
        try:self.queue.put_nowait(row)
        except queue.Full:self.dropped+=1
    def start(self):
        if self.running:return
        try:self.directory.mkdir(parents=True,exist_ok=True)
        except OSError:return
        self.running=True;self.heartbeat('startup')
        self.thread=threading.Thread(target=self._run,daemon=True,name='JieCropDiagnosticWriter')
        self.thread.start();self.emit('app_start',pid=os.getpid(),schema=1,app_version='1.5.1')
    def close(self):
        if not self.running:return
        self.emit('app_stop');self.running=False
        if self.thread:self.thread.join(timeout=1.5)
    def _write(self,row):
        if self.path.exists() and self.path.stat().st_size>=self.max_bytes:
            for i in range(self.backups,1,-1):
                prev=self.path.with_name(self.path.name+f'.{i-1}')
                dest=self.path.with_name(self.path.name+f'.{i}')
                if prev.exists():os.replace(prev,dest)
            os.replace(self.path,self.path.with_name(self.path.name+'.1'))
        with self.path.open('a',encoding='utf-8') as f:
            f.write(json.dumps(row,ensure_ascii=False,separators=(',',':'))+'\n')
    def _run(self):
        while self.running or not self.queue.empty():
            try:
                row=self.queue.get(timeout=0.5)
                try:self._write(row)
                except (OSError,TypeError,ValueError):pass
            except queue.Empty:pass
            if not self.running:continue
            age=time.monotonic()-self.heartbeat_at
            if age>=3 and not self.stalled:
                self.stalled=True
                self.emit('ui_heartbeat_stalled',heartbeat_age_s=round(age,2),last_stage=self.stage)
            elif age<1 and self.stalled:
                self.stalled=False;self.emit('ui_heartbeat_recovered',last_stage=self.stage)
            if self.dropped and not self.queue.full():
                n=self.dropped;self.dropped=0;self.emit('diagnostic_records_dropped',count=n)

DIAG=DiagnosticLog(Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'JieCrop'/'diagnostics')

class CaptureTrace:
    def __init__(self,hwnd,pid,log=DIAG):
        self.hwnd=int(hwnd);self.pid=int(pid);self.log=log
        self.captured=0;self.presented=0;self.presented_seq=0
        self.sample_changes=0;self._sample=None;self.frame_size=None
        now=time.monotonic();self.last_frame=now;self.last_present=now;self.last_visual_change=now;self.source_size=None
        self.last_input=None;self.input_seq=0;self.input_warned=False
        self.last_snapshot=0;self.flags=None
    def event(self,name,**fields):
        self.log.emit(name,source=self.hwnd,pid=self.pid,**fields)
    def frame(self,data,width,height,now):
        self.captured+=1;self.last_frame=now;self.frame_size=[int(width),int(height)]
        # Compare a tiny sample in memory only. Never persist pixels or hashes.
        try:
            sample=data[::max(1,height//16),::max(1,width//16)]
            digest=hashlib.blake2b(sample.tobytes(),digest_size=8).digest()
            if self._sample!=digest:
                self.sample_changes+=1;self.last_visual_change=now
            self._sample=digest
        except Exception:pass
    def present(self,seq,now):
        self.presented+=1;self.presented_seq=seq;self.last_present=now
    def input_sent(self,kind,now,seq=None):
        self.last_input=now;self.input_seq=self.captured if seq is None else seq;self.input_warned=False
        self.event('input_dispatched',kind=kind,capture_seq=self.input_seq)
    def observe(self,now,state,views,force=False):
        frame_age=max(0,now-self.last_frame);present_age=max(0,now-self.last_present);visual_age=max(0,now-self.last_visual_change)
        flags=[]
        if state['minimized']:flags.append('source_minimized')
        if not state['source_visible']:flags.append('source_hidden')
        if state['broken']:flags.append('capture_session_broken')
        if state['reconnecting']:flags.append('capture_reconnecting')
        if state['paused']:flags.append('preview_paused')
        if state['preview_visible'] and not state['minimized'] and frame_age>=10:
            flags.append('no_capture_frame_10s_static_or_stalled')
        if state['preview_visible'] and frame_age<2 and visual_age>=10:
            flags.append('capture_frames_arrive_sampled_picture_unchanged')
        if state['preview_visible'] and self.captured>self.presented_seq and present_age>=2 and frame_age<2:
            flags.append('capture_to_presentation_lag')
        for v in views:
            if v['visible'] and v['painted_seq']<self.presented_seq and v['paint_age_s']>=2:
                flags.append('presentation_to_paint_lag');break
        if self.last_input is not None:
            if self.captured>self.input_seq:
                self.event('frame_after_input',latency_ms=round((now-self.last_input)*1000),capture_seq=self.captured)
                self.last_input=None; self.input_warned=False
            elif now-self.last_input>=2:
                flags.append('input_no_new_frame')
                if not self.input_warned:
                    self.event('input_without_frame_2s',capture_seq=self.captured)
                    self.input_warned=True
        sig=(tuple(flags),state['parked'],state['auto_park'],state['generation'],state['rescale'])
        if force or sig!=self.flags or now-self.last_snapshot>=10:
            self.flags=sig;self.last_snapshot=now
            self.event('manual_snapshot' if force else 'source_snapshot',
                **state,flags=flags,frames_received=self.captured,frames_presented=self.presented,
                presented_seq=self.presented_seq,sampled_visual_changes=self.sample_changes,
                frame_size=self.frame_size,source_size=self.source_size,frame_age_s=round(frame_age,2),sampled_visual_age_s=round(visual_age,2),
                presentation_age_s=round(present_age,2),views=views)
