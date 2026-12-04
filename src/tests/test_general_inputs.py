import unittest,numpy as np
from advanced import Model,build_mesh,transform_values
from scene_mesher import SceneMesher
from adaptive_mesh import FieldProgram
from csg_intervals import SceneBounds
from cell_properties import replace_cell_materials

class GeneralInputTests(unittest.TestCase):
    def model(self,cells,surfaces,data='mode n'):
        m=Model('general\n'+cells+'\n\n'+surfaces+'\n\n'+data);self.assertFalse(m.diagnostics,m.diagnostics);return m
    def test_like_but_transformed_and_generated_surface_reference(self):
        m=self.model('1 1 -2 -1\n2 like 1 but mat=3 rho=-7 trcl=(5 0 0)\n3 0 -2001','1 so 1')
        self.assertEqual(len(m.cells),3);self.assertEqual(m.cells[2].material,3)
        points=np.array([[0.,0,0],[5,0,0],[7,0,0]])
        self.assertEqual(m.evaluate(2,points).tolist(),[False,True,False]);self.assertEqual(m.evaluate(3,points).tolist(),[False,True,False])
        self.assertEqual(m.defined_surface_count,1)
    def test_transformed_complement_all_evaluators(self):
        m=self.model('1 0 -1 trcl=(5 0 0)\n2 1 -1 -2 #1','1 so 1\n2 rpp 0 10 -2 2 -2 2')
        points=np.array([[5.,0,0],[2.,0,0]])
        self.assertEqual(m.evaluate(2,points).tolist(),[False,True])
        self.assertEqual((FieldProgram(m,2,np.zeros(3)).values(points)>0).tolist(),[False,True])
        (lo,hi),_=SceneBounds(m,2).intervals(points,np.full((2,3),.01));self.assertLess(hi[0],0);self.assertGreater(lo[1],0)
    def test_cell_order_data_parameters_and_shorthand(self):
        m=self.model('1 0 -1\n2 1 -1 -2\n3 2 -1 -3','1 rpp -5 5 -5 5 -5 5\n2 so 1\n3 s 3 0 0 1','u 0 7 1r\nfill 7 2j\nmode n')
        self.assertEqual(list(m.cells),[1,2,3]);self.assertEqual({c.source for c in m.scene.values()},{2,3})
    def test_optional_equals_and_negative_universe(self):
        m=self.model('1 0 -1 fill 7\n2 1 -1 -2 u -7','1 rpp -2 2 -2 2 -2 2\n2 so 1')
        self.assertEqual(len(m.scene),1)
    def test_no_fill_zero_cycle(self):
        m=self.model('1 1 -1 -1 fill=0','1 so 1');self.assertEqual(len(m.scene),1)
    def test_message_header_and_comment_continuation(self):
        m=Model('message: tasks 4\n\nactual title\n1 0 -1 &\n c ignored\n     -2\n\n1 so 2\n2 px 0\n\nmode n')
        self.assertEqual(m.title,'actual title');self.assertFalse(m.diagnostics);self.assertTrue(m.evaluate(1,np.array([[-1.,0,0]]))[0])
    def test_macrobody_facets_and_positive_outside(self):
        m=self.model('1 1 -1 -1\n2 0 1.1 -2','1 rpp -1 1 -2 2 -3 3\n2 so 5')
        self.assertEqual(m.evaluate(2,np.array([[2.,0,0],[0,0,0]])).tolist(),[True,False])
    def test_rotated_box_and_wedge(self):
        for surface,volume in [('box 0 0 0 1 1 0 -1 1 0 0 0 2',4),('wed 0 0 0 2 0 0 0 3 0 0 0 4',12)]:
            m=self.model('1 1 -1 -1','1 '+surface);mesh,_=build_mesh(m,1,[-5,5,-5,5,-5,5],40);self.assertAlmostEqual(mesh.volume,volume,places=6);self.assertTrue(mesh.is_manifold)
    def test_curved_macrobodies(self):
        shapes=[('sph 0 0 0 2',[1,0,0],[3,0,0]),('rec 0 0 0 0 0 4 2 0 0 0 1 0',[1,0,2],[0,2,2]),('trc 0 0 0 0 0 4 2 1',[1,0,2],[2,0,3]),('ell -1 0 0 1 0 0 4',[0,1,0],[0,3,0])]
        for shape,inside,outside in shapes:
            m=self.model('1 1 -1 -1','1 '+shape);self.assertEqual(m.evaluate(1,np.array([inside,outside],float)).tolist(),[True,False],shape)
            program=FieldProgram(m,1,np.zeros(3));self.assertEqual((program.values(np.array([inside,outside],float))>0).tolist(),[True,False],shape)
    def test_explicit_rectangular_lattice(self):
        m=self.model('1 0 -1 fill=1\n2 0 -2 u=1 lat=1 fill=-1:1 0:0 0:0 2 2r\n3 4 -1 -3 u=2','1 rpp -4 4 -2 2 -2 2\n2 rpp -1 1 -1 1 -1 1\n3 so .5')
        self.assertEqual(len(m.scene),3)
        centers=sorted(round(c.chain[-1][1][0,3],6) for c in m.scene.values());self.assertEqual(centers,[-2,0,2])
        for cid in m.scene:self.assertTrue(m.evaluate(cid,m.scene[cid].chain[-1][1][:3,3][None])[0])
    def test_lattice_parent_clipping_and_infinite_pitch(self):
        m=self.model('1 0 -1 fill=1\n2 0 -2 u=1 lat=1 fill=2\n3 1 -1 -3 u=2','1 rpp 0 5 0 1 0 1\n2 rpp 0 1 0 1 0 1\n3 s .5 .5 .5 .2')
        self.assertEqual(len(m.scene),5)
    def test_hexagonal_lattice(self):
        m=self.model('1 0 -1 fill=1\n2 0 -2 u=1 lat=2 fill=0:1 0:1 0:0 2 3r\n3 1 -1 -3 u=2','1 rpp -10 10 -10 10 -2 2\n2 hex 0 0 -1 0 0 2 1 0 0\n3 so .3')
        self.assertEqual(len(m.scene),4);centers=np.array([c.chain[-1][1][:3,3] for c in m.scene.values()]);self.assertAlmostEqual(np.linalg.norm(centers[1]-centers[0]),2,places=6)
    def test_lattice_filled_with_own_material(self):
        m=self.model('1 3 -1 -1 lat=1 fill=0:1 0:0 0:0 2 2\n2 3 -1 -1 u=2 lat=1 fill=0:0 0:0 0:0 2','1 rpp -1 1 -1 1 -1 1')
        self.assertEqual(len(m.scene),2)
    def test_sparse_and_partial_transforms(self):
        for values in [['1','2','3','9j'],['0','0','0','1','0','0'],['0','0','0','0','1','0','-1','0','0'],['0','0','0','.6','.8','0','-.8','2j','0','2j']]:
            matrix=transform_values(values);self.assertTrue(np.allclose(matrix[:3,:3].T@matrix[:3,:3],np.eye(3),atol=1e-10))
    def test_many_boolean_terms_no_recursion_error(self):
        m=self.model('1 0 '+' '.join(['-1']*2000),'1 so 2');self.assertTrue(m.evaluate(1,np.array([[0.,0,0]]))[0])
    def test_exact_thin_box_without_sampling(self):
        m=self.model('1 1 -1 -1','1 rpp 0 1e-9 0 2 0 3');mesh,_=build_mesh(m,1,[-1,1,-1,4,-1,4],150)
        self.assertEqual(mesh.n_cells,12);self.assertAlmostEqual(mesh.volume,6e-9,places=15)
    def test_like_material_edit_preserves_geometry(self):
        source='title\n1 1 -2 -1\n2 like 1 but trcl=(5 0 0) mat=3 rho=-7 $ note\n\n1 so 1\n\nmode n'
        updated=replace_cell_materials(source,[2],4,'-8');m=Model(updated);self.assertEqual(m.cells[2].material,4);self.assertEqual(m.cells[2].density,'-8');self.assertIn('$ note',updated);self.assertIn('trcl=(5 0 0)',updated)
    def test_undefined_surface_and_like_cycle_are_explicit(self):
        m=Model('t\n1 0 -99\n\n1 so 1\n\nmode n');self.assertIn('99',m.cells[1].error)
        with self.assertRaisesRegex(ValueError,'循环'):Model('t\n1 like 2 but mat=0\n2 like 1 but mat=0\n\n1 so 1\n\nmode n')

    def test_three_point_plane_sense_and_periodic_surface(self):
        m=self.model('1 0 -1 -2','1 p 2 0 0 2 0 1 2 1 0\n2 -3 pz 5\n3 pz -5')
        self.assertEqual(m.evaluate(1,np.array([[1.,0,0],[3,0,0]])).tolist(),[True,False])
        m=self.model('1 0 -1','1 p 0 0 0 0 0 1 0 1 0')
        self.assertEqual(m.evaluate(1,np.array([[-1.,0,0],[1,0,0]])).tolist(),[True,False])
    def test_point_defined_surfaces_and_rec_radius_form(self):
        for surface,points,expected in [('x 2 3',[[1,0,0],[3,0,0]],[True,False]),('z 1 1 2 2',[[3,0,4],[1,0,-2]],[True,False]),('x 7 5 3 2 4 3',[[4,2,0],[4,4,0]],[True,False]),('rec 0 0 0 0 0 4 2 0 0 1',[[1,0,2],[0,2,2]],[True,False])]:
            m=self.model('1 0 -1','1 '+surface);self.assertEqual(m.evaluate(1,np.array(points,float)).tolist(),expected,surface)
    def test_invalid_cards_retained_and_cancel_parse(self):
        m=Model('t\n1 2 0 -1\n2 0 -1\n\n1 so 1\n\nmode n')
        self.assertEqual(len(m.cells),2);self.assertTrue(m.cells[1].error);self.assertEqual(len(m.scene),2)
        def cancel():raise InterruptedError('cancel')
        with self.assertRaises(InterruptedError):Model('t\n1 0 -1\n\n1 so 1\n\nmode n',checkpoint=cancel)
    def test_far_transformed_box_default_bounds(self):
        m=self.model('1 1 -1 -1 trcl=(10000 -20000 30000)','1 box 0 0 0 1 1 0 -1 1 0 0 0 2')
        bounds=m.default_bounds();mesh,_=SceneMesher(m,bounds,150).build(1)
        self.assertTrue(mesh.is_manifold);self.assertAlmostEqual(mesh.volume,4,places=5)
        self.assertTrue(np.allclose(mesh.center,[10000,-19999,30001]))
    def test_memory_cache_preserves_geometry_and_metadata(self):
        import tempfile
        from pathlib import Path
        from mesh_cache import MeshCache
        m=self.model('1 1 -1 -1','1 so 1');m.adaptive_enabled=True;bounds=m.default_bounds();mesh,_=build_mesh(m,1,bounds,50)
        cache=MeshCache('test',bounds,50,True)
        with tempfile.TemporaryDirectory() as folder:
            cache.folder=Path(folder);cache.path=cache.folder/'cache.zip'
            cache.write({1:mesh},{'done':[1]},lambda:None,lambda *a:None)
            loaded,saved=cache.read(m,lambda:None,lambda *a:None)
            self.assertTrue(np.array_equal(loaded[1].points,mesh.points));self.assertTrue(np.array_equal(loaded[1].faces,mesh.faces))
            self.assertEqual(str(loaded[1].field_data['adaptive_stats_json']),str(mesh.field_data['adaptive_stats_json']))
            self.assertEqual(saved,{'done':[1]})

if __name__=='__main__':unittest.main()
