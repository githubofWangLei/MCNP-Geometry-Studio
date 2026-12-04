"""Enclosures of a placed expression independent of the current display window."""
import numpy as np
from fractions import Fraction
from automatic_bounds import detailed_box
from scene_planner import UNBOUNDED, intersect, transformed


def exact_weights(columns,target):
    k=columns.shape[1]
    if not 1<=k<=len(target):return None
    system=[[Fraction(v) for v in row]+[Fraction(value)] for row,value in zip(columns,target)]
    for j in range(k):
        pivot=next((i for i in range(j,len(system)) if system[i][j]),None)
        if pivot is None:return None
        system[j],system[pivot]=system[pivot],system[j]
        system[j]=[x/system[j][j] for x in system[j]]
        for i in range(len(system)):
            if i!=j:
                scale=system[i][j]
                system[i]=[a-scale*b for a,b in zip(system[i],system[j])]
    weights=[system[i][-1] for i in range(k)]
    if any(w<0 for w in weights) or any(row[-1] for row in system[k:]):return None
    return weights


def incompatible(rows):
    from linear_program import linprog
    equations=np.vstack((rows[:,:3].T,np.ones(len(rows))))
    target=np.array([0.,0.,0.,1.])
    lp=linprog(-rows[:,3],A_eq=equations,b_eq=target,bounds=(0,None),method='highs')
    if not lp.success or lp.fun>=0:return False
    active=lp.x>0
    weights=exact_weights(equations[:,active],target)
    if weights is None:return False
    terms=[w*Fraction(value) for w,value in zip(weights,rows[active,3])]
    return sum(terms)>Fraction(1,10**9)*(1+sum(abs(t) for t in terms))


def dual_bound(rows, axis, sign):
    """Bound an oblique slab intersection without guessing a finite search box."""
    from linear_program import linprog
    objective=np.eye(3)[axis]*sign
    lp=linprog(-objective,A_ub=rows[:,:3],b_ub=-rows[:,3],
               bounds=[(None,None)]*3,method='highs')
    if not lp.success:return None
    active=rows[lp.ineqlin.marginals<0]
    weights=exact_weights(active[:,:3].T,objective)
    if weights is None:return None
    terms=[w*Fraction(-d) for w,d in zip(weights,active[:,3])]
    bound=float(sum(terms))
    return np.nextafter(bound+1e-9*(1+sum(abs(float(t)) for t in terms)),np.inf)


def contract(rows):
    """Propagate necessary halfspaces outward, starting with the whole space."""
    if not rows:
        return UNBOUNDED
    rows = np.asarray(rows, float)
    normals, offsets = rows[:,:3], rows[:,3]
    lo, hi = (part.copy() for part in UNBOUNDED)
    # Each finite step is already an outer bound. Stopping early only loosens it.
    for _ in range(16):
        before = np.r_[lo,hi]
        for axis in range(3):
            n = normals[:,axis]
            residual = offsets.copy()
            magnitude = np.abs(offsets)
            for j in range(3):
                if j == axis:
                    continue
                coefficient = normals[:,j]
                term = np.zeros(len(rows))
                np.multiply(coefficient,np.where(coefficient>0,lo[j],hi[j]),
                            out=term,where=coefficient!=0)
                residual += term
                magnitude += abs(term)
            usable = np.isfinite(residual) & (n!=0)
            # Outward slack accounts for arithmetic and placement roundoff.
            rhs = -residual[usable]+1e-10*(1+magnitude[usable])
            values = rhs/n[usable]
            signs = n[usable]>0
            if np.any(signs):hi[axis]=min(hi[axis],np.nextafter(values[signs].min(),np.inf))
            if np.any(~signs):lo[axis]=max(lo[axis],np.nextafter(values[~signs].max(),-np.inf))
        if np.any(lo>hi):return np.full(3,np.inf),np.full(3,-np.inf)
        if np.array_equal(before,np.r_[lo,hi]):break
    if not np.isfinite(np.r_[lo,hi]).all() and incompatible(rows):
        return np.full(3,np.inf),np.full(3,-np.inf)
    for axis in range(3):
        if not np.isfinite(hi[axis]) and np.any(normals[:,axis]>0):
            upper=dual_bound(rows,axis,1)
            if upper is not None:hi[axis]=upper
        if not np.isfinite(lo[axis]) and np.any(normals[:,axis]<0):
            upper=dual_bound(rows,axis,-1)
            if upper is not None:lo[axis]=-upper
    return lo,hi


def enclosure(model,cid):
    box=UNBOUNDED
    for source,matrix in model.scene[cid].chain:
        local=detailed_box(model,source,global_support=True)
        if np.any(local[0]>local[1]):return local
        low,high=transformed(local,matrix)
        # A rotation/translation can subtract large numbers to obtain a small
        # world coordinate. Use the pre-cancellation magnitudes for padding.
        size=np.maximum(abs(local[0]),abs(local[1]))
        terms=np.zeros((3,3))
        np.multiply(abs(matrix[:3,:3]),size,out=terms,where=matrix[:3,:3]!=0)
        pad=1e-9*(1+abs(matrix[:3,3])+np.sum(np.where(np.isfinite(terms),terms,0.),axis=1))
        box=intersect(box,(low-pad,high+pad))
    return box


def quadric_branches(surface,ref,matrix):
    """Two conservative half-cones enclosing a quadric, including rounded cylinders.

    Complete the square in two transverse coordinates. The remaining coordinate
    is unrestricted, so a small residual quadratic term cannot be discarded.
    """
    from itertools import combinations
    from math import sqrt
    a,b,c,d,e,f,g,h,j,k=(Fraction(float(v))*(1 if ref<0 else -1) for v in surface.values)
    q=((a,d/2,f/2),(d/2,b,e/2),(f/2,e/2,c))
    linear=(g,h,j)
    pairs=[(q[i][i]*q[j][j]-q[i][j]**2,i,j)
           for i,j in combinations(range(3),2) if q[i][i]>0 and q[j][j]>0]
    if not pairs:return [[]]
    det,i,j=max(pairs)
    if det<=0:return [[]]
    t=3-i-j
    inv=((q[j][j]/det,-q[i][j]/det),(-q[i][j]/det,q[i][i]/det))
    cross=(q[i][t],q[j][t]);half=(linear[i]/2,linear[j]/2)
    slope=[-sum(v*w for v,w in zip(row,cross)) for row in inv]
    offset=[-sum(v*w for v,w in zip(row,half)) for row in inv]
    alpha=q[t][t]+sum(v*w for v,w in zip(cross,slope))
    beta=linear[t]+2*sum(v*w for v,w in zip(half,slope))
    gamma=k+sum(v*w for v,w in zip(half,offset))
    # |beta*t| <= |beta|*(t*t/scale + scale)/2 for every real t.
    scale=1+sum(abs(x) for x in offset)+1024
    const=max(-gamma,0)+abs(beta)*scale/2
    quadratic=max(-alpha,0)+abs(beta)/(2*scale)
    transform=matrix if surface.transform is None else matrix@surface.transform
    branches=[]
    for direction in (-1,1):
        rows=[]
        def plane(n,bound):
            world=transform[:3,:3]@n
            shift=world@transform[:3,3]
            rows.append(np.r_[world,-(bound+shift+1e-10*(1+abs(bound)+abs(shift)))])
        plane(-direction*np.eye(3)[t],0.)
        for axis,row in enumerate((i,j)):
            spread=sqrt(float(inv[axis][axis]*quadratic))
            width=sqrt(float(inv[axis][axis]*const))
            for sign in (-1,1):
                n=sign*np.eye(3)[row]
                # Round the longitudinal coefficient toward the outside on
                # this half-line; its magnitude is not bounded a priori.
                coeff=sign*float(slope[axis])+direction*spread
                n[t]=-(coeff+direction*1e-12*(1+abs(coeff)+spread))
                plane(n,sign*float(offset[axis])+width+1e-10*(1+abs(float(offset[axis]))+width))
        branches.append(rows)
    return branches

def proof_status(model,cid,checkpoint):
    """A global claim requires either strict separation or a proof covering all support."""
    from empty_proof import prove_empty
    from windowed_geometry import verified_empty
    lo,hi=enclosure(model,cid)
    empty=np.any(lo>hi)
    if not empty and np.isfinite([lo,hi]).all() and np.all(lo<hi):
        bounds=np.column_stack((lo,hi)).ravel()
        empty=prove_empty(model,cid,lo,hi,checkpoint) or verified_empty(model,cid,bounds,checkpoint)
        if not empty:
            from branch_proof import branches_empty
            empty=branches_empty(model,cid,bounds,checkpoint)
    if empty:
        return 'placement_empty' if len(model.scene[cid].chain)>1 else 'definition_empty'
    return ''
