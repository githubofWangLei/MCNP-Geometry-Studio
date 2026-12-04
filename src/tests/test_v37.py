import unittest,tempfile,tracemalloc
from pathlib import Path
from payload_spool import PayloadSpool
from runtime_health import check_display_budget,memory_snapshot
from crash_monitor import make_crash_report,atomic_json

class RuntimeTests(unittest.TestCase):
    def test_worker_file_is_read_then_reused_in_the_cache_and_cleaned(self):
        import numpy as np,pyvista as pv,sqlite3
        from contextlib import closing
        from mesh_transport import encode,decode
        from mesh_cache import MeshCache
        mesh=pv.Sphere(theta_resolution=90,phi_resolution=80)
        with tempfile.TemporaryDirectory() as folder,PayloadSpool() as spool:
            path=spool.open_worker_directory()/'19.vtp'
            mesh.field_data['mcnp_instance_id']=[19]
            spool[19]=encode(mesh,path);restored=decode(spool.get(19))
            np.testing.assert_array_equal(mesh.points,restored.points)
            np.testing.assert_array_equal(mesh.faces,restored.faces)
            self.assertEqual(int(restored.field_data['mcnp_instance_id'][0]),19)
            self.assertEqual(spool.bytes,path.stat().st_size)
            c=MeshCache('worker-file',[-1,1]*3,150,True)
            c.folder=Path(folder);c.path=c.folder/'sample.sqlite3'
            c.write({19:restored},{'done':[19]},lambda:None,lambda *args:None,serialized=spool)
            with closing(sqlite3.connect(c.path)) as db:
                parts=db.execute('SELECT data FROM parts WHERE cid=19 ORDER BY part')
                self.assertEqual(b''.join(data for data, in parts),path.read_bytes())
        self.assertFalse(path.parent.exists())
    def test_spool_lossless_cleanup(self):
        import pyvista as pv,numpy as np
        from mesh_transport import encode,decode
        mesh=pv.Sphere(theta_resolution=24,phi_resolution=24);mesh.field_data['mcnp_instance_id']=[37]
        xml=encode(mesh)
        with PayloadSpool() as spool:
            spool[37]=xml;p=spool.get(37);self.assertTrue(p.is_file())
            back=decode(p.read_bytes());np.testing.assert_array_equal(back.points,mesh.points);np.testing.assert_array_equal(back.faces,mesh.faces)
            self.assertEqual(back.field_data['mcnp_instance_id'][0],37)
            self.assertEqual(p.read_bytes(),xml.encode() if isinstance(xml,str) else xml)
        self.assertFalse(p.exists())
    def test_spool_exception_cleanup(self):
        with self.assertRaises(RuntimeError):
            with PayloadSpool() as spool:
                spool[1]=b'abc';p=spool.get(1);raise RuntimeError()
        self.assertFalse(p.exists())
    def test_no_temp_cache_fallback(self):
        from unittest.mock import patch
        with patch('payload_spool.tempfile.TemporaryFile',side_effect=OSError('full')):
            with PayloadSpool() as spool:
                spool[1]=b'abc';self.assertIsNone(spool.get(1))
    def test_bounded_payload_memory(self):
        tracemalloc.start()
        with PayloadSpool() as spool:
            for i in range(32):spool[i]=b'x'*(1024*1024)
            _,peak=tracemalloc.get_traced_memory();self.assertLess(peak,8*1024**2);self.assertEqual(spool.bytes,32*1024**2)
        tracemalloc.stop()
    def test_low_commit_guard(self):
        class Mesh:
            n_points=10;n_cells=12
            def GetActualMemorySize(self):return 2
        with self.assertRaises(MemoryError):check_display_budget({1:Mesh()},{'commit_available':1})
        stats,_=check_display_budget({1:Mesh()},{'commit_available':1024**3});self.assertEqual(stats['mesh_bytes'],2048)
    def test_crash_report_contains_last_stage(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);atomic_json(p/'test-phase.json',{'stage':'display_first_render','source_sha256':'abc'})
            (p/'studio-test-1.log').write_text('prior evidence',encoding='utf-8')
            report=make_crash_report(p,'test',0xC0000005,{'peak_working_set':123})
            text=report.read_text(encoding='utf-8');self.assertIn('0xC0000005',text);self.assertIn('display_first_render',text);self.assertIn('prior evidence',text)
    def test_memory_telemetry(self):
        import os
        if os.name=='nt':self.assertGreater(memory_snapshot()['physical_total'],0)
