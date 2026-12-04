"""Atomic VTK/VTP/PLY exchange of the currently selected surface meshes."""
import os,tempfile,json
from pathlib import Path
import numpy as np

def export_mesh(path,kind,records,cancel,progress):
    import pyvista as pv
    from geometry_export import _checkpoint
    path=Path(path);meshes=[]
    for i,r in enumerate(records):
        _checkpoint(cancel);mesh=r['mesh'].copy(deep=True);mesh.points=np.asarray(mesh.points,dtype=float)*10
        for key,value in [('instance_id',r['id']),('source_cell',r['sourceCell']),('material',r['material'])]:mesh.cell_data[key]=np.full(mesh.n_cells,value,dtype=np.int64)
        color=r['color'].lstrip('#');rgb=np.array([int(color[j:j+2],16) for j in (0,2,4)],dtype=np.uint8)
        mesh.point_data['RGB']=np.tile(rgb,(mesh.n_points,1));meshes.append(mesh)
        progress(int(80*(i+1)/len(records)),f'准备 {kind.upper()} · {i+1}/{len(records)}')
    merged=meshes[0].merge(meshes[1:],merge_points=False) if len(meshes)>1 else meshes[0]
    merged.field_data['units']=['mm'];merged.field_data['mcnp_metadata']=[json.dumps([{k:v for k,v in r.items() if k!='mesh'} for r in records],ensure_ascii=False)]
    descriptor,temp=tempfile.mkstemp(prefix='.'+path.stem+'.',suffix='.'+kind,dir=path.parent);os.close(descriptor)
    try:
        _checkpoint(cancel);merged.save(temp,**({'texture':'RGB'} if kind=='ply' else {}));_checkpoint(cancel);os.replace(temp,path)
    finally:
        if os.path.exists(temp):os.unlink(temp)
    return dict(objects=len(records),triangles=merged.n_cells,units='mm',format=kind,note='PLY 保留顶点颜色；VTK/VTP 另含源栅元、实例、材料及元数据。')
