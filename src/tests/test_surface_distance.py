import unittest
import numpy as np
from advanced import ExtendedSurface
from surface_distance import distance_field


class DistanceFieldTests(unittest.TestCase):
    def test_primitive_signs_preserved(self):
        points=np.random.default_rng(7).uniform(-4,4,(1000,3))
        cases=[('p',[2,3,4,1]),('so',[2]),('s',[1,2,3,2]),('sx',[1,2]),('sz',[1,2]),
            ('c/x',[1,2,2]),('cz',[2]),('tx',[0,0,0,2,1,.5]),('tz',[0,0,0,2,1,.5]),
            ('kx',[0,.3]),('k/z',[1,2,3,.4,1]),('gq',[1,2,3,.1,.2,.3,1,2,3,-4]),
            ('sq',[1,2,3,.1,.2,.3,-4,1,2,3]),('rpp',[-1,1,-2,2,-3,3])]
        for kind,values in cases:
            with self.subTest(kind=kind):
                surface=ExtendedSurface(kind,values)
                field=distance_field(surface,points)
                self.assertTrue(np.all(np.isfinite(field)))
                np.testing.assert_array_equal(field>=0,surface.field(points)>=0)

    def test_plane_scale_invariant(self):
        points=np.random.default_rng(1).normal(size=(100,3))
        np.testing.assert_allclose(distance_field(ExtendedSurface('p',[1,2,3,4]),points),
            distance_field(ExtendedSurface('p',[100,200,300,400]),points))

    def test_transformed_torus(self):
        matrix=np.eye(4);matrix[:3,:3]=[[0,-1,0],[1,0,0],[0,0,1]];matrix[:3,3]=[5,6,7]
        surface=ExtendedSurface('tz',[0,0,0,2,1,.5],matrix)
        points=np.random.default_rng(5).uniform(-10,10,(1000,3))
        np.testing.assert_array_equal(distance_field(surface,points)>=0,surface.field(points)>=0)
