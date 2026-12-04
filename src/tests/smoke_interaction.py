import sys,time,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6 import QtCore,QtWidgets as W
import numpy as np
from app import Window,ROOT

app=W.QApplication([]);w=Window();w.show()
assert w.busy() and not w.centralWidget().isEnabled()
assert w._load_dialog is not None and w._load_dialog.windowModality()==QtCore.Qt.ApplicationModal
def wait():
    deadline=time.monotonic()+45
    while w.busy():
        app.processEvents();time.sleep(.02)
        if time.monotonic()>deadline:raise TimeoutError('loading never completed')
    app.processEvents()
wait()
assert w.centralWidget().isEnabled() and w._load_dialog is None
assert w.material_color(0)=='#e5e7eb' and 2 in w.meshes
w.table.setCurrentItem(w.cell_items[4]);w.isolate();w.focus_selected();app.processEvents()
assert np.allclose(w.view.camera.focal_point,w.current_mesh(4).center)
assert '栅元编号：4' in w.cell_info.toPlainText() and 'U0' in w.cell_info.toPlainText()
renderer=w.view.renderer;renderer.SetWorldPoint(*w.current_mesh(4).center,1);renderer.WorldToDisplay();x,y,_=renderer.GetDisplayPoint()
w.clear_selection();assert w.pick_at(x,y)==4 and w.selected()==4
assert w._extra_actors # selected-cell highlight
w.set_selected_visible(False);assert 4 not in w.actors
w.set_selected_visible(True);assert 4 in w.actors
for axis,value in enumerate([10,0,0]):
    enabled,spin,slider,reverse=w._clip_controls[axis];enabled.setChecked(True);spin.setValue(value)
w._clip_timer.stop();w.refresh()
mesh=w.current_mesh(4)
assert mesh.n_points and mesh.bounds[0]>=10-1e-6 and mesh.bounds[2]>=-1e-6 and mesh.bounds[4]>=-1e-6
assert int(mesh.field_data['mcnp_instance_id'][0])==4
assert w.actors[4].prop.color.hex_rgb==w.cell_color(4)
old_bounds=w.built_bounds;w.built_bounds=[-10000,10000]*3;w.refresh();w.fit()
assert w.view.camera.distance<100 # guide planes must not shrink the object when fitting
w.built_bounds=old_bounds
w.focus_selected();renderer.SetWorldPoint(*mesh.center,1);renderer.WorldToDisplay();x,y,_=renderer.GetDisplayPoint()
assert w.pick_at(x,y)==4
w.set_selected_visible(False);assert 4 not in w.actors
w.set_selected_visible(True);assert 4 in w.actors
w.clear_clips();w._clip_timer.stop();w.refresh();w.show_all(False)
w.table.setCurrentItem(w.cell_items[2]);w.set_selected_visible(True);w.focus_selected()
assert w.actors[2].prop.color.hex_rgb=='#e5e7eb'
assert '真空' in w.cell_info.toPlainText() and '体积' in w.cell_info.toPlainText()
old=w.cell_items[2].checkState(0);w.begin_loading('检查加载锁定')
w.set_selected_visible(False);assert w.cell_items[2].checkState(0)==old
w.end_loading();w.show_all(True);w.iso();w.fit()
w.grab().save(str(ROOT/'interaction_preview.png'))
(ROOT/'interaction_verification.json').write_text(json.dumps({'passed':True,'checks':['modal load progress and disabled controls','world-coordinate cell picking','highlight','selected hide/show','three simultaneous clipping planes','picking after clipping','material colors preserved after clipping','vacuum gray-white and selectable','cell info and approximate volume','double-click focus camera']},indent=2),encoding='utf-8')
w.dirty=False;w.close();print('PASS: interaction smoke')
