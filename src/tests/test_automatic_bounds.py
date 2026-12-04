import unittest
from unittest.mock import patch
import numpy as np
from advanced import Model, necessary_halfspaces
from automatic_bounds import detailed_box
from reconstruction import one
from scene_mesher import SceneMesher


def deck(cells, surfaces, data='mode n'):
    return 'bounds regression\n'+cells+'\n\n'+surfaces+'\n\n'+data+'\n'


def slanted_prism(offset=1000, width=2):
    # Diamond in XY and finite Z, with no axis-aligned X/Y plane.
    return (f'1 p 1 1 0 {offset-width}\n2 p 1 1 0 {offset+width}\n'
            f'3 p 1 -1 0 {offset-width}\n4 p 1 -1 0 {offset+width}\n'
            '5 pz -3\n6 pz 3')


class AutomaticBoundsTests(unittest.TestCase):
    def assert_encloses(self, bounds, points):
        p = np.asarray(points)
        self.assertTrue(np.all(p >= np.array(bounds[::2])-1e-6), (bounds, p.min(0)))
        self.assertTrue(np.all(p <= np.array(bounds[1::2])+1e-6), (bounds, p.max(0)))

    def test_distant_oblique_void_prism_scale_and_translation(self):
        for offset, width in ((1000, 2), (-50000, .02), (100000, 20)):
            m = Model(deck('1 0 1 -2 3 -4 5 -6', slanted_prism(offset, width)))
            m.adaptive_enabled = True
            b = m.default_bounds()
            self.assertEqual(m.auto_bounds_unresolved, [])
            self.assert_encloses(b, [[offset-width, 0, -3], [offset+width, 0, 3], [offset, width, 0]])
            mesh, info = one(SceneMesher(m, b, 150), 1, lambda:None)
            self.assertEqual(info['status'], '')
            self.assertAlmostEqual(mesh.volume/(12*width*width), 1, delta=1e-6)

    def test_finite_neighbor_does_not_hide_remote_complex_cell(self):
        m = Model(deck('1 0 -7\n2 0 1 -2 3 -4 5 -6', slanted_prism()+'\n7 so 1'))
        self.assert_encloses(m.default_bounds(), [[-1, -1, -1], [1002, 0, 3]])
        self.assertEqual(m.auto_bounds_unresolved, [])

    def test_union_and_demorgan_and_cell_complement(self):
        surfaces = slanted_prism()+'\n7 s -2000 0 0 2'
        expressions = ['(1 -2 3 -4 5 -6):(-7)', '#(-1:2:-3:4:-5:6):(-7)']
        for expression in expressions:
            m = Model(deck('1 0 '+expression, surfaces))
            self.assertEqual(m.auto_bounds_unresolved if hasattr(m,'auto_bounds_unresolved') else [], [])
            self.assert_encloses(m.default_bounds(), [[-2002, 0, 0], [1002, 0, 3]])
        m = Model(deck('1 0 #2\n2 0 (-1:2:-3:4:-5:6) u=9 trcl=(0 200 0)', surfaces))
        self.assert_encloses(m.default_bounds(), [[1002, 200, 3], [998, 200, -3]])

    def test_fill_and_cell_transform(self):
        source = deck('1 0 -7 fill=9 (3000 20 0)\n2 5 -7.93 1 -2 3 -4 5 -6 u=9 trcl=(0 10 0)',
                      slanted_prism()+'\n7 rpp 3990 4010 0 60 -10 10')
        m = Model(source)
        self.assert_encloses(m.default_bounds(), [[3998, 30, -3], [4002, 30, 3]])
        self.assertTrue(all(c.material==5 and c.density=='-7.93' for c in m.scene.values()))
        self.assertEqual(m.auto_bounds_unresolved, [])

    def test_nested_constraints_combined_before_axis_projection(self):
        # The parent is infinite along (1,-1,0), child along (1,1,0).
        m = Model(deck('1 0 1 -2 fill=9\n2 0 3 -4 5 -6 u=9', slanted_prism()))
        b = m.default_bounds()
        self.assertEqual(m.auto_bounds_unresolved, [])
        self.assert_encloses(b, [[998, 0, -3], [1002, 0, 3]])
        self.assertLess(b[1]-b[0], 5)

    def test_surface_transform(self):
        surfaces = '\n'.join(line.split(' ',1)[0]+' 1 '+line.split(' ',1)[1] for line in slanted_prism().splitlines())
        m = Model(deck('1 0 1 -2 3 -4 5 -6', surfaces, 'tr1 0 2000 0'))
        self.assert_encloses(m.default_bounds(), [[998, 2000, -3], [1002, 2000, 3]])

    def test_branch_budget_never_drops_remote_union_parts(self):
        surfaces = '\n'.join(f'{i} s {i*1000} 0 0 1' for i in range(1,30))
        m = Model(deck('1 0 ('+':'.join(f'-{i}' for i in range(1,30))+')', surfaces))
        with patch('automatic_bounds.BRANCH_LIMIT', 4):
            low, high = detailed_box(m,1)
        self.assert_encloses([v for pair in zip(low,high) for v in pair], [[999,0,0],[29001,0,0]])

    def test_unbounded_unknown_is_reported_and_partial_position_kept(self):
        m = Model(deck('1 0 -1\n2 0 2', '1 so 1\n2 px 10000'))
        b = m.default_bounds()
        self.assertIn(2,m.auto_bounds_unresolved)
        self.assertTrue(m.auto_bounds_notes)
        self.assertGreater(b[1],10000)

    def test_cone_outer_enclosure_keeps_all_interior_points(self):
        rng = np.random.default_rng(41)
        for kind in ('kx','ky','kz','k/x','k/y','k/z'):
            for sheet in (-1,1):
                values = '1 2 3 .25' if '/' in kind else '3 .25'
                m = Model(deck('1 0 -1', f'1 {kind} {values} {sheet}'))
                surface = m.surfaces[1]
                points = rng.uniform(-10,10,(10000,3))
                points = points[surface.field(points)<0]
                self.assertGreater(len(points),0)
                rows,_ = necessary_halfspaces(surface,-1)
                self.assertEqual(len(rows),5)
                self.assertTrue(np.all(points@np.array(rows)[:,:3].T+np.array(rows)[:,3]<=1e-9))

    def test_cancellation_propagates(self):
        m = Model(deck('1 0 1 -2 3 -4 5 -6', slanted_prism()))
        def stop(): raise InterruptedError('cancelled')
        m._checkpoint = stop
        with self.assertRaises(InterruptedError): m.default_bounds()

    def test_double_sheet_cone_clipped_by_oblique_plane_pair(self):
        m = Model(deck('1 0 -1 2 -3', '1 kz 0 .25\n2 p .1 0 1 -5\n3 p .1 0 1 5'))
        b = m.default_bounds()
        self.assertEqual(m.auto_bounds_unresolved, [])
        self.assert_encloses(b, [[0,0,-5],[0,0,5],[-2,0,4.5]])

    def test_unknown_domain_is_not_reported_as_globally_empty(self):
        # A real infinite cylinder outside the finite preview: never infer global
        # emptiness from failure to see them inside a finite preview window.
        m = Model(deck('1 0 -1', '1 c/x 5 0 1'), prune=False)
        m.auto_bounds_unresolved=[1]
        mesh, info = one(SceneMesher(m,[-2,2]*3,30),1,lambda:None)
        self.assertIsNone(mesh)
        self.assertIn(info['status'],('bounds_unresolved','unresolved_sampling'))

    def test_disjoint_parallel_cylinders_have_no_volume_anywhere(self):
        m=Model(deck('1 0 -1 -2', '1 cx 1\n2 c/x 5 0 1'),prune=False)
        mesh,info=one(SceneMesher(m,[-2,2]*3,30),1,lambda:None)
        self.assertIsNone(mesh)
        self.assertEqual(info['status'],'definition_empty')


if __name__ == '__main__': unittest.main()
