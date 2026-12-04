"""Analytic fallback for small Boolean cells whose features evade spatial sampling."""
import json
import numpy as np


def triangulate(solid,deflection):
    import pyvista as pv
    from OCP.BRep import BRep_Tool
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.TopAbs import TopAbs_FACE,TopAbs_REVERSED
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS
    meshing=BRepMesh_IncrementalMesh(solid,deflection,False,.12,False)
    if not meshing.IsDone():return None
    points=[];faces=[]
    it=TopExp_Explorer(solid,TopAbs_FACE)
    while it.More():
        face=TopoDS.Face_s(it.Current());location=TopLoc_Location()
        tri=BRep_Tool.Triangulation_s(face,location)
        if tri is None:return None
        offset=len(points)
        for i in range(1,tri.NbNodes()+1):
            points.append(tri.Node(i).Transformed(location.Transformation()).Coord())
        for i in range(1,tri.NbTriangles()+1):
            a,b,c=tri.Triangle(i).Get()
            if face.Orientation()==TopAbs_REVERSED:b,c=c,b
            faces.extend((3,offset+a-1,offset+b-1,offset+c-1))
        it.Next()
    if not faces:return None
    from adaptive_mesh import surface_only
    return surface_only(pv.PolyData(np.asarray(points),faces).clean(tolerance=1e-9,absolute=True))


def recover_cad(model,cid,window,requested,resolution,checkpoint):
    from analytic_cad import Converter,solids,volume
    from cad_export import verify_shape
    from windowed_geometry import interior_witness
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    cell=model.scene[cid]
    if sum(len(model.cells[s].expression) for s,_ in cell.chain)>1600:return None,''
    pad=np.maximum((window[1::2]-window[::2])*.015,1e-4)
    lo=np.maximum(window[::2]-pad,requested[::2]);hi=np.minimum(window[1::2]+pad,requested[1::2])
    bounds=np.column_stack((lo,hi)).ravel()
    try:
        shape=Converter(model,bounds,checkpoint).convert(cid,True)
        parts=solids(shape)
        verify_shape(model,cid,shape,bounds,checkpoint)
        if not parts:return None,'cad_no_solid'
        meshes=[];witnesses=[];volumes=[]
        for solid in parts:
            checkpoint()
            mass=volume(solid);area=GProp_GProps()
            BRepGProp.SurfaceProperties_s(solid,area)
            if min(mass,area.Mass())<=0:return None,''
            # V/A tracks the small thickness even for a long, fine sliver.
            tolerance=max(1e-8,min(np.min(hi-lo)/resolution/4,mass/area.Mass()/16))
            mesh=triangulate(solid,tolerance)
            if mesh is None or not mesh.n_cells or not mesh.is_manifold:return None,''
            if abs(mesh.volume-mass)>mass*.01:return None,''
            if not interior_witness(mesh,model,cid,lo,hi):return None,''
            meshes.append(mesh);witnesses.append(mesh.field_data['csg_interior_witness'][0]);volumes.append(mass)
        result=meshes[0] if len(meshes)==1 else meshes[0].merge(meshes[1:],merge_points=False)
        result.field_data['csg_interior_witness']=np.array(witnesses[:1])
        result.field_data['component_witnesses']=np.array(witnesses)
        result.field_data['adaptive_stats_json']=[json.dumps(dict(method='analytic_cad_recovery',resolution=resolution,
                                        cad_components=len(parts),cad_volume_cm3=sum(volumes)))]
        return result,''
    except (InterruptedError,MemoryError):raise
    except (RuntimeError,ValueError,ArithmeticError):return None,''
