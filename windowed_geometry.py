"""Conservative supports for the original quadric within a finite preview window."""
import itertools

import numpy as np


def quadric_planes(surface,ref,placement,bounds):
    if surface.kind!='gq':return []
    matrix=placement if surface.transform is None else placement@surface.transform
    corners=np.array(list(itertools.product(*zip(bounds[::2],bounds[1::2]))))
    extent=np.max(np.abs((corners-matrix[:3,3])@matrix[:3,:3]),axis=0)
    a,b,c,d,e,f,g,h,j,k=np.asarray(surface.values)*(-1 if ref>0 else 1)
    q=np.array([[a,d/2,f/2],[d/2,b,e/2],[f/2,e/2,c]])
    linear=np.array([g,h,j])
    eigen,vectors=np.linalg.eigh(q)
    selected=eigen>np.max(np.abs(eigen))*1e-9
    if not np.any(selected):return []
    basis=vectors[:,selected];weights=eigen[selected]
    center=-.5*basis@((basis.T@linear)/weights)
    positive=(basis*weights)@basis.T
    # f(x) <= 0 implies (x-center)' P (x-center) <= level. Bound
    # every omitted quadratic and linear term over all eight window corners.
    # In particular a small negative eigenvalue is never rounded to zero.
    error_q=np.abs(q-positive)+64*np.finfo(float).eps*(np.abs(q)+np.abs(basis)@np.diag(weights)@np.abs(basis.T))
    error_l=np.abs(linear+2*positive@center)+64*np.finfo(float).eps*(np.abs(linear)+2*np.abs(positive)@np.abs(center))
    constant=center@positive@center-k
    level=constant+extent@error_q@extent+error_l@extent+1e-10*(1+abs(k)+np.abs(center)@np.abs(positive)@np.abs(center))
    if not np.isfinite(level) or level<=0:return []
    result=[]
    directions=list(np.eye(len(weights)))
    if len(weights)==2:
        directions=[np.array([np.cos(t),np.sin(t)]) for t in np.arange(8)*np.pi/8]
    for direction in directions:
        local=basis@direction
        width=np.sqrt(level*np.sum(direction**2/weights))
        n=matrix[:3,:3]@local
        mid=local@center+n@matrix[:3,3]
        slack=1e-9*(1+abs(mid)+width)
        result.extend((np.r_[n,-mid-width-slack],np.r_[-n,mid-width-slack]))
    return result


def _window_constraints(model,cid,bounds):
    from advanced import positive_constraints,necessary_halfspaces
    rows=[]
    for source,matrix in model.scene[cid].chain:
        for ref in positive_constraints(model,model.cells[source].tree):
            surface=model.surfaces[abs(ref)]
            primitives=[(surface,ref)]
            if ref<0 and surface.kind in ('rec','trc','ell'):
                from macrobody import facets
                from advanced import ExtendedSurface
                primitives=[(ExtendedSurface(k,v,surface.transform),-1) for k,v in facets(surface.kind,surface.values)]
            for primitive,side in primitives:
                if primitive.kind=='gq':
                    rows.extend(quadric_planes(primitive,side,matrix,bounds))
                else:
                    for row in necessary_halfspaces(primitive,side)[0]:
                        normal=matrix[:3,:3]@row[:3]
                        rows.append(np.r_[normal,row[3]-normal@matrix[:3,3]])
    if not rows:return None
    rows=np.asarray(rows)
    lo=np.array(bounds[::2]);hi=np.array(bounds[1::2]);half=(hi-lo)*.5;center=lo+half
    a=rows[:,:3]*half;d=rows[:,:3]@center+rows[:,3]
    scale=np.maximum(np.sum(abs(a),axis=1),1.)
    a/=scale[:,None];d/=scale
    error=(np.abs(rows[:,:3])@np.abs(center)+np.abs(rows[:,3]))/scale
    return a,d,error,center,half


def separation_certificate(model,cid,bounds,checkpoint):
    """Verify a nonnegative combination of necessary inequalities over the window."""
    from linear_program import linprog
    system=_window_constraints(model,cid,bounds)
    if system is None:return False
    a,d,error,_,_=system
    checkpoint()
    lp=linprog([0.,0.,0.,-1.],A_ub=np.column_stack((a,np.ones(len(d)))),b_ub=-d,
               bounds=[(-1,1)]*3+[(None,None)],method='highs')
    if not lp.success or lp.x[3]>=0:return False
    y=np.maximum(0.,-lp.ineqlin.marginals)
    guard=1e-9*(1+y@(np.abs(d)+error+np.abs(a).sum(1)))
    return bool(y@d-np.abs(y@a).sum()>guard)


def verified_empty(model,cid,bounds,checkpoint):
    """Recheck a suspected empty result independently over the initial world window."""
    from csg_intervals import SceneBounds
    from linear_program import linprog
    from empty_proof import prove_empty
    if separation_certificate(model,cid,bounds,checkpoint):return True
    lo=np.array(bounds[::2]);hi=np.array(bounds[1::2])
    system=_window_constraints(model,cid,bounds)
    if system is not None:
        a,d,error,center,half=system
        for axis in range(3):
            for sign in (1,-1):
                checkpoint();objective=sign*np.eye(3)[axis]
                lp=linprog(objective,A_ub=a,b_ub=-d,bounds=[(-1,1)]*3,method='highs')
                if not lp.success:continue
                y=np.maximum(0.,-lp.ineqlin.marginals)
                # A dual lower bound remains conservative even if the solver
                # stopped early: minimize the residual over the unit cube.
                lower=y@d-np.abs(objective+y@a).sum()-1e-9*(1+y@(abs(d)+error+abs(a).sum(1)))
                limit=center[axis]+sign*half[axis]*lower
                if sign>0:lo[axis]=max(lo[axis],np.nextafter(limit,-np.inf))
                else:hi[axis]=min(hi[axis],np.nextafter(limit,np.inf))
    if np.any(lo>=hi):return False
    return prove_empty(model,cid,lo,hi,checkpoint,max_depth=10,max_candidates=2048)


def recover(model,cid,bounds,resolution,checkpoint):
    """Retry in original world axes and a certified local window; keep the full CSG."""
    import copy
    from advanced import build_mesh,local_domain
    from csg_intervals import SceneBounds
    from empty_proof import refine_window
    checkpoint()
    domain,_,_=local_domain(model,cid,bounds,windowed=True)
    if domain is None:
        return None,False,'interval_empty' if verified_empty(model,cid,bounds,checkpoint) else 'unresolved_sampling'
    low=np.maximum(domain[0],bounds[::2]);high=np.minimum(domain[1],bounds[1::2])
    if np.any(low>=high):return None,False,'unresolved_sampling'
    valid,domain=refine_window(SceneBounds(model,cid),low,high,checkpoint)
    if not valid:
        return None,False,'interval_empty' if verified_empty(model,cid,bounds,checkpoint) else 'unresolved_sampling'
    low,high=domain
    pad=np.maximum((high-low)*.025,1e-6)
    lower=np.maximum(low-pad,bounds[::2]);upper=np.minimum(high+pad,bounds[1::2])
    proxy=copy.copy(model);proxy._oriented_sampling=True;proxy._adaptive_strategy={}
    local=[float(x) for pair in zip(lower,upper) for x in pair]
    mesh,_=build_mesh(proxy,cid,local,resolution)
    if not mesh.n_points:
        return None,False,'interval_empty' if verified_empty(model,cid,bounds,checkpoint) else 'unresolved_sampling'
    if not mesh.is_manifold:return None,False,'unresolved_topology'
    if interior_witness(mesh,model,cid,lower,upper):
        actual=np.asarray(mesh.bounds)
        cut=bool(np.any(actual[::2]<=np.array(bounds[::2])) or np.any(actual[1::2]>=np.array(bounds[1::2])))
        return mesh,cut,''
    return None,False,'unresolved_sampling'


def interior_witness(mesh,model,cid,lower,upper):
    from csg_intervals import SceneBounds
    # A contour alone (e.g. a tangency) cannot establish nonzero material.
    faces=mesh.faces.reshape(-1,4)[:,1:]
    sample=mesh.points[faces[np.linspace(0,len(faces)-1,min(len(faces),512),dtype=int)]].astype(float)
    centers=sample.mean(axis=1);normal=np.cross(sample[:,1]-sample[:,0],sample[:,2]-sample[:,0])
    normal/=np.maximum(np.linalg.norm(normal,axis=1)[:,None],1e-300)
    for scale in (1e-7,1e-5,1e-3):
        delta=normal*(scale*np.linalg.norm(upper-lower))
        candidates=np.vstack((centers+delta,centers-delta))
        interior=candidates[model.evaluate(cid,candidates)]
        if len(interior):
            radii=np.maximum(1.,np.abs(interior))*1e-12
            (lower_bound,_),_=SceneBounds(model,cid).intervals(interior,radii)
            interior=interior[lower_bound>0]
        if len(interior):
            mesh.field_data['csg_interior_witness']=interior[:1]
            return True
    return False
