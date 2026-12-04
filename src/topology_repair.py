"""Separate touching closed sheets without moving vertices or deleting triangles."""
import numpy as np

def split_touching_sheets(mesh):
    import pyvista as pv
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    if not mesh.n_cells or not mesh.is_all_triangles:return None
    faces=mesh.faces.reshape(-1,4)[:,1:];edges=np.sort(faces[:,[[0,1],[1,2],[2,0]]].reshape(-1,2),axis=1)
    _,inverse,counts=np.unique(edges,axis=0,return_inverse=True,return_counts=True)
    if np.any(counts==1) or not np.any(counts>2):return None
    order=np.argsort(inverse,kind='stable');offset=np.r_[0,np.cumsum(counts)];two=np.flatnonzero(counts==2)
    a=order[offset[two]]//3;b=order[offset[two]+1]//3
    graph=coo_matrix((np.ones(len(a)),(a,b)),shape=(len(faces),len(faces)))
    count,labels=connected_components(graph,directed=False)
    if count<2:return None
    pairs=np.column_stack([np.repeat(labels,3),faces.ravel()]);unique,remapped=np.unique(pairs,axis=0,return_inverse=True)
    result=pv.PolyData(mesh.points[unique[:,1]],np.c_[np.full(len(faces),3),remapped.reshape(-1,3)].ravel())
    if not result.is_manifold:return None
    result.field_data['topology_sheet_components']=[count]
    return result
