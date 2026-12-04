import math
import os
import threading
import time
import unittest
from unittest.mock import patch

import numpy as np

from advanced import Model
from cell_volume import estimate_volume, primitive_volume
from tests.test_v33 import deck


class CellVolumeTests(unittest.TestCase):
    def test_closed_form_independent_of_display_crop(self):
        shapes = (
            ('s 100000000 3 4 2', 32*math.pi/3),
            ('rcc 9 3 2 0 3 4 .5', 1.25*math.pi),
            ('rec 0 0 0 0 0 2 3 0 0 0 1 0', 6*math.pi),
            ('trc 1 3 4 0 3 4 1 2', 35*math.pi/3),
            ('rpp 3 4 6 8 -1 6', 14),
            ('wed 0 1 2 2 0 0 0 3 0 0 0 4', 12),
            ('tz 0 0 0 3 1 .5', 3*math.pi**2),
        )
        for card, expected in shapes:
            with self.subTest(card=card):
                model = Model(deck('-1', '1 '+card))
                result = estimate_volume(model, 1, [-.2, .2]*3)
                self.assertTrue(result.complete)
                self.assertEqual(result.method, '几何公式')
                self.assertAlmostEqual(result.value, expected, places=10)

    def test_shell_volumes_with_containment_check(self):
        from decimal import Decimal

        thin = Model(deck('-1 2', '1 so 7\n2 so 6.99999999'))
        inner = Decimal.from_float(thin.surfaces[2].values[-1])
        expected = 4*math.pi/3 * float(Decimal(7)**3 - inner**3)
        result = estimate_volume(thin, 1, [-1., 1.]*3)
        self.assertAlmostEqual(result.value / expected, 1., places=13)
        # Intersecting spheres exclude one hemispherical lens, not the whole sphere.
        offset = Model(deck('-1 2', '1 so 1\n2 s 1 0 0 1'))
        self.assertIsNone(primitive_volume(offset, 1))
        partial_shell = estimate_volume(offset, 1, [-1., 1.]*3)
        self.assertAlmostEqual(partial_shell.value, 4*math.pi/3 - 5*math.pi/12, places=7)

    def test_coaxial_rcc_shell_handles_reversed_ends_and_sub_tolerance_walls(self):
        from decimal import Decimal, localcontext
        outer = float(1234.56)
        inner = np.nextafter(outer, 0.)
        with localcontext() as ctx:
            ctx.prec = 60
            area = Decimal.from_float(outer)**2 - Decimal.from_float(inner)**2
            expected = math.pi * 5 * float(area)
        for bore in ('1 2 3 0 3 4', '1 5 7 0 -3 -4'):
            source = deck('2 -1', f'1 7 rcc 1 2 3 0 3 4 {outer!r}\n2 7 rcc {bore} {inner:.17g}')
            model = Model(source+'tr7 101 12 -3\n')
            result = estimate_volume(model, 1, [-1,1]*3)
            self.assertEqual(result.method, '几何公式')
            self.assertAlmostEqual(result.value / expected, 1., places=14)
        model = Model(deck('-1 2', '1 rcc 0 0 1 0 0 2 1.65\n2 rcc 0 0 1 0 0 2 .8'))
        self.assertAlmostEqual(primitive_volume(model, 1).value, 13.084733402201486, places=13)

    def test_rcc_shell_requires_matching_transforms_axis_and_caps(self):
        for bore in ('1e-9 0 0 0 0 2', '0 0 1e-9 0 0 2',
                     '0 0 0 0 0 1.999999999', '0 0 0 0 1e-9 2'):
            model = Model(deck('-1 2', '1 rcc 0 0 0 0 0 2 2\n2 rcc '+bore+' 1'))
            self.assertIsNone(primitive_volume(model, 1))
        source = deck('-1 2', '1 6 rcc 0 0 0 0 0 2 2\n2 7 rcc 0 0 0 0 0 2 1')
        model = Model(source+'tr6 4 6 8\ntr7 4.000000001 6 8\n')
        self.assertIsNone(primitive_volume(model, 1))
        # The forward end at 1e16+1 rounds to 1e16 in double precision.
        model = Model(deck('-1 2', '1 rcc 1e16 0 0 1 0 0 2\n2 rcc 1e16 0 0 -1 0 0 1'))
        self.assertIsNone(primitive_volume(model, 1))

    def test_placed_cell_includes_parent_and_hole_in_source(self):
        source = ('placement\n1 0 -1 fill=7 (5 0 0)\n2 8 -7.93 -2 #3 u=7\n'
                  '3 0 -3 u=7\n\n1 rpp 4 5 -2 2 -2 2\n2 so 1\n3 so .5\n\nm8 26056 1')
        model = Model(source)
        cid = next(cid for cid, cell in model.scene.items() if cell.source == 2)
        result = estimate_volume(model, cid, [-.2,.2]*3)
        expected = (4*math.pi/3)*(1-.5**3)/2
        self.assertTrue(result.complete)
        self.assertEqual(result.method, 'CSG 曲面积分')
        self.assertAlmostEqual(result.value, expected, places=8)
        self.assertIn(f'：{expected*2:.10g} cm³', result.text(np.diag([2.,1.,1.,1.])))

    def test_union_includes_component_outside_the_sampling_box(self):
        model = Model(deck('(-1:-2)', '1 s -5 0 0 1\n2 s 12 3 0 .5'))
        result = estimate_volume(model, 1, [-6,-4,-1,1,-1,1])
        self.assertTrue(result.complete)
        self.assertAlmostEqual(result.value, math.pi*1.5, places=8)

    def test_unbounded_halfspace_reports_only_the_requested_window(self):
        model = Model(deck('-1', '1 px 0'))
        for edge in (1., 2.):
            result = estimate_volume(model, 1, [-edge,edge]*3)
            self.assertFalse(result.complete)
            self.assertIn('当前采样范围内', result.text(np.eye(4)))
            self.assertAlmostEqual(result.value, 4*edge**3, places=8)

    def test_fallback_uses_original_csg_and_gives_a_geometric_interval(self):
        model = Model(deck('-1 -2', '1 so 1\n2 px 0'))
        expected = 2*math.pi/3
        with patch('cell_volume._cad_volume', side_effect=ValueError('no solid')):
            a = estimate_volume(model, 1, [-.1,.1]*3)
            b = estimate_volume(model, 1, [-2.,2.]*3)
        self.assertEqual(a, b)
        self.assertLess(a.interval[0], expected)
        self.assertGreater(a.interval[1], expected)
        self.assertLess(abs(a.value / expected - 1), .001)

    def test_unresolved_thin_region_is_never_reported_as_zero(self):
        model = Model(deck('-1 #(-2)', '1 so 1\n2 so .999999999999'))
        with patch('cell_volume._cad_volume', return_value=None):
            result = estimate_volume(model, 1, [-1,1]*3)
        self.assertIsNone(result.value)
        self.assertGreater(result.interval[1], 4*math.pi*1.e-12)
        self.assertEqual(result.interval[0], 0)

    def test_cancellation_is_propagated(self):
        model = Model(deck('-1 -2', '1 so 1\n2 px 0'))
        with patch('cell_volume._cad_volume', side_effect=InterruptedError):
            with self.assertRaises(InterruptedError):
                estimate_volume(model, 1, [-2,2]*3)


class InspectorVolumeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6 import QtWidgets
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        from app import Window
        self.w = Window()
        self.w.show()
        self.app.processEvents()

    def tearDown(self):
        self.w.dirty = False
        self.w.close()
        self.wait_until(lambda: self.w._volume_job is None and not self.w.isVisible())

    def wait_until(self, predicate):
        deadline = time.monotonic() + 12
        while not predicate():
            self.app.processEvents()
            self.assertLess(time.monotonic(), deadline)
            time.sleep(.002)
        self.app.processEvents()

    def load(self, radius):
        import pyvista as pv
        source = (f'inspector\n1 1 -1 -1 -2\n2 1 -1 -3 -2\n3 1 -1 -1\n\n'
                  f'1 so {radius}\n2 px 0\n3 so .5\n\nm1 1001 1')
        self.w._requested_source = source
        self.w.editor.setPlainText(source)
        # An open facet for cell 1 and no mesh for cell 2; neither can
        # supply a meaningful mesh volume. Use the ordinary scene installer.
        self.w.loaded(dict(model=Model(source), bounds=[-.1,.1]*3,
                           meshes={1: pv.Plane(i_resolution=1,j_resolution=1).triangulate()},
                           done={1,2}, truncated={1}, logs=[]))
        self.w.dirty = False

    def select(self, cid):
        self.w.table.setCurrentItem(self.w.cell_items[cid])

    def test_finished_callback_runs_on_gui_and_ignores_display_cuts(self):
        from PySide6 import QtCore
        self.load(1)
        self.assertIsNone(self.w._volume_job)
        threads = []
        update = self.w.update_info
        def observed():
            threads.append(QtCore.QThread.currentThread())
            update()
        with patch.object(self.w, 'update_info', observed):
            self.select(1)
            self.wait_until(lambda: self.w._volume_job is None)
            self.assertIn('CSG 曲面积分）：2.094395102 cm³', self.w.cell_info.toPlainText())
            self.assertTrue(threads and all(t is self.app.thread() for t in threads))
            self.w._clip_controls[0][0].setChecked(True)
            self.w.update_info()
            self.assertIn('CSG 曲面积分）：2.094395102 cm³', self.w.cell_info.toPlainText())
            self.select(2)
            self.wait_until(lambda: self.w._volume_job is None)
            self.assertIn('CSG 曲面积分）：0.2617993878 cm³', self.w.cell_info.toPlainText())

    def test_quick_selection_and_replacing_model_while_work_is_running(self):
        from cell_volume import estimate_volume as calculate
        self.load(1)
        started = threading.Event()
        release = threading.Event()
        def held(model, cid, bounds, checkpoint):
            if cid == 1:
                started.set()
                release.wait(5)
            return calculate(model, cid, bounds, checkpoint)
        with patch('cell_volume.estimate_volume', held):
            try:
                self.select(1)
                self.assertTrue(started.wait(5))
                self.select(2)
                release.set()
                self.wait_until(lambda: '0.2617993878 cm³' in self.w.cell_info.toPlainText())
                started.clear()
                release.clear()
                self.select(1)
                self.assertTrue(started.wait(5))
                self.load(2)
                self.select(1)
                release.set()
                self.wait_until(lambda: '16.75516082 cm³' in self.w.cell_info.toPlainText())
                self.assertEqual(self.w.selected(), 1)
            finally:
                release.set()

    def test_close_defers_until_selected_volume_worker_finishes(self):
        self.load(1)
        started = threading.Event()
        release = threading.Event()
        def held(model, cid, bounds, checkpoint):
            started.set()
            release.wait(5)
            checkpoint()
        with patch('cell_volume.estimate_volume', held):
            try:
                self.select(1)
                self.assertTrue(started.wait(5))
                self.assertFalse(self.w.close())
                self.assertTrue(self.w._closing_requested)
            finally:
                release.set()
            self.wait_until(lambda: self.w._volume_job is None and not self.w.isVisible())
            self.assertFalse(self.w._retired_workers)
