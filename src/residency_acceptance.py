"""Exercise display paging, isolation, material attributes and a camera redraw in the actual GUI."""
import json,sys,time,traceback
from pathlib import Path
from PySide6 import QtCore,QtWidgets as W
from runtime_health import memory_snapshot

def schedule(window,folder):
    out=Path(folder);out.mkdir(parents=True,exist_ok=True)
    start=time.perf_counter()
    def verify():
        if window.busy():
            QtCore.QTimer.singleShot(250,verify)
            return
        try:
            meshes=window.meshes
            assert meshes and not getattr(window.worker,'error',None)
            visible=set(window.actors)
            display=window._displayed_meshes
            total=sum(m.n_cells for m in meshes.values())
            resident=sum(bool(getattr(m,'_file_backed_geometry',False)) for m in meshes.values())
            rendered=sum(m.n_cells for m in display.values())
            assert resident and window.overview_label.isVisible() and set(display)==visible
            before=memory_snapshot()
            window.fit();window.view.camera.Azimuth(25);window.view.render()
            window.view.screenshot(str(out/'assembly.png'))
            cid=next(i for i in visible if display[i].n_cells<meshes[i].n_cells)
            full=meshes[cid];size=full.n_cells
            window.table.clearSelection();window.table.setCurrentItem(window.cell_items[cid]);window.isolate()
            assert set(window.actors)=={cid} and window._displayed_meshes[cid] is full
            assert full.n_cells==size and not window.overview_label.isVisible()
            window.fit();window.view.screenshot(str(out/'isolated.png'))
            assert int(full.field_data['mcnp_instance_id'][0])==cid
            report=dict(passed=True,frozen=bool(getattr(sys,'frozen',False)),meshes=len(meshes),triangles=total,
                visible=len(visible),overview_triangles=rendered,file_backed_meshes=resident,model_cells=len(window.model.cells),
                isolated_id=cid,isolated_full_triangles=size,full_identity=True,memory_at_first_view=before,memory_final=memory_snapshot(),
                elapsed_seconds=time.perf_counter()-start)
            (out/'verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
            window.dirty=False;window.close();W.QApplication.quit()
        except Exception:
            (out/'error.txt').write_text(traceback.format_exc(),encoding='utf-8');W.QApplication.exit(1)
    QtCore.QTimer.singleShot(250,verify)

