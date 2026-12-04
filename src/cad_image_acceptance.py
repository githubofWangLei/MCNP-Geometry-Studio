"""Check the image that was written to disk against material locations in the CAD view."""
import json
import math
from pathlib import Path
import re
import sys
import traceback
from unittest.mock import patch

import numpy as np
from PIL import Image
from PySide6 import QtCore, QtWidgets
from PySide6.QtTest import QTest

from cad_image_export import save_cad_image
from fullscreen_display_acceptance import _pump_until
from viewport_section_acceptance import DECK, _screen_position


def exercise(window, output, report, state_path):
    if state_path:
        window.load_state_path(state_path)
    else:
        path = output / 'sleeve.i'
        path.write_text(DECK, encoding='utf-8')
        window.load_text(path)
    _pump_until(lambda: not window.busy(), 'open model', 180)
    assert window.actors and window.meshes
    window.input_dock.hide()
    window.resize(1150, 810)
    QTest.qWait(150)
    assert window.ruler_action.text() == '网格标尺'
    button = window.image_export_button
    report['camera_button'] = {}

    def verify_camera_button():
        section = window.is_section_view()
        surface = window.section_canvas if section else window.view.interactor
        assert button.isVisible() and not button.icon().isNull()
        assert button.defaultAction() is window.image_export_action
        assert button.parentWidget() is surface
        assert button.pos() == QtCore.QPoint(button.margin, button.margin)
        if section:
            assert surface.plot_rect().top() > button.geometry().bottom()
        fullscreen = window.geometry_fullscreen_button
        assert surface.width() - fullscreen.geometry().right() - 1 == fullscreen.margin
        with patch('cad_image_export.choose_cad_image') as choose:
            QTest.mouseClick(button, QtCore.Qt.LeftButton)
            choose.assert_called_once_with(window)
        mode = '2d' if section else '3d'
        layout = 'fullscreen' if window.isFullScreen() else 'window'
        report['camera_button'][f'{mode}_{layout}'] = [button.x(),button.y()]

    verify_camera_button()

    def capture(filename, scale, transparent, probes=()):
        planar = window.is_section_view()
        surface = window.section_canvas if planar else window.view.interactor
        camera = np.array(tuple(window.view.camera_position))
        state = window.clip_state()
        actors = set(window.actors)
        path = output / filename
        save_cad_image(window, path, scale, transparent)
        assert np.allclose(camera, tuple(window.view.camera_position), rtol=0, atol=1e-10)
        assert window.clip_state() == state and set(window.actors) == actors
        with Image.open(path) as saved:
            saved.load()
            ratio = surface.devicePixelRatioF()
            size = tuple(round(x * ratio) * scale for x in (surface.width(), surface.height()))
            assert max(abs(a-b) for a,b in zip(saved.size,size)) <= scale, (saved.size,size)
            image = np.array(saved.convert('RGBA'))
            alpha = image[:,:,3]
            assert int(alpha.max()) == 255
            if transparent:
                assert np.count_nonzero(alpha == 0) > alpha.size * .1, filename
                assert np.count_nonzero(alpha == 255) > 200, filename
            else:
                assert np.all(alpha == 255), filename
                rgb = np.median(image[3:9,3:9,:3],axis=(0,1))
                assert np.allclose(rgb, (237,241,245), atol=4), (filename,rgb)
            for world, channel in probes:
                point = (surface.mapping().map(QtCore.QPointF(*world)) if planar
                         else _screen_position(window,world))
                x = round(point.x()*saved.width/surface.width())
                y = round(point.y()*saved.height/surface.height())
                color = np.median(image[y-2:y+3,x-2:x+3,:],axis=(0,1))
                assert color[3] >= 240 and color[channel] > max(np.delete(color[:3],channel))*1.4, (filename,world,color)
            report['files'][filename] = dict(format=saved.format, pixels=list(saved.size),
                                              transparent=transparent, material_probes=len(probes))
            if state_path and not planar:
                # Compare solid material interiors with the live renderer,
                # excluding silhouettes and anti-aliased text.
                ref = window.view.screenshot(transparent_background=False)[:,:,:3].astype(int)
                background = np.array([237,241,245])
                interior = np.max(abs(ref-background),axis=2) > 40
                for dy,dx in ((3,0),(-3,0),(0,3),(0,-3)):
                    interior &= np.max(abs(ref-np.roll(ref,(dy,dx),axis=(0,1))),axis=2) < 3
                with saved.convert('RGBA') as foreground:
                    composite = Image.new('RGBA',saved.size,(237,241,245,255))
                    composite.alpha_composite(foreground)
                    actual = np.asarray(composite.resize((ref.shape[1],ref.shape[0]),Image.Resampling.BOX))[:,:,:3]
                error = np.max(abs(actual-ref),axis=2)[interior]
                assert len(error)>500 and np.mean(error<=12)>.94, (filename,len(error),np.mean(error<=12))
                report['files'][filename]['interior_match_fraction'] = round(float(np.mean(error<=12)),5)

    report['meshes'] = len(window.meshes)
    if state_path:
        window.iso()
        window.fit()
        window.ruler_action.setChecked(True)
        capture('state-geometry.png',2,False)
        window.solid_cut_action.trigger()
        window._clip_controls[1][1].setValue(0.)
        _pump_until(window.clip_is_settled, 'cut loaded geometry', 180)
        capture('state-clip.png',2,True)
        window.grab().save(str(output / 'state-workbench.png'))
        return

    for material,color in [(1,'#306df3'),(2,'#27df4a'),(3,'#f54b26')]:
        window.set_material_color(material,color)
    pattern = re.compile(r'栅元体积（([^）]+)）：([0-9.eE+\-]+) cm³')
    def read_volume(cid):
        window.table.clearSelection()
        window.table.setCurrentItem(window.cell_items[cid])
        window.update_info()
        try:
            _pump_until(lambda: bool(pattern.search(window.cell_info.toPlainText())), f'volume {cid}', 60)
        except TimeoutError as error:
            raise AssertionError(window.cell_info.toPlainText()) from error
        match = pattern.search(window.cell_info.toPlainText())
        return match[1],float(match[2])
    volumes = {}
    for cid,expected in ((1,48.),(2,2*math.pi*(1.65**2-.8**2)),(3,2*math.pi*.8**2)):
        method, value = read_volume(cid)
        assert math.isclose(value, expected, rel_tol=2e-7), (cid,method,value,expected)
        volumes[cid] = dict(method=method, measured_cm3=value, reference_cm3=expected,
                            mesh_estimate_cm3=abs(window.meshes[cid].volume))
    report['volumes'] = volumes
    window.clear_selection()
    window.view.camera_position = [(0.,-15.,1.), (0.,0.,1.), (0.,0.,1.)]
    window.view.reset_camera(bounds=[-3,3,-2,2,-1,3])
    window.ruler_action.setChecked(False)
    window.plane_preview.setChecked(False)
    window.view.render()
    base = ((0.,0.,0.),2)
    sleeve = ((0.,0.,2.1),1)
    core = ((0.,0.,2.1),0)
    capture('完整视图.jpg',1,False,(base,sleeve))
    capture('完整视图-透明.png',2,True,(base,sleeve))
    window.geometry_fullscreen_button.click()
    QTest.qWait(100)
    verify_camera_button()
    window.solid_cut_action.trigger()
    window._clip_controls[1][1].setValue(0.)
    _pump_until(window.clip_is_settled, 'cut sleeve')
    assert math.isclose(read_volume(2)[1],volumes[2]['measured_cm3'])
    window.clear_selection()
    capture('全屏剖切.tiff',1,True,(base,core))
    window.section_axis.setCurrentIndex(2)
    window.section_position.setValue(2.)
    window.show_section()
    _pump_until(lambda: not window.busy(), 'section sleeve')
    assert window.is_section_view() and button.isVisible()
    verify_camera_button()
    capture('二维切面.png',2,True,(((0.,.3),0),((1.3,.2),1)))
    window.geometry_fullscreen_button.click()
    QTest.qWait(100)
    verify_camera_button()
    window.show_3d_view()
    window.iso()
    window.fit()
    window.ruler_action.setChecked(True)
    window.grab().save(str(output/'CAD工作界面.png'))
    capture('剖切与标尺.png',2,False)


def schedule(window,folder,state_path=None):
    output = Path(folder)
    output.mkdir(parents=True, exist_ok=True)
    app = QtWidgets.QApplication.instance()
    app.setQuitOnLastWindowClosed(False)
    def run():
        report = dict(passed=False, frozen=bool(getattr(sys,'frozen',False)), files={})
        try:
            exercise(window, output, report, state_path)
            report['passed'] = True
        except Exception:
            report['error'] = traceback.format_exc()
        (output/'verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        window.dirty = False
        window.close()
        app.exit(0 if report['passed'] else 1)
    QtCore.QTimer.singleShot(200,run)
