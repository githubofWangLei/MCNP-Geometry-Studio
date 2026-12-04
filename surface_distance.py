"""Length-scaled implicit fields for stable interpolation at CSG intersections."""
import numpy as np


def distance_field(surface,points):
    p=points
    if getattr(surface,'transform',None) is not None:
        matrix=surface.transform;p=(p-matrix[:3,3])@matrix[:3,:3]
    kind=surface.kind;v=surface.values
    if kind in ('px','py','pz'):return p[:,'xyz'.index(kind[1])]-v[0]
    if kind=='p':return (p@np.asarray(v[:3])-v[3])/max(np.linalg.norm(v[:3]),1e-15)
    if kind in ('so','s','sx','sy','sz'):
        center=np.zeros(3)
        if kind=='s':center=np.asarray(v[:3]);radius=v[3]
        elif kind=='so':radius=v[0]
        else:center['xyz'.index(kind[1])]=v[0];radius=v[1]
        return np.linalg.norm(p-center,axis=1)-radius
    if kind in ('cx','cy','cz','c/x','c/y','c/z'):
        axis='xyz'.index(kind[-1]);q=np.delete(p,axis,axis=1)
        if '/' in kind:q=q-np.asarray(v[:2]);radius=v[2]
        else:radius=v[0]
        return np.linalg.norm(q,axis=1)-radius
    if kind in ('tx','ty','tz'):
        q=p-np.asarray(v[:3]);axis='xyz'.index(kind[-1]);ax=q[:,axis]
        rho=np.linalg.norm(np.delete(q,axis,axis=1),axis=1);radial=rho-v[3]
        value=(ax/v[4])**2+(radial/v[5])**2-1
        gradient=2*np.sqrt(ax*ax/v[4]**4+radial*radial/v[5]**4)
        return value/np.maximum(gradient,1/max(v[4],v[5]))
    if kind=='gq':
        a,b,c,d,e,f,g,h,j,k=v
        q=np.array([[a,d/2,f/2],[d/2,b,e/2],[f/2,e/2,c]])
        value=np.einsum('ij,ij->i',p@q,p)+p@np.array([g,h,j])+k
        gradient=np.linalg.norm(2*p@q+np.array([g,h,j]),axis=1)
        return value/np.maximum(gradient,np.maximum(np.sqrt(np.abs(value)*np.linalg.norm(q)),1e-12))
    if kind=='sq':
        a,b,c,d,e,f,g,x,y,z=v;q=p-np.array([x,y,z]);diagonal=np.array([a,b,c]);linear=np.array([d,e,f])
        value=np.sum(q*q*diagonal+2*q*linear,axis=1)+g
        gradient=np.linalg.norm(2*q*diagonal+2*linear,axis=1)
        return value/np.maximum(gradient,np.maximum(np.sqrt(np.abs(value)*np.linalg.norm(diagonal)),1e-12))
    if kind.startswith('k'):
        axis='xyz'.index(kind[-1]);center=np.zeros(3)
        if '/' in kind:center=np.array(v[:3]);slope=v[3];sheet=v[4] if len(v)>4 else 0
        else:center[axis]=v[0];slope=v[1];sheet=v[2] if len(v)>2 else 0
        q=p-center;ax=q[:,axis];rho2=np.sum(np.delete(q,axis,axis=1)**2,axis=1)
        value=(rho2-slope*ax*ax)/np.maximum(2*np.sqrt(rho2+slope*slope*ax*ax),1e-12)
        if sheet:value=np.where(ax*sheet>=0,value,np.abs(value)+np.abs(ax))
        return value
    # Macrobodies already combine their boundary constraints; retain their exact zero set.
    return surface.field(points)
