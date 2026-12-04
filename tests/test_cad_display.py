import unittest,itertools
import numpy as np
from cad_display import camera_depth_range


class CameraDepthTests(unittest.TestCase):
    def test_rotations_cover_long_offset_model(self):
        bounds=[9000,13000,-50,50,-500,500]
        points=np.array(list(itertools.product(*[bounds[i:i+2] for i in (0,2,4)])))
        center=points.mean(0)
        for angle in np.linspace(0,2*np.pi,40):
            direction=np.array([np.cos(angle),np.sin(angle),.3]);direction/=np.linalg.norm(direction)
            position=center-direction*7000
            near,far=camera_depth_range(bounds,position,direction)
            depths=(points-position)@direction
            self.assertGreater(near,0)
            self.assertLess(near,depths.min())
            self.assertGreater(far,depths.max())
            self.assertLess(far-near,4500)

    def test_camera_inside_remains_valid(self):
        near,far=camera_depth_range([-1,1]*3,[0,0,0],[1,0,0])
        self.assertGreater(near,0);self.assertGreater(far,near)
