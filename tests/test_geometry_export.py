import json,tempfile,unittest
from pathlib import Path
import numpy as np
import pyvista as pv
from geometry_export import export_geometry,ExportCancelled

class ExportTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.records=[dict(id=8,material=3,density='-7.93',color='#123456',path='u=52',visible=False,mesh=pv.Cube().triangulate()),
                      dict(id=9,material=0,density=None,color='#e5e7eb',path='u=0',visible=True,mesh=pv.Cube(center=(2,0,0)).triangulate())]
    def tearDown(self):self.temp.cleanup()
    def test_stl_units_and_count(self):
        p=self.root/'two.stl';r=export_geometry(p,'stl',self.records);m=pv.read(p)
        self.assertEqual(m.n_cells,24);self.assertTrue(np.allclose(m.bounds,[-5,25,-5,5,-5,5]));self.assertEqual(p.stat().st_size,84+50*24)
    def test_mcsp_global_indices_colors_and_metadata(self):
        p=self.root/'two.mcsp';export_geometry(p,'mcsp',self.records,'original input')
        d=json.loads(p.read_text(encoding='utf-8'));self.assertEqual(d['format'],'MonteCarloStudio');self.assertEqual(d['version'],2)
        self.assertEqual(d['units'],'mm');self.assertEqual(d['representation'],'cad_surface_preview')
        self.assertEqual(d['solids'][0]['color'],'#123456');self.assertFalse(d['solids'][0]['visible'])
        self.assertGreaterEqual(np.min(d['solids'][1]['surfaceTriangles']),8)
        self.assertEqual(d['audit']['mcnpSource'],'original input');self.assertEqual(d['audit']['cells'][0]['density'],'-7.93')
        self.assertEqual(d['worldBounds'],[-5,-5,-5,25,5,5])
    def test_cancel_during_step_preserves_destination(self):
        p=self.root/'old.step';p.write_bytes(b'old');calls=[0]
        def cancel():calls[0]+=1;return calls[0]>3
        with self.assertRaises(ExportCancelled):export_geometry(p,'step',self.records,cancel=cancel)
        self.assertEqual(p.read_bytes(),b'old');self.assertEqual(list(self.root.iterdir()),[p])
    def test_open_clipped_surface_step(self):
        self.records[0]['mesh']=self.records[0]['mesh'].clip(normal=(1,0,0))
        p=self.root/'open.step';export_geometry(p,'step',self.records[:1]);s=p.read_text()
        self.assertIn('OPEN_SHELL',s);self.assertIn('FACE_SURFACE',s);self.assertIn('END-ISO-10303-21;',s)
    def test_step_degenerate_faces_do_not_abort_geometry(self):
        m=self.records[0]['mesh'];self.records[0]['mesh']=pv.PolyData(m.points,np.r_[m.faces,[3,0,0,1]])
        p=self.root/'degenerate.step';r=export_geometry(p,'step',self.records[:1])
        self.assertEqual(r['degenerate_triangles_ignored'],1);self.assertEqual(r['triangles'],12)
        self.assertIn('CLOSED_SHELL',p.read_text())
    def test_empty_export_does_not_create_file(self):
        p=self.root/'empty.stl'
        with self.assertRaises(ValueError):export_geometry(p,'stl',[])
        self.assertFalse(p.exists())
    def test_disconnected_shells(self):
        self.records[0]['mesh']=self.records[0]['mesh'].merge(self.records[1]['mesh'])
        p=self.root/'parts.step';export_geometry(p,'step',self.records[:1]);s=p.read_text()
        self.assertEqual(s.count('=CLOSED_SHELL'),2)

if __name__=='__main__':unittest.main()
