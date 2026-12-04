import sys,time,json,numpy as np
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6 import QtWidgets as W,QtCore
from app import Window,ROOT
app=W.QApplication([]);w=Window();w.show()
while w.busy():app.processEvents();time.sleep(.01)
app.processEvents();w.table.setCurrentItem(w.cell_items[4]);w.isolate();w.focus_selected()
original=np.array(w.ruler.GetBounds());assert np.allclose(original,w.current_mesh(4).bounds)
w.xyz[0].setValue(20);w.transform()
moved=np.array(w.ruler.GetBounds());assert np.allclose(moved[:2],original[:2]+20)
assert np.allclose(w.ruler.GetXAxisRange(),moved[:2])
w.built_bounds=[-50,50]*3;w.update_clip_ranges()
enabled,spin,slider,reverse=w._clip_controls[0];spin.setValue(w.meshes[4].center[0]+20);enabled.setChecked(True)
w._clip_timer.stop();w.refresh()
clipped=w.ruler.GetBounds();assert np.isclose(clipped[0],spin.value(),atol=1e-5)
w.snap_camera((-1,-1,1));assert np.allclose(w.ruler.GetBounds(),clipped)
w.set_selected_visible(False);assert not w.ruler.GetVisibility()
w.set_selected_visible(True);assert w.ruler.GetVisibility()
w.ruler_action.setChecked(False);assert not w.ruler.GetVisibility()
w.ruler_action.setChecked(True);assert w.ruler.GetVisibility()
(ROOT/'attached_axes_verification.json').write_text(json.dumps({'passed':True,'original_bounds':original.tolist(),'translated_bounds':moved.tolist(),'clipped_bounds':list(clipped),'checks':['bounds follow isolated geometry','coordinate labels follow translation','bounds follow clipping','camera follows rotation','hide/show follows geometry visibility']},indent=2),encoding='utf-8')
w.dirty=False;w.close();print('PASS: geometry-attached grid follows location, visibility and clipping')
