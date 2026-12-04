"""Launch actual Qt/VTK, reconstruct, transform, clip and render to PNG."""
import sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6 import QtCore, QtWidgets
from app import Window,ROOT
from unittest.mock import patch
app=QtWidgets.QApplication([])
w=Window();w.show()
def verify():
    try:
        assert len(w.meshes)==4,(w.meshes.keys(),w.log.toPlainText())
        w.table.setCurrentItem(w.cell_items[1])
        w.xyz[0].setValue(1);w.angles[2].setValue(15);w.transform()
        assert abs(w.transforms[1][0,3])>0.1
        w.clip.setChecked(True);w.position.setValue(0)
        assert w.current_mesh(1).n_points>0
        w.clip.setChecked(False);w.reset_transform();w.iso();w.fit()
        w.xyz[0].setValue(1);w.transform()
        project=ROOT/'tests'/'roundtrip.mgview'
        with patch.object(QtWidgets.QFileDialog,'getSaveFileName',return_value=(str(project),'')):
            w.save_project()
        assert project.exists()
        with patch.object(QtWidgets.QFileDialog,'getOpenFileName',return_value=(str(project),'')):
            w.load_project()
    except Exception:
        import traceback
        traceback.print_exc();raise RuntimeError('GUI verification failed')
def finish():
    try:
        assert abs(w.transforms[1][0,3]-1)<1e-6
        w.reset_transform()
        w.view.screenshot(str(ROOT/'preview.png'))
        w.grab().save(str(ROOT/'window_preview.png'))
        (ROOT/'gui_verification.txt').write_text('PASS: Qt window, 4 cell meshes, transform, clipping, reset, project save/reopen with transform, VTK screenshot.\n'+w.log.toPlainText(),encoding='utf-8')
        (ROOT/'tests'/'roundtrip.mgview').unlink(missing_ok=True)
        w.dirty=False;w.close();app.quit()
    except Exception:
        import traceback
        traceback.print_exc();raise RuntimeError('GUI verification failed')
def wait_worker():
    deadline=time.monotonic()+30
    while w.busy():
        app.processEvents();time.sleep(.02)
        if time.monotonic()>deadline:raise TimeoutError('GUI worker timeout')
    app.processEvents()
wait_worker();verify();wait_worker();finish()

