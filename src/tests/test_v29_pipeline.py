import json,tempfile,unittest
from pathlib import Path
import numpy as np
import pyvista as pv
from advanced import Model,build_mesh
from adaptive_mesh import FieldProgram
from mesh_cache import MeshCache
from topology_repair import split_touching_sheets
from visible_picker import VisiblePicker
from reconstruction import is_exterior

class PipelineTests(unittest.TestCase):
    def test_hidden_outer_does_not_intercept_ray(self):
        picker=VisiblePicker();outer=pv.Sphere(radius=3);inner=pv.Cube().triangulate()
        self.assertEqual(picker.ray([0,0,5],[0,0,-5],{1:outer,2:inner}),1)
        self.assertEqual(picker.ray([0,0,5],[0,0,-5],{2:inner}),2)
        self.assertIsNone(picker.ray([0,0,5],[0,0,-5],{2:inner.translate([4,0,0],inplace=False)}))
        clipped=inner.clip(normal=(1,0,0),origin=(.2,0,0),invert=False)
        self.assertIsNone(picker.ray([0,0,5],[0,0,-5],{2:clipped}))
    def test_torus_compiled_predicate_intervals_and_gradient(self):
        rng=np.random.default_rng(29)
        for kind in ('tx','ty','tz'):
            text=f't\n1 1 -1 -1 trcl=(4 -3 2 0 1 0 -1 0 0 0 0 1)\n\n1 {kind} 0 0 0 3 1 .6\n\nmode n'
            m=Model(text);p=FieldProgram(m,1,[1,2,3]);points=rng.uniform(-5,5,(1000,3))
            values,ids=p.values(points,True);self.assertTrue(np.array_equal(values>0,m.evaluate(1,points+p.origin)))
            centers=rng.uniform(-4,4,(20,3));half=np.full_like(centers,.2);(lo,hi),_=p.intervals(centers,half)
            for i,center in enumerate(centers):
                actual=p.values(center+rng.uniform(-.2,.2,(100,3)));self.assertGreaterEqual(actual.min(),lo[i]-1e-9);self.assertLessEqual(actual.max(),hi[i]+1e-9)
            gradient=p.gradient(points[:20],ids[:20]);eps=1e-5
            finite=np.column_stack([(p.values(points[:20]+np.eye(3)[a]*eps)-p.values(points[:20]-np.eye(3)[a]*eps))/(2*eps) for a in range(3)])
            self.assertTrue(np.allclose(gradient,finite,atol=1e-6))
    def test_direct_torus_and_thin_torus_shell(self):
        for kind in ('tx','ty','tz'):
            for shell in (False,True):
                expr='-1 2' if shell else '-1';surfaces=f'1 {kind} 0 0 0 3 1 .6\n2 {kind} 0 0 0 3 .999 .599'
                m=Model('t\n1 1 -1 '+expr+'\n\n'+surfaces+'\n\nmode n');m.adaptive_enabled=True
                mesh,_=build_mesh(m,1,[-5,5]*3,150);self.assertTrue(mesh.is_manifold)
                expected=2*np.pi**2*3*(.6-.999*.599 if shell else .6)
                self.assertLess(abs(mesh.volume/expected-1),.0002)
                self.assertIn('analytic_curvature_torus',str(mesh.field_data['adaptive_stats_json']))
    def test_analytic_surface_plane_intersection(self):
        for surfaces,expr,expected in [('1 so 1\n2 p 1 .3 .2 0','-1 2',2*np.pi/3),('1 cz 2\n2 pz -2\n3 pz 2\n4 px 0','-1 2 -3 4',8*np.pi)]:
            m=Model('t\n1 1 -1 '+expr+'\n\n'+surfaces+'\n\nmode n');m.adaptive_enabled=True
            mesh,_=build_mesh(m,1,[-5,5]*3,150);self.assertTrue(mesh.is_manifold)
            self.assertLess(abs(mesh.volume/expected-1),.003);self.assertIn('analytic_surface_plane_clip',str(mesh.field_data['adaptive_stats_json']))
    def test_touching_sheets_repair_preserves_every_triangle(self):
        a=pv.Cube(bounds=(0,1,0,1,0,1)).triangulate();b=pv.Cube(bounds=(1,2,1,2,0,1)).triangulate()
        bad=a.merge(b,merge_points=True);self.assertFalse(bad.is_manifold);fixed=split_touching_sheets(bad)
        self.assertIsNotNone(fixed);self.assertTrue(fixed.is_manifold)
        self.assertEqual(fixed.n_cells,bad.n_cells);self.assertAlmostEqual(fixed.area,bad.area,places=10)
        self.assertTrue(np.array_equal(fixed.points[fixed.faces.reshape(-1,4)[:,1:]],bad.points[bad.faces.reshape(-1,4)[:,1:]]))
        self.assertIsNone(split_touching_sheets(a.clip()))
    def test_importance_zero_is_not_a_bounded_geometry_filter(self):
        m=Model('t\n1 0 -1 imp:n=0\n2 0 1 imp:n=0\n\n1 so 1\n\nmode n')
        self.assertFalse(is_exterior(m.scene[1],m));self.assertTrue(is_exterior(m.scene[2],m))
        far=Model('t\n1 0 -1 imp:n=0\n\n1 rpp 1000 1001 0 1 0 1\n\nmode n')
        self.assertGreater(far.default_bounds()[0],900)
    def test_native_evaluator_matches_numpy(self):
        m=Model('t\n1 1 -1 (-1:-2) -3 #(-4)\n\n1 tz 0 0 0 3 1 .6\n2 so 2\n3 rpp -5 5 -5 5 -5 5\n4 s 1 0 0 .3\n\nmode n')
        p=FieldProgram(m,1,[1,-2,3]);points=np.random.default_rng(29).normal(size=(12345,3))*4
        self.assertIsNotNone(p._native_plan);native,ids=p.values(points,True);p._native_plan=None;reference,ref_ids=p.values(points,True)
        self.assertTrue(np.allclose(native,reference,rtol=1e-12,atol=1e-12));self.assertTrue(np.array_equal(ids,ref_ids))
    def test_partial_cache_merge_preserves_other_cells(self):
        m=Model('t\n1 0 -1\n2 0 -2\n\n1 so 1\n2 s 4 0 0 1\n\nmode n');cache=MeshCache(m.source,[-5,5]*3,150,True)
        with tempfile.TemporaryDirectory() as folder:
            cache.folder=Path(folder);cache.path=cache.folder/'test.zip';saved=dict(done=[1],truncated=[],cell_status={},logs=[])
            cache.write({1:pv.Sphere()},saved,lambda:None,lambda *a:None)
            cache.write({2:pv.Sphere(center=(4,0,0))},dict(saved,done=[2]),lambda:None,lambda *a:None,merge=True)
            meshes,result=cache.read(m,lambda:None,lambda *a:None)
            self.assertEqual(set(meshes),{1,2});self.assertEqual(set(result['done']),{1,2})
            subset,_=cache.read(m,lambda:None,lambda *a:None,{2});self.assertEqual(set(subset),{2})

if __name__=='__main__':unittest.main()
