import unittest
from unittest.mock import patch
import numpy as np
import pyvista as pv
from advanced import Model,build_mesh,local_domain,necessary_halfspaces,ExtendedSurface


class QualityTests(unittest.TestCase):
    def test_subtractive_complex_region_keeps_outer_union_bound(self):
        holes=':'.join(f'-{i}' for i in range(3,23))
        cards='\n'.join(f'{i} so 0.1' for i in range(3,23))
        model=Model('quality\n1 0 (-1:-2) #('+holes+')\n\n1 so 2\n2 s 5 0 0 2\n'+cards+'\n\nmode n')
        (low,high),_,_=local_domain(model,1,[-100,100,-100,100,-100,100])
        self.assertTrue(np.allclose(low,[-2,-2,-2]))
        self.assertTrue(np.allclose(high,[7,2,2]))
    def test_union_local_bounds(self):
        model=Model('quality\n1 0 (-1 3 -4):(-2 3 -4)\n\n1 so 1\n2 s 5 0 0 1\n3 px -10\n4 px 10\n\nmode n')
        (low,high),_,_=local_domain(model,1,[-100,100,-100,100,-100,100])
        self.assertTrue(np.allclose(low,[-1,-1,-1]))
        self.assertTrue(np.allclose(high,[6,1,1]))

    def test_gq_cylinder_constraints_are_outer_bounds(self):
        surface=ExtendedSurface('gq',[1,1,0,0,0,0,0,0,0,-4])
        planes,_=necessary_halfspaces(surface,-1)
        self.assertGreaterEqual(len(planes),16)
        points=np.array([[2*np.cos(t),2*np.sin(t),z] for t in np.linspace(0,2*np.pi,100) for z in [-1000,1000]])
        self.assertLessEqual(max(np.max(points@p[:3]+p[3]) for p in planes),1e-8)
        reverse=ExtendedSurface('gq',[-v for v in surface.values])
        self.assertEqual(len(necessary_halfspaces(reverse,1)[0]),len(planes))
    def test_oblique_plane_stays_planar_in_curved_boolean_cell(self):
        model=Model('quality\n1 1 -1 -1 2\n\n1 so 1\n2 p 1 0.3 0.2 0\n\nmode n')
        mesh,_=build_mesh(model,1,[-2,2,-2,2,-2,2],150)
        points=mesh.points[np.linalg.norm(mesh.points,axis=1)<.6]
        self.assertGreater(len(points),100)
        deviation=np.max(np.abs(points@np.array([1.,.3,.2])))/np.linalg.norm([1,.3,.2])
        self.assertLess(deviation,2e-6)

    def test_large_assemblies_honor_150(self):
        cells='\n'.join(f'{i} 1 -1 -1' for i in range(1,102))
        model=Model('quality\n'+cells+'\n\n1 so 1\n\nmode n')
        with patch('advanced.continuous_mesh',return_value=(pv.PolyData(),False)) as rebuild:
            build_mesh(model,1,[-2,2,-2,2,-2,2],150)
        self.assertEqual(rebuild.call_args.args[-1],150)
