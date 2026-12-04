import os
import unittest
from unittest.mock import patch

import numpy as np
import pyvista as pv
from PySide6 import QtCore, QtWidgets
from PySide6.QtTest import QTest

from advanced import Model
from app import Window


class ViewportFullscreenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.window = window = Window()
        self.action = window.geometry_fullscreen_action
        window.show()
        window.activateWindow()
        self.app.processEvents()
        source = 'two spheres\n1 1 -1 -1\n2 1 -1 -2\n\n1 so 1\n2 s 3 0 0 1\n\nm1 1001 1\n'
        meshes = {1: pv.Sphere(), 2: pv.Sphere(center=(3, 0, 0))}
        window._requested_source = source
        window.editor.setPlainText(source)
        window.loaded(dict(model=Model(source), bounds=[-5, 5] * 3,
                           meshes=meshes, done=set(meshes), truncated=set(), logs=[]))
        window.cell_items[2].setCheckState(0, QtCore.Qt.Unchecked)
        self.app.processEvents()

    def tearDown(self):
        self.window.dirty = False
        self.window.close()
        self.app.processEvents()

    def test_f11_and_escape_restore_geometry_splitters_and_visible_dock(self):
        w = self.window
        w.resize(1200, 680)
        self.app.processEvents()
        w.centralWidget().setSizes([360, 685])
        w.geometry_splitter.setSizes([475, 235])
        self.app.processEvents()
        old_geometry = w.geometry()
        splitters = (w.centralWidget(), w.geometry_splitter, w.left_splitter)
        sizes = [s.sizes() for s in splitters]
        dock_width = w.input_dock.width()
        view = w.view.interactor
        camera = w.view.camera
        initial_camera = tuple(tuple(x) for x in w.view.camera_position)
        self.assertIn(self.action, w.menus['视图'].actions())
        self.assertNotIn(self.action, w.geometry_toolbar.actions())
        button = w.geometry_fullscreen_button
        self.assertIs(button.defaultAction(), self.action)
        self.assertIs(button.parentWidget(), view)
        self.assertFalse(button.testAttribute(QtCore.Qt.WA_NativeWindow))
        self.assertEqual(button.toolButtonStyle(), QtCore.Qt.ToolButtonIconOnly)
        self.assertTrue(button.isVisible())
        self.assertFalse(button.icon().isNull())
        expand_icon = button.icon().cacheKey()
        QTest.keyClick(view, QtCore.Qt.Key_F11)
        self.app.processEvents()
        self.assertTrue(self.action.isChecked())
        self.assertTrue(w.isFullScreen())
        self.assertTrue(w.capture_state()['input_visible'])
        for widget in (w.input_dock, w.centralWidget().widget(0), w.geometry_lower_panel,
                       w.selection_bar, w.menuBar(), w.statusBar(), w.input_toggle_button):
            self.assertTrue(widget.isHidden())
        self.assertTrue(w.geometry_toolbar.isVisible())
        self.assertTrue(w.geometry_tools_row.isVisible())
        self.assertTrue(button.isVisible())
        self.assertNotEqual(button.icon().cacheKey(), expand_icon)
        self.assertEqual(view.width() - button.geometry().right() - 1, button.margin)
        self.assertFalse(w.view_cube.geometry().intersects(button.geometry()))
        self.assertIs(w.view.camera, camera)
        self.assertIs(w.view.interactor, view)
        self.assertEqual(tuple(tuple(x) for x in w.view.camera_position), initial_camera)
        self.assertEqual(set(w.actors), {1})
        if w.view.render_window.GetSize() == (0, 0):
            # Qt's offscreen platform has no native surface to supply a size.
            w.view.render_window.SetSize(view.width(), view.height())
        renderer = w.view.renderer
        renderer.SetWorldPoint(0, 0, 0, 1)
        renderer.WorldToDisplay()
        x, y, _ = renderer.GetDisplayPoint()
        w.pick_at(round(x), round(y))
        self.assertEqual(w.selected_cell_ids(), [1])
        w.standard_view('xy')
        current_camera = tuple(tuple(x) for x in w.view.camera_position)
        self.assertNotEqual(current_camera, initial_camera)
        QTest.keyClick(view, QtCore.Qt.Key_Escape)
        self.app.processEvents()
        self.assertFalse(w.isFullScreen())
        self.assertFalse(self.action.isChecked())
        self.assertEqual(button.icon().cacheKey(), expand_icon)
        self.assertEqual(w.geometry(), old_geometry)
        self.assertEqual(w.input_dock.width(), dock_width)
        self.assertEqual([s.sizes() for s in splitters], sizes)
        self.assertTrue(w.input_dock.isVisible())
        self.assertTrue(w.input_toggle_button.isVisible())
        self.assertEqual(tuple(tuple(x) for x in w.view.camera_position), current_camera)
        self.assertEqual(set(w.actors), {1})
        self.assertEqual(w.selected_cell_ids(), [1])

    def test_maximized_and_closed_dock_survive_corner_button_roundtrip(self):
        w = self.window
        w.input_dock.hide()
        w.showMaximized()
        self.app.processEvents()
        QTest.mouseClick(w.geometry_fullscreen_button, QtCore.Qt.LeftButton)
        self.app.processEvents()
        self.assertTrue(w.isFullScreen())
        QTest.mouseClick(w.geometry_fullscreen_button, QtCore.Qt.LeftButton)
        self.app.processEvents()
        self.assertTrue(w.isMaximized())
        self.assertFalse(w.isFullScreen())
        self.assertTrue(w.input_dock.isHidden())
        self.assertFalse(w.input_action.isChecked())

    def test_compact_cube_snaps_to_all_faces_edges_and_corners(self):
        w = self.window
        cube = w.view_cube
        self.assertLessEqual(cube.width(), 100)
        self.assertLessEqual(cube.height(), 110)
        self.assertEqual(w.ruler_action.text(), '网格标尺')
        vertices = cube.vertices.copy()
        directions = set()
        for base in [(1, 1, 1), (-1, -1, -1)]:
            w.snap_camera(base)
            targets = [(polygon.boundingRect().center(), normal) for polygon, normal in cube.hit_faces]
            for a, b, direction in cube.hit_edges:
                # Exercise the edge away from its midpoint.
                targets.append((QtCore.QPointF(*(a * .65 + b * .35)), direction))
            targets.extend((QtCore.QPointF(*point), direction) for point, direction in cube.hit_vertices)
            for point, direction in targets:
                w.snap_camera(base)
                QTest.mouseClick(cube, QtCore.Qt.LeftButton, pos=point.toPoint())
                actual = np.asarray(w.view.camera.position) - w.view.camera.focal_point
                np.testing.assert_allclose(actual / np.linalg.norm(actual),
                                           direction / np.linalg.norm(direction), atol=1e-7)
                directions.add(tuple(direction))
        self.assertEqual(len(directions), 26)
        np.testing.assert_array_equal(cube.vertices, vertices)
        # Empty corners of the transparent overlay pass through to the CAD view.
        view = w.view.interactor
        self.assertIsNot(view.childAt(cube.mapToParent(QtCore.QPoint(0, 0))), cube)
        iso = cube.iso_rect.center().toPoint()
        self.assertIs(view.childAt(cube.mapToParent(iso)), cube)
        QTest.mouseClick(cube, QtCore.Qt.LeftButton, pos=iso)
        np.testing.assert_allclose(w.view.camera.direction, -np.ones(3) / np.sqrt(3), atol=1e-7)

    def test_camera_button_uses_image_menu_action_on_each_active_surface(self):
        w = self.window
        camera = w.image_export_button
        self.assertIs(camera.defaultAction(), w.image_export_action)
        self.assertIn(w.image_export_action, w.menus['视图'].actions())
        self.assertFalse(camera.icon().isNull())
        with patch('cad_image_export.choose_cad_image') as choose_image:
            for fullscreen, section in [(False, False), (True, False), (True, True), (False, True)]:
                if fullscreen != w.isFullScreen():
                    w.geometry_fullscreen_action.trigger()
                if section != w.is_section_view():
                    w.section_action.trigger()
                    for _ in range(500):
                        if not w.busy():
                            break
                        QTest.qWait(10)
                self.app.processEvents()
                self.assertEqual(w.isFullScreen(), fullscreen)
                self.assertEqual(w.is_section_view(), section)
                surface = w.section_canvas if section else w.view.interactor
                self.assertIs(camera.parentWidget(), surface)
                self.assertTrue(camera.isVisible())
                self.assertTrue(w.geometry_fullscreen_button.isVisible())
                self.assertEqual(camera.pos(), QtCore.QPoint(camera.margin, camera.margin))
                self.assertLess(camera.geometry().right(), w.geometry_fullscreen_button.x())
                self.assertEqual(camera.y(), w.geometry_fullscreen_button.y())
                if section:
                    self.assertGreater(surface.plot_rect().top(), camera.geometry().bottom())
                else:
                    self.assertFalse(w.view_cube.geometry().intersects(camera.geometry()))
                QTest.mouseClick(camera, QtCore.Qt.LeftButton)
                choose_image.assert_called_once_with(w)
                choose_image.reset_mock()

    def test_button_follows_2d_surface_across_fullscreen_and_page_changes(self):
        w = self.window
        button = w.geometry_fullscreen_button
        w.section_action.trigger()
        for _ in range(500):
            if not w.busy():
                break
            QTest.qWait(10)
        self.assertFalse(w.busy())
        self.assertTrue(w.is_section_view())
        self.assertIs(button.parentWidget(), w.section_canvas)
        QTest.mouseClick(button, QtCore.Qt.LeftButton)
        self.app.processEvents()
        self.assertTrue(w.isFullScreen())
        self.assertTrue(w.section_controls.isVisible())
        self.assertTrue(button.isVisible())
        self.assertEqual(w.section_canvas.width() - button.geometry().right() - 1, button.margin)
        w.show_3d_view()
        self.app.processEvents()
        self.assertIs(button.parentWidget(), w.view.interactor)
        self.assertTrue(button.isVisible())
        self.assertFalse(w.view_cube.geometry().intersects(button.geometry()))
        w.section_action.trigger()
        self.app.processEvents()
        self.assertIs(button.parentWidget(), w.section_canvas)
        QTest.mouseClick(button, QtCore.Qt.LeftButton)
        self.app.processEvents()
        self.assertFalse(w.isFullScreen())
        self.assertTrue(w.is_section_view())
        self.assertTrue(button.isVisible())

    def test_locating_input_from_fullscreen_reveals_editor(self):
        w = self.window
        w.input_dock.hide()
        self.action.trigger()
        self.app.processEvents()
        w.table.setCurrentItem(w.cell_items[1])
        w.locate_cell_text()
        self.app.processEvents()
        self.assertFalse(self.action.isChecked())
        self.assertTrue(w.input_dock.isVisible())
        self.assertTrue(w.original_input.extraSelections())

    def test_edit_3d_cut_in_fullscreen(self):
        w = self.window
        self.action.trigger()
        w.solid_cut_action.trigger()
        self.app.processEvents()
        self.assertTrue(self.action.isChecked())
        self.assertTrue(w.clip_editor.isVisible())
        self.assertIs(w.clip_editor.parentWidget(), w.geometry_panel)
        enabled, position, _, _ = w._clip_controls[1]
        self.assertTrue(enabled.isChecked())
        position.setValue(0.1)
        saved = w.clip_state()
        self.action.trigger()
        self.app.processEvents()
        self.assertEqual(w.clip_state(), saved)
        self.assertTrue(w.clip_editor.isVisible())
