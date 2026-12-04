"""Feature-aware octree sampling and conforming tetrahedral CSG contouring.

Interval bounds are conservative for the compiled polynomial primitives. Error
figures are sampled geometric estimates, not a certified Hausdorff bound.
"""
import json,math,time
import numpy as np
from threadpoolctl import threadpool_limits
from geometry import GeometryError


class UnsupportedAdaptive(ValueError):pass
class ProvenEmpty(ValueError):pass


def collect_quality(meshes):
    methods={};cells={};limited=[];over=[];fallback=[]
    for cid,mesh in meshes.items():
        if 'adaptive_stats_json' in mesh.field_data:stats=json.loads(str(mesh.field_data['adaptive_stats_json'][0]))
        else:stats=dict(method='exact_or_cached')
        method=stats['method'];methods[method]=methods.get(method,0)+1;cells[str(cid)]=stats
        if stats.get('budget_limited') or stats.get('unresolved_nodes',0):limited.append(cid)
        if stats.get('triangles_over_error_target',0):over.append(cid)
        if method=='uniform_safety_fallback':fallback.append(cid)
    return dict(methods=methods,cells=cells,budget_limited_cells=limited,sampled_error_over_target_cells=over,safety_fallback_cells=fallback)


def surface_only(mesh):
    import pyvista as pv
    return pv.PolyData(mesh.points,mesh.faces)


def analytic_tubes(program,model,cid,lo,hi,resolution):
    import pyvista as pv
    if len(program.polys) not in (3,4):return None
    curved=[];planes=[]
    for q,b,c in program.polys:
        if np.linalg.norm(q)<1e-12:planes.append((b,c));continue
        values,vectors=np.linalg.eigh(q);nonzero=np.abs(values)>max(np.max(np.abs(values)),1e-15)*1e-8
        if np.sum(nonzero)!=2 or not np.isclose(values[nonzero][0],values[nonzero][1],rtol=1e-7):return None
        scalar=np.mean(values[nonzero]);axis=vectors[:,~nonzero][:,0]
        center=-.5*np.linalg.pinv(q,rcond=1e-8)@b;r2=center@center-c/scalar
        if r2<=0 or abs(b@axis)>1e-6*(1+np.linalg.norm(b)):return None
        curved.append((axis,center,np.sqrt(r2)))
    if len(planes)!=2 or len(curved) not in (1,2):return None
    axis,center,_=curved[0]
    for other,c,r in curved:
        if abs(other@axis)<1-1e-7 or np.linalg.norm((c-center)-axis*((c-center)@axis))>1e-6*r:return None
    caps=[]
    for b,c in planes:
        if abs(b@axis)<np.linalg.norm(b)*(1-1e-7):return None
        caps.append(-(b@center+c)/(b@axis))
    bottom,top=sorted(caps);radii=sorted(c[2] for c in curved);radius=radii[-1]
    u=np.eye(3)[np.argmin(np.abs(axis))];u-=axis*(u@axis);u/=np.linalg.norm(u);v=np.cross(axis,u)
    middle=(bottom+top)/2;radial=(sum(radii)/2 if len(radii)==2 else radius/2)
    directions=np.array([u,v,-u,-v]);world_center=center+program.origin
    if not np.all(model.evaluate(cid,world_center+axis*middle+directions*radial)):return None
    if np.any(model.evaluate(cid,world_center+axis*middle+directions*radius*1.02)):return None
    if len(radii)==2 and model.evaluate(cid,(world_center+axis*middle)[None])[0]:return None
    if np.any(model.evaluate(cid,np.array([world_center+axis*(bottom-abs(top-bottom)*.01)+u*radial,world_center+axis*(top+abs(top-bottom)*.01)+u*radial]))):return None
    theta=np.arange(resolution)*2*np.pi/resolution;circle=np.cos(theta)[:,None]*u+np.sin(theta)[:,None]*v;n=resolution
    points=[world_center+axis*bottom+circle*radius,world_center+axis*top+circle*radius];tri=[]
    for i in range(n):
        j=(i+1)%n;tri.extend([(i,j,n+j),(i,n+j,n+i)])
    if len(radii)==2:
        points.extend([world_center+axis*bottom+circle*radii[0],world_center+axis*top+circle*radii[0]])
        for i in range(n):
            j=(i+1)%n;tri.extend([(2*n+i,3*n+j,2*n+j),(2*n+i,3*n+i,3*n+j),
                (n+i,n+j,3*n+j),(n+i,3*n+j,3*n+i),(i,2*n+j,j),(i,2*n+i,2*n+j)])
    else:
        points.extend([(world_center+axis*bottom)[None],(world_center+axis*top)[None]])
        for i in range(n):j=(i+1)%n;tri.extend([(i,2*n,j),(n+i,n+j,2*n+1)])
    coordinates=np.concatenate(points)
    if np.any(coordinates<lo-1e-7) or np.any(coordinates>hi+1e-7):return None
    mesh=pv.PolyData(coordinates,np.c_[np.full(len(tri),3),np.array(tri)].ravel())
    stats=dict(method='analytic_curvature_tube' if len(radii)==2 else 'analytic_curvature_cylinder',sample_points=mesh.n_points,
        target_error=radius*(1-np.cos(np.pi/resolution)),estimated_min_wall=radii[1]-radii[0] if len(radii)==2 else None,
        budget_limited=False,unresolved_nodes=0,seconds=0.)
    mesh.field_data['adaptive_stats_json']=[json.dumps(stats)]
    return mesh,False


def tighten_interval_domain(program,bounds):
    """Prune only boxes whose conservative CSG upper bound is negative."""
    original_lo=np.array(bounds[::2])-program.origin;original_hi=np.array(bounds[1::2])-program.origin
    lo=original_lo.copy();hi=original_hi.copy()
    signs=np.array([[x,y,z] for x in range(8) for y in range(8) for z in range(8)])
    for _ in range(3):
        step=(hi-lo)/8;l=lo+signs*step;h=l+step
        (_,maximum),_=program.intervals((l+h)/2,(h-l)/2)
        possible=maximum>=0
        if not np.any(possible):
            if np.all(maximum < -np.maximum(1.,abs(maximum))*1e-10):
                raise ProvenEmpty('全部子区域的保守 CSG 上界严格为负')
            return bounds
        lower=l[possible].min(0);upper=h[possible].max(0)
        if np.allclose(lower,lo) and np.allclose(upper,hi):break
        lo,hi=lower,upper
    margin=np.maximum((hi-lo)*.02,1e-7)
    lo=np.maximum(original_lo,lo-margin)+program.origin;hi=np.minimum(original_hi,hi+margin)+program.origin
    return [value for pair in zip(lo,hi) for value in pair]


def feature_grid(program,bounds,resolution):
    """Conforming nonuniform grid aligned with analytic wall/curvature features."""
    import pyvista as pv
    from vtkmodules.vtkFiltersCore import vtkContourFilter
    begin=time.perf_counter();lo=np.array(bounds[::2])-program.origin;hi=np.array(bounds[1::2])-program.origin;span=hi-lo
    axes=[{} for _ in range(3)];plane_locations=[[] for _ in range(3)]
    def add(axis,value,priority):
        if not lo[axis]<=value<=hi[axis]:return
        key=float(np.round((value-lo[axis])/span[axis],12))
        axes[axis][key]=max(priority,axes[axis].get(key,-1))
    for axis in range(3):
        for x in np.linspace(lo[axis],hi[axis],max(24,int(resolution*.4))):add(axis,x,0)
        for x in np.linspace(lo[axis],hi[axis],24):add(axis,x,2)
        add(axis,lo[axis],10);add(axis,hi[axis],10)
    for q,b,c in program.polys:
        if np.linalg.norm(q)<1e-12:
            if np.linalg.norm(b)<1e-15:continue
            axis=int(np.argmax(np.abs(b)))
            if np.linalg.norm(np.delete(b,axis))<abs(b[axis])*1e-6:
                position=-c/b[axis];add(axis,position,5);plane_locations[axis].append(position)
            continue
        eigen,vectors=np.linalg.eigh(q);sign=1 if eigen[-1]>abs(eigen[0]) else -1
        matrix=q*sign;linear=b*sign;constant=c*sign
        values,vectors=np.linalg.eigh(matrix);tol=max(np.max(np.abs(values)),1e-12)*1e-8
        if np.min(values)<-tol:continue
        positive=values>tol
        if not np.any(positive):continue
        inverse=(vectors[:,positive]/values[positive])@vectors[:,positive].T
        center=-.5*inverse@linear
        if np.linalg.norm(linear+2*matrix@center)>1e-6*(1+np.linalg.norm(linear)):continue
        level=-(constant+linear@center+center@matrix@center)
        if level<=0:continue
        for axis in range(3):
            if np.sum(vectors[axis,~positive]**2)>1e-8:continue
            radius=np.sqrt(max(level*inverse[axis,axis],0))
            if radius<=0:continue
            for value in [center[axis]-radius,center[axis]+radius]:add(axis,value,4)
            for value in center[axis]+radius*np.cos(np.linspace(0,np.pi,max(16,int(np.sqrt(resolution)*3)))):add(axis,value,1)
    for primitive in program.nonlinear.values():
        features=primitive.points(24,16)-program.origin
        for axis in range(3):
            for value in features[:,axis]:add(axis,value,1)
    minimum_wall=None
    for axis in range(3):
        positions=sorted(set(p for p in plane_locations[axis] if lo[axis]<=p<=hi[axis]))
        for a,b in zip(positions,positions[1:]):
            width=b-a
            if width<=span[axis]*1e-10:continue
            if width<span[axis]/4:add(axis,(a+b)/2,4)
            if width<span[axis]/resolution*3:
                minimum_wall=width if minimum_wall is None else min(minimum_wall,width)
                for f in [-.25,.25,.75,1.25]:add(axis,a+width*f,4)
    budget=max(200000,int(resolution)**3*3//5);limited=False
    def fit_axes():
        lengths=np.array([len(axis) for axis in axes]);mandatory=np.array([sum(value>=4 for value in axis.values()) for axis in axes])
        if np.prod(lengths)<=budget:return False
        if np.prod(mandatory)>budget:raise UnsupportedAdaptive('关键薄层采样点超过预算，保留原均匀重建')
        factor=(budget/np.prod(lengths))**(1/3);targets=np.maximum(mandatory,np.floor(lengths*factor).astype(int))
        while np.prod(targets)>budget:
            eligible=np.where(targets>mandatory,targets/np.maximum(mandatory,1),-1)
            axis=int(np.argmax(eligible));targets[axis]-=1
        for axis,dictionary in enumerate(axes):
            selected=[key for key,value in dictionary.items() if value>=4];remaining=int(targets[axis])-len(selected)
            for priority in [3,2,1,0]:
                pool=np.array(sorted(key for key,value in dictionary.items() if value==priority))
                if not remaining or not len(pool):continue
                if len(pool)<=remaining:selected.extend(pool.tolist());remaining-=len(pool);continue
                distance=np.min(np.abs(pool[:,None]-np.array(selected)[None,:]),axis=1) if selected else np.ones(len(pool))
                for _ in range(remaining):
                    index=int(np.argmax(distance));value=pool[index];selected.append(float(value));distance=np.minimum(distance,np.abs(pool-value));distance[index]=-1
                remaining=0
            keep=set(selected);axes[axis]={key:value for key,value in dictionary.items() if key in keep}
        return True
    limited=fit_axes()
    tolerance=float(np.linalg.norm(span)/(resolution*12))
    if minimum_wall is not None:tolerance=min(tolerance,minimum_wall/8)
    truncated=False;nonmanifold=0
    for iteration in range(3 if resolution>=175 else 2):
        from meshing_runtime import checkpoint
        checkpoint()
        coordinates=[lo[i]+np.array(sorted(axis))*span[i] for i,axis in enumerate(axes)]
        grid=pv.RectilinearGrid(*[coordinate+program.origin[i] for i,coordinate in enumerate(coordinates)])
        # Evaluate the identical VTK point sequence in Z slabs. A complex cell
        # no longer holds several full (N,3) float arrays in every worker.
        xs,ys,zs = [axis-origin for axis,origin in zip((grid.x,grid.y,grid.z),program.origin)]
        plane = len(xs)*len(ys)
        slab_depth = max(1,65536//plane)
        field = np.empty(grid.n_points)
        for start in range(0,len(zs),slab_depth):
            z = zs[start:start+slab_depth]
            block = np.empty((len(z),len(ys),len(xs),3))
            block[...,0] = xs
            block[...,1] = ys[:,None]
            block[...,2] = z[:,None,None]
            field[start*plane:(start+len(z))*plane] = program.values(block.reshape(-1,3))
        if not np.any(field>0):raise UnsupportedAdaptive('特征网格未采样到内部')
        cube=field.reshape(tuple(len(c) for c in coordinates),order='F')
        if any(np.any(a>1e-8) for a in [cube[0],cube[-1],cube[:,0],cube[:,-1],cube[:,:,0],cube[:,:,-1]]):
            truncated=True
            for axis,values in enumerate((xs,ys,zs)):
                shape=[1,1,1];shape[axis]=len(values)
                margin=np.minimum(values-lo[axis],hi[axis]-values).reshape(shape)
                np.minimum(cube,margin,out=cube)
        grid.point_data['adaptive_field']=field
        contour=vtkContourFilter();contour.SetInputData(grid);contour.SetValue(0,np.linalg.norm(span)*1e-12);contour.SetOutputPointsPrecision(1);contour.ComputeNormalsOff();contour.Update()
        mesh=surface_only(pv.wrap(contour.GetOutput()).triangulate().clean(tolerance=0))
        if not mesh.n_points:raise UnsupportedAdaptive('特征网格等值面为空')
        if not mesh.is_manifold:
            boundary=mesh.extract_feature_edges(boundary_edges=True,non_manifold_edges=False,feature_edges=False,manifold_edges=False).n_cells
            if boundary:raise UnsupportedAdaptive('特征网格有开放边界')
            nonmanifold=mesh.extract_feature_edges(boundary_edges=False,non_manifold_edges=True,feature_edges=False,manifold_edges=False).n_cells
            if nonmanifold:
                from topology_repair import split_touching_sheets
                repaired=split_touching_sheets(mesh)
                if repaired is None:raise UnsupportedAdaptive('特征网格存在无法分离的非流形接触边，安全回退')
                mesh=repaired;nonmanifold=0
        faces = mesh.faces.reshape(-1,4)[:,1:]
        if len(faces)>10000:faces=faces[np.linspace(0,len(faces)-1,10000,dtype=int)]
        centers=mesh.points[faces].mean(axis=1)-program.origin
        if truncated:centers=centers[np.min(np.minimum(centers-lo,hi-centers),axis=1)>np.linalg.norm(span)*1e-8]
        if not len(centers):residual=np.array([0.]);bad=np.array([],dtype=int);break
        value,ids=program.values(centers,True);gradient=program.gradient(centers,ids)
        residual=np.abs(value)/np.maximum(np.linalg.norm(gradient,axis=1),1e-12)
        bad=np.flatnonzero(residual>tolerance*2)
        if not len(bad) or iteration==(2 if resolution>=175 else 1):break
        where=bad[np.argsort(residual[bad])[-min(1000,len(bad)):]]
        intervals=np.column_stack([np.clip(np.searchsorted(c,centers[where,i])-1,0,len(c)-2) for i,c in enumerate(coordinates)])
        widths=np.column_stack([np.diff(c)[intervals[:,i]] for i,c in enumerate(coordinates)])
        chosen=np.argmax(np.abs(gradient[where])*widths,axis=1)
        added=0
        for axis in range(3):
            for index in np.unique(intervals[chosen==axis,axis]):
                midpoint=(coordinates[axis][index]+coordinates[axis][index+1])/2
                count=len(axes[axis]);add(axis,midpoint,3);added+=len(axes[axis])-count
        if not added:break
        limited=fit_axes() or limited
    stats=dict(method='adaptive_feature_grid',sample_points=grid.n_points,axis_points=[len(c) for c in coordinates],
        estimated_min_wall=minimum_wall,budget_limited=limited,target_error=tolerance,refinement_passes=iteration+1,
        sampled_max_error=float(np.max(residual)),triangles_over_error_target=len(bad),nonmanifold_edges=nonmanifold,truncated=truncated,seconds=time.perf_counter()-begin)
    mesh.field_data['adaptive_stats_json']=[json.dumps(stats)]
    return mesh,truncated


def sampling_frame(model,cid):
    program=FieldProgram(model,cid,np.zeros(3));directions={};vectors_by_key={}
    def add(vector):
        length=np.linalg.norm(vector)
        if length<1e-12:return
        n=vector/length
        if n[np.argmax(np.abs(n))]<0:n=-n
        key=tuple(np.round(n,4));directions[key]=directions.get(key,0)+1
        vectors_by_key[key]=vectors_by_key.get(key,np.zeros(3))+n
    for q,b,c in program.polys:
        if np.linalg.norm(q)<1e-12:add(b)
        else:
            values,vectors=np.linalg.eigh(q);scale=max(np.max(np.abs(values)),1e-15)
            if np.sum(np.abs(values)<scale*1e-8)==1:add(vectors[:,np.argmin(np.abs(values))])
    if not directions:return None
    ordered=sorted(directions,key=lambda key:directions[key],reverse=True);first=vectors_by_key[ordered[0]].copy();first/=np.linalg.norm(first)
    candidates=[(directions[key]*np.linalg.norm(np.cross(first,vectors_by_key[key]/np.linalg.norm(vectors_by_key[key])))**2,vectors_by_key[key]/np.linalg.norm(vectors_by_key[key])) for key in ordered]
    candidates += [(0.01,np.eye(3)[axis]) for axis in range(3)]
    _,second=max(candidates,key=lambda item:item[0] if np.linalg.norm(np.cross(first,item[1]))>.2 else -1)
    second=second-first*(second@first);second/=np.linalg.norm(second);third=np.cross(first,second)
    basis=np.column_stack([first,second,third])
    if np.all(np.max(np.abs(basis),axis=0)>1-1e-8):return None
    return basis


def analytic_spheres(program,model,cid,lo,hi,resolution):
    """Concentric spherical layers share a tessellation, independent of wall width."""
    import pyvista as pv
    if len(program.polys) not in (1,2):return None
    shapes=[]
    for q,b,c in program.polys:
        scalar=np.trace(q)/3
        if abs(scalar)<1e-14 or not np.allclose(q,np.eye(3)*scalar,rtol=1e-8,atol=abs(scalar)*1e-9):return None
        center=-b/(2*scalar);r2=center@center-c/scalar
        if r2<=0:return None
        shapes.append((center+program.origin,np.sqrt(r2)))
    center=shapes[0][0]
    if any(np.linalg.norm(c-center)>1e-7*shapes[0][1] for c,r in shapes):return None
    radii=sorted(r for c,r in shapes);outer=radii[-1]
    if np.any(center-outer<lo) or np.any(center+outer>hi):return None
    directions=np.r_[np.eye(3),-np.eye(3)]
    middle=outer/2 if len(radii)==1 else sum(radii)/2
    if not np.all(model.evaluate(cid,center+directions*middle)):return None
    if np.any(model.evaluate(cid,center+directions*outer*1.02)):return None
    if len(radii)==2 and model.evaluate(cid,center[None])[0]:return None
    sphere=pv.Sphere(radius=1,theta_resolution=int(resolution),phi_resolution=max(12,int(resolution)//2))
    unit=sphere.points.astype(np.float64);tri=sphere.faces.reshape(-1,4)[:,1:]
    points=[center+unit*outer];faces=[np.c_[np.full(len(tri),3),tri]]
    if len(radii)==2:
        points.append(center+unit*radii[0]);faces.append(np.c_[np.full(len(tri),3),tri[:,::-1]+len(unit)])
    mesh=pv.PolyData(np.concatenate(points),np.concatenate(faces).ravel())
    stats=dict(method='analytic_curvature_shell' if len(radii)==2 else 'analytic_curvature_sphere',sample_points=mesh.n_points,
        target_error=outer*(1-np.cos(np.pi/resolution)),estimated_min_wall=radii[1]-radii[0] if len(radii)==2 else None,
        budget_limited=False,unresolved_nodes=0,seconds=0.)
    mesh.field_data['adaptive_stats_json']=[json.dumps(stats)]
    return mesh,False


class FieldProgram:
    def __init__(self,model,cid,origin):
        self.origin=np.asarray(origin);self.polys=[];self.nodes=[];self.memo={};self.surfaces={};self.nonlinear={};self.analytic_primitives={};leaf_memo={}
        def node(op,a,b=None):
            if op in ('min','max') and a==b:return a
            if op=='neg' and self.nodes[a][0]=='neg':return self.nodes[a][1]
            key=(op,a,b)
            if key not in self.memo:self.memo[key]=len(self.nodes);self.nodes.append(key)
            return self.memo[key]
        def leaf(q,b,c,transform):
            rotation=transform[:3,:3];translation=transform[:3,3]-self.origin
            q=rotation@q@rotation.T;rb=rotation@b
            c=float(c+translation@q@translation-rb@translation);b=rb-2*q@translation
            scale=max(np.linalg.norm(b),2*np.sqrt(abs(c)*np.linalg.norm(q,2)),1e-12)
            q=q/scale;b=b/scale;c=c/scale;key=(q.tobytes(),b.tobytes(),float(c))
            if key in leaf_memo:return node('leaf',leaf_memo[key])
            index=len(self.polys);self.polys.append((q,b,c));leaf_memo[key]=index
            return node('leaf',index)
        def surface(sid,transform,descriptor=None):
            key=(sid,transform.tobytes())
            if key in self.surfaces:return self.surfaces[key]
            s=descriptor if descriptor is not None else model.surfaces[sid];k,v=s.kind,s.values
            from macrobody import KINDS,facets
            if k in KINDS or k=='rpp':
                from advanced import ExtendedSurface
                children=[surface((sid,i),transform,ExtendedSurface(kind,values,s.transform)) for i,(kind,values) in enumerate(facets(k,v))]
                if k=='trc' and v[7]!=v[6]:
                    world=transform if s.transform is None else transform@s.transform
                    axis=np.array(v[3:6],float);length=np.linalg.norm(axis);axis/=length;slope=(v[7]-v[6])/length
                    center=np.array(v[:3])-axis*(v[6]/slope)
                    self.analytic_primitives[self.nodes[children[0]][1]]=dict(kind='cone',center=world[:3,:3]@center+world[:3,3],axis=world[:3,:3]@axis,slope=abs(float(slope)))
                result=children[0]
                for child in children[1:]:result=node('max',result,child)
                self.surfaces[key]=result;return result
            world=transform if s.transform is None else transform@s.transform
            if k in ('tx','ty','tz'):
                from torus_fields import TorusField
                index=len(self.polys);self.polys.append((np.zeros((3,3)),np.zeros(3),0.))
                self.nonlinear[index]=TorusField(k,v,world,self.origin)
                result=node('leaf',index);self.surfaces[key]=result;return result
            q=np.zeros((3,3));b=np.zeros(3);c=0.
            if k in ('px','py','pz'):b['xyz'.index(k[1])]=1;c=-v[0]
            elif k=='p':b=np.array(v[:3]);c=-v[3]
            elif k in ('so','s','sx','sy','sz','cx','cy','cz','c/x','c/y','c/z'):
                center=np.zeros(3);q=np.eye(3)
                if k.startswith('c'):
                    axis='xyz'.index(k[-1]);q[axis,axis]=0
                    if '/' in k:center[[a for a in range(3) if a!=axis]]=v[:2]
                elif k=='s':center=np.array(v[:3])
                elif k!='so':center['xyz'.index(k[1])]=v[0]
                b=-2*q@center;c=center@q@center-v[-1]**2
            elif k=='gq':
                a,d,e,f,g,h,i,j,l,c=v;q=np.array([[a,f/2,h/2],[f/2,d,g/2],[h/2,g/2,e]]);b=np.array([i,j,l])
            elif k=='sq':
                a,d,e,f,g,h,c,x,y,z=v;q=np.diag([a,d,e]);center=np.array([x,y,z]);linear=2*np.array([f,g,h]);b=linear-2*q@center;c=c+center@q@center-linear@center
            elif k.startswith('k'):
                axis='xyz'.index(k[-1]);center=np.zeros(3)
                if '/' in k:center=np.array(v[:3]);t2=v[3];sheet=v[4] if len(v)>4 else 0
                else:center[axis]=v[0];t2=v[1];sheet=v[2] if len(v)>2 else 0
                q=np.eye(3);q[axis,axis]=-t2;b=-2*q@center;c=center@q@center
                cone=leaf(q,b,c,world)
                self.analytic_primitives[self.nodes[cone][1]]=dict(kind='cone',center=world[:3,:3]@center+world[:3,3],axis=world[:3,:3]@np.eye(3)[axis],slope=float(np.sqrt(t2)))
                if sheet:
                    normal=np.eye(3)[axis]*-sheet
                    cone=node('max',cone,leaf(np.zeros((3,3)),normal,float(-normal@center),world))
                self.surfaces[key]=cone;return cone
            elif k=='rpp':
                parts=[leaf(np.zeros((3,3)),np.eye(3)[axis]*sign,-bound*sign,world)
                       for axis in range(3) for bound,sign in [(v[2*axis],-1),(v[2*axis+1],1)]]
                result=parts[0]
                for part in parts[1:]:result=node('max',result,part)
                self.surfaces[key]=result;return result
            elif k=='rcc':
                center=np.array(v[:3]);height=np.array(v[3:6]);length=np.linalg.norm(height);axis=height/length
                q=np.eye(3)-np.outer(axis,axis);b=-2*q@center;c=center@q@center-v[6]**2
                radial=leaf(q,b,c,world)
                bottom=leaf(np.zeros((3,3)),-axis,float(axis@center),world)
                top=leaf(np.zeros((3,3)),axis,float(-axis@center-length),world)
                result=node('max',radial,node('max',bottom,top));self.surfaces[key]=result;return result
            else:raise UnsupportedAdaptive(f'自适应暂不编译曲面 {k}，改用连续均匀网格')
            result=leaf(q,b,c,world);self.surfaces[key]=result;return result
        def raw(source,transform,stack=()):
            if source in stack:raise GeometryError('栅元补集循环')
            def compile_tree(t):
                if t[0]=='surface':
                    result=surface(abs(t[1]),transform)
                    return result if t[1]>0 else node('neg',result)
                if t[0]=='cellnot':return node('neg',raw(t[1],transform@model.meta[t[1]]['cellmatrix'],stack+(source,)))
                if t[0]=='not':return node('neg',compile_tree(t[1]))
                return node('min' if t[0]=='and' else 'max',compile_tree(t[1]),compile_tree(t[2]))
            return compile_tree(model.cells[source].tree)
        roots=[raw(source,matrix) for source,matrix in model.scene[cid].chain]
        self.root=roots[0]
        for root in roots[1:]:self.root=node('min',self.root,root)
        self.q=np.array([p[0] for p in self.polys]);self.b=np.array([p[1] for p in self.polys]);self.c=np.array([p[2] for p in self.polys])
        self.coefficients=np.c_[self.q[:,0,0],self.q[:,1,1],self.q[:,2,2],2*self.q[:,0,1],2*self.q[:,1,2],2*self.q[:,0,2],self.b,self.c]
        self.qnorm=np.linalg.norm(self.q,axis=(1,2));self.pairs=self.feature_pairs()
        from native_field import prepare
        self._native_plan=prepare(self)

    def feature_pairs(self):
        groups={}
        for i,(q,b,c) in enumerate(self.polys):
            vector=np.r_[q.ravel(),b];scale=np.linalg.norm(vector)
            if scale<1e-12:continue
            normalized=vector/scale;sign=1 if normalized[np.argmax(np.abs(normalized))]>=0 else -1
            key=tuple(np.round(normalized*sign,8))
            groups.setdefault(key,[]).append((c/scale*sign,i))
        pairs=[]
        for group in groups.values():
            ordered=sorted(group)
            for (a,i),(b,j) in zip(ordered,ordered[1:]):
                if abs(a-b)>1e-10:pairs.append((i,j))
        return pairs

    def values(self,points,active=False):
        from meshing_runtime import checkpoint
        result=[];indices=[]
        for start in range(0,len(points),4096):
            checkpoint()
            if self._native_plan is not None:
                from native_field import evaluate
                value=evaluate(self,points[start:start+4096],active)
                if active:result.append(value[0]);indices.append(value[1])
                else:result.append(value)
                continue
            p=points[start:start+4096];values=[];ids=[]
            x,y,z=p.T
            features=np.array([x*x,y*y,z*z,x*y,y*z,x*z,x,y,z,np.ones(len(p))])
            polynomial=self.coefficients@features
            for index,primitive in self.nonlinear.items():polynomial[index]=primitive.value_gradient(p)
            for op,a,b in self.nodes:
                if op=='leaf':
                    values.append(polynomial[a])
                    if active:ids.append(np.full(len(p),a+1,dtype=np.int32))
                elif op=='neg':
                    values.append(-values[a])
                    if active:ids.append(-ids[a])
                else:
                    if active:
                        take=values[a]<=values[b] if op=='min' else values[a]>=values[b]
                        values.append(np.where(take,values[a],values[b]));ids.append(np.where(take,ids[a],ids[b]))
                    else:values.append((np.minimum if op=='min' else np.maximum)(values[a],values[b]))
            result.append(values[self.root])
            if active:indices.append(ids[self.root])
        value=np.concatenate(result)
        return (value,np.concatenate(indices)) if active else value

    def intervals(self,centers,half):
        values=[];leaf_ranges={}
        for op,a,b in self.nodes:
            if op=='leaf':
                if a in self.nonlinear:
                    bound=self.nonlinear[a].intervals(centers,half);leaf_ranges[a]=bound;values.append(bound);continue
                q=self.q[a];gradient=2*centers@q+self.b[a]
                center=np.einsum('ni,ij,nj->n',centers,q,centers)+centers@self.b[a]+self.c[a]
                radius=np.sum(np.abs(gradient)*half,axis=1)+np.einsum('ni,ij,nj->n',half,np.abs(q),half)
                error=(np.abs(center)+radius+1)*2e-13
                bound=(center-radius-error,center+radius+error);leaf_ranges[a]=bound
            elif op=='neg':bound=(-values[a][1],-values[a][0])
            else:
                fn=np.minimum if op=='min' else np.maximum;bound=(fn(values[a][0],values[b][0]),fn(values[a][1],values[b][1]))
            values.append(bound)
        return values[self.root],leaf_ranges

    def gradient(self,points,ids):
        index=np.abs(ids)-1
        gradient=2*np.einsum('nij,nj->ni',self.q[index],points)+self.b[index]
        for i,primitive in self.nonlinear.items():
            mask=index==i
            if np.any(mask):gradient[mask]=primitive.value_gradient(points[mask],True)[1]
        return gradient*np.sign(ids)[:,None]

    def project_leaf(self,points,index):
        p=points.copy();q=self.q[index];b=self.b[index];c=self.c[index]
        for _ in range(4):
            if index in self.nonlinear:f,gradient=self.nonlinear[index].value_gradient(p,True)
            else:f=np.einsum('ni,ij,nj->n',p,q,p)+p@b+c;gradient=2*p@q+b
            p-=f[:,None]*gradient/np.maximum(np.sum(gradient*gradient,axis=1),1e-25)[:,None]
        return p


@threadpool_limits.wrap(limits=1,user_api='blas')
def adaptive_mesh(model,cid,bounds,resolution):
    import pyvista as pv
    from scipy.spatial import Delaunay
    from PySide6.QtCore import QThread
    begin=time.perf_counter();lo=np.array(bounds[::2]);hi=np.array(bounds[1::2]);origin=(lo+hi)/2
    lower=lo-origin;upper=hi-origin;span=upper-lower;size=float(np.linalg.norm(span))
    program=FieldProgram(model,cid,origin)
    if program.nonlinear:
        from direct_surfaces import analytic_tori
        analytic=analytic_tori(program,lo,hi,resolution)
        return analytic if analytic is not None else feature_grid(program,bounds,resolution)
    analytic=analytic_spheres(program,model,cid,lo,hi,resolution)
    if analytic is None:analytic=analytic_tubes(program,model,cid,lo,hi,resolution)
    if analytic is not None:return analytic
    tolerance=size/(max(resolution,24)*12)
    max_depth=int(np.ceil(np.log2(resolution)))+3;budget=int(np.clip(resolution*400,14000,72000))
    signs=np.array([[x,y,z] for x in [0,1] for y in [0,1] for z in [0,1]])
    axis=[np.linspace(lower[i],upper[i],5) for i in range(3)]
    points=[np.stack(np.meshgrid(*axis,indexing='ij'),axis=-1).reshape(-1,3)]
    lows=np.stack(np.meshgrid(*[a[:-1] for a in axis],indexing='ij'),axis=-1).reshape(-1,3)
    highs=lows+span/4;depth=2;node_count=0;thin_seeds=0;budget_limited=False;unresolved=0;minimum_wall=None
    def checkpoint():
        from meshing_runtime import checkpoint as check
        check()
    while len(lows):
        checkpoint();new_low=[];new_high=[]
        for start in range(0,len(lows),512):
            l=lows[start:start+512];h=highs[start:start+512];center=(l+h)/2;half=(h-l)/2
            (minimum,maximum),ranges=program.intervals(center,half);node_count+=len(l)
            uncertain=(minimum<=0)&(maximum>=0)
            if not np.any(uncertain):
                interior=minimum>0
                if np.any(interior):points.append(center[interior])
                continue
            l=l[uncertain];h=h[uncertain];center=center[uncertain];half=half[uncertain]
            corners=l[:,None,:]+(h-l)[:,None,:]*signs[None,:,:]
            values=program.values(corners.reshape(-1,3)).reshape(-1,8)
            middle,ids=program.values(center,True);gradient=program.gradient(center,ids);gradient_norm=np.maximum(np.linalg.norm(gradient,axis=1),.1)
            curvature=np.einsum('ni,nij,nj->n',half,np.abs(program.q[np.abs(ids)-1]),half)*.35/gradient_norm
            interpolation=np.abs(middle-values.mean(axis=1))/gradient_norm
            error=np.maximum(curvature,interpolation)
            captured=np.any(values>0,axis=1)|(middle>0)
            wall_seeded=np.zeros(len(l),dtype=bool)
            # Seed multiple samples through nearby parallel / concentric boundaries.
            for a,b in program.pairs:
                ra,rb=ranges[a],ranges[b]
                active=((ra[0]<=0)&(ra[1]>=0)&(rb[0]<=0)&(rb[1]>=0))[uncertain]
                where=np.flatnonzero(active)
                if not len(where):continue
                pa=program.project_leaf(center[where],a);pb=program.project_leaf(center[where],b)
                wall=np.linalg.norm(pb-pa,axis=1);mid=(pa+pb)/2
                valid=np.all(mid>=l[where],axis=1)&np.all(mid<=h[where],axis=1)&(wall>size*1e-10)&(wall<np.linalg.norm(h[where]-l[where],axis=1))
                valid&=(~captured[where])|(wall<tolerance*4)
                candidate=np.flatnonzero(valid)
                if not len(candidate):continue
                valid[candidate]&=program.values(mid[candidate])>0
                if not np.any(valid):continue
                where=where[valid];pa=pa[valid];pb=pb[valid];wall=wall[valid]
                minimum_wall=float(np.min(wall)) if minimum_wall is None else min(minimum_wall,float(np.min(wall)))
                samples=pa[:,None,:]+(pb-pa)[:,None,:]*np.array([-.25,.25,.5,.75,1.25])[None,:,None]
                samples=samples.reshape(-1,3);inside=np.all(samples>=lower,axis=1)&np.all(samples<=upper,axis=1)
                points.append(samples[inside]);thin_seeds+=int(np.sum(inside));captured[where]=True;wall_seeded[where]=True
            error[wall_seeded]=curvature[wall_seeded]
            local_tolerance=np.minimum(tolerance,gradient_norm/np.maximum(program.qnorm[np.abs(ids)-1]*resolution*4,1e-20))
            split=(error>local_tolerance)|~captured
            if depth>=max_depth:unresolved+=int(np.sum(split));split[:]=False
            estimate=sum(len(p) for p in points)+len(l)*9+int(np.sum(split))*8
            if estimate>budget:
                budget_limited=True;unresolved+=int(np.sum(split));split[:]=False
            keep=~split
            if np.any(keep):points.extend([corners[keep].reshape(-1,3),center[keep]])
            if np.any(split):
                child_low=l[split,None,:]+half[split,None,:]*signs[None,:,:]
                new_low.append(child_low.reshape(-1,3));new_high.append((child_low+half[split,None,:]).reshape(-1,3))
        if not new_low:break
        lows=np.concatenate(new_low);highs=np.concatenate(new_high);depth+=1
    checkpoint()
    samples=np.unique(np.round((np.concatenate(points)-lower)/span,12),axis=0)
    samples=lower+samples*span
    if len(samples)>budget*1.6:raise UnsupportedAdaptive('薄层/曲率点数超过预算，回退到连续均匀网格')
    field=program.values(samples)
    if not np.any(field>0):raise UnsupportedAdaptive('八叉树仍未捕获内部采样点，回退到连续均匀网格')
    on_boundary=np.any((np.abs(samples-lower)<size*1e-11)|(np.abs(samples-upper)<size*1e-11),axis=1)
    truncated=bool(np.any(field[on_boundary]>1e-7))
    if truncated:raise UnsupportedAdaptive('栅元触及预览边界，回退到带封口的均匀网格')
    residual=0.;bad_count=0
    for iteration in range(3):
        checkpoint();unit=(samples-lower)/span
        perturbation=1e-6 if minimum_wall is None else min(1e-6,minimum_wall/size*1e-4)
        jitter=np.random.default_rng(12345+iteration).uniform(-1,1,unit.shape)*perturbation
        unit=np.clip(unit+jitter,0,1);samples=lower+unit*span;field=program.values(samples)
        triangulation=Delaunay(unit,qhull_options='Qbb Qc Qz Q12')
        tetra=triangulation.simplices
        determinants=np.linalg.det(unit[tetra[:,1:]]-unit[tetra[:,0,None]])
        valid=np.abs(determinants)>1e-24;tetra=tetra[valid].copy();determinants=determinants[valid]
        reverse=determinants<0;temporary=tetra[reverse,1].copy();tetra[reverse,1]=tetra[reverse,2];tetra[reverse,2]=temporary
        grid=pv.UnstructuredGrid(np.c_[np.full(len(tetra),4),tetra].ravel(),np.full(len(tetra),10,np.uint8),samples+origin)
        grid.point_data['adaptive_field']=field
        from vtkmodules.vtkFiltersCore import vtkContourFilter
        contour=vtkContourFilter();contour.SetInputData(grid);contour.SetValue(0,size*1e-11)
        contour.SetOutputPointsPrecision(1);contour.ComputeNormalsOff();contour.Update()
        mesh=surface_only(pv.wrap(contour.GetOutput()).triangulate().clean(tolerance=0.))
        if not mesh.n_points:raise UnsupportedAdaptive('四面体等值面为空，回退均匀网格')
        centers=mesh.points[mesh.faces.reshape(-1,4)[:,1:]].mean(axis=1)-origin
        value,ids=program.values(centers,True);grad=program.gradient(centers,ids);norm=np.maximum(np.linalg.norm(grad,axis=1),1e-12)
        distance=np.abs(value)/norm;residual=float(np.max(distance));bad=np.flatnonzero(distance>tolerance*2);bad_count=len(bad)
        if not len(bad) or iteration==2:break
        remaining=(budget-len(samples))//3
        if remaining<=0:budget_limited=True;break
        chosen=bad[np.argsort(distance[bad])[-min(remaining,2000):]]
        projection=centers[chosen]-value[chosen,None]*grad[chosen]/(norm[chosen,None]**2)
        normal=grad[chosen]/norm[chosen,None]
        extra=np.concatenate([projection,projection+normal*tolerance*.2,projection-normal*tolerance*.2])
        extra=extra[np.all(extra>lower,axis=1)&np.all(extra<upper,axis=1)]
        samples=np.unique(np.round((np.concatenate([samples,extra])-lower)/span,12),axis=0)*span+lower
        field=program.values(samples)
    if not mesh.is_manifold:
        from topology_repair import split_touching_sheets
        repaired=split_touching_sheets(mesh)
        if repaired is None:
            error=UnsupportedAdaptive('等值面未闭合，回退到连续均匀网格');error.mesh=mesh;raise error
        mesh=repaired
    stats=dict(method='adaptive_octree_tetrahedra',sample_points=len(samples),visited_octree_nodes=node_count,
        max_depth=depth,point_budget=budget,budget_limited=budget_limited,unresolved_nodes=unresolved,
        thin_layer_seed_points=thin_seeds,estimated_min_wall=minimum_wall,target_error=tolerance,
        sampled_max_error=residual,triangles_over_error_target=bad_count,seconds=time.perf_counter()-begin)
    mesh.field_data['adaptive_stats_json']=[json.dumps(stats)]
    return mesh,truncated
