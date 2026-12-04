"""Ray picking against visible geometry only, independent of composite block IDs."""
import numpy as np
from vtkmodules.vtkCommonCore import reference
from vtkmodules.vtkCommonDataModel import vtkStaticCellLocator


class VisiblePicker:
    def __init__(self):self.locators={}

    def pick(self,renderer,x,y,meshes):
        return self.ray(*self.display_ray(renderer,x,y),meshes)

    @staticmethod
    def display_ray(renderer,x,y):
        endpoints=[]
        for depth in (0.,1.):
            renderer.SetDisplayPoint(float(x),float(y),depth);renderer.DisplayToWorld()
            point=np.array(renderer.GetWorldPoint());endpoints.append(point[:3]/point[3])
        return endpoints

    def ray(self,start,end,meshes):
        start=np.asarray(start);end=np.asarray(end);direction=end-start;candidates=[]
        active=set(meshes)
        self.locators={k:v for k,v in self.locators.items() if k in active and v[0] is meshes[k]}
        for cid,mesh in meshes.items():
            if not mesh.n_cells:continue
            bounds=np.asarray(mesh.bounds).reshape(3,2);low=0.;high=1.
            for axis in range(3):
                if direction[axis]==0:
                    if not bounds[axis,0]<=start[axis]<=bounds[axis,1]:high=-1;break
                else:
                    a,b=(bounds[axis]-start[axis])/direction[axis]
                    low=max(low,min(a,b));high=min(high,max(a,b))
            if low<=high:candidates.append((low,cid,mesh))
        best=1.000001;chosen=None
        for entry,cid,mesh in sorted(candidates,key=lambda value:value[0]):
            if entry>best:break
            old=self.locators.get(cid)
            if old is None or old[1]!=mesh.GetMTime():
                locator=vtkStaticCellLocator();locator.SetDataSet(mesh);locator.BuildLocator()
                self.locators[cid]=(mesh,mesh.GetMTime(),locator)
            else:locator=old[2]
            t=reference(0.);sub=reference(0);cell=reference(0);point=[0.]*3;coords=[0.]*3
            if locator.IntersectWithLine(start,end,1e-8,t,point,coords,sub,cell) and float(t)<best:
                best=float(t);chosen=cid
        return chosen
