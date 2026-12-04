import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pyvista as pv

from app import BaseWindow
from export_controls import ExportWorker
from viewer_interaction import InteractionMixin


def widget(value):
    return SimpleNamespace(isChecked=lambda: value, value=lambda: value, currentIndex=lambda: value)


def view(mesh, clips, legacy=None, matrix=None):
    old = legacy or (0, 0., False)
    window = SimpleNamespace(transforms={7: np.eye(4) if matrix is None else matrix}, _clip_cache={},
                             clip=widget(legacy is not None), axis=widget(old[0]), position=widget(old[1]),
                             invert=widget(old[2]), clip_state=lambda: clips)
    window.transform_and_clip = lambda cid, src: BaseWindow.transform_and_clip(window, cid, src)
    return InteractionMixin.filtered_mesh(window, 7, mesh)


def cap_area(mesh, axis, value):
    tri = mesh.triangulate()
    triangles = tri.points[tri.regular_faces]
    caps = triangles[np.all(np.isclose(triangles[:, :, axis], value, atol=1.e-8), axis=1)]
    return np.linalg.norm(np.cross(caps[:, 1]-caps[:, 0], caps[:, 2]-caps[:, 0]), axis=1).sum()/2


class SolidSectionTests(unittest.TestCase):
    def test_cube_with_split_vertices_multi_axis_and_legacy_after_world_transform(self):
        source = pv.Cube(clean=False)
        points, faces = source.points.copy(), source.faces.copy()
        source.field_data['material'] = [43]
        matrix = np.eye(4)
        matrix[:3, 3] = [10, 20, 30]
        result = view(source, [(False, 0., False), (True, 20., True), (True, 30., False)],
                      (0, 10., False), matrix)
        self.assertEqual(result.n_open_edges, 0)
        self.assertAlmostEqual(result.volume, .125, places=6)
        for axis, value in enumerate((10, 20, 30)):
            self.assertAlmostEqual(cap_area(result, axis, value), .25, places=6)
        np.testing.assert_array_equal(result.field_data['material'], [43])
        np.testing.assert_array_equal(result.field_data['mcnp_instance_id'], [7])
        np.testing.assert_array_equal(source.points, points)
        np.testing.assert_array_equal(source.faces, faces)
        self.assertNotIn('mcnp_instance_id', source.field_data)

    def test_hollow_shell_closes_only_material_even_when_windings_are_reversed(self):
        outer = pv.Cube(x_length=2, y_length=2, z_length=2).triangulate()
        inner = pv.Cube().triangulate()
        for mesh in (outer + inner.flip_faces(), outer.flip_faces() + inner, outer + inner):
            with self.subTest():
                cut = view(mesh, [(True, 0., False)])
                self.assertEqual(cut.n_open_edges, 0)
                self.assertAlmostEqual(cut.volume, 3.5, places=6)
                self.assertAlmostEqual(cap_area(cut, 0, 0), 3., places=6)
                hits, _ = cut.ray_trace([-.1, 0, 0], [.1, 0, 0])
                self.assertEqual(len(hits), 0)

    def test_open_mesh_has_no_invented_face(self):
        mesh = pv.Plane(i_resolution=2, j_resolution=2).triangulate()
        cut = view(mesh, [(True, .1, False)])
        self.assertGreater(cut.n_open_edges, 0)
        self.assertEqual(cap_area(cut, 0, .1), 0.)

    def test_touching_and_outside_planes_and_unchanged_source(self):
        mesh = pv.Cube().triangulate()
        self.assertEqual(view(mesh, [(True, .5, False)]).n_cells, 0)
        self.assertEqual(view(mesh, [(True, 1., False)]).n_cells, 0)
        self.assertAlmostEqual(view(mesh, [(True, -.5, False)]).volume, 1.)
        self.assertNotIn('mcnp_instance_id', mesh.field_data)

    def test_as_displayed_stl_matches_solid_section(self):
        source = pv.Cube().triangulate()
        record = dict(id=7, sourceCell=4, material=43, density='-1', path='4', color='#556677',
                      visible=True, mesh=source, matrix=np.eye(4))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'cut.stl'
            job = ExportWorker(path, 'stl', [record], '', [(0, 0, False)])
            job.execute()
            restored = pv.read(path)
            self.assertEqual(restored.n_open_edges, 0)
            self.assertAlmostEqual(restored.volume, 500., places=4)  # exported mm³
            self.assertAlmostEqual(cap_area(restored, 0, 0), 100., places=5)

    def test_reconstructed_mcnp_spherical_shell(self):
        from advanced import Model, build_mesh
        model = Model('shell\n1 1 -1 -1 2\n\n1 so 2\n2 so 1\n\nm1 1001 1')
        shell, _ = build_mesh(model, 1, [-2.1, 2.1]*3, 40)
        cut = view(shell, [(True, 0., False)])
        self.assertEqual(cut.n_open_edges, 0)
        self.assertAlmostEqual(cut.volume / shell.volume, .5, places=3)
        self.assertAlmostEqual(cap_area(cut, 0, 0), 3*np.pi, delta=.08)

    def test_reuses_prepared_surface_and_preserves_integer_source_during_a_transform(self):
        from solid_section import SectionCache, _prepare, clip_solid
        mesh = pv.Cube().triangulate()
        mesh.points = np.rint(mesh.points*2).astype(np.int32)
        matrix = np.eye(4)
        matrix[:3, :3] = [[0, -1, 0], [1, 0, 0], [0, 0, 1]]
        matrix[:3, 3] = [12, 20, 0]
        cache = SectionCache()
        with patch('solid_section._prepare', wraps=_prepare) as prepare:
            a = clip_solid(mesh, matrix, [(0, 12., False)], cache)
            b = clip_solid(mesh, matrix, [(0, 12.5, False)], cache)
            c = clip_solid(mesh, matrix, [(0, 3., False)], cache)
            self.assertEqual(prepare.call_count, 1)
        for cut, volume in ((a, 4.), (b, 2.), (c, 8.)):
            self.assertAlmostEqual(cut.volume, volume, places=5)
            self.assertEqual(cut.n_open_edges, 0)
        self.assertEqual(mesh.points.dtype, np.int32)
