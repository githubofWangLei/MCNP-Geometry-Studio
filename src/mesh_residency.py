"""Keep exact VTK geometry in file-backed pages once a scene exceeds its RAM budget."""
import tempfile
import numpy as np
import pyvista as pv
from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy
from vtkmodules.vtkCommonCore import vtkPoints
from vtkmodules.vtkCommonDataModel import vtkCellArray
from vtkmodules.vtkFiltersCore import vtkBinnedDecimation

MIB = 1024**2
OVERVIEW_TRIANGLES = 6_000_000


class MeshStorageError(RuntimeError):
    """The temporary backing store for exact geometry could not be allocated."""


def overview(mesh):
    """A separate navigation surface. Analysis, state and export own the original."""
    if mesh.n_cells < 6000 or mesh.GetNumberOfPolys() != mesh.n_cells:
        return None
    f = vtkBinnedDecimation()
    f.SetInputData(mesh)
    # More bins along long axes. BinPoints keeps a representative input vertex.
    bounds = np.asarray(mesh.bounds).reshape(3,2)
    span = np.maximum(0., bounds[:,1]-bounds[:,0])
    if not np.any(span):
        return None
    divisions = np.maximum(2, np.ceil(32 * span/span.max())).astype(int)
    f.AutoAdjustNumberOfDivisionsOff()
    f.SetNumberOfDivisions(*divisions)
    f.SetPointGenerationModeToBinPoints()
    f.ProduceCellDataOff()
    f.ProducePointDataOff()
    f.Update()
    result = pv.wrap(f.GetOutput())
    if not (0 < result.n_cells < mesh.n_cells):
        return None
    return result


def file_backed(mesh):
    """Preserve coordinates, connectivity, ordering, attributes and field metadata."""
    if getattr(mesh, '_file_backed_geometry', False) or mesh.GetActualMemorySize() < 64:
        return mesh
    source_points = vtk_to_numpy(mesh.GetPoints().GetData())
    arrays = [source_points]
    cells = []
    for kind in ('Verts','Lines','Polys','Strips'):
        group = getattr(mesh,'Get'+kind)()
        if not group.GetNumberOfCells():
            continue
        offsets = vtk_to_numpy(group.GetOffsetsArray())
        ids = vtk_to_numpy(group.GetConnectivityArray())
        if len(ids) <= np.iinfo(np.int32).max and mesh.n_points <= np.iinfo(np.int32).max:
            offsets = offsets.astype(np.int32,copy=False)
            ids = ids.astype(np.int32,copy=False)
        cells.append((kind,len(arrays)))
        arrays.extend((offsets,ids))
    views = []
    with tempfile.TemporaryFile(prefix='mcnp-mesh-') as file:
        layout = []
        for array in arrays:
            array = np.ascontiguousarray(array)
            file.write(bytes((-file.tell()) % 8))
            layout.append((array.shape,array.dtype,file.tell()))
            file.write(memoryview(array).cast('B'))
        file.flush()
        backing = np.memmap(file, mode='r+', dtype=np.uint8, shape=(file.tell(),))
        for shape,dtype,position in layout:
            views.append(np.ndarray(shape,dtype,buffer=backing,offset=position))
    result = mesh.copy(deep=False)
    points = vtkPoints()
    data = numpy_to_vtk(views[0],deep=False)
    data.SetName(mesh.GetPoints().GetData().GetName())
    points.SetData(data)
    result.SetPoints(points)
    for kind,index in cells:
        group = vtkCellArray()
        group.SetData(numpy_to_vtk(views[index],deep=False),numpy_to_vtk(views[index+1],deep=False))
        getattr(result,'Set'+kind)(group)
    object.__setattr__(result,'_file_backed_geometry',True)
    object.__setattr__(result,'_geometry_mapping',backing)
    object.__setattr__(result,'_navigation_mesh',overview(mesh))
    return result


class MeshResidency:
    def __init__(self,budget=None):
        if budget is None:
            from runtime_health import memory_snapshot
            available=memory_snapshot().get('commit_available',8*1024**3)
            budget=min(256*MIB,max(32*MIB,available//12))
        self.budget=budget
        self.total=0
        self.paging=False

    def add(self,meshes,cid,mesh,checkpoint):
        self.total += mesh.GetActualMemorySize()*1024
        try:
            if self.total > self.budget and not self.paging:
                self.paging = True
                for key in meshes:
                    checkpoint()
                    meshes[key] = file_backed(meshes[key])
            meshes[cid] = file_backed(mesh) if self.paging else mesh
        except OSError as error:
            raise MeshStorageError(
                f'无法暂存完整几何网格，请检查临时目录 {tempfile.gettempdir()} 的可用空间和权限。{error}'
            ) from error

