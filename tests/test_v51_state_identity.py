from pathlib import Path
import tempfile
import unittest

import numpy as np
import pyvista as pv

from advanced import Model
from state_io import StateWorker


TILTED = """tilted lattice
1 0 -10 fill=1
2 0 -11 12 lat=1 u=1 fill=2
3 1 -1 -13 u=2
4 0 13 u=2
5 0 10

10 rpp -1 1 -1 1 -1 1
11 p 1 1 0 1
12 p 1 1 0 -1
13 so .25

m1 1001 1"""


def snapshot(source, cid):
    return dict(source=source, bounds=[-2, 2]*3, resolution=150, transforms={},
                visible=[str(cid)], camera=[[3, 3, 3], [0, 0, 0], [0, 0, 1]],
                clip_xyz=[[False, 0, False]]*3, assembly_version=28)


class StateIdentityTests(unittest.TestCase):
    def roundtrip(self, state, cid, mesh):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'sample.mgstate'
            StateWorker(path, state, {cid: mesh}).write_state()
            reader = StateWorker(path)
            reader.read_state()
            return reader.result

    def test_legacy_numeric_id_collision_keeps_original_lattice_element_on_resave(self):
        cid = 10
        self.assertEqual(Model(TILTED).scene[cid].path, '1 / 2[-1,0,0] / 3')
        state = snapshot(TILTED, cid)
        mesh = pv.Sphere(radius=.25, center=(1, 1, 0))
        for save in range(2):
            restored = self.roundtrip(state, cid, mesh)
            self.assertEqual(restored['model'].scene[cid].path, '1 / 2[1,0,0] / 3')
            np.testing.assert_array_equal(restored['meshes'][cid].points, mesh.points)
            if save == 0:
                from state_assembly import capture_assembly
                state.update(capture_assembly(restored['model']))

    def test_legacy_arb_preserves_snapshot_and_reports_provenance(self):
        source = ('tetra\n1 1 -1 -1\n\n1 arb 10 10 10 11 10 10 10 11 10 10 10 11 '
                  '0 11r 1230 1240 1340 2340 0 0\n\nm1 1001 1')
        mesh = pv.Cube()
        result = self.roundtrip(snapshot(source, 1), 1, mesh)
        self.assertTrue(any('ARB' in note for note in result['logs']))
        np.testing.assert_array_equal(result['meshes'][1].points, mesh.points)

    def test_assembly_window_is_independent_of_mesh_window_and_identity_checked(self):
        from state_assembly import capture_assembly
        root_lat = 'root\n1 0 -1 lat=1 fill=2\n2 1 -1 -2 u=2\n\n1 rpp -1 1 -1 1 -1 1\n2 so .25\n\nm1 1001 1'
        model = Model(root_lat, view_bounds=[19, 21, -1, 1, -1, 1])
        cid = next(k for k,v in model.scene.items() if '[10,0,0]' in v.path)
        state = snapshot(root_lat, cid)
        mesh = pv.Sphere(center=(20, 0, 0))
        with self.assertRaisesRegex(ValueError, '原始装配范围'):
            self.roundtrip(state, cid, mesh)
        state.update(capture_assembly(model))
        result = self.roundtrip(state, cid, mesh)
        self.assertEqual(result['model'].scene[cid].path, model.scene[cid].path)
        self.assertEqual(result['model'].view_bounds, model.view_bounds)
        state['assembly_view_bounds'] = [-21, -19, -1, 1, -1, 1]
        with self.assertRaisesRegex(ValueError, '装配身份'):
            self.roundtrip(state, cid, mesh)
