import unittest,json,tempfile
from pathlib import Path
import numpy as np
from advanced import Model,build_mesh
from material_catalog import plan_import,inventory,insert_material_cards
from material_cards import decode_material_file
from csg_queries import classify,ray_segments,sample_audit

def deck(expr,surfaces):return f'test\n1 1 -1 {expr}\n\n{surfaces}\n\nm1 1001 1\n'

class MaterialImportTests(unittest.TestCase):
    def test_material_only_first_line_and_comments(self):
        source='M7 1001 2 &\n8016 1\nc preserved comment\nMT7 lwtr.20t\nMX7:n 0 0\n'
        result=plan_import(source,{7});self.assertEqual(result[0]['card'],'M1 1001 2 8016 1');self.assertEqual(len(result[0]['related']),2)
    def test_utf16_and_gb18030(self):
        for encoding in ('utf-16','utf-8-sig','gb18030'):
            text='c 材料库\nm1 1001 1\n';self.assertEqual(decode_material_file(text.encode(encoding)),text)
    def test_like_density_and_message(self):
        source='message: outp=abc\n\ntitle\n1 7 -2 -1\n2 like 1 but rho=-3\n\n1 so 5\n\nm7 1001 1\n'
        self.assertEqual({d['raw'] for d in inventory(source)[7]['densities']},{'-2','-3'})
        changed=insert_material_cards(source,['m8 8016 1']);self.assertIn(8,inventory(changed));self.assertTrue(changed.startswith('message:'))
    def test_unrelated_geometry_and_options(self):
        records=plan_import('standalone materials\nm12 1001.80c 1\n     nlib=80c\n\nmt12 lwtr.20t\n',set())
        self.assertIn('nlib=80c',records[0]['card']);self.assertEqual(records[0]['related'],['mt12 lwtr.20t'])
    def test_binary_rejected(self):
        with self.assertRaises(ValueError):decode_material_file(b'PK\x00\x01')

class PlanarTests(unittest.TestCase):
    def check_shape(self,source,volume):
        model=Model(source);model.adaptive_enabled=True;mesh,cut=build_mesh(model,1,[-5,5]*3,150)
        self.assertTrue(mesh.is_manifold);self.assertAlmostEqual(mesh.volume,volume,places=8)
        self.assertEqual(json.loads(mesh.field_data['adaptive_stats_json'][0])['method'],'analytic_planar_arrangement')
        # Compare independent point membership against the resulting closed surface.
        import pyvista as pv
        points=np.random.default_rng(11).uniform(-3,3,(2000,3));actual=pv.PolyData(points).select_enclosed_points(mesh,tolerance=1e-9)['SelectedPoints'].astype(bool)
        np.testing.assert_array_equal(actual,model.evaluate(1,points))
    def test_overlapping_union(self):self.check_shape(deck('(-1:-2)','1 rpp -2 1 -1 1 -1 1\n2 rpp 0 2 -1 1 -1 1'),16.)
    def test_cavity(self):self.check_shape(deck('-1 #(-2)','1 rpp -2 2 -2 2 -2 2\n2 rpp -1 1 -1 1 -1 1'),56.)
    def test_disconnected(self):self.check_shape(deck('(-1:-2)','1 rpp -2 -1 -1 1 -1 1\n2 rpp 1 2 -1 1 -1 1'),8.)
    def test_thin_boolean(self):self.check_shape(deck('-1 (2:3)','1 rpp -2 2 -2 2 -2 2\n2 px 1.999\n3 px 1.9995'),.016)

class QueryTests(unittest.TestCase):
    def test_slice_integer_plane_retains_fractional_coordinates(self):
        from csg_queries import source_slice
        model=Model(deck('-1','1 so 1'));r=source_slice(model,[-2,2]*3,2,0,{1:'#ffffff'},100)
        inside=np.all(r['pixels']==255,axis=2).sum();self.assertLess(abs(inside-np.pi/16*10000),50)
    def test_sphere_ray(self):
        m=Model(deck('-1','1 so 2'));r=ray_segments(m,[-3,0,0],[3,0,0]);self.assertTrue(r['complete']);self.assertEqual([x['instances'] for x in r['segments']],[[],[1],[]]);self.assertAlmostEqual(r['segments'][1]['length_cm'],4)
    def test_thin_shell_ray(self):
        m=Model(deck('-1 2','1 so 2\n2 so 1.999'));r=ray_segments(m,[-3,0,0],[3,0,0]);lengths=[s['length_cm'] for s in r['segments'] if s['instances']]
        np.testing.assert_allclose(lengths,[.001,.001],atol=1e-11)
    def test_torus_ray(self):
        m=Model(deck('-1','1 tz 0 0 0 3 1 1'));r=ray_segments(m,[-5,0,0],[5,0,0]);np.testing.assert_allclose([s['length_cm'] for s in r['segments'] if s['instances']],[2,2],atol=1e-8)
    def test_overlap_and_undefined(self):
        m=Model('overlap\n1 1 -1 -1\n2 2 -2 -2\n\n1 so 2\n2 so 1\n\nm1 1001 1\nm2 8016 1\n');hits,errors=classify(m,[[0,0,0],[1.5,0,0],[3,0,0]])
        self.assertEqual(hits,[[1,2],[1],[]]);self.assertFalse(errors);self.assertGreater(sample_audit(m,[-2,2]*3,100)['overlap_samples'],0)
    def test_transformed_parent_clip(self):
        m=Model('nested\n1 0 -1 fill=7 (10 0 0)\n2 1 -1 -2 u=7\n\n1 rpp 10 11 -2 2 -2 2\n2 so 2\n\nm1 1001 1\n');r=ray_segments(m,[7,0,0],[13,0,0]);np.testing.assert_allclose([s['length_cm'] for s in r['segments'] if s['instances']],[1],atol=1e-10)
    def test_invalid_ray(self):
        with self.assertRaises(ValueError):ray_segments(Model(deck('-1','1 so 2')),[0,0,0],[0,0,0])

class EllipsoidTests(unittest.TestCase):
    def test_quadric_shell(self):
        model=Model(deck('-1 2','1 gq 1 4 9 0 0 0 0 0 0 -36\n2 gq 1 4 9 0 0 0 0 0 0 -35.99'));model.adaptive_enabled=True
        mesh,_=build_mesh(model,1,[-10,10]*3,150);self.assertTrue(mesh.is_manifold)
        expected=4*np.pi/3*36*(1-(35.99/36)**1.5)
        self.assertLess(abs(mesh.volume/expected-1),.002)
        self.assertEqual(json.loads(mesh.field_data['adaptive_stats_json'][0])['method'],'analytic_ellipsoid_shell')

    def test_single_ellipsoid(self):
        model=Model(deck('-1','1 gq 1 4 9 0 0 0 0 0 0 -36'));model.adaptive_enabled=True
        mesh,_=build_mesh(model,1,[-10,10]*3,150);self.assertLess(abs(mesh.volume/(48*np.pi)-1),.002)

class MeshExportTests(unittest.TestCase):
    def test_roundtrip(self):
        import pyvista as pv
        from geometry_export import export_geometry
        record=dict(id=1,sourceCell=7,material=3,color='#123456',mesh=pv.Cube().triangulate())
        with tempfile.TemporaryDirectory() as folder:
            for kind in ('vtp','vtk','ply'):
                path=Path(folder)/('test.'+kind);export_geometry(path,kind,[record]);mesh=pv.read(path)
                np.testing.assert_allclose(mesh.bounds,[-5,5]*3);self.assertEqual(mesh.n_cells,12)
                if kind!='ply':self.assertEqual(set(mesh.cell_data['material']),{3})
                else:np.testing.assert_array_equal(mesh['RGB'][0],[18,52,86])
