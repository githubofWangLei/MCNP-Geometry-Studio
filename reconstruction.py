"""One reconstruction pipeline for initial loads, selection, retries and recovery."""
import copy,json,os,time,traceback
import numpy as np
from scene_mesher import SceneMesher
from mesh_cache import MeshCache
from diagnostics import record

def is_exterior(cell,model=None):
    """Skip a root graveyard only when its region contains all sufficiently distant points."""
    if cell.material or model is None or cell.error or len(cell.chain)!=1:
        return False
    from mcnp_syntax import parameters
    from geometry import number
    importance=[v for k,v in parameters(cell.parameters).items() if k.startswith('imp:')]
    try:
        if not importance or any(number(v)!=0 for v in importance):
            return False
    except ValueError:
        return False
    from macrobody import primitive_box
    cache=getattr(model,'_far_membership',None)
    if cache is None:
        cache=model._far_membership={}

    def outside(source):
        if source not in cache:
            cache[source]=evaluate(model.cells[source].tree)
        return cache[source]

    def evaluate(node):
        op=node[0]
        if op=='surface':
            ref=node[1]
            surface=model.surfaces[abs(ref)]
            for sense,member in ((ref,False),(-ref,True)):
                box=primitive_box(surface,sense)
                if box is not None and np.isfinite(box).all():
                    return member
            return None
        if op in ('not','cellnot'):
            value=outside(node[1]) if op=='cellnot' else evaluate(node[1])
            return None if value is None else not value
        left=evaluate(node[1])
        decisive=(op=='or')
        if left is decisive:
            return decisive
        right=evaluate(node[2])
        if right is decisive:
            return decisive
        return None if left is None or right is None else not decisive

    return outside(cell.source) is True

def one(mesher,cid,checkpoint):
    start=time.perf_counter();checkpoint();model=mesher.model;bounds=mesher.bounds;status='';cut=False;mesh=None;error=''
    reused_before=mesher.reused
    try:
        box=model.instance_bounds.get(cid,(np.array(bounds[::2]),np.array(bounds[1::2])))
        lo=np.maximum(box[0],bounds[::2]);hi=np.minimum(box[1],bounds[1::2])
        from placement_domain import enclosure,proof_status
        from empty_proof import prove_empty
        from windowed_geometry import recover
        disjoint=cid in getattr(model,'globally_disjoint_instances',())
        if cid in getattr(model,'legacy_empty_instances',()) and not disjoint:
            status=proof_status(model,cid,checkpoint)
        if disjoint:
            status='placement_empty' if len(model.scene[cid].chain)>1 else 'definition_empty'
        elif not status:
            local_empty=np.any(lo>=hi) or (len(model.scene[cid].chain)>1 and prove_empty(model,cid,lo,hi,checkpoint))
            failure=None
            if not local_empty:
                try:mesh,cut=mesher.build(cid)
                except (InterruptedError,MemoryError):raise
                except (ValueError,RuntimeError,ArithmeticError) as exc:failure=exc
            if mesh is None or not mesh.n_points:
                if cid in (getattr(model,'deferred_scope_ids',None) or ()) and np.array_equal(bounds,model.deferred_scope_bounds):
                    # Recovery can depend on the working window even for a bounded prototype.
                    # Use the same window and the same recovery sequence as a full load.
                    if not hasattr(mesher,'full_scope_mesher'):
                        complete=copy.copy(model)
                        complete.deferred_scope_ids=None
                        complete._checkpoint=checkpoint
                        mesher.full_scope_mesher=SceneMesher(complete,complete.default_bounds(),mesher.resolution)
                    mesh,info=one(mesher.full_scope_mesher,cid,checkpoint)
                    info.update(started_at=start,seconds=time.perf_counter()-start)
                    return mesh,info
                mesh=None
                status=proof_status(model,cid,checkpoint)
                if not status:
                    low,high=enclosure(model,cid)
                    low=np.maximum(low,bounds[::2]);high=np.minimum(high,bounds[1::2])
                    if np.any(low>=high):status='constraints_empty'
                    else:
                        if local_empty and prove_empty(model,cid,low,high,checkpoint):
                            status='interval_empty'
                        else:
                            window=np.column_stack((low,high)).ravel()
                            from placement_recovery import branch_mesh
                            mesh=branch_mesh(model,cid,window,bounds,mesher.resolution,checkpoint)
                            if mesh is None:
                                mesh,cut,status=recover(model,cid,window,mesher.resolution,checkpoint)
                            if mesh is None and status.startswith('unresolved'):
                                from cad_recovery import recover_cad
                                mesh,cad_status=recover_cad(model,cid,window,bounds,mesher.resolution,checkpoint)
                                if mesh is not None or cad_status:status=cad_status
                            if mesh is not None:
                                mb=np.array(mesh.bounds)
                                cut=bool(np.any(mb[::2]<=np.array(bounds[::2])) or np.any(mb[1::2]>=np.array(bounds[1::2])))
                    if failure is not None and status.startswith('unresolved'):
                        raise RuntimeError(f'原始重建失败，世界坐标复核仍未获得网格：{failure}') from failure
    except (InterruptedError,MemoryError):raise
    except Exception:
        status='reconstruction_error';error=traceback.format_exc()
    quality={}
    if status in ('constraints_empty','interval_empty') and cid in getattr(model,'auto_bounds_unresolved',()):
        status='bounds_unresolved'
    if mesh is not None and 'adaptive_stats_json' in mesh.field_data:quality=json.loads(str(mesh.field_data['adaptive_stats_json'][0]))
    return mesh,dict(id=cid,source=model.scene[cid].source,status=status,cut=bool(cut),error=error,seconds=time.perf_counter()-start,
        method=quality.get('method','exact_or_cached'),fallback=quality.get('reason',''),triangles=mesh.n_cells if mesh is not None else 0,
        prototype_reused=mesher.reused>reused_before,worker_pid=os.getpid(),started_at=start,finished_at=time.perf_counter())

def _initialize(model,bounds,resolution,event,worker_directory,start_barrier):
    global _mesher,_thread_limits,_worker_directory,_start_barrier
    import meshing_runtime
    from threadpoolctl import threadpool_limits
    meshing_runtime._event=event;model._checkpoint=meshing_runtime.checkpoint
    from diagnostics import setup
    setup()
    _worker_directory=worker_directory;_start_barrier=start_barrier
    _thread_limits=threadpool_limits(limits=1);_mesher=SceneMesher(model,bounds,resolution)

def _fixed_member(_):
    # Each worker occupies exactly one slot until all requested processes exist.
    _start_barrier.wait(timeout=180)
    return os.getpid()


def _process_batch(cids):
    from meshing_runtime import checkpoint
    from mesh_transport import encode
    output=[]
    for cid in cids:
        mesh,info=one(_mesher,cid,checkpoint)
        if mesh is not None:mesh.field_data['mcnp_instance_id']=[cid]
        payload=None
        if mesh is not None:
            if _worker_directory is not None and mesh.GetActualMemorySize()>=256:
                try:payload=encode(mesh,_worker_directory/f'{cid}.vtp')
                except OSError:pass  # The pipe remains usable if temporary storage fills.
            if payload is None:payload=encode(mesh)
        output.append((payload,info))
    return output

from reconstruction_schedule import worker_limit


def expensive(model,cid):
    todo=[model.cells[s].tree for s,_ in model.scene[cid].chain];curves=0;nodes=0;nonconvex=False
    while todo:
        tree=todo.pop();nodes+=1
        if tree[0]=='surface':curves+=model.surfaces[abs(tree[1])].kind not in ('p','px','py','pz','rpp','box','wed','rhp','hex','arb')
        elif tree[0] in ('and','or'):todo.extend(tree[1:]);nonconvex|=tree[0]=='or'
        else:nonconvex=True
    # Boolean plane arrangements and complements can be expensive too. Cost
    # classification only changes scheduling, never the reconstruction method.
    if nonconvex or (curves>0 and nodes>10):return 2
    return int(curves>0 or nodes>20)

def run(model,bounds,resolution,source,ids=None,checkpoint=lambda:None,progress=lambda *a:None,read_cache=True,parallel=True,workers=None,existing_bytes=0):
    from payload_spool import PayloadSpool
    with PayloadSpool() as payloads:
        return _run(model,bounds,resolution,source,ids,checkpoint,progress,read_cache,parallel,workers,payloads,existing_bytes)

def _run(model,bounds,resolution,source,ids,checkpoint,progress,read_cache,parallel,workers,serialized,existing_bytes=0):
    started=time.perf_counter();targets=list(ids) if ids is not None else [k for k,c in model.scene.items() if not c.error and not is_exterior(c,model)]
    targets=[k for k in targets if k in model.scene and not model.scene[k].error]
    assembly=None
    if model.assembly_version!=51 or not model.prune or getattr(model,'assembly_used_window',False):
        assembly=dict(version=model.assembly_version,prune=model.prune,
                      view_bounds=list(model.view_bounds) if getattr(model,'assembly_used_window',False) else None)
    cache=MeshCache(source,bounds,resolution,getattr(model,'adaptive_enabled',True),assembly=assembly);t=time.perf_counter()
    from mesh_residency import MeshResidency,MeshStorageError
    residency=MeshResidency()
    residency.total=existing_bytes
    target_set=set(targets)
    cached=cache.read(model,checkpoint,progress,target_set,residency=residency) if read_cache else None
    meshes={};done=set();statuses={};truncated=set();logs=[];timings=[]
    if cached:
        meshes,saved=cached;done=set(saved.get('done',[]))&target_set;statuses={int(k):v for k,v in saved.get('cell_status',{}).items() if int(k) in target_set};truncated=set(saved.get('truncated',[]))&target_set
        for cid,mesh in meshes.items():mesh.field_data['mcnp_instance_id']=[cid]
        # Failed/unfinished cells are retried; negative interval proofs remain reusable.
        done={k for k in done if k in meshes or statuses.get(k) in ('placement_empty','definition_empty')}
    # The matching v44-v46 cache has usable positive meshes. Recheck its old
    # negative entries against the original source before rerunning a mesher.
    model=copy.copy(model)
    model.legacy_empty_instances=set(statuses)-done
    # Numeric entries record the last actual build; None identifies older cache entries.
    elapsed_by_id = {str(cid):saved.get('elapsed_by_id',{}).get(str(cid)) for cid in done}
    cache_ids = sorted(done)
    cache_seconds=time.perf_counter()-t;pending=[k for k in targets if k not in done];mesher=SceneMesher(model,bounds,resolution)
    from reconstruction_schedule import plan
    planning_started=time.perf_counter()
    requested=int(getattr(model,'parallel_workers',0) if workers is None else workers)
    fixed = bool(parallel and requested)
    if not parallel:requested=1
    schedule=plan(mesher,pending,expensive,requested,checkpoint)
    count=schedule['workers'];planning_seconds=time.perf_counter()-planning_started
    mode='自动' if not requested else f'固定 {requested} 个进程'
    def dispatch_message():
        return f'{mode} · {count} 个重建进程'
    if pending:
        progress(6,f'{dispatch_message()} · 待重建 {len(pending)} 个实例')
        record('reconstruction_schedule',requested_workers=requested,planned_workers=count,
               remote_batches=len(schedule['jobs']),local_cells=len(schedule['serial']),pending=len(pending))
    def accept(mesh,info):
        cid=info['id']
        if mesh is not None:
            mesh.field_data['mcnp_instance_id']=[cid]
            residency.add(meshes,cid,mesh,checkpoint)
        done.add(cid);timings.append(info);statuses.pop(cid,None);truncated.discard(cid)
        if info['status']:statuses[cid]=info['status']
        if info['cut']:truncated.add(cid)
        if info['error']:logs.append(f'源栅元 {info["source"]} / 实例 {cid}：'+info['error'].splitlines()[-1])
        record('cell_reconstruction',**info)
        progress(6+int(80*len(done)/max(1,len(targets))),f'{dispatch_message()} · 重建 {len(done)}/{len(targets)} · 源栅元 {info["source"]} / 实例 {cid} · 耗时 {info["seconds"]:.3f} 秒')
    mesh_started=time.perf_counter()
    started_pids = []
    if not pending or not parallel or (count==1 and not fixed):
        for cid in schedule['serial'] or pending:checkpoint();accept(*one(mesher,cid,checkpoint))
    else:
        import multiprocessing as mp
        from collections import deque
        from concurrent.futures import ProcessPoolExecutor,wait,FIRST_COMPLETED
        from concurrent.futures.process import BrokenProcessPool
        from mesh_transport import decode
        context=mp.get_context('spawn');event=context.Event();snapshot=copy.copy(model);snapshot._checkpoint=None
        snapshot._adaptive_strategy={}
        barrier = context.Barrier(count) if fixed else None
        initargs=(snapshot,bounds,resolution,event,serialized.open_worker_directory(),barrier)
        pool=ProcessPoolExecutor(max_workers=count,mp_context=context,initializer=_initialize,initargs=initargs)
        futures={};waiting=deque(schedule['jobs']);local=deque();restarts=0
        def refill():
            while waiting and len(futures)<count*2:
                checkpoint();batch=waiting.popleft()
                try:futures[pool.submit(_process_batch,batch)]=batch
                except Exception:
                    if fixed:raise
                    record('parallel_submit_retry',error=traceback.format_exc())
                    local.extend(batch)
                    for group in waiting:local.extend(group)
                    waiting.clear();break
        try:
            if fixed:
                progress(6, f'正在启动 {count} 个固定重建进程…')
                members = {pool.submit(_fixed_member,i) for i in range(count)}
                while members:
                    checkpoint()
                    ready,members = wait(members,timeout=.05,return_when=FIRST_COMPLETED)
                    started_pids.extend(future.result() for future in ready)
                if len(set(started_pids)) != count:
                    raise RuntimeError('重建进程启动数量与固定设置不一致')
                record('fixed_pool_ready',pids=started_pids)
            refill()
            while futures or local or waiting:
                checkpoint()
                ready,_=wait(futures,timeout=0 if local else .05,return_when=FIRST_COMPLETED) if futures else (set(),set())
                for future in ready:
                    batch=futures.pop(future)
                    try:
                        entries=future.result()
                        if {entry[1]['id'] for entry in entries}!=set(batch):raise ValueError('并行任务返回的栅元不完整')
                        for data,info in entries:
                            cid=info['id']
                            mesh=decode(data) if data is not None else None
                            if mesh is not None and (mesh.n_cells!=info['triangles'] or int(mesh.field_data['mcnp_instance_id'][0])!=cid):
                                raise ValueError('并行网格与返回的实例编号或面数不符')
                            if data is not None:serialized[cid]=data
                            accept(mesh,info)
                    except (InterruptedError,MemoryError,MeshStorageError):raise
                    except BrokenProcessPool:
                        if fixed:raise RuntimeError(f'固定 {count} 个进程重建期间有进程退出，请检查内存及运行日志。')
                        # A crashed worker invalidates all queued futures, not their
                        # geometry. Retry outstanding work in a smaller fresh pool.
                        retry=list(batch)
                        for remaining in futures.values():retry.extend(remaining)
                        for remaining in waiting:retry.extend(remaining)
                        futures.clear();waiting.clear()
                        pool.shutdown(wait=True,cancel_futures=True)
                        retry=list(dict.fromkeys(c for c in retry if c not in done))
                        restarts+=1
                        record('parallel_pool_restart',attempt=restarts,unfinished=len(retry),workers=max(1,count//2))
                        if restarts<=2:
                            count=max(1,count//2)
                            pool=ProcessPoolExecutor(max_workers=count,mp_context=context,initializer=_initialize,initargs=initargs)
                            waiting.extend([c] for c in retry)
                        else:raise RuntimeError('几何工作进程连续异常退出；已保留原模型。请导出诊断日志，未将失败栅元静默省略。') from None
                        break
                    except Exception:
                        if fixed:raise
                        record('parallel_retry_in_parent',ids=batch,error=traceback.format_exc())
                        local.extend(cid for cid in batch if cid not in done)
                refill()
                if local:
                    cid=local.popleft()
                    if cid not in done:accept(*one(mesher,cid,checkpoint))
        finally:
            event.set()
            if barrier is not None:barrier.abort()
            pool.shutdown(wait=True,cancel_futures=True)
    # Stable input order also makes overlapping-cell selection independent of completion order.
    meshes={cid:meshes[cid] for cid in targets if cid in meshes}
    if done!=target_set:raise RuntimeError('重建任务未完整结束，未安装部分结果')
    mesh_seconds=time.perf_counter()-mesh_started;checkpoint();write_started=time.perf_counter()
    elapsed_by_id.update({str(row['id']):row['seconds'] for row in timings})
    if pending:
        new_ids=set(pending)
        saved=dict(elapsed_by_id={str(cid):elapsed_by_id[str(cid)] for cid in new_ids},done=list(new_ids),truncated=list(truncated & new_ids),cell_status={i:s for i,s in statuses.items() if i in new_ids},logs=logs)
        try:cache.write({k:v for k,v in meshes.items() if k in new_ids},saved,checkpoint,progress,merge=True,serialized=serialized)
        except InterruptedError:raise
        except (OSError,ValueError,MemoryError):record('cache_write_failed',reason=traceback.format_exc())
    from adaptive_mesh import collect_quality
    quality=collect_quality(meshes);quality.update(reconstruction_seconds=time.perf_counter()-started,cache_hit=bool(cached) and not pending,
        spooled_payload_bytes=serialized.bytes,spooled_payload_count=serialized.count,file_backed=residency.paging,
        elapsed_by_id=elapsed_by_id,cached_instance_ids=cache_ids,started_pids=sorted(started_pids),worker_pids=sorted({info['worker_pid'] for info in timings}),
        cached_meshes=len(meshes)-sum(i['triangles']>0 for i in timings),cache_read_seconds=cache_seconds,meshing_seconds=mesh_seconds,
        cache_write_seconds=time.perf_counter()-write_started,parallel_workers=count,requested_workers=requested,planning_seconds=planning_seconds,prototype_groups=schedule['prototype_groups'],prototype_reuses=sum(row['prototype_reused'] for row in timings),cell_timings=timings)
    logs.append(f'统一重建：新建 {len(timings)} 个实例，缓存 {quality["cached_meshes"]} 个；计算 {mesh_seconds:.3f} 秒，缓存写入 {quality["cache_write_seconds"]:.3f} 秒，并行进程 {count}。')
    global_empty=sum(status=='placement_empty' for status in statuses.values())
    if global_empty:logs.append(f'父子 CSG 已确认裁空的 FILL 放置：{global_empty} 处。每处按装配变换单独核对，同一源栅元在其他位置仍可有实体。')
    if timings:
        slowest=sorted(timings,key=lambda row:row['seconds'],reverse=True)[:10]
        logs.append('重建耗时最长的栅元（选中任一栅元可查看其耗时）\n'+'\n'.join(
            f"源栅元 {row['source']} / 实例 {row['id']}　{row['seconds']:.3f} 秒" for row in slowest))
    record('reconstruction_complete',**{k:v for k,v in quality.items() if k not in ('cells','cell_timings','elapsed_by_id','cached_instance_ids')})
    return dict(meshes=meshes,done=done,cell_status=statuses,truncated=truncated,logs=logs,quality=quality)
