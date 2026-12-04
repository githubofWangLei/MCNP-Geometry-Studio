"""Read-only Windows memory telemetry; no precision or CPU instruction changes."""
import os,ctypes
from ctypes import wintypes as wt

def memory_snapshot(pid=None):
    result={}
    if os.name!='nt':return result
    class Memory(ctypes.Structure):
        _fields_=[('length',wt.DWORD),('load',wt.DWORD)]+[(n,ctypes.c_ulonglong) for n in ('physical_total','physical_available','commit_limit','commit_available','virtual_total','virtual_available','extended')]
    class Counters(ctypes.Structure):
        _fields_=[('cb',wt.DWORD),('faults',wt.DWORD)]+[(n,ctypes.c_size_t) for n in ('peak_working_set','working_set','peak_paged_pool','paged_pool','peak_nonpaged_pool','nonpaged_pool','pagefile','peak_pagefile','private_bytes')]
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.OpenProcess.argtypes=[wt.DWORD,wt.BOOL,wt.DWORD];kernel.OpenProcess.restype=wt.HANDLE
    kernel.CloseHandle.argtypes=[wt.HANDLE]
    m=Memory();m.length=ctypes.sizeof(m)
    if kernel.GlobalMemoryStatusEx(ctypes.byref(m)):
        result.update({n:int(getattr(m,n)) for n in ('physical_total','physical_available','commit_limit','commit_available')})
    handle=kernel.OpenProcess(0x1000|0x10,False,pid or os.getpid())
    if handle:
        try:
            c=Counters();c.cb=ctypes.sizeof(c);psapi=ctypes.WinDLL('psapi',use_last_error=True)
            psapi.GetProcessMemoryInfo.argtypes=[wt.HANDLE,ctypes.c_void_p,wt.DWORD]
            if psapi.GetProcessMemoryInfo(handle,ctypes.byref(c),ctypes.sizeof(c)):
                result.update({n:int(getattr(c,n)) for n in ('peak_working_set','working_set','private_bytes','peak_pagefile')})
        finally:kernel.CloseHandle(handle)
    return result

def check_display_budget(meshes,snapshot=None,visible_ids=None):
    stats=dict(meshes=len(meshes),points=sum(m.n_points for m in meshes.values()),triangles=sum(m.n_cells for m in meshes.values()),mesh_bytes=sum(m.GetActualMemorySize()*1024 for m in meshes.values()))
    memory=memory_snapshot() if snapshot is None else snapshot
    from mesh_residency import OVERVIEW_TRIANGLES
    ids=list(meshes if visible_ids is None else visible_ids)
    overview=len(ids)>1 and sum(meshes[c].n_cells for c in ids)>OVERVIEW_TRIANGLES
    def render_input(mesh):
        proxy=getattr(mesh,'_navigation_mesh',None) if overview else None
        return proxy if proxy is not None else mesh
    display_bytes=sum(render_input(meshes[c]).GetActualMemorySize()*1024 for c in ids)
    reserve=max(32*1024**2,display_bytes//4)
    stats.update(visible=len(ids),display_bytes=display_bytes,commit_reserve=reserve)
    if memory.get('commit_available',reserve)>=reserve:return stats,memory
    raise MemoryError('系统可用提交内存不足以安全安装三维场景。已停止本次显示安装，保留原模型；请关闭占内存程序或增加 Windows 分页文件后重试，也可使用指定栅元加载。没有降低精度或丢弃栅元。')


def prepare_display(result):
    from reconstruction import is_exterior
    meshes=result['meshes']
    model=result['model']
    if 'scene_state' in result:
        ids={int(i) for i in result['scene_state']['visible']}.intersection(meshes)
    elif result.get('explicit_scope'):
        ids=set(meshes)
    else:
        ids={cid for cid in meshes if not is_exterior(model.scene[cid],model) and (model.scene[cid].material!=0 or len(model.scene)<100)}
    stats,memory=check_display_budget(meshes,visible_ids=ids)
    result.update(display_stats=stats,initial_visible=ids)
