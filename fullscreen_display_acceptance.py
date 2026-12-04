"""Read the pixels Windows actually presents, without triggering an OpenGL repaint."""
import json
from pathlib import Path
import sys
import tempfile
import time
import traceback

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtTest import QTest

from viewport_section_acceptance import DECK, _screen_position


def _show_for_screen_capture(window):
    # A background-launched acceptance instance must be above the desktop
    # before reading its presented pixels. This changes only the test window.
    from ctypes import WinDLL, c_void_p
    from ctypes import wintypes
    u = WinDLL('user32', use_last_error=True)
    u.SetWindowPos.argtypes = [wintypes.HWND,wintypes.HWND,wintypes.INT,wintypes.INT,wintypes.INT,wintypes.INT,wintypes.UINT]
    if not u.SetWindowPos(int(window.winId()), c_void_p(-1), 0,0,0,0,0x43):
        raise RuntimeError("could not show the acceptance window")


def _pump_until(ready, description, timeout=90):
    deadline = time.monotonic()+timeout
    while not ready():
        QtWidgets.QApplication.processEvents()
        if time.monotonic() >= deadline:
            raise TimeoutError(description)
        time.sleep(.005)


def _capture(surface):
    from ctypes import WinDLL, byref
    from ctypes import wintypes
    screen = surface.window().windowHandle().screen()
    top_left = surface.mapToGlobal(QtCore.QPoint()) - screen.geometry().topLeft()
    user32 = WinDLL('user32')
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND,wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    hwnd = int(surface.window().winId())
    center = surface.mapTo(surface.window(), surface.rect().center())
    scale = surface.devicePixelRatioF()
    point = wintypes.POINT(round(center.x()*scale),round(center.y()*scale))
    user32.ClientToScreen(wintypes.HWND(hwnd), byref(point))
    if user32.GetAncestor(user32.WindowFromPoint(point), 2) != hwnd:
        raise AssertionError('Desktop occluded at the CAD viewport')
    pixmap = screen.grabWindow(0)
    ratio = pixmap.devicePixelRatio()
    rect = QtCore.QRect(round(top_left.x()*ratio), round(top_left.y()*ratio),
                        round(surface.width()*ratio), round(surface.height()*ratio))
    if pixmap.isNull() or not pixmap.rect().contains(rect):
        raise AssertionError("CAD surface is outside the test screen")
    picture = pixmap.copy(rect).toImage().convertToFormat(QtGui.QImage.Format_RGB888)
    pixels = np.frombuffer(picture.constBits(), np.uint8, count=picture.sizeInBytes())
    pixels = pixels.reshape(picture.height(), picture.bytesPerLine())[:, :picture.width()*3]
    return picture, pixels.reshape(picture.height(), picture.width(), 3), ratio


def _click_corner(window):
    button = window.geometry_fullscreen_button
    point = button.rect().center()
    assert QtWidgets.QApplication.widgetAt(button.mapToGlobal(point)) is button
    QTest.mouseClick(window.windowHandle(), QtCore.Qt.LeftButton, pos=button.mapTo(window, point))


def _exercise(window, output, report):
    with tempfile.TemporaryDirectory(prefix='mgs-fullscreen-') as folder:
        path = Path(folder) / 'sleeve.i'
        path.write_text(DECK, encoding='utf-8')
        window.load_text(path)
        _pump_until(lambda: not window.busy(), 'load test model')
    assert set(window.actors) == {1, 2, 3}
    window.raise_()
    window.activateWindow()
    _show_for_screen_capture(window)
    window.ruler_action.setChecked(False)
    window.plane_preview.setChecked(False)
    for material, color in [(1,'#306df3'),(2,'#27df4a'),(3,'#f54b26')]:
        window.set_material_color(material,color)
    window.view.camera_position = [(0., -15., 1.), (0., 0., 1.), (0., 0., 1.)]
    window.view.reset_camera(bounds=[-3,3,-2,2,-1,3])
    window.view.render()
    view = window.view.interactor
    def verify(label, section=False, cut=False):
        QTest.qWait(250)
        surface = window.section_canvas if section else view
        if section:
            points = [(surface.mapping().map(QtCore.QPointF(x,y)), channel)
                      for x,y,channel in ((0,.3,0), (1.3,.2,1))]
        else:
            points = [(_screen_position(window,p), channel)
                      for p,channel in (((0.,0.,0.),2), ((0.,0.,2.1),0 if cut else 1))]
        img, pixels, ratio = _capture(surface)
        img.save(str(output / (label+'.png')))
        readings = []
        for point, channel in points:
            x, y = round(point.x()*ratio), round(point.y()*ratio)
            rgb = np.median(pixels[y-3:y+4,x-3:x+4],axis=(0,1)).astype(int)
            ok = rgb[channel] > 50 and rgb[channel] > max(np.delete(rgb,channel))*1.45
            readings.append(dict(point=[x,y], rgb=rgb.tolist(), expected_channel=int(channel), visible=bool(ok)))
        report['frames'][label] = readings

    verify('window-solid')
    _click_corner(window)
    assert window.isFullScreen()
    verify('fullscreen-solid')
    _click_corner(window)
    verify('restored-solid')
    window.solid_cut_action.trigger()
    window._clip_controls[1][1].setValue(0)
    _pump_until(window.clip_is_settled,'closed cut ready')
    verify('window-cut',cut=True)
    _click_corner(window)
    verify('fullscreen-cut',cut=True)
    window.section_axis.setCurrentIndex(2)
    window.section_position.setValue(2)
    window.show_section()
    _pump_until(lambda: not window.busy(),'section ready')
    verify('fullscreen-section',section=True)
    window.show_3d_view()
    verify('fullscreen-return-to-cut',cut=True)
    QTest.keyClick(view,QtCore.Qt.Key_Escape)
    verify('restored-cut',cut=True)
    window.showMaximized()
    QTest.qWait(150)
    QTest.keyClick(view,QtCore.Qt.Key_F11)
    verify('maximized-to-fullscreen-cut',cut=True)
    QTest.keyClick(view,QtCore.Qt.Key_F11)
    verify('restored-maximized-cut',cut=True)
    assert window.isMaximized() and not window.isFullScreen()
    missing = [name for name,rows in report['frames'].items() if not all(r['visible'] for r in rows)]
    if missing:
        raise AssertionError(f'missing material pixels in {missing}')


def _exercise_state(window, output, report, state_path):
    from zipfile import ZipFile
    with ZipFile(state_path) as archive:
        state = json.loads(archive.read('state.json'))
    scene = state['scene']
    window.load_state_path(state_path)
    _pump_until(lambda: not window.busy(), 'restore model state', 900)
    assert len(window.meshes) == len(state['mesh_ids'])
    assert not window.is_section_view()
    assert not window._restore_section_timer.isActive()
    report['state'] = dict(file=Path(state_path).name, meshes=len(window.meshes),
                           visible=len(window._displayed_meshes), legacy_tab=scene.get('lower_tab_name'),
                           triangles=sum(m.GetNumberOfCells() for m in window.meshes.values()))
    window.raise_()
    window.activateWindow()
    _show_for_screen_capture(window)

    def frame(name):
        QTest.qWait(450)
        image, pixels, _ = _capture(window.view.interactor)
        image.save(str(output / (name+'.png')))
        # Exclude the navigation cube, axes, text and toolbar. Require coherent
        # material-coloured regions, excluding the background, grids and white UI.
        h, w = pixels.shape[:2]
        rgb = pixels[h//6:5*h//6, w//5:4*w//5, :].astype(np.int16)
        fg = (rgb.max(axis=2)>72) & (rgb.min(axis=2)<230) & (np.ptp(rgb, axis=2)>12)
        blocks = fg[2:-2,2:-2] & fg[:-4,2:-2] & fg[4:,2:-2] & fg[2:-2,:-4] & fg[2:-2,4:]
        count = int(np.count_nonzero(blocks))
        report['frames'][name] = dict(width=w, height=h, material_pixels=count)
        assert count > 200, f'{name}: only {count} solid interior pixels'

    camera = tuple(tuple(v) for v in window.view.camera_position)
    frame('assembly-window')
    _click_corner(window)
    assert window.isFullScreen()
    frame('assembly-fullscreen')
    assert tuple(tuple(v) for v in window.view.camera_position) == camera
    _click_corner(window)
    # Keep the complete assembly for both frames above. Exercise the exact cut
    # on a single visible component through the normal isolation workflow.
    cid = next(cid for cid,m in window._displayed_meshes.items()
               if window.model.scene[cid].material and 1000 < m.GetNumberOfCells() < 80000)
    window.table.clearSelection()
    window.table.setCurrentItem(window.cell_items[cid])
    window.isolate()
    window.table.clearSelection()
    assert set(window._displayed_meshes) == {cid}
    window.iso()
    window.fit()
    _,_,lo,hi,_,_ = window._displayed_meshes[cid].bounds
    window.plane_preview.setChecked(False)
    window.solid_cut_action.trigger()
    window._clip_controls[1][1].setValue((lo+hi)/2)
    _pump_until(window.clip_is_settled, 'cut real component')
    assert window._displayed_meshes[cid].GetNumberOfCells() > 0
    after = window._displayed_meshes[cid].bounds
    assert after[2] > lo+(hi-lo)*.4 or after[3] < hi-(hi-lo)*.4
    report['cut_cell'] = dict(id=cid, material=window.model.scene[cid].material,
                              cut_y_cm=window._clip_controls[1][1].value(),
                              original_y=[lo,hi], clipped_y=list(after[2:4]))
    frame('component-window-cut')
    _click_corner(window)
    frame('component-fullscreen-cut')
    assert window.isFullScreen() and not window.is_section_view()


def schedule(window, output, state_path=None):
    output = Path(output)
    output.mkdir(exist_ok=True, parents=True)
    app = QtWidgets.QApplication.instance()
    app.setQuitOnLastWindowClosed(False)
    def run():
        report = dict(passed=False, frozen=bool(getattr(sys,'frozen',False)), frames={})
        try:
            if state_path:
                _exercise_state(window, output, report, state_path)
            else:
                _exercise(window, output, report)
            report['passed'] = True
        except Exception:
            report['error'] = traceback.format_exc()
        (output/'onscreen.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
        window.dirty = False
        window.close()
        app.exit(0 if report['passed'] else 1)
    QtCore.QTimer.singleShot(250,run)
