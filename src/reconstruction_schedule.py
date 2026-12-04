"""Bounded scheduling only: no geometry approximation or sampling changes."""
import os,math
from collections import defaultdict

MAX_WORKERS = 61 if os.name == "nt" else 256

def available_memory():
    available=4*1024**3
    if os.name=='nt':
        import ctypes
        class Memory(ctypes.Structure):
            _fields_=[('length',ctypes.c_ulong),('load',ctypes.c_ulong)]+[(name,ctypes.c_ulonglong) for name in ('total','available','page_total','page_available','virtual_total','virtual_available','extended')]
        memory=Memory();memory.length=ctypes.sizeof(memory)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory)):available=min(memory.available,memory.page_available)
    return available

def worker_limit(requested=0,resolution=150,source_bytes=0):
    if requested:
        if not 1 <= requested <= MAX_WORKERS:
            raise ValueError(f"固定进程数必须在 1 到 {MAX_WORKERS} 之间")
        return requested
    cpu=os.cpu_count() or 2
    # Leave room for the GUI, the parent mesh store and native sampling temporaries.
    per_worker=max(1536*1024**2,int(resolution)**3*160)+source_bytes*16
    memory=max(1,int(available_memory()*.45/per_worker))
    desired=min(8,max(1,cpu//2))
    return max(1,min(desired,max(1,cpu-1),memory))

def plan(mesher,ids,expensive,requested,checkpoint):
    limit = worker_limit(requested, mesher.resolution, len(mesher.model.source.encode('utf-8')))
    groups = defaultdict(list)
    heavy, cheap = [], []
    count_complex = 0
    for cid in ids:
        checkpoint()
        item = mesher.model.scene[cid]
        key = mesher.prototype_key(cid) if mesher.uses[item.tree] > 1 else None
        if key is None:
            grouped = [cid]
        else:
            grouped = groups[key]
            grouped.append(cid)
            if len(grouped) > 1:
                continue
        cost = expensive(mesher.model, cid)
        if cost:
            heavy.append((cost, grouped))
            count_complex += cost >= 2
        else:
            cheap.append(grouped)
    useful = (len(heavy) >= 4 and (len(ids) >= 32 or count_complex >= 4)) or len(ids) >= 2048
    workers = limit if requested else (min(limit, max(2, math.ceil(len(ids)/3))) if useful else 1)
    if not ids:
        return dict(workers=0,jobs=[],serial=[],prototype_groups=0)
    # Keep repeated shapes adjacent within a batch, but split large families
    # so that one worker cannot acquire all their placements at the tail.
    batch_size = min(16, max(1, len(ids)//(workers*8)))
    jobs = []
    for cost, group in heavy:
        for start in range(0, len(group), batch_size):
            jobs.append((cost, group[start:start+batch_size]))
    flat = [cid for group in cheap for cid in group]
    jobs.extend((0, flat[i:i+batch_size]) for i in range(0,len(flat),batch_size))
    # Equal-cost jobs often follow source/universe order. Stripe across those
    # regions so the last universe starts while other workers are still busy.
    ordered = []
    for cost in sorted({cost for cost,_ in jobs}, reverse=True):
        bucket = [batch for score,batch in jobs if score == cost]
        stripes = min(len(bucket), max(8, workers*2))
        length = math.ceil(len(bucket)/stripes)
        striped = [job for offset in range(length) for job in bucket[offset::length]]
        if cost:
            # A placement clipped to a small parent often finishes with a quick
            # interval test. Start broad, curved candidates early.
            def span_class(job):
                lo,hi = mesher.model.instance_bounds[job[0]]
                widths = [max(0., min(h,b)-max(l,a)) for l,h,a,b in
                          zip(lo,hi,mesher.bounds[::2],mesher.bounds[1::2])]
                return sum(math.log2(max(w,1e-12)) for w in widths)//3
            striped.sort(key=span_class,reverse=True)
        ordered.extend(striped)
    if workers==1 and not requested:
        return dict(workers=1,jobs=[],serial=[cid for batch in ordered for cid in batch],prototype_groups=len(groups))
    return dict(workers=workers,jobs=ordered,serial=[],prototype_groups=len(groups))
