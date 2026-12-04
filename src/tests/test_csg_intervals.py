import unittest
import numpy as np
from advanced import ExtendedSurface,Model
from csg_intervals import surface_bounds,SceneBounds


class IntervalTests(unittest.TestCase):
    def test_surface_bounds_include_actual_values(self):
        rng=np.random.default_rng(12)
        cases=[('p',[1,2,3,4]),('s',[1,2,3,2]),('c/y',[1,2,1]),
            ('tz',[0,0,0,3,1,.6]),('kx',[0,.3,1]),('k/z',[1,2,3,.4,-1]),
            ('gq',[1,-2,3,.1,.2,.3,1,2,3,-4]),('sq',[1,2,3,.1,.2,.3,-4,1,2,3]),
            ('rpp',[-1,1,-2,2,-3,3]),('rcc',[1,2,3,2,3,4,1])]
        for kind,values in cases:
            for transformed in [False,True]:
                m=np.eye(4);angle=.7;m[:3,:3]=[[np.cos(angle),-np.sin(angle),0],[np.sin(angle),np.cos(angle),0],[0,0,1]];m[:3,3]=[1,2,3]
                surface=ExtendedSurface(kind,values,m if transformed else None)
                centers=rng.uniform(-4,4,(30,3));half=rng.uniform(.01,2,(30,3));lo,hi=surface_bounds(surface,centers,half)
                for i in range(len(centers)):
                    points=centers[i]+rng.uniform(-1,1,(200,3))*half[i]
                    actual=surface.field(points)
                    self.assertGreaterEqual(float(actual.min()),lo[i]-1e-8,(kind,transformed))
                    self.assertLessEqual(float(actual.max()),hi[i]+1e-8,(kind,transformed))

    def test_complement_and_fill_sign_bounds(self):
        source='interval\n1 0 -1 fill=10\n2 1 -1 -2 #3 u=10\n3 0 -3 u=10\n\n1 rpp -4 4 -4 4 -4 4\n2 tz 0 0 0 2 1 .5\n3 so 1\n\nmode n'
        model=Model(source);rng=np.random.default_rng(8)
        for cid in model.scene:
            centers=rng.uniform(-4,4,(30,3));half=rng.uniform(.05,.6,(30,3))
            (lo,hi),_=SceneBounds(model,cid).intervals(centers,half)
            for i in range(30):
                inside=model.evaluate(cid,centers[i]+rng.uniform(-1,1,(200,3))*half[i])
                if hi[i]<0:self.assertFalse(inside.any())
                if lo[i]>0:self.assertTrue(inside.all())
