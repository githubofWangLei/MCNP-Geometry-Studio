import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pyvista as pv
from studio_runtime.mesh_io import decode, encode
from studio_runtime.tasks import BackgroundTask


class BlockingTask(BackgroundTask):
    error_message = 'test task failure'

    def __init__(self, outcome='success'):
        super().__init__()
        self.outcome = outcome
        self.started_work = threading.Event()
        self.release = threading.Event()
        self.cleaned = False

    def execute(self):
        self.result = 'partial result'
        self.started_work.set()
        if not self.release.wait(5):
            raise TimeoutError('test release timed out')
        self.checkpoint()
        if self.outcome == 'failure':
            raise ValueError('fixture failure')
        self.result = 'committed result'
        if self.outcome == 'late_cancel':
            self.requestInterruption()

    def cleanup(self):
        self.cleaned = True


class RuntimeTaskTests(unittest.TestCase):
    def run_task(self, outcome='success', cancel=False):
        task = BlockingTask(outcome)
        task.start()
        ready = task.started_work.wait(5)
        if cancel:
            task.requestInterruption()
        task.release.set()
        self.assertTrue(task.wait(6000), 'worker did not stop')
        self.assertTrue(ready)
        self.assertTrue(task.cleaned)
        return task

    def test_success_keeps_committed_result(self):
        task = self.run_task()
        self.assertEqual(task.result, 'committed result')
        self.assertIsNone(task.error)
        self.assertFalse(task.cancelled)

    def test_failure_discards_partial_result_and_logs(self):
        with patch('diagnostics.failure') as logged:
            task = self.run_task('failure')
        self.assertIsNone(task.result)
        self.assertEqual(task.error, 'fixture failure')
        self.assertFalse(task.cancelled)
        logged.assert_called_once_with('test task failure')

    def test_cancel_discards_partial_result_without_failure_log(self):
        with patch('diagnostics.failure') as logged:
            task = self.run_task(cancel=True)
        self.assertTrue(task.cancelled)
        self.assertIsNone(task.result)
        self.assertIsNone(task.error)
        logged.assert_not_called()

    def test_late_cancel_does_not_relabel_committed_output(self):
        task = self.run_task('late_cancel')
        self.assertEqual(task.result, 'committed result')
        self.assertFalse(task.cancelled)


class LosslessMeshIOTests(unittest.TestCase):
    def mesh(self):
        mesh = pv.PolyData(np.array([[1e9, 0, 0], [1e9+.001, 0, 0], [1e9, .002, 0]], dtype=np.float64),
                           faces=[3, 0, 1, 2], lines=[2, 0, 1], verts=[1, 2])
        mesh.point_data['精细数值'] = np.array([1e-13, 2.3456789012345, -1e10], dtype=np.float64)
        mesh.cell_data['material'] = np.arange(mesh.n_cells, dtype=np.int64) + 2**40
        mesh.field_data['notes'] = ['M3 / density -7.93 / source 2001']
        return mesh

    def assert_same(self, before, after):
        for attr in ('points', 'faces', 'lines', 'verts', 'strips'):
            np.testing.assert_array_equal(getattr(before, attr), getattr(after, attr))
        self.assertEqual(before.points.dtype, after.points.dtype)
        for association in ('point_data', 'cell_data', 'field_data'):
            lhs, rhs = getattr(before, association), getattr(after, association)
            self.assertEqual(set(lhs.keys()), set(rhs.keys()))
            for name in lhs:
                np.testing.assert_array_equal(lhs[name], rhs[name])
                self.assertEqual(lhs[name].dtype, rhs[name].dtype)

    def test_worker_bytes_and_state_file_preserve_all_arrays(self):
        mesh = self.mesh()
        self.assert_same(mesh, decode(encode(mesh)))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'中文.vtp'
            encode(mesh, path, compression_level=5)
            self.assert_same(mesh, pv.read(path))
            self.assert_same(mesh, decode(path))

    def test_existing_pyvista_and_appended_vtp_remain_readable(self):
        mesh = self.mesh()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'legacy.vtp'
            mesh.save(path)
            old_bytes = path.read_bytes()
            self.assert_same(mesh, decode(path))
            encode(mesh, path, compression_level=5)
            self.assertEqual(old_bytes, path.read_bytes())
            encode(mesh, path, appended=True)
            self.assert_same(mesh, decode(path))

    def test_empty_or_damaged_payload_rejected(self):
        for data in (b'<not-vtk/>', encode(pv.PolyData())):
            with self.subTest(data=data[:40]):
                with self.assertRaises(ValueError):
                    decode(data)


if __name__ == '__main__':
    unittest.main()
