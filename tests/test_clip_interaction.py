import os
import threading
import time
import unittest
from unittest.mock import Mock, patch

import numpy as np
import pyvista as pv
from PySide6 import QtCore, QtWidgets

from clip_interaction import ClipController, _cut_batch, instance_mesh


class Viewport(QtCore.QObject):
    def __init__(self):
        super().__init__()
        self.meshes = {1: pv.Cube().triangulate()}
        self.transforms = {}
        self._clip_cache = {}
        self._after_clip = None
        self.planes = ()
        self.status = Mock()
        self.controller = ClipController(self)
        self.refresh()

    def refresh(self):
        self.display, _ = self.controller.scene(list(self.meshes), False, self.planes, False)

    def statusBar(self):
        return self.status

    def busy(self):
        return False


class ClipInteractionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.host = Viewport()
        self.addCleanup(self.host.controller.close)

    def pump(self, ready):
        deadline = time.monotonic() + 8
        while not ready():
            self.app.processEvents()
            time.sleep(.001)
            if time.monotonic() >= deadline:
                self.fail('clip worker timeout')

    def test_in_flight_edit_and_model_replacement_use_only_the_latest_request(self):
        host = self.host
        first_started, release = threading.Event(), threading.Event()
        calls = []

        def gated(cid, source, matrix, planes, cache=None):
            if planes:
                calls.append((source, planes, threading.get_ident()))
                if len(calls) == 1:
                    first_started.set()
                    if not release.wait(5):
                        raise TimeoutError()
            return instance_mesh(cid, source, matrix, planes, cache)

        with patch('clip_interaction.instance_mesh', side_effect=gated):
            host.planes = ((0, 0., False),)
            host.refresh()
            self.assertTrue(first_started.wait(5))
            host.controller.new_model()
            host.meshes = {1: pv.Cube(x_length=4).triangulate()}
            for x in np.linspace(-1, 1, 21):
                host.planes = ((0, x, False),)
                host.refresh()
            self.assertEqual(len(calls), 1)
            self.assertTrue(host.controller.preview)
            self.assertAlmostEqual(host.display[1].volume, 4.)
            release.set()
            self.pump(lambda: not host.controller.preview)
        self.assertEqual(len(calls), 2)
        self.assertIs(calls[-1][0], host.meshes[1])
        self.assertEqual(calls[-1][1], ((0, 1., False),))
        self.assertNotEqual(calls[0][2], threading.get_ident())
        self.assertEqual(host.display[1].n_open_edges, 0)
        self.assertAlmostEqual(host.display[1].volume, 1.)

    def test_equivalent_effective_planes_reuse_cut_and_retained_cells(self):
        host = self.host
        host.meshes[2] = pv.Cube(center=(10, 0, 0)).triangulate()
        host.planes = ((0, -.25, False), (1, 0., False))
        with patch('clip_interaction._cut_batch', wraps=_cut_batch) as batches:
            host.refresh()
            self.pump(lambda: not host.controller.preview)
            unchanged = host.display[2]
            host.planes = ((0, .25, False), (1, 0., False))
            host.refresh()
            self.pump(lambda: not host.controller.preview)
            self.assertIs(host.display[2], unchanged)
            self.assertEqual(list(batches.call_args_list[1].args[0]), [1])
            host.refresh()
            self.assertEqual(batches.call_count, 2)

    def test_failed_batch_can_retry_or_restore_uncut_scene(self):
        host = self.host
        host.planes = ((0, 0., True),)
        host._after_clip = Mock()
        with patch('clip_interaction._cut_batch', side_effect=ValueError('test')), patch('diagnostics.failure'):
            host.refresh()
            self.pump(lambda: bool(host.controller.failure))
            self.assertTrue(host.controller.preview)
            self.assertIsNone(host._after_clip)
            self.assertFalse(host.controller.poll.isActive())
        host.controller.failure = None
        host.refresh()
        self.pump(lambda: not host.controller.preview)
        self.assertAlmostEqual(host.display[1].volume, .5)
        host.planes = ()
        host.refresh()
        self.assertAlmostEqual(host.display[1].volume, 1.)

    def test_closing_discards_in_flight_result_without_touching_window(self):
        host = self.host
        entered, release = threading.Event(), threading.Event()

        def gated(requests, cancelled, surfaces):
            entered.set()
            if not release.wait(5):
                raise TimeoutError()
            return {1: (requests[1][0], requests[1][1])}

        with patch('clip_interaction._cut_batch', side_effect=gated):
            host.planes = ((0, 0., False),)
            host.refresh()
            self.assertTrue(entered.wait(5))
            host.controller.close()
            self.assertFalse(host.controller.poll.isActive())
            release.set()
            self.pump(host.controller.future.done)
        self.assertFalse(host._clip_cache)
