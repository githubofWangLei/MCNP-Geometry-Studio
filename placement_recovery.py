"""Resolve a union one alternative at a time, preserving its world-space CSG."""
import copy
from dataclasses import replace
import numpy as np


def branch_mesh(model,cid,window,requested,resolution,checkpoint):
    from advanced import ExtendedSurface
    from automatic_bounds import detailed_box
    from csg_intervals import surface_bounds
    from scene_planner import transformed
    from adaptive_mesh import FieldProgram,feature_grid,UnsupportedAdaptive
    from planar_csg import planar_mesh
    from scipy.spatial import QhullError
    chain=model.scene[cid].chain
    if len(chain)<2:return None
    leaf,matrix=chain[-1]
    if model.cells[leaf].tree[0]!='or':return None
    branches=[]
    stack=[model.cells[leaf].tree]
    while stack:
        tree=stack.pop()
        if tree[0]=='or':stack.extend(tree[1:])
        else:branches.append(tree)
        if len(stack)+len(branches)>32:return None
    # Keep a margin around true extreme faces. Only the user window clips geometry.
    pad=np.maximum((window[1::2]-window[::2])*.015,1e-5)
    low=np.maximum(window[::2]-pad,requested[::2])
    high=np.minimum(window[1::2]+pad,requested[1::2])
    proxy=copy.copy(model)
    proxy.cells=dict(model.cells)
    proxy.surfaces={}
    ids={}
    def combine(op,left,right):
        if op=='and':
            if left is False or right is False:return False
            if left is True:return right
            if right is True:return left
        else:
            if left is True or right is True:return True
            if left is False:return right
            if right is False:return left
        if left==right:return left
        return (op,left,right)

    def reduce(tree,frame,limits):
        op=tree[0]
        if op=='surface':
            ref=tree[1];sid=abs(ref);key=(sid,frame.tobytes())
            if key not in ids:
                original=model.surfaces[sid]
                transform=frame if original.transform is None else frame@original.transform
                index=len(ids)+1;ids[key]=index
                proxy.surfaces[index]=ExtendedSurface(original.kind,original.values,transform)
            index=ids[key]
            if limits is not None:
                center,half,memo=limits
                if index not in memo:
                    a,b=surface_bounds(proxy.surfaces[index],center,half)
                    tol=1e-9*(1+abs(a[0])+abs(b[0]))
                    memo[index]=True if a[0]>tol else False if b[0]<-tol else None
                sign=memo[index]
                if sign is not None:return sign==(ref>0)
            return ('surface',index if ref>0 else -index)
        if op in ('not','cellnot'):
            child=reduce(tree[1],frame,limits) if op=='not' else reduce(
                model.cells[tree[1]].tree,frame@model.meta[tree[1]]['cellmatrix'],limits)
            return not child if isinstance(child,bool) else ('not',child)
        left=reduce(tree[1],frame,limits)
        if (op=='and' and left is False) or (op=='or' and left is True):return left
        return combine(op,left,reduce(tree[2],frame,limits))

    alternatives=False
    probe=copy.copy(model);probe.cells=dict(model.cells)
    for branch in branches:
        checkpoint()
        probe.cells[leaf]=replace(model.cells[leaf],tree=branch)
        probe._global_definition_boxes={}
        local=detailed_box(probe,leaf,global_support=True)
        if np.any(local[0]>local[1]):continue
        a,b=transformed(local,matrix)
        # Enlarge for arithmetic in the placement and the enclosure.
        guard=1e-8*(1+abs(matrix[:3,3])+np.maximum(abs(low),abs(high)))
        lo=np.maximum(a-guard,low);hi=np.minimum(b+guard,high)
        if np.any(lo>=hi):continue
        limits=((lo+hi)[None,:]/2,(hi-lo)[None,:]/2,{})
        expr=reduce(branch,matrix,None)  # always retain the branch guard
        for source,frame in chain[:-1]:
            expr=combine('and',expr,reduce(model.cells[source].tree,frame,limits))
            if expr is False:break
        alternatives=combine('or',alternatives,expr)
    if isinstance(alternatives,bool):return None
    proxy.cells[leaf]=replace(model.cells[leaf],tree=alternatives)
    proxy.scene={cid:replace(model.scene[cid],chain=((leaf,np.eye(4)),))}
    try:
        program=FieldProgram(proxy,cid,(low+high)/2)
        result=planar_mesh(program,low,high)
        if result is None:
            try:result=feature_grid(program,np.column_stack((low,high)).ravel(),resolution)
            except UnsupportedAdaptive:
                mesh=tiled_contour(program,low,high,resolution,checkpoint)
                if mesh is None:return None
                result=mesh,False
    except (QhullError,UnsupportedAdaptive,ArithmeticError,ValueError):return None
    mesh,_=result
    if not mesh.n_cells or not mesh.is_manifold:return None
    from windowed_geometry import interior_witness
    if not interior_witness(mesh,model,cid,low,high):return None
    return mesh


def tiled_contour(program,low,high,resolution,checkpoint):
    """Contour one conforming rectilinear lattice using only live tiles in RAM."""
    import itertools,json
    import pyvista as pv

    origin=program.origin
    axes=[]
    for axis in range(3):
        faces=[]
        for q,b,c in program.polys:
            if np.any(q) or b[axis]==0 or np.count_nonzero(b)!=1:continue
            pos=origin[axis]-c/b[axis]
            if low[axis]<pos<high[axis]:faces.append(pos)
        faces=np.unique(faces)
        widths=np.diff(faces)
        thin=(widths>0)&(widths<(high[axis]-low[axis])/max(1,resolution-1))
        extra=np.r_[faces[:-1][thin]+.25*widths[thin],faces[:-1][thin]+.75*widths[thin]]
        coordinates=np.unique(np.r_[np.linspace(low[axis],high[axis],resolution),faces,extra,
                                    (faces[1:]+faces[:-1])*.5])
        axes.append(coordinates)
    groups=[[(i,min(i+20,len(a)-1)) for i in range(0,len(a)-1,20)] for a in axes]
    tiles=itertools.product(*groups)
    level=np.linalg.norm(high-low)*1e-11
    faces=[]
    shape=tuple(len(a) for a in axes)
    strides=np.array([shape[1]*shape[2],shape[2],1])
    corners=np.array([[i&1,(i>>1)&1,(i>>2)&1] for i in range(8)])
    offsets=corners@strides
    # A single body diagonal and the same face diagonals in every voxel.
    tets=[(0,1<<i,(1<<i)|(1<<j),7) for i,j,k in itertools.permutations(range(3))]
    cases={}
    for tet in tets:
        for mask in range(1,15):
            inside=[v for i,v in enumerate(tet) if mask & (1<<i)]
            outside=[v for v in tet if v not in inside]
            if len(inside)==2:
                a,b=inside;c,d=outside
                ring=[(a,c),(a,d),(b,d),(b,c)]
            else:ring=list(itertools.product(inside,outside))
            triangles=[ring[:3]] if len(ring)==3 else [ring[:3],[ring[0],ring[2],ring[3]]]
            codes=[]
            for triangle in triangles:
                mid=np.array([(corners[a]+corners[b])*.5 for a,b in triangle])
                if np.cross(mid[1]-mid[0],mid[2]-mid[0])@(corners[outside].mean(0)-corners[inside].mean(0))<0:
                    triangle=list(reversed(triangle))
                codes.append([8*offsets[min(a,b)]+(a^b) for a,b in triangle])
            cases[tet,mask]=np.array(codes)
    count=0
    while True:
        batch=list(itertools.islice(tiles,128))
        if not batch:break
        checkpoint()
        lo=np.array([[axis[start] for axis,(start,end) in zip(axes,t)] for t in batch])
        hi=np.array([[axis[end] for axis,(start,end) in zip(axes,t)] for t in batch])
        (minimum,maximum),_=program.intervals((lo+hi)*.5-origin,(hi-lo)*.5)
        for index,t in enumerate(batch):
            if maximum[index]<level:continue
            edge=any(start==0 or end==len(axis)-1 for axis,(start,end) in zip(axes,t))
            if not edge and minimum[index]>level:continue
            checkpoint()
            xyz=[axis[start:end+1] for axis,(start,end) in zip(axes,t)]
            points=np.stack(np.meshgrid(*xyz,indexing='ij'),axis=-1).reshape(-1,3)
            values=program.values(points-origin)
            if edge:
                perimeter=np.any((points==low)|(points==high),axis=1)
                values[perimeter]=np.minimum(values[perimeter],0.)
            if values.max()<level or values.min()>level:continue
            signs=(values>=level).reshape(tuple(map(len,xyz)))
            shifts=[tuple(slice(x,None if x else -1) for x in corner) for corner in corners]
            flags=np.array([signs[shift] for shift in shifts])
            active=np.any(flags,axis=0)&~np.all(flags,axis=0)
            if not active.any():continue
            count+=1
            base=(np.argwhere(active)+[part[0] for part in t])@strides
            flags=flags[:,active]
            for tet in tets:
                masks=sum(flags[v].astype(np.uint8)<<i for i,v in enumerate(tet))
                for mask in np.unique(masks):
                    if mask in (0,15):continue
                    ids=base[masks==mask]
                    faces.append((8*ids[:,None,None]+cases[tet,mask]).reshape(-1,3))
    if not count or not faces:return None
    keys,indices=np.unique(np.concatenate(faces),return_inverse=True)
    indices=indices.reshape(-1,3)
    first=keys//8;second=first+offsets[keys%8]
    nodes,inverse=np.unique(np.r_[first,second],return_inverse=True)
    points=np.column_stack([axis[index] for axis,index in zip(axes,np.unravel_index(nodes,shape))])
    values=program.values(points-origin)
    # Only boundary vertices are capped; interior vertices use the same field
    # sampled in every tile to locate the original surface.
    ijk=np.array(np.unravel_index(nodes,shape)).T
    boundary=np.any((ijk==0)|(ijk==np.array(shape)-1),axis=1)
    values[boundary]=np.minimum(values[boundary],0.)
    a,b=np.split(inverse,2)
    fraction=np.clip((level-values[a])/(values[b]-values[a]),0.,1.)
    vertices=points[a]+fraction[:,None]*(points[b]-points[a])
    mesh=pv.PolyData(vertices,np.c_[np.full(len(indices),3),indices].ravel())
    mesh.field_data['adaptive_stats_json']=[json.dumps(dict(method='branch_aligned_tiles',resolution=resolution,
                                                           axis_counts=[len(a) for a in axes],contoured_tiles=count))]
    return mesh
