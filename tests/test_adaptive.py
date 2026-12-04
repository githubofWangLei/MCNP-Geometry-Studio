import json,unittest
import numpy as np
from advanced import Model,build_mesh
from adaptive_mesh import FieldProgram,adaptive_mesh


class AdaptiveTests(unittest.TestCase):
    def test_thin_spherical_shell(self):
        model=Model('t\n1 1 -1 -1 2\n\n1 so 1\n2 so 0.9999\n\nmode n')
        mesh,_=adaptive_mesh(model,1,[-1.03,1.03]*3,150)
        expected=4*np.pi/3*(1-.9999**3)
        self.assertTrue(mesh.is_manifold);self.assertLess(abs(abs(mesh.volume)/expected-1),.002)
        self.assertEqual(json.loads(mesh.field_data['adaptive_stats_json'][0])['method'],'analytic_curvature_shell')

    def test_thin_cylindrical_wall(self):
        model=Model('t\n1 1 -1 -1 2 -3 4\n\n1 cz 1\n2 cz 0.9999\n3 pz 1\n4 pz -1\n\nmode n')
        mesh,_=adaptive_mesh(model,1,[-1.03,1.03]*3,150)
        expected=2*np.pi*(1-.9999**2)
        self.assertTrue(mesh.is_manifold);self.assertLess(abs(abs(mesh.volume)/expected-1),.002)

    def test_octree_conforming_half_sphere(self):
        model=Model('t\n1 1 -1 -1 2\n\n1 so 1\n2 p 1 0.3 0.2 0\n\nmode n')
        mesh,_=adaptive_mesh(model,1,[-1.03,1.03]*3,100)
        self.assertTrue(mesh.is_manifold);self.assertLess(abs(abs(mesh.volume)/(2*np.pi/3)-1),.015)
        self.assertEqual(json.loads(mesh.field_data['adaptive_stats_json'][0])['method'],'adaptive_octree_tetrahedra')

    def test_conservative_intervals_and_transformed_csg(self):
        model=Model('t\n1 0 -1 fill=7 (10 0 0)\n2 1 -1 -2 u=7\n\n1 rpp 9 11 -1 1 -1 1\n2 so 5\n\nmode n')
        cid=next(iter(model.scene));program=FieldProgram(model,cid,[10,0,0])
        points=np.random.default_rng(4).uniform(-2,2,(1000,3))
        self.assertTrue(np.array_equal(program.values(points)>=0,model.evaluate(cid,points+program.origin)))
        center=np.array([[0.,0.,0.]]);half=np.array([[2.,2.,2.]])
        (low,high),_=program.intervals(center,half);values=program.values(points)
        self.assertLessEqual(low[0],values.min());self.assertGreaterEqual(high[0],values.max())

    def test_directional_mesh_keeps_input_transforms(self):
        model=Model('t\n1 1 -1 -1 2\n\n1 so 1\n2 p 1 0.3 0.2 0\n\nmode n');model.adaptive_enabled=True
        original=model.scene[1].chain[0][1].copy();mesh,_=build_mesh(model,1,[-2,2]*3,100)
        self.assertTrue(mesh.n_points>0);self.assertTrue(np.array_equal(model.scene[1].chain[0][1],original))
