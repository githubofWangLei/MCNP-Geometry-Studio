"""Stable CAD camera depth range, two-sided surfaces and readable lighting."""
import itertools
import numpy as np

CAD_BACKGROUND = '#edf1f5'
GUIDE_COLORS = ((.65, .13, .17), (.10, .42, .20), (.13, .32, .64))


def camera_depth_range(bounds,position,direction):
    corners=np.array(list(itertools.product(*[bounds[i:i+2] for i in (0,2,4)])))
    direction=np.asarray(direction,dtype=float)
    direction/=max(np.linalg.norm(direction),1e-15)
    depths=(corners-np.asarray(position))@direction
    span=max(float(np.linalg.norm(np.asarray(bounds)[1::2]-np.asarray(bounds)[::2])),1e-6)
    pad=max(float(np.ptp(depths))*.04,span*.001)
    near=max(span*1e-7,float(depths.min())-pad)
    far=max(near+span*.01,float(depths.max())+pad)
    return near,far


class CadDisplayMixin:
    def __init__(self):
        self._depth_updating=False
        super().__init__()
        self.view.renderer.TwoSidedLightingOn()
        self.view.enable_anti_aliasing('fxaa')
        self._cad_render_observer=self.view.renderer.AddObserver('StartEvent',self.update_camera_depth)

    def update_camera_depth(self,*_):
        if self._depth_updating:return
        bounds=self.guide_geometry_bounds()
        if bounds is None:return
        self._depth_updating=True
        try:
            camera=self.view.camera
            # Parallel projection is independent of camera distance. After a
            # small-cell focus the camera may sit inside the overall assembly.
            # Translate it backwards without changing focal point or scale.
            if camera.GetParallelProjection():
                corners=np.array(list(itertools.product(*[bounds[i:i+2] for i in (0,2,4)])))
                direction=np.asarray(camera.direction)
                depths=(corners-np.asarray(camera.position))@direction
                span=max(float(np.linalg.norm(np.asarray(bounds)[1::2]-np.asarray(bounds)[::2])),1e-6)
                if depths.min()<span*.05:
                    camera.position=np.asarray(camera.position)-direction*(span*.1-float(depths.min()))
            near,far=camera_depth_range(bounds,camera.position,camera.direction)
            if not np.allclose(camera.clipping_range,(near,far),rtol=1e-8,atol=1e-9):
                camera.SetClippingRange(near,far)
        finally:self._depth_updating=False

    def refresh(self,*args,**kwargs):
        super().refresh(*args,**kwargs)
        for actor in getattr(self,'render_actors',[]):
            prop=actor.GetProperty()
            prop.BackfaceCullingOff();prop.FrontfaceCullingOff()
            prop.SetAmbient(.30);prop.SetDiffuse(.70);prop.SetSpecular(.10);prop.SetSpecularPower(24)
            mapper=actor.GetMapper()
            if hasattr(mapper,'SetVBOShiftScaleMethod'):mapper.SetVBOShiftScaleMethod(1)
        self.update_camera_depth()
