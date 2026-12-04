import json,time
from pathlib import Path
from PySide6 import QtCore,QtWidgets as W
from unittest.mock import patch


def verify_file_load(window,deck,source_ids,workers,out):
    """Drive File > Open with the real scope dialog and record exact geometry hashes."""
    import hashlib,sys,traceback
    import numpy as np
    from cell_scope import ScopeDialog,parse_ids,scene_ids
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    app=W.QApplication.instance()
    check_full_start=source_ids=='all-start'
    def select_scope():
        dialog=app.activeModalWidget()
        if isinstance(dialog,ScopeDialog):
            if not check_full_start:
                dialog.mode.setCurrentIndex(1);dialog.ids.setText(source_ids)
            dialog.workers.setValue(int(workers))
            dialog.validate()
    def verify():
        try:
            assert not window.meshes
            initial_choice=window.parallel_workers.currentData()
            with patch.object(W.QFileDialog,'getOpenFileName',return_value=(deck,'')):
                QtCore.QTimer.singleShot(0,select_scope)
                start=time.perf_counter();window.open_file()
            messages=[];bound_progress=[]
            assert window.worker and window.worker.parallel_workers==int(workers)
            window.worker.stage.connect(lambda n,s:messages.append(s) if '个重建进程' in s else None)
            window.worker.stage.connect(lambda n,s:bound_progress.append([n,s]) if '确定装配范围' in s else None)
            heartbeat=0
            while window.busy():
                app.processEvents();time.sleep(.01)
                heartbeat+=1
                if check_full_start and messages:
                    worker=window.worker
                    window._load_dialog.button.click()
                    assert not window.busy()
                    while worker in window._retired_workers:
                        app.processEvents();time.sleep(.01)
                        if time.perf_counter()-start>180:raise TimeoutError('full load cancellation')
                    assert bound_progress and heartbeat>1
                    report=dict(frozen=bool(getattr(sys,'frozen',False)),bounds_updates=bound_progress,
                        first_reconstruction=messages[0],cancelled=worker.cancelled,elapsed=time.perf_counter()-start)
                    (out/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
                    window.dirty=False;window.close();app.quit();return
                if time.perf_counter()-start>600:raise TimeoutError('scoped load')
            app.processEvents()
            assert not window.worker.error,window.worker.error
            q=window._quality_summary
            assert q['requested_workers']==int(workers) and q['cached_meshes']==0 and messages
            assert window._load_source_ids==parse_ids(source_ids) and set(window.meshes)<=set(scene_ids(window.model,window._load_source_ids))
            def digest(a):return hashlib.sha256(np.ascontiguousarray(a).view(np.uint8)).hexdigest()
            cases={str(cid):dict(points=digest(m.points),faces=digest(m.faces),triangles=m.n_cells,
                    source=window.model.scene[cid].source,material=window.model.scene[cid].material) for cid,m in window.meshes.items()}
            for cid,mesh in window.meshes.items():
                if 'csg_interior_witness' in mesh.field_data:
                    point=np.asarray(mesh.field_data['csg_interior_witness']).reshape(1,3)
                    assert mesh.is_manifold and window.model.evaluate(cid,point)[0]
                    cases[str(cid)].update(witness=point[0].tolist(),closed=True,path=window.model.scene[cid].path)
            if int(workers):
                assert len(set(q['started_pids']))==int(workers)
                assert set(q['worker_pids'])<=set(q['started_pids'])
            cid=next(iter(window.meshes))
            window.table.setCurrentItem(window.cell_items[cid]);window.update_info()
            assert '重建耗时' in window.cell_info.toPlainText()
            assert any('耗时' in message for message in messages)
            events=sorted((t,delta) for r in q['cell_timings'] for t,delta in ((r['started_at'],1),(r['finished_at'],-1)))
            active=overlap=0
            for t,delta in events:
                active+=delta;overlap=max(overlap,active)
            report=dict(frozen=bool(getattr(sys,'frozen',False)),wall_to_gui=time.perf_counter()-start,
                initial_choice=initial_choice,started_pids=q['started_pids'],requested=int(workers),workers=q['parallel_workers'],pids=q['worker_pids'],peak_concurrent=overlap,
                cached=q['cached_meshes'],parse=q['parse_seconds'],bounds=q['bounds_seconds'],
                meshing=q['meshing_seconds'],cache_write=q['cache_write_seconds'],progress=messages[0],cases=cases,
                bounds_updates=bound_progress,statuses={str(i):v for i,v in window.cell_status.items() if v})
            (out/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
            window.dirty=False;window.close();app.quit()
        except Exception:
            (out/'error.txt').write_text(traceback.format_exc(),encoding='utf-8');app.exit(1)
    QtCore.QTimer.singleShot(100,verify)
