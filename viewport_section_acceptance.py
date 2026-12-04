"""Exercise the section tools in the real Qt/VTK window, including frozen builds."""
import hashlib
import json
import math
import sys
import tempfile
import time
import traceback
from pathlib import Path

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtTest import QTest


DECK = """Viewport acceptance - aluminium base, steel sleeve and copper insert
1 1 -2.70 -1
2 2 -7.85 -2 3
3 3 -8.96 -3

1 rpp -3 3 -2 2 -1 1
2 rcc 0 0 1 0 0 2 1.65
3 rcc 0 0 1 0 0 2 0.80

m1 13027 1
m2 26056 1
m3 29063 1
"""


def _mesh_hash(mesh):
    digest = hashlib.sha256()
    for array in (mesh.points, mesh.faces):
        data = np.ascontiguousarray(array)
        digest.update(str((data.dtype.str, data.shape)).encode())
        digest.update(memoryview(data).cast('B'))
    return digest.hexdigest()


def _assert_equal(actual, expected, description):
    if actual != expected:
        raise AssertionError(f'{description}: expected {expected!r}, got {actual!r}')


def _near(actual, expected, description, atol=1e-7, rtol=0.):
    if not np.allclose(actual, expected, rtol=rtol, atol=atol):
        raise AssertionError(f'{description}: expected {expected!r}, got {actual!r}')


def _pump_until(condition, description, timeout=30):
    deadline = time.monotonic() + timeout
    while not condition():
        QtWidgets.QApplication.processEvents()
        if time.monotonic() > deadline:
            raise TimeoutError(description)
        QTest.qWait(10)
    QtWidgets.QApplication.processEvents()


def _screen_position(window, point):
    renderer = window.view.renderer
    renderer.SetWorldPoint(*point, 1.)
    renderer.WorldToDisplay()
    x, y, _ = renderer.GetDisplayPoint()
    width, height = window.view.render_window.GetSize()
    view = window.view.interactor
    return QtCore.QPoint(round(x * view.width() / width), round((height - y - 1) * view.height() / height))


def _save_widget(widget, path):
    QtWidgets.QApplication.processEvents()
    if not widget.grab().save(str(path)):
        raise OSError(f'Could not save {path}')


def _check_box(window, expected_volume, planes, report):
    box = window._displayed_meshes[1]
    _assert_equal(box.n_open_edges, 0, 'open edges in displayed cut')
    _near(abs(box.volume), expected_volume, 'cut box volume')
    points = np.asarray(box.points)
    triangles = box.regular_faces
    cap_areas = {}
    for axis, position in planes:
        is_cap = np.isclose(points[triangles, axis], position, atol=1e-7, rtol=0).all(axis=1)
        a, b, c = points[triangles[is_cap]].transpose(1, 0, 2)
        area = float(np.linalg.norm(np.cross(b-a, c-a), axis=1).sum() / 2)
        if not area > 0.:
            raise AssertionError(f'missing cap at {"XYZ"[axis]}={position}')
        cap_areas["XYZ"[axis]] = area
    report.append(dict(planes=[["XYZ"[i], p] for i, p in planes], expected_cm3=expected_volume,
                       measured_cm3=float(abs(box.volume)), open_edges=box.n_open_edges, cap_area_cm2=cap_areas))


def _exercise(window, output, report):
    qt = QtCore.Qt
    with tempfile.TemporaryDirectory(prefix='mcnp-viewport-test-') as folder:
        path = Path(folder) / 'viewport_example.i'
        path.write_text(DECK, encoding='utf-8')
        window.load_text(path)
        _pump_until(lambda: not window.busy(), 'loading MCNP fixture', timeout=90)
        _assert_equal(getattr(window.worker, 'error', None) or '', '', 'model loading')
        _assert_equal(set(window.meshes), {1, 2, 3}, 'loaded cell IDs')
        _assert_equal(set(window.actors), {1, 2, 3}, 'visible cell IDs')
        original = {cid: _mesh_hash(mesh) for cid, mesh in window.meshes.items()}
        source = window.editor.toPlainText()
        original_text = window.original_input.toPlainText()
        report['model'] = dict(cells=3, source_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        _near(window.meshes[1].volume, 48., 'full box volume')

        window.showNormal()
        screen = window.screen().availableGeometry()
        window.resize(min(1490, screen.width()-40), min(930, screen.height()-60))
        window.input_action.setChecked(False)
        window.centralWidget().setSizes([310, 1050])
        window.geometry_splitter.setSizes([590, 220])
        window.activateWindow()
        window.view.interactor.setFocus()
        QTest.qWait(100)

        palette = {1: '#76aede', 2: '#44ab9c', 3: '#df894c'}
        for material, color in palette.items():
            window.set_material_color(material, color)
        window.ruler_action.setChecked(False)

        def comparison_camera():
            window.view.camera_position = [(-6., -13., 8.), (0., 0., .8), (0., 0., 1.)]
            window.view.reset_camera(bounds=[-3, 3, -2, 2, -1, 3])
            window.view.render()

        def settle_clip():
            _pump_until(window.clip_is_settled, 'applying exact 3D cut')
            window.view.render()

        def set_plane(axis, value, *, enabled=True, reverse=False):
            on, position, _, invert = window._clip_controls[axis]
            position.setValue(value)
            invert.setChecked(reverse)
            on.setChecked(enabled)

        comparison_camera()
        actions = window.geometry_toolbar.actions()
        _assert_equal([a.text() for a in actions[:6]], ['重建几何','适应窗口','等轴测','XY','XZ','YZ'], 'camera tools')
        _assert_equal(actions[6:], [window.ruler_action,window.origin_axes_action,window.solid_cut_action,window.section_action], 'CAD tool order')
        assert window.geometry_fullscreen_action not in actions
        window.view.screenshot(str(output/'uncut-3d.png'))
        window.solid_cut_action.trigger()
        settle_clip()
        _assert_equal(window.solid_cut_action.isChecked(), True, '3D cut action')
        _assert_equal(window.clip_editor.parentWidget(), window.geometry_panel, 'main viewport owns controls')
        _assert_equal(window.clip_editor.isVisible(), True, 'onscreen controls')
        for _, coordinate, slider, _ in window._clip_controls:
            if coordinate.geometry().right() >= slider.geometry().left():
                raise AssertionError(f'coordinate input overlaps its slider: {coordinate.geometry()}, {slider.geometry()}')
        _assert_equal(window.clip_state()[1][0], True, 'default Y cut')
        window.plane_preview.setChecked(False)
        set_plane(1, 0.)
        settle_clip()
        _check_box(window, 24., [(1, 0.)], report['cuts'])
        _near(report['cuts'][-1]['cap_area_cm2']['Y'], 12., 'Y cap area')
        colors = {}
        for cid, actor in window.actors.items():
            rgb = actor.GetProperty().GetColor()
            expected = QtGui.QColor(palette[window.model.scene[cid].material])
            _near(rgb, expected.getRgbF()[:3], f'cut material color on cell {cid}', atol=1e-4)
            colors[cid] = expected.name()
        report['colors'] = colors

        window.view.camera_position = [(0., -12., 1.), (0., 0., 1.), (0., 0., 1.)]
        window.view.reset_camera(bounds=[-3, 3, -2, 2, -1, 3])
        window.view.render()
        cap_point = _screen_position(window, (2.2, 0., .13))
        view = window.view.interactor
        QTest.mouseClick(view, qt.LeftButton, pos=cap_point)
        _pump_until(lambda: window.selected_cell_ids() == [1], 'picking the box cut face')
        window.set_selected_visible(False)
        _assert_equal(1 in window.actors, False, 'hidden cell removed')
        QTest.mouseClick(view, qt.LeftButton, pos=cap_point)
        _pump_until(lambda: not window.selected_cell_ids(), 'hidden cut face no longer pickable')
        window.cell_items[1].setCheckState(0, qt.Checked)
        settle_clip()
        _assert_equal(1 in window.actors, True, 'shown cell returns')
        report['mouse_pick'] = dict(pixel=[cap_point.x(), cap_point.y()], cell=1, hidden_ignored=True)

        set_plane(0, -1.2)
        set_plane(1, .5)
        set_plane(2, -.25)
        settle_clip()
        _check_box(window, 7.875, [(0, -1.2), (1, .5), (2, -.25)], report['cuts'])
        set_plane(0, -1.2, reverse=True)
        settle_clip()
        _check_box(window, 3.375, [(0, -1.2), (1, .5), (2, -.25)], report['cuts'])
        set_plane(0, 0., enabled=False)
        set_plane(2, 0., enabled=False)
        set_plane(1, 0.)
        settle_clip()
        comparison_camera()
        window.view.screenshot(str(output/'cut-3d.png'))
        _save_widget(window, output/'workspace-cut.png')

        splitters = (window.centralWidget(), window.geometry_splitter, window.left_splitter)
        old_sizes = [s.sizes() for s in splitters]
        old_window = window.geometry()
        view_size = [view.width(), view.height()]
        cam = tuple(tuple(v) for v in window.view.camera_position)
        corner = window.geometry_fullscreen_button
        assert corner.isVisible() and not corner.icon().isNull()
        QTest.mouseClick(corner, qt.LeftButton)
        _pump_until(lambda: window.isFullScreen() and window.geometry_fullscreen_action.isChecked(),
                    'upper right icon entering fullscreen', timeout=5)
        _assert_equal(window.clip_editor.isVisible(), True, 'cut controls usable in fullscreen')
        if view.width() <= view_size[0] and view.height() <= view_size[1]:
            raise AssertionError(f'viewport did not enlarge: {view_size}, {view.size()}')
        _near(tuple(tuple(v) for v in window.view.camera_position), cam, 'camera on entry')
        set_plane(1, .25)
        settle_clip()
        _check_box(window, 21., [(1, .25)], report['cuts'])
        _save_widget(window, output/'fullscreen-cut.png')
        QTest.mouseClick(corner, qt.LeftButton)
        _pump_until(lambda: not window.isFullScreen() and not window.geometry_fullscreen_action.isChecked(),
                    'upper right icon restoring layout', timeout=5)
        QTest.qWait(80)
        _assert_equal(window.geometry(), old_window, 'pre-fullscreen window geometry')
        _near([v for s in splitters for v in s.sizes()], [v for a in old_sizes for v in a],
              'pre-fullscreen splitter sizes', atol=2)
        _near(window.clip_state()[1][1], .25, 'cut position after fullscreen')
        report['fullscreen'] = dict(viewport_before=view_size, restored_splitters=[s.sizes() for s in splitters],
                                    retained_cut_cm=.25)

        set_plane(1, 0.)
        settle_clip()
        cut_hash = _mesh_hash(window._displayed_meshes[1])
        window.section_axis.setCurrentIndex(2)
        window.section_position.setValue(2.)
        window.section_action.trigger()
        _pump_until(lambda: not window.busy(), 'drawing two-dimensional section')
        assert window.is_section_view() and window.cad_stack.currentWidget() is window.section_page
        assert window.details_tabs.indexOf(window.section_page) == -1
        _assert_equal(window.solid_cut_action.isChecked(), True, '3D cut retained during 2D view')
        _assert_equal(_mesh_hash(window._displayed_meshes[1]), cut_hash, 'independent section leaves 3D cut intact')
        section = window._section_result
        _assert_equal(section['axis'], 2, 'section axis')
        _near(section['position'], 2., 'section position')
        _assert_equal(section['open_contours'], 0, 'closed section contours')
        _assert_equal({r['cid'] for r in section['records']}, {2, 3}, 'horizontal cut through sleeve and insert')
        areas = {}
        for row in section['records']:
            loops = row['loops']
            for _, points in loops:
                if points[:, 1].min() < -1.e-6:
                    raise AssertionError('2D section includes the removed Y half')
            # Rings can be represented by separate nested loops or one concave outline.
            name = next(p for p in window.section_canvas.paths if p[0] == row['cid'])
            fill = name[2]
            self_point = QtCore.QPointF(.05, .3)
            _assert_equal(fill.contains(self_point), row['cid'] == 3, 'sleeve hole and copper insert')
            loop_areas = []
            for _, xy in loops:
                x, y = xy.T
                loop_areas.append(float(abs(np.dot(x, np.roll(y, 1))-np.dot(y, np.roll(x, 1))) / 2))
            areas[row['cid']] = 2 * max(loop_areas) - sum(loop_areas)
        _near(areas[2], .5 * math.pi * (1.65**2 - .8**2), 'sleeve half-section area', rtol=.025)
        _near(areas[3], .5 * math.pi * .8**2, 'insert half-section area', rtol=.025)
        QTest.qWait(100)
        _save_widget(window.section_canvas, output/'planar-section.png')
        _save_widget(window, output/'workspace-section.png')
        QTest.mouseClick(corner, qt.LeftButton)
        _pump_until(lambda: window.isFullScreen() and window.is_section_view(), 'fullscreen 2D view', timeout=5)
        assert window.section_controls.isVisible() and corner.isVisible()
        _save_widget(window, output/'fullscreen-section.png')
        QTest.mouseClick(corner, qt.LeftButton)
        _pump_until(lambda: not window.isFullScreen() and window.is_section_view(), 'restoring 2D view', timeout=5)
        report['section'] = dict(axis='Z', position_cm=2., open_contours=0, cell_areas_cm2=areas)
        QTest.mouseClick(window.section_return_button, qt.LeftButton)
        assert not window.is_section_view() and window.view.interactor.isVisible()
        window.solid_cut_action.trigger()
        settle_clip()
        _assert_equal(window.solid_cut_action.isChecked(), False, 'end solid section')
        _assert_equal([state[0] for state in window.clip_state()], [False]*3, 'all cut planes cleared')
        _near(window._displayed_meshes[1].volume, 48., 'restored full model')
        _assert_equal({cid: _mesh_hash(m) for cid, m in window.meshes.items()}, original, 'all input mesh hashes')
        _assert_equal(window.editor.toPlainText(), source, 'working source unchanged')
        _assert_equal(window.original_input.toPlainText(), original_text, 'original input unchanged')
        _assert_equal(path.read_text(encoding='utf-8'), DECK, 'source file unchanged')
        report['original_mesh_hashes'] = original


def schedule(window, output):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    application = QtWidgets.QApplication.instance()
    application.setQuitOnLastWindowClosed(False)

    def verify():
        report = dict(passed=False, frozen=bool(getattr(sys, 'frozen', False)), executable=sys.executable, cuts=[])
        try:
            _exercise(window, output, report)
            report['passed'] = True
        except Exception:
            report['error'] = traceback.format_exc()
        finally:
            report_path = output/'viewport_section_verification.json'
            report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
            window.dirty = False
            window.close()
            application.exit(0 if report['passed'] else 1)

    QtCore.QTimer.singleShot(200, verify)
