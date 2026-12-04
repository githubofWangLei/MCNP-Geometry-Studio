"""Analytic MCNP macrobodies and documented facet order (manual table 5.2)."""
import numpy as np
from geometry import GeometryError
KINDS={'box':(12,),'sph':(4,),'trc':(8,),'rec':(12,),'ell':(7,),'wed':(12,),'rhp':(9,15),'hex':(9,15),'arb':(30,)}

def plane(normal,point):
    normal=np.asarray(normal,float);length=np.linalg.norm(normal)
    if not length:raise GeometryError('宏体包含零长度方向')
    normal/=length;return ('p',[*normal,float(normal@point)])
def quad(q,b,c):return ('gq',[q[0,0],q[1,1],q[2,2],2*q[0,1],2*q[1,2],2*q[0,2],*b,float(c)])

def _arb_geometry(values):
    """Resolve ARB face codes; unreferenced vertex slots are placeholders."""
    vertices = values[:24].reshape(8, 3)
    face_indices = []
    for code in values[24:]:
        if not code:
            continue
        indices = list(dict.fromkeys(int(digit) - 1 for digit in str(int(code)) if digit != '0'))
        if len(indices) < 3 or any(i < 0 or i > 7 for i in indices):
            raise GeometryError('ARB 面顶点编号无效')
        face_indices.append(indices)
    used = sorted({i for face in face_indices for i in face})
    if len(used) < 4:
        raise GeometryError('ARB 至少需要四个已引用顶点')
    return vertices[used], [vertices[indices] for indices in face_indices]

def facets(kind,values):
    v=np.asarray(values,float);origin=v[:3]
    if kind=='rpp':
        return [plane(np.eye(3)[i]*sgn,np.eye(3)[i]*v[2*i+(sgn>0)]) for i in range(3) if v[2*i]!=v[2*i+1] for sgn in [1,-1]]
    if kind=='box':
        vectors=v[3:].reshape(3,3);inverse=np.linalg.inv(vectors.T)
        return [plane(inverse[i]*sgn,origin+(vectors[i] if sgn>0 else 0)) for i in range(3) for sgn in [1,-1]]
    if kind=='sph':return [('s',v.tolist())]
    if kind in ('rcc','rec','trc','hex','rhp'):
        height=v[3:6];length=np.linalg.norm(height)
        if length<=0:raise GeometryError('宏体高度必须大于零')
        axis=height/length;caps=[plane(axis,origin+height),plane(-axis,origin)]
        radial=np.eye(3)-np.outer(axis,axis)
        if kind=='rcc':q=radial;return [quad(q,-2*q@origin,origin@q@origin-v[6]**2)]+caps
        if kind=='rec':
            a,b=v[6:9],v[9:12]
            if min(np.linalg.norm(a),np.linalg.norm(b))<=0 or abs(a@b)>1e-8*np.linalg.norm(a)*np.linalg.norm(b) or abs(a@axis)>1e-8*np.linalg.norm(a) or abs(b@axis)>1e-8*np.linalg.norm(b):raise GeometryError('REC 轴必须非零且互相垂直')
            q=np.outer(a,a)/(a@a)**2+np.outer(b,b)/(b@b)**2
            return [quad(q,-2*q@origin,origin@q@origin-1)]+caps
        if kind=='trc':
            slope=(v[7]-v[6])/length;q=radial-slope*slope*np.outer(axis,axis);linear=-2*v[6]*slope*axis
            return [quad(q,linear-2*q@origin,origin@q@origin-linear@origin-v[6]**2)]+caps
        r=v[6:9]
        if abs(r@axis)>1e-8*np.linalg.norm(r):raise GeometryError('HEX/RHP 侧面方向必须垂直于高度方向')
        directions=v[6:].reshape(3,3) if len(v)==15 else np.array([r,np.cos(np.pi/3)*r+np.sin(np.pi/3)*np.cross(axis,r),-np.cos(np.pi/3)*r+np.sin(np.pi/3)*np.cross(axis,r)])
        return [plane(r*sgn,origin+r*sgn) for r in directions for sgn in [1,-1]]+caps
    if kind=='ell':
        if v[6]==0:raise GeometryError('ELL 长轴参数不能为零')
        if v[6]>0:
            center=(v[:3]+v[3:6])/2;direction=(v[3:6]-v[:3])/2;f=np.linalg.norm(direction);major=v[6]/2
            if major<=f:raise GeometryError('ELL 长轴长度必须大于焦距')
            minor=np.sqrt(major*major-f*f);axis=direction/f if f else np.array([1.,0,0])
        else:
            center=v[:3];direction=v[3:6];major=np.linalg.norm(direction);minor=-v[6];axis=direction/major
        q=np.eye(3)/minor**2+np.outer(axis,axis)*(1/major**2-1/minor**2)
        return [quad(q,-2*q@center,center@q@center-1)]
    if kind=='wed':
        a,b,h=v[3:6],v[6:9],v[9:12];inside=origin+(a+b)/3+h/2
        planes=[]
        for p,x,y in [(origin+a,b-a,h),(origin,b,h),(origin,a,h),(origin+h,a,b),(origin,a,b)]:
            n=np.cross(x,y)
            if n@(inside-p)>0:n=-n
            planes.append(plane(n,p))
        return planes
    if kind=='arb':
        vertices,faces=_arb_geometry(v);center=vertices.mean(0);result=[]
        for face in faces:
            p,a,b=face[:3];n=np.cross(a-p,b-p)
            if n@(center-p)>0:n=-n
            item=plane(n,p)
            if np.max(np.abs((face-p)@np.array(item[1][:3])))>1e-7:raise GeometryError('ARB 面顶点不共面')
            result.append(item)
        return result
    return None

def install_facets(model):
    from advanced import ExtendedSurface
    refs=set()
    def visit(t):
        if not t:return
        if t[0]=='surface':refs.add(abs(t[1]))
        elif t[0] in ('and','or'):visit(t[1]);visit(t[2])
        elif t[0]=='not':visit(t[1])
    for c in model.cells.values():visit(c.tree)
    model.defined_surface_count=getattr(model,'defined_surface_count',len(model.surfaces))
    for ref in refs:
        if isinstance(ref,int):continue
        sid=int(ref);index=int(round((ref-sid)*10));surface=model.surfaces.get(sid)
        if surface is None:continue
        parts=facets(surface.kind,surface.values)
        if not parts or abs(ref-sid-index/10)>1e-7 or not 1<=index<=len(parts):continue
        kind,values=parts[index-1];model.surfaces[ref]=ExtendedSurface(kind,values,surface.transform)

def primitive_box(surface,ref,*,legacy_arb=False):
    """Conservative analytic AABB, before any hierarchy/view-domain clipping."""
    k=surface.kind;v=np.array(surface.values,float);box=None
    if ref>0:
        if k=='gq':v=-v
        else:return None
    if k in ('s','so','sx','sy','sz','sph'):
        c=np.zeros(3)
        if k in ('s','sph'):c=v[:3]
        elif k!='so':c['xyz'.index(k[1])]=v[0]
        box=c-v[-1],c+v[-1]
    elif k=='rpp':
        lo=v[::2].copy();hi=v[1::2].copy();mask=lo==hi;lo[mask]=-np.inf;hi[mask]=np.inf;box=lo,hi
    elif k in ('box','wed'):
        import itertools
        o=v[:3];vectors=v[3:].reshape(3,3)
        coefficients=list(itertools.product([0,1],repeat=3)) if k=='box' else [(a,b,h) for a,b in [(0,0),(1,0),(0,1)] for h in [0,1]]
        points=o+np.array(coefficients)@vectors;box=points.min(0),points.max(0)
    elif k in ('rcc','rec','trc'):
        start=v[:3];height=v[3:6];axis=height/np.linalg.norm(height)
        radius=np.sqrt(v[6:9]**2+v[9:12]**2) if k=='rec' else max(v[6:])*np.sqrt(np.maximum(0,1-axis*axis))
        box=np.minimum(start,start+height)-radius,np.maximum(start,start+height)+radius
    elif k=='arb':
        vertices=v[:24].reshape(8,3) if legacy_arb else _arb_geometry(v)[0]
        box=vertices.min(0),vertices.max(0)
    elif k in ('hex','rhp'):
        from scipy.spatial import HalfspaceIntersection
        hs=np.array([np.r_[values[:3],-values[3]] for _,values in facets(k,v)])
        points=HalfspaceIntersection(hs,v[:3]+v[3:6]/2).intersections;box=points.min(0),points.max(0)
    elif k in ('gq','ell'):
        if k=='ell':_,values=facets(k,v)[0];v=np.array(values)
        a,b,c,d,e,f,g,h,j,last=v;q=np.array([[a,d/2,f/2],[d/2,b,e/2],[f/2,e/2,c]]);linear=np.array([g,h,j])
        eigen=np.linalg.eigvalsh(q)
        if eigen.min()>max(eigen.max(),1e-300)*1e-12:
            inverse=np.linalg.inv(q);center=-.5*inverse@linear;level=-(last+linear@center+center@q@center)
            if level>0:r=np.sqrt(np.maximum(level*np.diag(inverse),0));box=center-r,center+r
    if box is not None and surface.transform is not None:
        from scene_planner import transformed
        box=transformed(box,surface.transform)
    return box
