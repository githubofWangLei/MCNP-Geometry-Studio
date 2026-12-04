import unittest
from unittest.mock import patch
from advanced import Model
from scene_mesher import SceneMesher
from reconstruction import expensive
from reconstruction_schedule import plan,worker_limit
from v32_fixtures import grid_fixture, repeated_clipped_fixture

class ScheduleTests(unittest.TestCase):
    def test_fixed_worker_start_failure_is_reported(self):
        from concurrent.futures import Future
        from reconstruction import run
        class FailedPool:
            def __init__(self,**kwargs):pass
            def submit(self,fn,batch):
                result=Future();result.set_exception(RuntimeError('simulated worker exit'));return result
            def shutdown(self,**kwargs):pass
        model=Model(grid_fixture(64));model.adaptive_enabled=True;bounds=model.default_bounds()
        with patch('concurrent.futures.ProcessPoolExecutor',FailedPool),patch('reconstruction_schedule.worker_limit',return_value=4),patch('mesh_cache.MeshCache.write'):
            with self.assertRaisesRegex(RuntimeError,'simulated worker exit'):
                run(model,bounds,150,model.source,workers=4,read_cache=False)
    def test_memory_cpu_caps(self):
        with patch('reconstruction_schedule.available_memory',return_value=4*1024**3),patch('os.cpu_count',return_value=32):
            self.assertEqual(worker_limit(0),1);self.assertEqual(worker_limit(8),8)
        with patch('reconstruction_schedule.available_memory',return_value=64*1024**3),patch('os.cpu_count',return_value=8):
            self.assertEqual(worker_limit(0),4);self.assertEqual(worker_limit(1),1)
            self.assertEqual(worker_limit(0,500),1);self.assertEqual(worker_limit(8,500),8)
    def test_nested_reuse_and_clips_are_partitioned_once(self):
        model=Model(repeated_clipped_fixture());mesher=SceneMesher(model,model.default_bounds(),150);ids=list(model.scene)
        with patch('reconstruction_schedule.worker_limit',return_value=4):s=plan(mesher,ids,expensive,4,lambda:None)
        planned=s['serial']+[cid for batch in s['jobs'] for cid in batch]
        self.assertEqual(sorted(planned),sorted(ids));self.assertEqual(len(planned),len(set(planned)))
        clipped=[cid for cid in ids if model.scene[cid].source==901 and mesher.prototype_key(cid) is None]
        self.assertGreater(len(clipped),1)
        remote={cid for batch in s['jobs'] for cid in batch};self.assertTrue(set(clipped)<=remote)
        self.assertGreater(s['prototype_groups'],0)
