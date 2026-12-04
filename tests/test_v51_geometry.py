import unittest

import numpy as np

from advanced import Model
from reconstruction import one
from scene_mesher import SceneMesher


class ArbTests(unittest.TestCase):
    def test_sparse_tetrahedron_is_translation_invariant(self):
        vertices = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]])
        for offset in (0, 10, -20):
            with self.subTest(offset=offset):
                # ARB needs eight vertex slots even for a tetrahedron.
                used = " ".join(map(str, (vertices + offset).flat))
                card = f"1 arb {used} 0 11r 1230 1240 1340 2340 0 0"
                model = Model(f"ARB\n1 1 -1 -1\n2 0 1 imp:n=0\n\n{card}\n\nm1 1001 1")
                self.assertEqual(model.diagnostics, [])
                points = offset + np.array([[.25, .25, .25], [-.25, -.25, -.25]])
                np.testing.assert_array_equal(model.evaluate(1, points), [True, False])
                np.testing.assert_allclose(model.instance_bounds[1], [[offset] * 3, [offset + 1] * 3])
                mesh, report = one(SceneMesher(model, model.default_bounds(), 150), 1, lambda: None)
                self.assertEqual(report['error'], '')
                self.assertTrue(mesh.is_manifold)
                self.assertAlmostEqual(abs(mesh.volume), 1 / 6, places=8)


class LatticeTests(unittest.TestCase):
    def _compare_placements(self, element, faces, parent_center, count, lat=1, sphere='so .25'):
        width = .2
        bounds = ' '.join(f'{x-width:.12g} {x+width:.12g}' for x in parent_center)
        deck = ('tilted lattice\n1 0 -10 fill=1\n'
                f'2 0 {element} lat={lat} u=1 fill={{}}\n3 1 -1 -13 u=2\n\n'
                f'10 rpp {bounds}\n{faces}\n13 {sphere}\n\nm1 1001 1')
        implicit = Model(deck.format('2'))
        explicit = Model(deck.format(f'{count-2}:{count+2} 0:0 0:0 2 4r'))
        probe = np.array([parent_center])
        def matches(model):
            self.assertEqual(model.diagnostics, [])
            return {item.path for key, item in model.scene.items() if model.evaluate(key, probe)[0]}
        expected = {f'1 / 2[{count},0,0] / 3'}
        self.assertEqual(matches(explicit), expected)
        self.assertEqual(matches(implicit), expected)

    def test_tilted_slab_with_offset_definition_and_distant_parent(self):
        self._compare_placements('-11 12', '11 p 1 1 0 11\n12 p 1 1 0 9',
                                 [45, 45, 0], 40, sphere='s 5 5 0 .25')

    def test_finite_tilted_element_with_axis_unbounded_coarse_box(self):
        faces = ('11 p 1 1 0 1\n12 p 1 1 0 -1\n'
                 '21 p 1 -1 0 1\n22 p 1 -1 0 -1\n31 pz 1\n32 pz -1')
        self._compare_placements('-11 12 -21 22 -31 32', faces, [-40, -40, 0], -40)

    def test_uncapped_tilted_hexagonal_lattice(self):
        radial = np.array([1., 1., 0.]) / np.sqrt(2)
        axial = np.array([0., 0., 1.]) * np.sqrt(3) / 2
        faces = []
        for number, normal in zip([21, 23, 25], [radial, radial / 2 + axial, -radial / 2 + axial]):
            direction = ' '.join(str(c) for c in normal)
            faces.extend([f'{number} p {direction} 1', f'{number+1} p {direction} -1'])
        self._compare_placements('-21 22 -23 24 -25 26', '\n'.join(faces), 40 * radial, 20, lat=2)

    def test_finite_axis_aligned_element_keeps_existing_instance_ids(self):
        model = Model('finite\n1 0 -10 fill=1\n2 0 -11 u=1 lat=1 fill=2\n3 1 -1 -13 u=2\n\n'
                      '10 rpp 0 5 0 1 0 1\n11 rpp 0 1 0 1 0 1\n13 s .5 .5 .5 .2\n\nm1 1001 1')
        self.assertEqual({key: item.path for key, item in model.scene.items()},
                         {114+i: f'1 / 2[{i},0,0] / 3' for i in range(5)})
