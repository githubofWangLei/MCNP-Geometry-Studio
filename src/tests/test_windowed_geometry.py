import unittest
from unittest.mock import patch
import numpy as np
from advanced import ExtendedSurface,Model
from automatic_bounds import detailed_box
from windowed_geometry import quadric_planes,recover,separation_certificate

def deck(cells,surfaces):
    return f'window regression\n{cells}\n\n{surfaces}\n\nmode n\n'


class WindowedTests(unittest.TestCase):
    def test_indefinite_rounded_cylinder_supports_preserve_far_real_points(self):
        surface=ExtendedSurface('gq',[1.,1.,-1e-7,0.,0.,0.,0.,0.,0.,-1.])
        bounds=[-5,5,-5,5,9000,10000]
        rows=np.array(quadric_planes(surface,-1,np.eye(4),bounds))
        rng=np.random.default_rng(443)
        points=rng.uniform(bounds[::2],bounds[1::2],(16000,3))
        inside=points[surface.field(points)<0]
        self.assertGreater(np.max(abs(inside[:,0])),2.)
        self.assertTrue(np.all(inside@rows[:,:3].T+rows[:,3]<=0))

    def test_rotated_translated_quadric_with_positive_sense(self):
        # Negating both the coefficients and the requested sense yields the same inside.
        m=np.eye(4);m[:3,3]=[800.,-60.,30.]
        m[:2,:2]=[[.8,-.6],[.6,.8]]
        surface=ExtendedSurface('gq',[-1.,0.,-1.,0.,0.,0.,0.,0.,0.,1.])
        bounds=[780,820,-100,-20,25,35]
        rows=np.array(quadric_planes(surface,1,m,bounds))
        rng=np.random.default_rng(735);pts=rng.uniform(bounds[::2],bounds[1::2],(20000,3))
        inside=pts[surface.field((pts-m[:3,3])@m[:3,:3])>0]
        self.assertGreater(len(inside),10)
        self.assertTrue(np.all(inside@rows[:,:3].T+rows[:,3]<=0))

    def test_bounded_world_recovery_requires_interior_and_closed_surface(self):
        m=Model(deck('1 4 -1 -1 2 -3','1 gq 1 1 -0.0000001 0 0 0 0 0 0 -1\n2 pz 9999\n3 pz 10000'))
        m.adaptive_enabled=True
        mesh,_,status=recover(m,1,[-1e6,1e6,-1e6,1e6,9900,10100],80,lambda:None)
        self.assertEqual(status,'')
        self.assertTrue(mesh.is_manifold)
        self.assertTrue(m.evaluate(1,np.asarray(mesh.field_data['csg_interior_witness']).reshape(1,3))[0])

    def test_certificate_distinguishes_parent_with_and_without_overlap(self):
        src=deck('1 0 1 -2 fill=3\n2 4 -1 3 -4 u=3',
                 '1 p 1 1 0 10\n2 p 1 1 0 12\n3 p 1 1 0 13\n4 p 1 1 0 15')
        m=Model(src);i=next(iter(m.scene))
        self.assertTrue(separation_certificate(m,i,[-20,20]*3,lambda:None))
        m=Model(src.replace('0 13','0 11'))
        self.assertFalse(separation_certificate(m,next(iter(m.scene)),[-20,20]*3,lambda:None))

    def test_long_union_includes_differently_oriented_remote_bodies(self):
        surfaces=[];terms=[]
        for index in range(12):
            theta=.13*index;c=np.cos(theta);s=np.sin(theta);x=1000.*(index+1)
            ids=[]
            for j,(a,b,delta) in enumerate([(c,s,-2),(c,s,2),(-s,c,-2),(-s,c,2)]):
                k=4*index+j+1;surfaces.append(f'{k} p {a} {b} 0 {a*x+delta}')
                ids.append(str(k if j%2==0 else -k))
            terms.append('('+' '.join(ids)+' 91 -92)')
        surfaces+=['91 pz -1','92 pz 1']
        m=Model(deck('1 0 '+':'.join(terms),'\n'.join(surfaces)))
        with patch('automatic_bounds.BRANCH_LIMIT',4):lo,hi=detailed_box(m,1)
        self.assertTrue(np.isfinite(np.r_[lo,hi]).all())
        self.assertLess(lo[0],1000);self.assertGreater(hi[0],12000)
