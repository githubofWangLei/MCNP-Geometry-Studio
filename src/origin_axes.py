"""World-origin guides, rendered over geometry using the same world camera."""
import numpy as np
from cad_display import GUIDE_COLORS
from vtkmodules.vtkRenderingAnnotation import vtkAxesActor
from vtkmodules.vtkRenderingCore import vtkActor,vtkPolyDataMapper,vtkBillboardTextActor3D,vtkRenderer
from vtkmodules.vtkFiltersSources import vtkSphereSource

class OriginAxes:
    def __init__(self,view):
        self.view=view;self.length=None;self.bounds=None
        self.axes=vtkAxesActor();self.axes.SetPosition(0,0,0)
        self.axes.SetShaftTypeToCylinder();self.axes.SetCylinderRadius(.015);self.axes.SetConeRadius(.07)
        for axis,color in zip('XYZ',GUIDE_COLORS):
            for part in ('Shaft','Tip'):
                material=getattr(self.axes,'Get'+axis+'Axis'+part+'Property')()
                material.SetColor(*color);material.SetAmbient(.65);material.SetDiffuse(.35)
            caption=getattr(self.axes,'Get'+axis+'AxisCaptionActor2D')()
            prop=caption.GetCaptionTextProperty();prop.SetColor(*color);prop.SetFontSize(14);prop.BoldOn();prop.ShadowOff()
            caption.GetTextActor().SetTextScaleModeToNone()
        self.sphere=vtkSphereSource();self.sphere.SetCenter(0,0,0);self.sphere.SetThetaResolution(16);self.sphere.SetPhiResolution(12)
        mapper=vtkPolyDataMapper();mapper.SetInputConnection(self.sphere.GetOutputPort())
        self.point=vtkActor();self.point.SetMapper(mapper);self.point.GetProperty().SetColor(.15,.21,.27)
        self.point.GetProperty().SetAmbient(1);self.point.GetProperty().SetDiffuse(0)
        self.label=vtkBillboardTextActor3D();self.label.SetInput('(0, 0, 0)');self.label.SetPosition(0,0,0);self.label.SetDisplayOffset(-30,-65)
        prop=self.label.GetTextProperty();prop.SetFontSize(14);prop.SetColor(.95,.97,1);prop.SetBackgroundColor(.08,.12,.18);prop.SetBackgroundOpacity(.75)
        # Keep the origin readable even inside a solid. This is a world-camera
        # overlay, not a viewport corner marker, and cannot intercept cell picking.
        self.renderer=vtkRenderer();window=view.render_window;layer=window.GetNumberOfLayers()
        window.SetNumberOfLayers(layer+1);self.renderer.SetLayer(layer)
        self.renderer.SetPreserveColorBuffer(True);self.renderer.SetPreserveDepthBuffer(False);self.renderer.InteractiveOff()
        self.renderer.SetActiveCamera(view.camera);self.renderer.SetViewport(view.renderer.GetViewport())
        for prop in (self.axes,self.point,self.label):prop.PickableOff();prop.UseBoundsOff();self.renderer.AddViewProp(prop)
        window.AddRenderer(self.renderer);self.update(None,False)

    def update(self,bounds,visible):
        length=1.
        if bounds is not None:
            values=np.asarray(bounds,float).reshape(3,2)
            if np.isfinite(values).all():
                # Include the distance to zero so an off-centre model still has a readable origin.
                extent=np.maximum(values[:,1],0)-np.minimum(values[:,0],0)
                length=max(float(np.max(extent))*.12,1e-6)
        if length!=self.length:
            self.length=length;self.axes.SetTotalLength(length,length,length);self.sphere.SetRadius(length*.025)
            self.bounds=(-.1*length,1.2*length)*3
        self.renderer.SetActiveCamera(self.view.camera);self.renderer.SetViewport(self.view.renderer.GetViewport())
        self.renderer.SetDraw(bool(visible))
        for prop in (self.axes,self.point,self.label):prop.SetVisibility(bool(visible))
