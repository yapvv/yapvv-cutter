"""Локальные характеристики Windows и замеры скорости завершённых этапов."""
import ctypes
import hashlib
import json
import math
import os
import statistics
import uuid
import winreg
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def detect():
    threads = os.cpu_count() or 1
    cpu, mhz = "Процессор Windows", 0
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
            cpu = winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
            mhz = winreg.QueryValueEx(key, "~MHz")[0]
    except OSError:
        pass
    kib = ctypes.c_ulonglong()
    ram = round(kib.value / 1048576) if ctypes.windll.kernel32.GetPhysicallyInstalledSystemMemory(ctypes.byref(kib)) else 0
    if not ram:
        class MemoryStatus(ctypes.Structure):
            _fields_ = [("length",ctypes.c_uint32),("load",ctypes.c_uint32)] + [
                (name,ctypes.c_uint64) for name in ("physical","free","page","free_page","virtual","free_virtual","extended")]
        mem=MemoryStatus()
        mem.length=ctypes.sizeof(mem)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
            ram=round(mem.physical/(1024**3))
    gpu, sm, vram = "", 0, 0
    try:
        driver = ctypes.WinDLL("nvcuda")
        dev = ctypes.c_int()
        if driver.cuInit(0) == 0 and driver.cuDeviceGet(ctypes.byref(dev), 0) == 0:
            name = ctypes.create_string_buffer(128)
            units, memory = ctypes.c_int(), ctypes.c_size_t()
            if driver.cuDeviceGetName(name,128,dev)==0:
                gpu = name.value.decode("utf8","replace")
            if driver.cuDeviceGetAttribute(ctypes.byref(units),16,dev)==0:
                sm = units.value
            if driver.cuDeviceTotalMem_v2(ctypes.byref(memory),dev)==0:
                vram = round(memory.value / (1024**3),1)
    except (OSError, AttributeError):
        pass
    return dict(cpu=cpu,threads=threads,mhz=mhz,ram=ram,gpu=gpu,sm=sm,vram=vram)


def rates_folder(root, stage):
    identity = json.dumps([detect(),stage],sort_keys=True).encode()
    return Path(root)/"Скорость"/(hashlib.sha256(identity).hexdigest()[:20]+".json")


def samples(root, stage):
    try:
        values=json.loads(rates_folder(root,stage).read_text("utf8"))
        return [v for v in values if type(v) in (int,float) and math.isfinite(v) and v>0][-7:]
    except (OSError,ValueError,TypeError):
        return []


def record(root, stage, value):
    path=rates_folder(root,stage)
    tmp=path.with_name(uuid.uuid4().hex+".tmp")
    try:
        path.parent.mkdir(parents=True,exist_ok=True)
        tmp.write_text(json.dumps((samples(root,stage)+[value])[-7:]),"utf8")
        os.replace(tmp,path)
    except OSError:
        pass
    finally:
        tmp.unlink(missing_ok=True)


def forecast(root, duration, model, device, method, count, cached=False):
    hw=detect()
    cpu_speed=max(.25,min(3,(min(hw["threads"],32)/16)**.67 * (max(1500,hw["mhz"] or 3200)/3200)**.4))
    gpu_speed=max(.27,min(3,(hw["sm"] or 48)/48))
    memory_penalty=1.35 if 0<hw["ram"]<12 else 1
    asr=(.08/gpu_speed if device=="cuda" and hw["gpu"] else .52/cpu_speed)*memory_penalty
    asr*= {"small":1,"medium":2.1,"base":.65}.get(model,1)
    history=samples(root,"asr-"+model+device)
    speech=0 if cached else duration*(statistics.median(history) if history else asr)+8
    groups=math.ceil(duration/32)
    if method=="Ollama · быстро":
        groups=min(groups,math.ceil(3*count/4))
    if method=="Быстрый по тексту":
        groups=0
    rank=samples(root,"ollama-context")
    batch_time=65/gpu_speed if hw["vram"]>=6 else 155/cpu_speed
    seconds=speech+groups*(statistics.median(rank) if rank else batch_time)+2
    return dict(low=max(1,round(seconds*.62)),high=max(2,round(seconds*1.75)),cached=cached,
                measured=bool((history and not cached) or (rank and groups)))


def export_rate(root, mode):
    history=samples(root,"export-"+mode)
    if history:
        return statistics.median(history)
    hw=detect()
    speed=max(.3,min(2.5,(hw["threads"]/16)**.65 * (max(1500,hw["mhz"] or 3200)/3200)**.4))
    return (.36 if mode=="По говорящему" else .26)/speed

