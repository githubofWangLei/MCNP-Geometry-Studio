"""LAT=1/2 placements, explicit FILL maps and parent-bounded regular repetitions."""
import re,itertools
from math import prod
import numpy as np
from geometry import GeometryError
from mcnp_syntax import parameters,expand_numbers

def read_lattice(model,cid):
    meta=model.meta[cid];cell=model.cells[cid];p=parameters(cell.parameters);lat=int(p.get('lat','0'))
    meta['lattice']=lat
    if not lat:return
    if lat not in (1,2):raise GeometryError('LAT 只能为 1 或 2')
    fill=p.get('fill',p.get('*fill',''));angular='*fill' in p
    if not fill:raise GeometryError('LAT 栅元缺少 FILL')
    ranges=list(re.finditer(r'([+-]?\d+)\s*:\s*([+-]?\d+)',fill))
    def entry(text):
        m=re.fullmatch(r'\s*(\d+)\s*(?:\(([^)]*)\))?\s*',text)
        if not m:raise GeometryError('FILL 晶格条目无效：'+text)
        matrix=np.eye(4)
        if m[2]:
            from advanced import transform_values
            vals=m[2].split();matrix=model.tr[int(vals[0])] if len(vals)==1 else transform_values(vals,angular)
        return int(m[1]),matrix
    if ranges:
        if len(ranges)!=3:raise GeometryError('晶格 FILL 需要三个索引范围')
        bounds=[(int(m[1]),int(m[2])) for m in ranges]
        if any(a>b for a,b in bounds):raise GeometryError('晶格索引范围上下界颠倒')
        values=re.findall(r'\d+\s*\([^)]*\)|\S+',fill[ranges[-1].end():]);values=expand_numbers(values)
        size=int(np.prod([b-a+1 for a,b in bounds]))
        if len(values)!=size:raise GeometryError(f'FILL 范围需要 {size} 项，实际 {len(values)} 项')
        meta['lattice_ranges']=bounds;meta['lattice_entries']=[entry(v) for v in values]
    else:meta['lattice_ranges']=None;meta['lattice_entries']=[entry(fill)]
    meta['fill']=None
    if cell.error.startswith('LAT 晶格尚不支持'):cell.error=''

def ordered_planes(model,cid):
    from advanced import plane,ExtendedSurface
    from macrobody import facets
    tree=model.cells[cid].tree
    def walk(t):
        if t[0]=='and':return walk(t[1])+walk(t[2])
        if t[0]!='surface':raise GeometryError('LAT 基元必须由平面交集组成')
        surface=model.surfaces[abs(t[1])];p=plane(surface)
        if p is not None:return [p*(-1 if t[1]>0 else 1)]
        pieces=facets(surface.kind,surface.values)
        if t[1]>0 or not pieces:raise GeometryError('LAT 基元宏体无效')
        rows=[plane(ExtendedSurface(k,v,surface.transform)) for k,v in pieces]
        if any(p is None for p in rows):raise GeometryError('LAT 基元必须是六面体或六棱柱')
        return rows
    hs=np.array(walk(tree),float);hs/=np.linalg.norm(hs[:,:3],axis=1)[:,None]
    for i in range(0,len(hs),2):
        if i+1==len(hs) or not np.allclose(hs[i,:3],-hs[i+1,:3],atol=1e-7):raise GeometryError('LAT 相邻的面必须成对平行，面顺序决定晶格索引方向')
    return hs

def lattice_basis(model,cid):
    from scipy.spatial import HalfspaceIntersection
    from linear_program import linprog
    hs=ordered_planes(model,cid);meta=model.meta[cid];lat=meta['lattice']
    if lat==1:
        if len(hs) not in (2,4,6):raise GeometryError('LAT=1 需要 1 至 3 对边界平面')
        normals=hs[::2,:3];width=-(hs[::2,3]+hs[1::2,3])
        if np.any(width<=0):raise GeometryError('晶格基元宽度必须大于零')
        if np.linalg.matrix_rank(normals) != len(width):
            raise GeometryError('LAT=1 的不同面对应独立的晶格索引方向')
        basis=np.zeros((3,3));basis[:,:len(width)]=np.linalg.pinv(normals)@np.diag(width)
        if meta['lattice_ranges'] is None:
            # In reciprocal coordinates each opposite face pair bounds one index.
            meta['element_projection'] = (normals / width[:, None],
                                          hs[1::2, 3] / width, -hs[::2, 3] / width)
        return basis
    if len(hs) not in (6,8):raise GeometryError('LAT=2 需要六个侧面及可选两个端面')
    uncapped = len(hs)==6
    if uncapped:
        axis=np.cross(hs[0,:3],hs[2,:3]);axis/=np.linalg.norm(axis);hs=np.vstack([hs,np.r_[axis,-.5],np.r_[-axis,-.5]])
    result=linprog([0,0,0,-1],A_ub=np.c_[hs[:,:3],np.ones(len(hs))],b_ub=-hs[:,3],bounds=[(None,None)]*3+[(0,None)],method='highs')
    if not result.success or result.x[3]<=0:raise GeometryError('六棱柱晶格基元无有效内部')
    vertices=HalfspaceIntersection(hs,result.x[:3]).intersections;centers=[]
    for h in hs:
        face=vertices[np.abs(vertices@h[:3]+h[3])<1e-6]
        if not len(face):raise GeometryError('无法确定晶格面中心')
        centers.append(face.mean(0))
    basis=np.column_stack([centers[i]-centers[i+1] for i in [0,2,6]])
    if uncapped:basis[:,2]=0
    if meta['lattice_ranges'] is None:
        # For an infinite prism the two index coordinates are constant along
        # its free axis; either artificial cap has the same projected polygon.
        reciprocal = np.linalg.pinv(basis[:, :2] if uncapped else basis)
        projected = vertices @ reciprocal.T
        meta['element_projection'] = (reciprocal, projected.min(0), projected.max(0))
    return basis

def placements(model,cid,parent_box,world):
    from scene_planner import definition_box,transformed
    meta=model.meta[cid];basis=meta.get('lattice_basis')
    if basis is None:basis=lattice_basis(model,cid);meta['lattice_basis']=basis
    ranges=meta['lattice_ranges'];entries=meta['lattice_entries']
    if ranges is None:
        inverse=np.eye(4);inverse[:3,:3]=world[:3,:3].T;inverse[:3,3]=-world[:3,:3].T@world[:3,3]
        low,high=transformed(parent_box,inverse);element=definition_box(model,cid)
        if not np.isfinite(np.r_[low,high]).all():
            model.assembly_used_window = True
            window=getattr(model,'view_bounds',None)
            if window is None:raise GeometryError('无限晶格缺少有限父边界；请设置采样范围后重建')
            low,high=transformed((np.array(window[::2]),np.array(window[1::2])),inverse)
        # Any intersecting element has a translation in [parent.lo-element.hi, parent.hi-element.lo].
        if model.assembly_version < 51 or np.isfinite(element).all():
            # Keep the established enumeration order and IDs for bounded AABBs.
            # Historic state files index their stored meshes by the old walk,
            # which substituted zero on unbounded element axes.
            a=np.where(np.isfinite(element[1]),low-element[1],0)
            b=np.where(np.isfinite(element[0]),high-element[0],0)
            corners=np.array(list(itertools.product(*zip(a,b))))
            indices=corners@np.linalg.pinv(basis).T
            lower,upper=indices.min(0),indices.max(0)
        else:
            reciprocal, element_low, element_high = meta['element_projection']
            corners = np.array(list(itertools.product(*zip(low, high))))
            parent_indices = corners @ reciprocal.T
            lower = parent_indices.min(0) - element_high
            upper = parent_indices.max(0) - element_low
        ranges=[(int(np.floor(a))-1,int(np.ceil(b))+1) if np.any(basis[:,i]) else (0,0)
                for i,(a,b) in enumerate(zip(lower,upper))]
        ranges.extend([(0,0)]*(3-len(ranges)))
    count=prod(b-a+1 for a,b in ranges)
    if count>2000000:raise GeometryError(f'晶格显示范围包含 {count} 个位置，请缩小范围')
    index=0
    for k in range(ranges[2][0],ranges[2][1]+1):
        for j in range(ranges[1][0],ranges[1][1]+1):
            for i in range(ranges[0][0],ranges[0][1]+1):
                model._checkpoint();target,matrix=entries[index] if meta['lattice_ranges'] is not None else entries[0];index+=1
                translation=np.eye(4);translation[:3,3]=basis@np.array([i,j,k]);yield (i,j,k),translation,target,matrix
