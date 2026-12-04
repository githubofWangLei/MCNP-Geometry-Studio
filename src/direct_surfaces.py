"""Closed analytic surface meshes for provable primitive/intersection cases."""
import json
import numpy as np

def intersection_leaves(program):
    def visit(index,sign=1):
        op,a,b=program.nodes[index]
        if op=='leaf':return {a:sign}
        if op=='neg':return visit(a,-sign)
        if (op,sign) not in (('min',1),('max',-1)):return None
        left,right=visit(a,sign),visit(b,sign)
        if left is None or right is None:return None
        if any(k in left and left[k]!=v for k,v in right.items()):return None
        return left|right
    return visit(program.root)

def analytic_ellipsoids(program,lo,hi,resolution):
    """Positive definite quadrics, optionally concentric homothetic shells."""
    import pyvista as pv
    if program.nonlinear:return None
    leaves=intersection_leaves(program)
    if not leaves or len(leaves)>2:return None
    outer=[i for i,s in leaves.items() if s==-1];inner=[i for i,s in leaves.items() if s==1]
    if len(outer)!=1 or len(inner)>1:return None
    shapes={}
    for i in leaves:
        q,b,c=program.polys[i];eigen,basis=np.linalg.eigh(q)
        if eigen.min()<=eigen.max()*1e-13:return None
        center=-.5*np.linalg.solve(q,b);level=center@q@center-c
        if level<=0:return None
        shapes[i]=(center,q/level,basis@np.diag(np.sqrt(level/eigen)))
    center,metric,matrix=shapes[outer[0]]
    # Existing sphere fast path has its own stable tessellation.
    if np.allclose(metric,np.eye(3)*np.trace(metric)/3,rtol=1e-10,atol=0):return None
    ratio=None
    if inner:
        inner_center,inner_metric,_=shapes[inner[0]];factor=np.sum(inner_metric*metric)/np.sum(metric*metric)
        if factor<=1 or not np.allclose(inner_center,center,rtol=0,atol=1e-11) or not np.allclose(inner_metric,metric*factor,rtol=1e-12,atol=0):return None
        ratio=1/np.sqrt(factor)
    center=center+program.origin;extent=np.linalg.norm(matrix,axis=1)
    if np.any(center-extent<lo) or np.any(center+extent>hi):return None
    unit=pv.Sphere(radius=1,theta_resolution=max(32,resolution),phi_resolution=max(24,resolution//2))
    points=np.asarray(unit.points,dtype=float)@matrix.T+center;faces=unit.faces.reshape(-1,4)[:,1:].copy()
    if np.linalg.det(matrix)<0:faces=faces[:,::-1]
    if ratio is not None:
        inner_points=(points-center)*ratio+center;faces=np.concatenate([faces,faces[:,::-1]+len(points)]);points=np.concatenate([points,inner_points])
    mesh=pv.PolyData(points,np.c_[np.full(len(faces),3),faces].ravel())
    if not mesh.is_manifold:return None
    mesh.field_data['adaptive_stats_json']=[json.dumps(dict(method='analytic_ellipsoid_shell' if ratio is not None else 'analytic_ellipsoid',
        sample_points=mesh.n_points,budget_limited=False,unresolved_nodes=0,target_error=float(np.linalg.norm(matrix,2)*(1-np.cos(np.pi/max(24,resolution//2))))))]
    return mesh,False

def analytic_tori(program,lo,hi,resolution):
    import pyvista as pv
    leaves=intersection_leaves(program)
    if not leaves or len(leaves) not in (1,2) or any(i not in program.nonlinear for i in leaves):return None
    outer=[i for i,s in leaves.items() if s==-1];inner=[i for i,s in leaves.items() if s==1]
    if len(outer)!=1 or len(inner)>1:return None
    primitive=program.nonlinear[outer[0]]
    if primitive.values[3]<=primitive.values[5]:return None # self-intersecting spindle tori use the general path
    if inner:
        other=program.nonlinear[inner[0]]
        if other.kind!=primitive.kind or not np.array_equal(other.matrix,primitive.matrix) or not np.array_equal(other.values[:4],primitive.values[:4]):return None
        if not np.all(other.values[4:]<primitive.values[4:]):return None
    # Match the surface density of a local volume grid without sampling its interior.
    # The two angles must both resolve curvature, including very thin torus shells.
    nu=max(64,int(resolution)*3);nv=max(48,int(resolution)*2)
    a=np.arange(nu*nv).reshape(nu,nv);b=np.roll(a,-1,axis=0);c=np.roll(b,-1,axis=1);d=np.roll(a,-1,axis=1)
    faces=np.concatenate([np.stack([a,b,c],axis=-1).reshape(-1,3),np.stack([a,c,d],axis=-1).reshape(-1,3)])
    points=primitive.points(nu,nv)
    # The XY parameter basis can be left-handed for the Y axis.
    local_center=primitive.values[:3]@primitive.matrix[:3,:3].T+primitive.matrix[:3,3]
    normals=np.cross(points[faces[:,1]]-points[faces[:,0]],points[faces[:,2]]-points[faces[:,0]])
    centers=points[faces].mean(1)-program.origin;gradient=primitive.value_gradient(centers,True)[1]
    flip=np.einsum('ij,ij->i',normals,gradient)<0;faces[flip]=faces[flip][:,[0,2,1]]
    if np.any(points<lo-1e-8) or np.any(points>hi+1e-8):return None
    if inner:
        points=np.concatenate([points,program.nonlinear[inner[0]].points(nu,nv)])
        faces=np.concatenate([faces,faces[:,[0,2,1]]+nu*nv])
    mesh=pv.PolyData(points,np.c_[np.full(len(faces),3),faces].ravel())
    if not mesh.is_manifold:return None
    stats=dict(method='analytic_curvature_torus_shell' if inner else 'analytic_curvature_torus',
        sample_points=mesh.n_points,budget_limited=False,unresolved_nodes=0,target_error=float((primitive.values[3]+primitive.values[5])*(1-np.cos(np.pi/nu))+max(primitive.values[4:])*(1-np.cos(np.pi/nv))))
    mesh.field_data['adaptive_stats_json']=[json.dumps(stats)];return mesh,False

def analytic_plane_clipped(program,lo,hi,resolution):
    import pyvista as pv
    from vtkmodules.vtkCommonDataModel import vtkPlane,vtkPlaneCollection
    from vtkmodules.vtkFiltersGeneral import vtkClipClosedSurface
    if program.nonlinear:return None
    leaves=intersection_leaves(program)
    if not leaves:return None
    curved=[i for i in leaves if program.qnorm[i]>1e-12];planes=[i for i in leaves if program.qnorm[i]<=1e-12]
    if len(curved)!=1 or not planes or leaves[curved[0]]!=-1:return None
    i=curved[0];q,b,c=program.polys[i];eigen,basis=np.linalg.eigh(q);scale=max(np.max(abs(eigen)),1e-20);positive=eigen>scale*1e-13
    if np.min(eigen)<-scale*1e-13:return None
    if positive.sum() not in (2,3) or not np.allclose(eigen[positive],eigen[positive][0],rtol=1e-12,atol=scale*1e-14):return None
    scalar=eigen[positive][0];center=-.5*np.linalg.pinv(q,rcond=1e-13)@b
    if np.linalg.norm(2*q@center+b)>1e-12*(1+np.linalg.norm(b)):return None
    radius2=(center@q@center-c)/scalar
    if radius2<=0:return None
    radius=np.sqrt(radius2);center+=program.origin
    if positive.sum()==3:mesh=pv.Sphere(radius=radius,center=center,theta_resolution=resolution,phi_resolution=max(24,resolution//2))
    else:
        axis=basis[:,~positive][:,0];corners=np.array([[x,y,z] for x in [lo[0],hi[0]] for y in [lo[1],hi[1]] for z in [lo[2],hi[2]]])
        values=(corners-center)@axis;a=values.min();z=values.max();padding=max(z-a,1)*.01
        mesh=pv.Cylinder(center=center+axis*(a+z)/2,direction=axis,radius=radius,height=z-a+2*padding,resolution=resolution,capping=True).triangulate()
    collection=vtkPlaneCollection()
    for index in planes:
        normal=program.b[index]*leaves[index];constant=program.c[index]*leaves[index]-normal@program.origin
        length=np.linalg.norm(normal)
        if not length:return None
        plane=vtkPlane();plane.SetNormal(normal/length);plane.SetOrigin(-constant*normal/(length*length));collection.AddItem(plane)
    clip=vtkClipClosedSurface();clip.SetInputData(mesh);clip.SetClippingPlanes(collection);clip.SetGenerateFaces(True);clip.SetTolerance(max(np.linalg.norm(np.array(hi)-lo),1)*1e-10);clip.Update()
    result=pv.wrap(clip.GetOutput()).triangulate()
    if not result.n_cells or not result.is_manifold:return None
    if np.any(result.points<np.asarray(lo)-1e-6) or np.any(result.points>np.asarray(hi)+1e-6):return None
    # Check all planar halfspaces; this also verifies the clipping-plane sense.
    for index in planes:
        residual=(result.points-program.origin)@program.b[index]+program.c[index]
        if np.min(residual*leaves[index])<-1e-6:return None
    result.field_data['adaptive_stats_json']=[json.dumps(dict(method='analytic_surface_plane_clip',sample_points=result.n_points,budget_limited=False,unresolved_nodes=0,target_error=float(radius*(1-np.cos(np.pi/max(24,resolution//2))))))]
    return result,False
