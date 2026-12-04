"""Conservative CSG box bounds, including elliptical tori and nested complements."""
import numpy as np


def square_bounds(lo,hi):
    return np.where((lo<=0)&(hi>=0),0,np.minimum(lo*lo,hi*hi)),np.maximum(lo*lo,hi*hi)


def surface_bounds(surface,center,half):
    if surface.transform is not None:
        m=surface.transform;center=(center-m[:3,3])@m[:3,:3];half=half@np.abs(m[:3,:3])
    kind=surface.kind;v=surface.values;lo=center-half;hi=center+half
    from macrobody import KINDS,facets
    if kind in KINDS or kind=='rpp':
        from advanced import ExtendedSurface
        values=[surface_bounds(ExtendedSurface(k,v),center,half) for k,v in facets(kind,v)]
        return np.maximum.reduce([v[0] for v in values]),np.maximum.reduce([v[1] for v in values])
    if kind in ('px','py','pz'):
        a='xyz'.index(kind[-1]);return lo[:,a]-v[0],hi[:,a]-v[0]
    if kind=='p':
        mid=center@np.array(v[:3])-v[3];radius=half@np.abs(v[:3])
        radius+=32*np.finfo(float).eps*((abs(center)+half)@np.abs(v[:3])+abs(v[3]))
        return mid-radius,mid+radius
    if kind in ('so','s','sx','sy','sz'):
        origin=np.zeros(3)
        if kind=='s':origin=np.array(v[:3])
        elif kind!='so':origin['xyz'.index(kind[-1])]=v[0]
        lower,upper=square_bounds(lo-origin,hi-origin)
        return lower.sum(1)-v[-1]**2,upper.sum(1)-v[-1]**2
    if kind in ('cx','cy','cz','c/x','c/y','c/z'):
        a='xyz'.index(kind[-1]);origin=np.array(v[:2]) if '/' in kind else np.zeros(2)
        lower,upper=square_bounds(np.delete(lo,a,1)-origin,np.delete(hi,a,1)-origin)
        return lower.sum(1)-v[-1]**2,upper.sum(1)-v[-1]**2
    if kind in ('tx','ty','tz'):
        lo=lo-np.array(v[:3]);hi=hi-np.array(v[:3]);a='xyz'.index(kind[-1])
        l,u=square_bounds(np.delete(lo,a,1),np.delete(hi,a,1));rl=np.sqrt(l.sum(1));ru=np.sqrt(u.sum(1))
        al,au=square_bounds(lo[:,a],hi[:,a]);bl,bu=square_bounds(rl-v[3],ru-v[3])
        return al/v[4]**2+bl/v[5]**2-1,au/v[4]**2+bu/v[5]**2-1
    if kind.startswith('k'):
        a='xyz'.index(kind[-1]);origin=np.zeros(3)
        if '/' in kind:origin=np.array(v[:3]);slope=v[3];sheet=v[4] if len(v)>4 else 0
        else:origin[a]=v[0];slope=v[1];sheet=v[2] if len(v)>2 else 0
        lo=lo-origin;hi=hi-origin
        l,u=square_bounds(np.delete(lo,a,1),np.delete(hi,a,1));al,au=square_bounds(lo[:,a],hi[:,a])
        lower=l.sum(1)-slope*au;upper=u.sum(1)-slope*al
        if sheet:
            wrong=(hi[:,a]<0) if sheet>0 else (lo[:,a]>0)
            mixed=(lo[:,a]<=0)&(hi[:,a]>=0)
            largest=np.maximum(np.abs(lower),np.abs(upper))+1
            lower=np.where(wrong,1,np.where(mixed,np.minimum(lower,1),lower));upper=np.where(wrong|mixed,largest,upper)
        return lower,upper
    if kind in ('gq','sq'):
        if kind=='gq':
            a,b,c,d,e,f,g,h,j,k=v;q=np.array([[a,d/2,f/2],[d/2,b,e/2],[f/2,e/2,c]]);linear=np.array([g,h,j]);constant=k
        else:
            q=np.diag(v[:3]);linear=2*np.array(v[3:6]);constant=v[6];center=center-np.array(v[7:10])
        mid=np.einsum('ni,ij,nj->n',center,q,center)+center@linear+constant
        radius=np.sum(np.abs(2*center@q+linear)*half,1)+np.einsum('ni,ij,nj->n',half,np.abs(q),half)
        magnitude=np.abs(center)+half
        radius+=64*np.finfo(float).eps*(np.einsum('ni,ij,nj->n',magnitude,np.abs(q),magnitude)+magnitude@np.abs(linear)+abs(constant))
        return mid-radius,mid+radius
    if kind=='rpp':
        low=np.array(v[::2]);high=np.array(v[1::2])
        return np.maximum(low-hi,lo-high).max(1),np.maximum(low-lo,hi-high).max(1)
    if kind=='rcc':
        axis=np.array(v[3:6],dtype=float);length=np.linalg.norm(axis);axis/=length
        u=np.eye(3)[np.argmin(np.abs(axis))];u-=axis*(u@axis);u/=np.linalg.norm(u)
        basis=np.column_stack([u,np.cross(axis,u),axis]);c=(center-np.array(v[:3]))@basis;h=half@np.abs(basis)
        low=c-h;high=c+h;l,r=square_bounds(low[:,:2],high[:,:2])
        return np.maximum.reduce([np.sqrt(l.sum(1))-v[6],-high[:,2],low[:,2]-length]),np.maximum.reduce([np.sqrt(r.sum(1))-v[6],-low[:,2],high[:,2]-length])
    raise ValueError('No conservative bound for '+kind)


class SceneBounds:
    def __init__(self,model,cid):self.model=model;self.cid=cid;self.origin=np.zeros(3)
    def intervals(self,centers,half):
        result=None
        for source,matrix in reversed(self.model.scene[self.cid].chain):
            center=(centers-matrix[:3,3])@matrix[:3,:3];extent=half@np.abs(matrix[:3,:3]);leaves={};cells={}
            def cell(key,stack=(),c=None,h=None,scope=()):
                c=center if c is None else c;h=extent if h is None else h
                cache_key=(key,scope)
                if key in stack:raise ValueError('CSG complement cycle')
                if cache_key in cells:return cells[cache_key]
                def ev(tree):
                    op=tree[0]
                    if op=='surface':
                        sid=abs(tree[1]);leaf_key=(sid,scope)
                        if leaf_key not in leaves:leaves[leaf_key]=surface_bounds(self.model.surfaces[sid],c,h)
                        lo,hi=leaves[leaf_key];return (lo,hi) if tree[1]>0 else (-hi,-lo)
                    if op in ('not','cellnot'):
                        if op=='cellnot':
                            matrix=self.model.meta[tree[1]]['cellmatrix']
                            lo,hi=cell(tree[1],stack+(key,),(c-matrix[:3,3])@matrix[:3,:3],h@np.abs(matrix[:3,:3]),scope+(tree[1],))
                        else:lo,hi=ev(tree[1])
                        return -hi,-lo
                    a,b=ev(tree[1]),ev(tree[2]);fn=np.minimum if op=='and' else np.maximum
                    return fn(a[0],b[0]),fn(a[1],b[1])
                value=ev(self.model.cells[key].tree);cells[cache_key]=value;return value
            bound=cell(source)
            result=bound if result is None else (np.minimum(result[0],bound[0]),np.minimum(result[1],bound[1]))
            if np.all(result[1]<0):break
        error=(np.abs(result[0])+np.abs(result[1])+1)*1e-11
        return (result[0]-error,result[1]+error),{}
