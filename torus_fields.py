"""Analytic torus value, gradient and conservative intervals in world coordinates."""
import numpy as np

class TorusField:
    def __init__(self,kind,values,matrix,origin):
        self.kind=kind;self.values=np.array(values,float);self.matrix=matrix.copy();self.origin=np.array(origin)
        self.axis='xyz'.index(kind[-1]);self.radial=[i for i in range(3) if i!=self.axis]
        self.scale=min(values[4],values[5])/2
    def local(self,points):return (points+self.origin-self.matrix[:3,3])@self.matrix[:3,:3]-self.values[:3]
    def value_gradient(self,points,gradient=False):
        p=self.local(points);a=self.axis;i,j=self.radial;major,axial,radial=self.values[3:]
        rho=np.hypot(p[:,i],p[:,j]);dr=rho-major
        value=((p[:,a]/axial)**2+(dr/radial)**2-1)*self.scale
        if not gradient:return value
        grad=np.zeros_like(p);factor=2*dr/(radial**2*np.maximum(rho,1e-300))*self.scale
        grad[:,i]=factor*p[:,i];grad[:,j]=factor*p[:,j];grad[:,a]=2*p[:,a]/axial**2*self.scale
        return value,grad@self.matrix[:3,:3].T
    def intervals(self,centers,half):
        from advanced import ExtendedSurface
        from csg_intervals import surface_bounds
        low,high=surface_bounds(ExtendedSurface(self.kind,self.values,self.matrix),centers+self.origin,half)
        return low*self.scale,high*self.scale
    def points(self,nu,nv):
        u=np.arange(nu)*2*np.pi/nu;v=np.arange(nv)*2*np.pi/nv
        u,v=np.meshgrid(u,v,indexing='ij');p=np.zeros((nu,nv,3));i,j=self.radial
        rho=self.values[3]+self.values[5]*np.cos(v)
        p[:,:,i]=rho*np.cos(u);p[:,:,j]=rho*np.sin(u);p[:,:,self.axis]=self.values[4]*np.sin(v)
        return (p.reshape(-1,3)+self.values[:3])@self.matrix[:3,:3].T+self.matrix[:3,3]
