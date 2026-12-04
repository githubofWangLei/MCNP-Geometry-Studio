import os
import time
import unittest
from unittest.mock import patch

import pyvista as pv
from PySide6 import QtCore, QtWidgets

from advanced import Model
from app import Window


class MainSectionViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.window = Window()
        self.window.show()
        self.app.processEvents()

    def tearDown(self):
        self.window.dirty = False
        self.window.close()
        self.app.processEvents()

    def load_box(self, center=0):
        w = self.window
        source = f'box\n1 1 -1 -1\n\n1 rpp {center-1} {center+1} -1 1 -1 1\n\nm1 1001 1\n'
        w._requested_source = source
        w.editor.setPlainText(source)
        w.loaded(dict(model=Model(source), bounds=[center-2, center+2, -2, 2, -2, 2],
                      meshes={1: pv.Cube(center=(center, 0, 0)).triangulate()},
                      done={1}, truncated=set(), logs=[]))

    def wait_section(self):
        w = self.window
        deadline = time.monotonic() + 10
        while w.busy() or w._restore_section_timer.isActive():
            self.app.processEvents()
            self.assertLess(time.monotonic(), deadline)
            time.sleep(.002)
        self.assertIsNotNone(w._section_result)

    def test_actions_show_cut_in_main_view_and_keep_camera_and_inspector(self):
        w = self.window
        self.load_box()
        tabs = [w.details_tabs.tabText(i) for i in range(w.details_tabs.count())]
        self.assertEqual(tabs, ['栅元信息', '材料信息', '解析与重建报告'])
        actions = w.geometry_toolbar.actions()
        self.assertEqual([a.text() for a in actions[:6]], ['重建几何','适应窗口','等轴测','XY','XZ','YZ'])
        self.assertEqual(actions[6:], [w.ruler_action, w.origin_axes_action, w.solid_cut_action, w.section_action])
        w.details_tabs.setCurrentWidget(w.material_info)
        sizes = w.geometry_splitter.sizes()
        camera = tuple(map(tuple, w.view.camera_position))
        w.section_action.trigger()
        self.wait_section()
        self.assertTrue(w.is_section_view())
        self.assertTrue(w.section_canvas.isVisible())
        self.assertFalse(w.view.interactor.isVisible())
        self.assertTrue(w.section_controls.isVisible())
        self.assertIs(w.details_tabs.currentWidget(), w.material_info)
        self.assertEqual(w.geometry_splitter.sizes(), sizes)
        self.assertEqual([r['cid'] for r in w._section_result['records']], [1])
        w.section_canvas.manual = True
        w.section_return_button.click()
        self.assertIs(w.cad_stack.currentWidget(), w.view.interactor)
        self.assertFalse(w.section_action.isChecked())
        self.assertEqual(tuple(map(tuple, w.view.camera_position)), camera)
        with patch.object(w.tasks, 'start', side_effect=AssertionError('unchanged section recomputed')):
            w.section_action.trigger()
        self.assertTrue(w.section_canvas.manual)
        w.section_fit_button.click()
        self.assertFalse(w.section_canvas.manual)
        w.section_axis.setCurrentIndex(0)
        w.section_position.setValue(4)
        self.assertTrue(w.section_canvas.stale)
        w.section_update_button.click()
        self.wait_section()
        self.assertEqual(w._section_result['records'], [])
        w.standard_view('xy')
        self.assertFalse(w.is_section_view())

    def test_menu_switches_inside_fullscreen_without_covering_section_controls(self):
        w = self.window
        self.load_box()
        interactor = w.view.interactor
        camera = w.view.camera
        w.geometry_fullscreen_button.click()
        self.app.processEvents()
        section = next(a for a in w.menus['几何'].actions() if a.text() == '显示二维切面…')
        section.trigger()
        self.wait_section()
        self.app.processEvents()
        self.assertTrue(w.isFullScreen())
        button = w.geometry_fullscreen_button
        self.assertIs(button.parentWidget(), w.section_canvas)
        origin = button.mapToGlobal(QtCore.QPoint(0, 0))
        button_rect = QtCore.QRect(origin, button.size())
        for widget in (w.section_update_button, w.section_return_button):
            self.assertTrue(widget.isVisible())
            rect = QtCore.QRect(widget.mapToGlobal(QtCore.QPoint(0, 0)), widget.size())
            self.assertFalse(rect.intersects(button_rect))
        button.click()
        self.app.processEvents()
        self.assertFalse(w.isFullScreen())
        self.assertTrue(w.is_section_view())
        self.assertIs(w.section_action, next(a for a in w.menus['视图'].actions() if a.text() == '二维切面'))
        w.section_action.trigger()
        self.app.processEvents()
        self.assertIs(w.cad_stack.currentWidget(), interactor)
        self.assertIs(w.view.camera, camera)
        self.assertIs(button.parentWidget(), interactor)

    def test_section_uses_latest_plane_before_3d_actors_are_ready(self):
        w = self.window
        self.load_box()
        enabled, position, _, _ = w._clip_controls[0]
        enabled.setChecked(True)
        position.setValue(.1)
        w.actors.clear()  # The previous 3-D clip hid this cell entirely.
        with patch.object(w, 'refresh', side_effect=AssertionError('synchronous 3-D clipping')):
            w.show_section()
        self.wait_section()
        records = w._section_result['records']
        self.assertEqual([r['cid'] for r in records], [1])
        self.assertTrue(all((points[:, 0] >= .1-1e-6).all() for _, points in records[0]['loops']))
        w.cell_items[1].setCheckState(0, QtCore.Qt.Unchecked)
        w.show_section()
        self.wait_section()
        self.assertEqual(w._section_result['records'], [])

    def test_restore_saved_and_legacy_views_then_replace_model(self):
        w = self.window
        self.load_box()
        w.details_tabs.setCurrentWidget(w.material_info)
        w.section_axis.setCurrentIndex(2)
        w.section_position.setValue(.25)
        w.show_section()
        self.wait_section()
        saved = w.capture_state()
        self.assertEqual(saved['cad_view'], '2d')
        self.assertEqual(saved['lower_tab_name'], '材料信息')
        w.show_3d_view()
        w.apply_state_settings(saved)
        self.wait_section()
        self.assertTrue(w.is_section_view())
        self.assertIs(w.details_tabs.currentWidget(), w.material_info)
        for old_name in ('二维剖面', '二维切面'):
            legacy = dict(saved, lower_tab_name=old_name)
            legacy.pop('cad_view')
            w.apply_state_settings(legacy)
            self.assertFalse(w.is_section_view())
            self.assertFalse(w._restore_section_timer.isActive())
            self.assertIs(w.details_tabs.currentWidget(), w.cell_info_page)
            self.assertEqual((w.section_axis.currentIndex(),w.section_position.value()), (2,.25))
        self.load_box(3)
        self.assertFalse(w.is_section_view())
        self.assertIsNone(w._section_result)
        self.assertFalse(w.section_canvas.paths)
        legacy.pop('lower_tab_name')
        legacy['lower_tab'] = 1
        w.apply_state_settings(legacy)
        self.assertFalse(w.is_section_view())
        self.assertIs(w.details_tabs.currentWidget(), w.log)


if __name__ == '__main__':
    unittest.main()
