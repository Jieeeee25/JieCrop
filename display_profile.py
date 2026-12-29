"""Virtual display alignment. Never modify the primary or other adapters.

Windows has no public setter for per-monitor scaling. The guarded device-info
-3/-4 requests used here are best-effort and verified after applying. If Windows
does not support them, keep the display and explain the manual adjustment.
"""
import ctypes as c
from ctypes import wintypes as w
import time
import win32api as a

U=c.windll.user32
SCALES=(100,125,150,175,200,225,250,300,350,400,450,500)
class Luid(c.Structure):
    _fields_=[('low',w.DWORD),('high',w.LONG)]
class Source(c.Structure):
    _fields_=[('adapter',Luid),('id',w.UINT),('mode',w.UINT),('flags',w.UINT)]
class Rational(c.Structure):
    _fields_=[('num',w.UINT),('den',w.UINT)]
class Target(c.Structure):
    _fields_=[('adapter',Luid),('id',w.UINT),('mode',w.UINT),('tech',c.c_int),('rotation',c.c_int),('scaling',c.c_int),('rate',Rational),('scan',c.c_int),('available',w.BOOL),('flags',w.UINT)]
class Path(c.Structure):
    _fields_=[('source',Source),('target',Target),('flags',w.UINT)]
class Mode(c.Structure):
    _fields_=[('type',w.UINT),('id',w.UINT),('adapter',Luid),('data',c.c_uint64*6)]
class Header(c.Structure):
    _fields_=[('type',c.c_int),('size',w.UINT),('adapter',Luid),('id',w.UINT)]
class Name(c.Structure):
    _fields_=[('header',Header),('name',w.WCHAR*32)]
class ScaleInfo(c.Structure):
    _fields_=[('header',Header),('minimum',c.c_int),('current',c.c_int),('maximum',c.c_int)]
class ScaleSet(c.Structure):
    _fields_=[('header',Header),('relative',c.c_int)]
assert c.sizeof(Path)==72 and c.sizeof(Mode)==64 and c.sizeof(ScaleInfo)==32 and c.sizeof(ScaleSet)==24

def primary_device():
    for h,_,_ in a.EnumDisplayMonitors():
        info=a.GetMonitorInfo(h)
        if info['Flags'] & 1:return info['Device']
    raise RuntimeError('无法识别主屏')

def adapters():
    for i in range(64):
        try: dev=a.EnumDisplayDevices(None,i)
        except a.error: break
        if dev.DeviceString=='Virtual Display Driver' and dev.DeviceID.lower()==r'root\mttvdd':
            yield dev

def virt_name():
    candidates=list(adapters())
    if len(candidates)!=1:raise RuntimeError('未找到唯一的 Virtual Display Driver；不会修改其他显示器')
    v=candidates[0]
    if v.StateFlags & 4 or v.DeviceName == primary_device():raise RuntimeError('虚拟显示器处于异常或主屏状态')
    return v.DeviceName

def paths():
    for _ in range(3):
        n=w.UINT();m=w.UINT()
        e=U.GetDisplayConfigBufferSizes(2,c.byref(n),c.byref(m))
        if e:raise OSError(e,'GetDisplayConfigBufferSizes')
        p=(Path*n.value)();q=(Mode*m.value)()
        e=U.QueryDisplayConfig(2,c.byref(n),p,c.byref(m),q,None)
        if e==122:continue
        if e:raise OSError(e,'QueryDisplayConfig')
        out={}
        for row in p[:n.value]:
            v=row.source
            request=Name(Header(1,c.sizeof(Name),v.adapter,v.id))
            if U.DisplayConfigGetDeviceInfo(c.byref(request))==0:
                out[str(request.name).upper()]=(v.adapter,v.id)
        return out
    raise RuntimeError('显示布局正在变化，请稍后重试')

def read_scale(device):
    adapter,source=paths()[device.upper()]
    p=ScaleInfo(Header(-3,c.sizeof(ScaleInfo),adapter,source))
    e=U.DisplayConfigGetDeviceInfo(c.byref(p))
    if e:raise OSError(e,'读取 DPI 缩放')
    i=p.current-p.minimum
    if p.minimum>0 or p.maximum<0 or i<0 or i>=len(SCALES) or p.current<p.minimum or p.current>p.maximum:
        raise RuntimeError('Windows DPI 返回值超出已知范围')
    return SCALES[i],p

def get_mode(device):
    m=a.EnumDisplaySettings(device,-1)
    return int(m.PelsWidth),int(m.PelsHeight),int(m.DisplayFrequency)

def canvas_candidates(device,primary_mode):
    modes=set()
    for i in range(512):
        try:
            m=a.EnumDisplaySettings(device,i)
        except a.error:
            break
        modes.add((m.PelsWidth,m.PelsHeight))
    preferred=[(7680,4320),(5120,2880),(5120,1440),primary_mode[:2]]
    # Preserve a usable existing display even on GPUs rejecting 8K.
    try:preferred.append(get_mode(device)[:2])
    except a.error:pass
    return list(dict.fromkeys(q for q in preferred if q in modes)) or [primary_mode[:2]]

def canvas_mode(device,primary_mode):
    return canvas_candidates(device,primary_mode)[0]

def status():
    p=primary_device();v=virt_name()
    pm=get_mode(p);vm=get_mode(v)
    ps,_=read_scale(p);vs,_=read_scale(v)
    return {'primary':p,'virtual':v,'primary_resolution':pm[:2],
            'virtual_resolution':vm[:2],'primary_scale':ps,'virtual_scale':vs,
            'matched':vm[:2] in canvas_candidates(v,pm) and ps==vs,
            'preferred_resolution':canvas_mode(v,pm)}

def match_virtual(enable=False):
    p=primary_device();v=virt_name()
    pm=get_mode(p)
    # Only extend the exact VDD adapter. Never change topology via /extend on
    # all displays. The installed driver may retain its last attached mode.
    active={a.GetMonitorInfo(h)['Device'] for h,_,_ in a.EnumDisplayMonitors()}
    if v not in active:
        if not enable:raise RuntimeError('请先连接虚拟副屏')
        if a.ChangeDisplaySettingsEx(v,None,0)!=0:raise RuntimeError('连接虚拟副屏失败')
        for _ in range(20):
            if v in {a.GetMonitorInfo(h)['Device'] for h,_,_ in a.EnumDisplayMonitors()}:break
            time.sleep(.1)
        else:raise RuntimeError('请在 Windows 显示设置中扩展虚拟副屏')
    selected=None
    for width,height in canvas_candidates(v,pm):
        if get_mode(v)[:2]==(width,height):
            selected=(width,height);break
        m=a.EnumDisplaySettings(v,-1)
        m.PelsWidth=width;m.PelsHeight=height;m.DisplayFrequency=60;m.Fields=0x580000
        if a.ChangeDisplaySettingsEx(v,m,2)!=0:continue
        if a.ChangeDisplaySettingsEx(v,m,0)!=0:continue
        if get_mode(v)[:2]==(width,height):
            selected=(width,height);break
    if selected is None:raise RuntimeError('No supported virtual canvas mode')
    desired,_=read_scale(p)
    current,packet=read_scale(v)
    if current!=desired:
        idx=SCALES.index(desired)+packet.minimum
        if not packet.minimum<=idx<=packet.maximum:raise RuntimeError(f'虚拟副屏不支持 {desired}% 缩放')
        if v==primary_device():raise RuntimeError('主屏已变化，停止')
        change=ScaleSet(Header(-4,c.sizeof(ScaleSet),packet.header.adapter,packet.header.id),idx)
        e=U.DisplayConfigSetDeviceInfo(c.byref(change))
        if e:raise OSError(e,'自动调整虚拟副屏缩放失败，请在 Windows 显示设置中手动匹配')
    for _ in range(20):
        result=status()
        if result['matched'] and result['virtual_resolution']==selected:return result
        time.sleep(.15)
    raise RuntimeError(f'未能核实分辨率及缩放完全一致：{result}')
