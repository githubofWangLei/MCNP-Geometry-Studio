import sys,time,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6 import QtWidgets as W
from unittest.mock import patch
from app import Window,ROOT
from view_guides import validate_guides
app=W.QApplication([]);w=Window();w.show()
def wait():
    deadline=time.monotonic()+30
    while w.busy():
        app.processEvents();time.sleep(.02)
        if time.monotonic()>deadline:raise TimeoutError('load timeout')
    app.processEvents()
wait();report=validate_guides(w)
project=ROOT/'tests/guides_roundtrip.mgview'
w.ruler_action.setChecked(False);w.view.camera.parallel_scale=7.5
with patch.object(W.QFileDialog,'getSaveFileName',return_value=(str(project),'')):w.save_project()
w.ruler_action.setChecked(True);w.view.camera.parallel_scale=15
with patch.object(W.QFileDialog,'getOpenFileName',return_value=(str(project),'')):w.load_project()
wait()
assert not w.ruler.GetVisibility() and abs(w.view.camera.parallel_scale-7.5)<1e-8
project.unlink();w.ruler_action.setChecked(True);w.iso();w.fit();app.processEvents()
w.grab().save(str(ROOT/'guides_preview.png'))
report['saved_visibility_and_camera_scale_verified']=True
(ROOT/'guides_verification.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
w.dirty=False;w.close();print('PASS: calibrated ruler, cube mouse clicks, axes and project roundtrip')
