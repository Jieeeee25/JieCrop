"""Persistence and transactional Windows global hotkey registration."""
import copy
import json
import math
import os
from pathlib import Path

DEFAULTS = {
    "hotkey":{"modifiers":["Ctrl","Alt"],"key":"J"},
    "auto_park":True,"auto_park_delay_seconds":5,
    "capture_interval_ms":100,"stale_seconds":15,"retry_interval_seconds":45,
    "initial_view_width":850,"initial_view_height":520,
}
MODS={"Ctrl":2,"Alt":1,"Shift":4,"Win":8}
KEYS={chr(i):i for i in range(48,58)} | {chr(i):i for i in range(65,91)}
KEYS.update({f"F{i}":0x6F+i for i in range(1,25)})
KEYS.update({"Space":0x20,"Tab":9,"Enter":13,"Esc":27,"Backspace":8,
             "Delete":46,"Insert":45,"Home":36,"End":35,"PgUp":33,"PgDown":34,
             "Left":37,"Up":38,"Right":39,"Down":40})
ALIASES={"meta":"Win","win":"Win","control":"Ctrl","return":"Enter",
         "escape":"Esc","del":"Delete","ins":"Insert","pageup":"PgUp","pagedown":"PgDown"}
def normalize_hotkey(hotkey):
    if not isinstance(hotkey,dict): raise ValueError("请选择有效快捷键")
    names={x.casefold():x for x in MODS}
    mods=hotkey.get("modifiers",[])
    if not isinstance(mods,list):raise ValueError("快捷键修饰键无效")
    normalized=[ALIASES.get(str(m).casefold(),names.get(str(m).casefold())) for m in mods]
    if any(m not in MODS for m in normalized) or len(set(normalized))!=len(normalized):
        raise ValueError("快捷键修饰键无效")
    raw=str(hotkey.get("key","")).strip()
    key=ALIASES.get(raw.casefold(),next((x for x in KEYS if x.casefold()==raw.casefold()),""))
    if key not in KEYS or key=="F12" or (not normalized and not (key.startswith("F") and key[1:].isdigit())):
        raise ValueError("请选择 Ctrl/Alt/Shift/Win 加字母、数字或常用键，也可选择 F1–F24（F12 除外）")
    return {"modifiers":[m for m in MODS if m in normalized],"key":key}
def parse_hotkey_text(text):
    if not text or "," in text:raise ValueError("请输入一组快捷键，而不是多段组合")
    parts=[p.strip() for p in text.split("+")]
    return normalize_hotkey({"modifiers":parts[:-1],"key":parts[-1]})
def hotkey_label(hotkey,qt=False):
    h=normalize_hotkey(hotkey)
    return "+".join([("Meta" if qt and m=="Win" else m) for m in h["modifiers"]]+[h["key"]])
def hotkey_parts(hotkey):
    h=normalize_hotkey(hotkey)
    return sum(MODS[m] for m in h["modifiers"])|0x4000,KEYS[h["key"]]
def normalize_settings(raw):
    if not isinstance(raw,dict):raw={}
    out=copy.deepcopy(DEFAULTS)
    out.update(raw)
    try:out["hotkey"]=normalize_hotkey(out["hotkey"])
    except ValueError:out["hotkey"]=copy.deepcopy(DEFAULTS["hotkey"])
    out["auto_park"]=out.get("auto_park",True) is True
    for name,lo,hi in [("auto_park_delay_seconds",0.5,300),("capture_interval_ms",50,1000),
                       ("stale_seconds",10,120),("retry_interval_seconds",30,300),
                       ("initial_view_width",300,1600),("initial_view_height",200,1000)]:
        try:
            value=float(out[name])
            if not math.isfinite(value):raise ValueError()
            value=max(lo,min(hi,value))
            out[name]=round(value,1) if name=="auto_park_delay_seconds" else int(value)
        except (ValueError,TypeError,KeyError):out[name]=DEFAULTS[name]
    return out
def load_settings(path):
    try:return normalize_settings(json.loads(Path(path).read_text(encoding="utf-8-sig")))
    except (OSError,ValueError):return copy.deepcopy(DEFAULTS)
def save_settings(path,settings):
    path=Path(path);tmp=path.with_name(path.name+".tmp")
    try:
        with tmp.open("w",encoding="utf-8") as f:
            json.dump(normalize_settings(settings),f,ensure_ascii=False,indent=2);f.write("\n")
            f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    except BaseException:
        try:tmp.unlink(missing_ok=True)
        except OSError:pass
        raise
class HotkeyRegistration:
    """Prepare a replacement while retaining the old shortcut until save succeeds."""
    def __init__(self,register,unregister):
        self.register=register;self.unregister=unregister
        self.current_id=None;self.current=None
    def prepare(self,hotkey):
        candidate=normalize_hotkey(hotkey)
        if self.current==candidate:return None
        token=(2 if self.current_id==1 else 1,candidate)
        mods,key=hotkey_parts(candidate)
        if not self.register(token[0],mods,key):
            raise ValueError("快捷键 "+hotkey_label(candidate)+" 已被占用或系统不允许注册，请换一个。")
        return token
    def commit(self,token):
        if token is None:return
        old=self.current_id
        self.current_id,self.current=token
        if old is not None:self.unregister(old)
    def rollback(self,token):
        if token is not None:self.unregister(token[0])
    def close(self):
        if self.current_id is not None:self.unregister(self.current_id)
        self.current_id=None;self.current=None