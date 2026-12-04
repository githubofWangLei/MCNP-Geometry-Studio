"""Qt/VTK acceptance of editable ruler bounds and portable state restoration."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import time
import traceback
from unittest.mock import patch
import numpy as np
from PySide6 import QtCore,QtWidgets as W
from PySide6.QtTest import QTest


def schedule(window,output,deck=None,sources=None):
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    (output/'error.txt').unlink(missing_ok=True)
    app=W.QApplication.instance()
    def verify():
        original_workers=window.parallel_workers.currentData()
        try:
            report=validate(window,output,deck,sources)
            report.update(frozen=bool(getattr(sys,'frozen',False)),executable=sys.executable)
            (output/'ruler_range_verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
            window.parallel_workers.setValue(original_workers)
            window.dirty=False;window.close();app.quit()
        except Exception:
            window.parallel_workers.setValue(original_workers)
            (output/'error.txt').write_text(traceback.format_exc(),encoding='utf8')
            app.exit(1)
    QtCore.QTimer.singleShot(0,verify)


def validate(window,output,deck,sources):
    from app import ASSETS
    from cell_scope import ScopeDialog
    from ruler_settings import RulerRangeDialog
    from state_io import StateWorker
    app=W.QApplication.instance()
    def wait():
        deadline=time.monotonic()+180
        while window.busy():
            app.processEvents();time.sleep(.005)
            if time.monotonic()>deadline:raise TimeoutError('ruler range load')
        app.processEvents()
        assert window.worker is None or not window.worker.error,window.worker.error
    def scope():
        dialog=app.activeModalWidget()
        assert isinstance(dialog,ScopeDialog)
        if sources:
            dialog.mode.setCurrentIndex(1);dialog.ids.setText(sources)
        dialog.workers.setValue(1);dialog.validate()
    target=str(deck or ASSETS/'examples/demo.i')
    with patch.object(W.QFileDialog,'getOpenFileName',return_value=(target,'')):
        QtCore.QTimer.singleShot(0,scope)
        window.open_file()
    wait()
    assert window.meshes and window.ruler_range_mode=='auto'
    source_hash=hashlib.sha256(window.built_source.encode()).hexdigest()
    original_bounds=np.array(window.geometry_bounds())
    np.testing.assert_allclose(window.ruler.GetBounds(),original_bounds)
    meshes=window.meshes;model=window.model;worker=window.worker
    custom=original_bounds.copy();padding=(custom[1::2]-custom[::2])*.3+10
    custom[::2]-=padding;custom[1::2]+=padding
    custom=tuple(float(v) for v in custom)
    # Exercise the native split button: main area toggles, arrow opens a menu.
    button=window.ruler_button
    assert button.popupMode()==W.QToolButton.MenuButtonPopup
    click=QtCore.QPoint(12,button.height()//2)
    QTest.mouseClick(button,QtCore.Qt.LeftButton,pos=click)
    assert not window.ruler.GetVisibility()
    QTest.mouseClick(button,QtCore.Qt.LeftButton,pos=click)
    assert window.ruler.GetVisibility()
    errors=[];edited=[]
    def edit():
        dialog=app.activeModalWidget()
        try:
            assert isinstance(dialog,RulerRangeDialog)
            dialog.manual.click()
            for spin,value in zip(dialog.spins,custom):spin.setValue(value)
            dialog.spins[1].setValue(dialog.spins[0].value())
            QTest.mouseClick(dialog.buttons.button(W.QDialogButtonBox.Apply),QtCore.Qt.LeftButton)
            assert dialog.error.text() and window.ruler_range_mode=='auto'
            np.testing.assert_allclose(window.ruler.GetBounds(),original_bounds)
            dialog.spins[1].setValue(custom[1])
            QTest.mouseClick(dialog.buttons.button(W.QDialogButtonBox.Apply),QtCore.Qt.LeftButton)
            assert window.ruler_range_mode=='manual' and not dialog.error.text()
            dialog.grab().save(str(output/'ruler_range_dialog.png'))
            # Cancel discards only the edits made after the last Apply.
            dialog.spins[0].setValue(custom[0]-123)
            QTest.mouseClick(dialog.buttons.button(W.QDialogButtonBox.Cancel),QtCore.Qt.LeftButton)
        except Exception:
            errors.append(traceback.format_exc())
            if isinstance(dialog,W.QDialog):dialog.reject()
        finally:edited.append(True)
    def choose_settings():
        menu=button.menu()
        try:
            assert menu.isVisible()
            QtCore.QTimer.singleShot(30,edit)
            QTest.mouseClick(menu,QtCore.Qt.LeftButton,pos=menu.actionGeometry(window.ruler_settings_action).center())
        except Exception:
            errors.append(traceback.format_exc());menu.close()
    QtCore.QTimer.singleShot(60,choose_settings)
    QTest.mouseClick(button,QtCore.Qt.LeftButton,pos=QtCore.QPoint(button.width()-5,button.height()//2))
    deadline=time.monotonic()+10
    while not edited and not errors:
        app.processEvents();time.sleep(.005)
        if time.monotonic()>deadline:raise TimeoutError('ruler popup did not open')
    assert not errors,'\n'.join(errors)
    np.testing.assert_allclose(window.ruler.GetBounds(),custom,rtol=0,atol=1e-7)
    assert window.model is model and window.meshes is meshes and window.worker is worker
    directions=[(1,1,1),(1,0,0),(-1,0,0),(0,1,0),(0,-1,0),(0,0,1),(0,0,-1),(-1,-1,-1)]
    visible_labels=[]
    for index,direction in enumerate(directions):
        window.snap_camera(direction);window.fit();window.view.render();app.processEvents()
        np.testing.assert_allclose(window.ruler.GetBounds(),custom,rtol=0,atol=1e-7)
        for axis,part in zip('XYZ',(custom[:2],custom[2:4],custom[4:])):
            np.testing.assert_allclose(getattr(window.ruler,'Get'+axis+'AxisRange')(),part)
        labels=[actor.GetInput() for row in window._ruler_text for actor in row if actor.GetVisibility()]
        assert len(labels)>=6,(direction,labels)
        visible_labels.append(labels)
        if index in (0,5):window.view.interactor.grab().save(str(output/f'manual_range_view_{index}.png'))
    for name in ('XY','XZ','YZ'):
        next(a for a in window.geometry_toolbar.actions() if a.text()==name).trigger()
        window.view.render()
        np.testing.assert_allclose(window.ruler.GetBounds(),custom)
        renderer=window.view.renderer
        width,height=window.view.render_window.GetSize()
        import itertools
        for point in itertools.product(*zip(custom[::2],custom[1::2])):
            renderer.SetWorldPoint(*point,1);renderer.WorldToDisplay()
            x,y,z=renderer.GetDisplayPoint()
            assert 0<=x<=width and 0<=y<=height and 0<=z<=1,(name,point,(x,y,z))
    visible={key:item.checkState(0) for key,item in window.cell_items.items()}
    window.show_all(False)
    assert window.geometry_bounds() is None and window.ruler.GetVisibility()
    np.testing.assert_allclose(window.ruler.GetBounds(),custom)
    window.table.blockSignals(True)
    for key,value in visible.items():window.cell_items[key].setCheckState(0,value)
    window.table.blockSignals(False);window.sync_groups();window.refresh()
    original_clip=window.clip_state()
    enabled,position,_,reverse=window._clip_controls[0]
    position.setValue((original_bounds[0]+original_bounds[1])/2);enabled.setChecked(True)
    window._clip_timer.stop();window.refresh()
    np.testing.assert_allclose(window.ruler.GetBounds(),custom)
    for controls,state in zip(window._clip_controls,original_clip):
        controls[0].setChecked(state[0]);controls[1].setValue(state[1]);controls[3].setChecked(state[2])
    window._clip_timer.stop();window.refresh()
    window.snap_camera((1,1,1));window.fit()
    state=window.capture_state()
    path=output/'manual_ruler.mgstate'
    window.save_state_path(path);wait()
    window.ruler_auto_action.trigger()
    assert window.ruler_range_mode=='auto' and window.ruler_manual_bounds is not None
    np.testing.assert_allclose(window.ruler.GetBounds(),window.geometry_bounds())
    window.dirty=False
    with patch('reconstruction.run',side_effect=AssertionError('state invoked mesher')):
        window.load_state_path(path);wait()
    assert window.ruler_range_mode=='manual'
    np.testing.assert_allclose(window.ruler.GetBounds(),custom)
    np.testing.assert_allclose(np.asarray(list(window.view.camera_position)),state['camera'])
    window.grab().save(str(output/'manual_ruler_window.png'))
    # A malformed range must be rejected while the active model is still intact.
    bad=copy.deepcopy(state);bad['view_guides']['ruler_bounds']=[0,0]*3
    bad_path=output/'invalid_range.mgstate'
    job=StateWorker(bad_path,bad,{});job.run();assert not job.error
    current=window.model;messages=[]
    with patch.object(W.QMessageBox,'warning',side_effect=lambda *a:messages.append(a)):
        window.load_state_path(bad_path)
        while window.busy():app.processEvents();time.sleep(.005)
    assert messages and window.model is current and window.ruler_range_mode=='manual'
    bad_path.unlink()
    # Existing states have no custom-range fields.
    legacy=copy.deepcopy(state)
    legacy['view_guides'].pop('ruler_mode');legacy['view_guides'].pop('ruler_bounds')
    legacy_path=output/'legacy_ruler.mgstate'
    job=StateWorker(legacy_path,legacy,dict(window.meshes));job.run();assert not job.error
    window.load_state_path(legacy_path);wait()
    assert window.ruler_range_mode=='auto' and window.ruler_manual_bounds is None
    np.testing.assert_allclose(window.ruler.GetBounds(),window.geometry_bounds())
    window.set_ruler_range('manual',custom)
    window.dirty=False;window.example();wait()
    assert window.ruler_range_mode=='auto' and window.ruler_manual_bounds is None
    report=dict(passed=True,source=target,source_sha256=source_hash,
                geometry_bounds=original_bounds.tolist(),manual_bounds=custom,view_labels=visible_labels,
                checks=['split button toggle and popup','invalid limits rejected','apply and cancel edits','standard views fit manual frame',
                        'eight camera directions','hidden geometry keeps manual frame','clipping keeps manual range',
                        'settings do not rebuild geometry','automatic reset','state restores bounds and camera',
                        'invalid state preserves active scene','old state defaults to auto','new input resets to auto'])
    return report
