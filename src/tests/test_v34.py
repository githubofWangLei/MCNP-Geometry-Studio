import unittest,tempfile,json,math
from pathlib import Path
import numpy as np
from advanced import Model
from tests.test_v33 import deck
from analytic_cad import Converter,contains,volume,solids,CadError
from cad_export import verify_shape,export_step
from void_fill import generate
from empty_proof import prove_empty

QUADRIC_CASES = {
    'sphere': 'so 1',
    'ellipsoid': 'gq 1 2 3 0 0 0 0 0 0 -1',
    'cylinder': 'c/z .3 .2 .8',
    'cone': 'kz 0 1',
    'one_sheet': 'gq 1 1 -1 0 0 0 0 0 0 -1',
    'two_sheet': 'gq 1 1 -1 0 0 0 0 0 0 1',
    'negative_one': 'gq -1 -1 1 0 0 0 0 0 0 1',
    'paraboloid': 'gq 1 2 0 0 0 0 0 0 -1 0',
    'saddle': 'gq 1 -2 0 0 0 0 0 0 -1 0',
    'parabolic_cylinder': 'gq 1 0 0 0 0 0 0 0 -1 0',
    'hyperbolic_cylinder': 'gq 1 -1 0 0 0 0 0 0 0 -1',
    'two_hyperbolic_cylinder': 'gq 1 -1 0 0 0 0 0 0 0 1',
    'pair_planes': 'gq 1 0 0 0 0 0 0 0 0 -1',
    'torus': 'tz 0 0 0 1.2 .3 .4',
}


class AnalyticCadTests(unittest.TestCase):
    def check(self,source,expected=None,bounds=None):
        model=Model(source);bounds=bounds or [-3,3]*3;converter=Converter(model,bounds)
        for cid in model.scene:
            shape=converter.convert(cid);report=verify_shape(model,cid,shape,bounds);self.assertEqual(report['mismatches'],0)
            if expected is not None:self.assertAlmostEqual(volume(shape),expected,delta=max(expected*2e-7,1e-8))
        return shape
    def test_sphere(self):self.check(deck('-1','1 so 1'),4*math.pi/3)
    def test_ellipsoid(self):self.check(deck('-1','1 gq 1 2 3 0 0 0 0 0 0 -1'),4*math.pi/(3*math.sqrt(6)))
    def test_capped_elliptic_cylinder(self):self.check(deck('-1','1 rec 0 0 -1 0 0 2 1 0 0 0 .5 0'),math.pi)
    def test_thin_shell_boolean(self):
        self.check(deck('-1 2','1 so 1\n2 so .9999'),4*math.pi/3*(1-.9999**3))
    def test_disconnected_union(self):self.check(deck('(-1:-2)','1 rpp -2 -1 -1 1 -1 1\n2 rpp 1 2 -1 1 -1 1'),8.)
    def test_transformed_clipped_universe(self):
        source='nested\n1 0 -1 fill=7 (1 0 0)\n2 8 -7.93 -2 u=7\n\n1 rpp -1 1 -1 1 -1 1\n2 so 1\n\nm8 26056 1\n'
        self.check(source,2*math.pi/3)
    def test_general_quadrics(self):
        for kind,surface in QUADRIC_CASES.items():
            with self.subTest(kind=kind):self.check(deck('-1','1 '+surface),bounds=[-2,2]*3)
    def test_cone_sheet(self):self.check(deck('-1','1 kz 0 1 1'),math.pi*9,bounds=[-4,4,-4,4,-3,3])
    def test_macro_truncated_cone(self):self.check(deck('-1','1 trc 0 0 0 0 0 2 1 .5'),math.pi*2*(1+.5+.25)/3)
    def test_step_color_density_clipping(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'sphere.step';report=export_step(path,deck('-1','1 so 1'),[-2,2]*3,[dict(id=1,color='#123456')],[(0,0,False)])
            self.assertAlmostEqual(report['readback_volume_mm3'],2000*math.pi/3,places=5)
            text=path.read_text();self.assertIn('M1',text);self.assertIn('rho=-1',text);self.assertIn('material property',text)
            self.assertIn(',-3.)',text)
            self.assertEqual(report['cells'][0]['material'],1);self.assertEqual(report['cells'][0]['color'],'#123456')
    def test_spindle_torus(self):self.check(deck('-1','1 tz 0 0 0 .1 .3 .3'))
    def test_invalid_domain_not_accepted(self):
        with self.assertRaises(CadError):Converter(Model(deck('-1','1 so 1')),[0,0]*3)

class VoidTests(unittest.TestCase):
    def test_nested_void_coverage_and_preservation(self):
        source='test\n1 0 -1 fill=7 (1 0 0)\n2 8 -7.93 -2 u=7 trcl=(.1 0 0)\n3 0 2 -3 u=7\n\n1 rpp -2 2 -2 2 -2 2\n2 so .5\n3 so .7\n\nm8 26056 1\n'
        result=generate(source,[-3,3]*3);self.assertEqual(len(result['generated']),2)
        old=Model(source);new=Model(result['source']);points=np.random.default_rng(21).uniform(-2.99,2.99,(3000,3));counts=np.zeros(len(points),int)
        for cid in new.scene:counts+=new.evaluate(cid,points)
        self.assertTrue(np.all(counts==1));self.assertEqual(new.cells[2].density,'-7.93')
        self.assertEqual(new.cells[2].material,8);self.assertIn('m8 26056 1',result['source'])
        with self.assertRaises(ValueError):generate(result['source'],[-3,3]*3)
    def test_existing_void_and_outside_domain(self):
        source='test\n1 1 -1 -1\n2 0 1 -2\n\n1 so 1\n2 so 2\n\nm1 1001 1\n'
        result=generate(source,[-3,3]*3);model=Model(result['source']);cid=result['generated'][0]['cell']
        self.assertEqual(model.raw_evaluate(cid,np.array([[1.5,0,0],[2.5,0,0],[4,0,0]])).tolist(),[False,True,False])
    def test_invalid_input_not_filled(self):
        with self.assertRaises(ValueError):generate(deck('-999','1 so 1'),[-2,2]*3)
    def test_lattice_footprint_and_void_slots(self):
        for fill in ('-1:1 0:0 0:0 2 2r','-1:1 0:0 0:0 2 0 2','2'):
            source='lattice\n1 0 -1 fill=1\n2 0 -2 u=1 lat=1 fill='+fill+'\n3 4 -1 -3 u=2\n\n1 rpp -4 4 -2 2 -2 2\n2 rpp -1 1 -1 1 -1 1\n3 so .5\n\nm4 1001 1\n'
            result=generate(source,[-5,5]*3);model=Model(result['source']);points=np.random.default_rng(4).uniform(-4.9,4.9,(2000,3));counts=np.zeros(len(points),int)
            for cid in model.scene:counts+=model.evaluate(cid,points)
            self.assertTrue(np.all(counts==1),fill)

class EmptyProofTests(unittest.TestCase):
    def test_curved_disjoint_proof(self):
        model=Model(deck('-1 -2','1 s -1 0 0 .8\n2 s 1 0 0 .8'),prune=False)
        self.assertTrue(prove_empty(model,1,np.array([-2]*3),np.array([2]*3)))
    def test_thin_region_never_excluded(self):
        for width in (1e-2,1e-5,1e-8):
            model=Model(deck('-1 2',f'1 so 1\n2 so {1-width:.12g}'))
            self.assertFalse(prove_empty(model,1,np.array([-2]*3),np.array([2]*3)))

class SchedulingTests(unittest.TestCase):
    def test_boundary_solver_across_short_lived_threads(self):
        from concurrent.futures import ThreadPoolExecutor
        from linear_program import linprog
        def solve(i):
            r=linprog([-1.,-1.,-1.],A_ub=[[1,0,0],[0,1,0],[0,0,1]],b_ub=[1,2,3],bounds=[(0,None)]*3,method='highs')
            self.assertTrue(r.success);np.testing.assert_array_equal(r.x,[1,2,3]);return r.fun
        for batch in range(4):
            with ThreadPoolExecutor(max_workers=4) as pool:self.assertEqual(list(pool.map(solve,range(12))),[-6.]*12)

    def test_worker_crash_retries_all_without_serial_collapse(self):
        from unittest.mock import patch
        from concurrent.futures import Future
        from concurrent.futures.process import BrokenProcessPool
        from reconstruction import run,_process_batch
        pools=[]
        class Pool:
            def __init__(self,**kw):
                self.broken=not pools;pools.append(kw['max_workers']);kw['initializer'](*kw['initargs'])
            def submit(self,fn,ids):
                result=Future()
                if self.broken:result.set_exception(BrokenProcessPool('injected worker failure'))
                else:result.set_result(fn(ids))
                return result
            def shutdown(self,**kw):pass
        source='retry\n'+'\n'.join(f'{i} 1 -1 -{i}' for i in range(1,7))+'\n\n'+'\n'.join(f'{i} s {i*3} 0 0 1' for i in range(1,7))+'\n\nm1 1001 1\n'
        model=Model(source);model.adaptive_enabled=True
        try:
            with patch('concurrent.futures.ProcessPoolExecutor',Pool),patch('reconstruction.expensive',return_value=2),patch('reconstruction_schedule.worker_limit',return_value=2),patch('mesh_cache.MeshCache.write'):
                result=run(model,[0,20,-2,2,-2,2],40,source,read_cache=False,workers=0)
            self.assertEqual(pools,[2,1]);self.assertEqual(set(result['meshes']),set(model.scene));self.assertEqual(result['done'],set(model.scene))
        finally:
            import meshing_runtime
            meshing_runtime._event=None
