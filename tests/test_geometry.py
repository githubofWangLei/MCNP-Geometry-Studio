import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import unittest
import numpy as np
from geometry import Model, Expression, Surface, GeometryError, build_mesh


class GeometryTests(unittest.TestCase):
    def model(self,expr='-1',extra='',surface='1 so 2'):
        return Model(f'test\n1 0 {expr}\n{extra}\n\n{surface}\n\nmode n')
    def test_sphere_and_sense(self):
        m=self.model(); self.assertEqual(m.evaluate(1,np.array([[0.,0,0],[3,0,0]])).tolist(),[True,False])
    def test_precedence(self):
        m=self.model('-1 : 2 -3',surface='1 so 2\n2 px 4\n3 px 6')
        self.assertEqual(m.evaluate(1,np.array([[0.,0,0],[3,0,0],[5,0,0],[7,0,0]])).tolist(),[True,False,True,False])
    def test_complements(self):
        m=self.model('#2',extra='2 0 -1')
        self.assertEqual(m.evaluate(1,np.array([[0.,0,0],[3,0,0]])).tolist(),[False,True])
        m=self.model('#(-1)');self.assertEqual(m.evaluate(1,np.array([[0.,0,0],[3,0,0]])).tolist(),[False,True])
    def test_cycles_and_missing(self):
        self.assertIn('循环',self.model('#2',extra='2 0 #1').cells[1].error)
        self.assertIn('缺少',self.model('-9').cells[1].error)
    def test_reject_unsupported(self):
        for param in ['u=1','fill=2','lat=1','trcl=(1 2 3)','*trcl=1']:
            self.assertTrue(self.model('-1 '+param).cells[1].error)
        self.assertTrue(self.model('-1',surface='1 2 so 2').cells[1].error)
    def test_continuation_and_comments(self):
        m=Model('test\nc comment\n1 0 -1 &\n  2 $ inline\n\n\nc hi\n1 so 2\n2 px 0\n\nmode n')
        self.assertFalse(m.cells[1].error)
        self.assertEqual(m.evaluate(1,np.array([[1.,0,0],[-1,0,0]])).tolist(),[True,False])
    def test_rcc(self):
        f=Surface('rcc',[1,2,3,3,0,0,2]).field(np.array([[2.,2,3],[0,2,3],[2,5,3],[5,2,3]]))
        self.assertEqual((f<0).tolist(),[True,False,False,False])
    def test_gq(self):
        f=Surface('gq',[1,1,1,0,0,0,0,0,0,-4]).field(np.array([[0.,0,0],[3,0,0]]))
        self.assertEqual((f<0).tolist(),[True,False])
    def test_bad_expression(self):
        for e in ['-1:', '()', '#-1','(-1','-1 rubbish','0']:
            with self.assertRaises(GeometryError):Expression(e)
    def test_mesh_volume_and_clipping(self):
        mesh,cut=build_mesh(self.model(),1,[-3,3,-3,3,-3,3],64)
        self.assertFalse(cut);self.assertTrue(mesh.is_manifold)
        self.assertLess(abs(mesh.volume-4/3*np.pi*8)/(4/3*np.pi*8),0.04)
        _,cut=build_mesh(self.model(),1,[-1,1,-1,1,-1,1],24);self.assertTrue(cut)
    def test_demo_partition(self):
        m=Model((Path(__file__).resolve().parents[1]/'examples/demo.i').read_text())
        self.assertFalse(m.diagnostics)
        pts=np.random.default_rng(5).uniform(-14,14,(10000,3))
        count=sum(m.evaluate(cid,pts).astype(int) for cid in m.cells)
        self.assertTrue(np.all(count==1))

if __name__=='__main__':unittest.main()
