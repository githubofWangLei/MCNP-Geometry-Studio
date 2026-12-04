"""World-space clipping of per-cell surfaces. Closed shells retain solid cut faces."""
from collections import OrderedDict
import weakref

import numpy as np
import pyvista as pv
from vtkmodules.vtkCommonDataModel import vtkPlane, vtkPlaneCollection
from vtkmodules.vtkCommonExecutionModel import vtkAlgorithm
from vtkmodules.vtkCommonTransforms import vtkTransform
from vtkmodules.vtkFiltersCore import vtkOrientPolyData, vtkPolyDataConnectivityFilter
from vtkmodules.vtkFiltersGeneral import vtkClipClosedSurface, vtkTransformPolyDataFilter
from vtkmodules.vtkFiltersModeling import vtkSelectEnclosedPoints


def active_planes(window):
    planes = []
    if window.clip.isChecked():
        planes.append((window.axis.currentIndex(), window.position.value(), window.invert.isChecked()))
    planes.extend((axis, value, reverse) for axis, (enabled, value, reverse)
                  in enumerate(window.clip_state()) if enabled)
    return tuple(planes)


def crossing_planes(bounds, matrix, planes):
    """None means fully removed; an empty tuple means fully retained."""
    if not planes:
        return ()
    box = np.array(bounds, dtype=float).reshape(3, 2)
    if matrix is not None:
        center = matrix[:3, :3] @ box.mean(1) + matrix[:3, 3]
        half = abs(matrix[:3, :3]) @ ((box[:, 1] - box[:, 0]) / 2)
        box = np.column_stack((center-half, center+half))
    active = []
    for axis, value, reverse in planes:
        low, high = box[axis]
        if (reverse and high <= value) or (not reverse and low >= value):
            continue
        if (reverse and low >= value) or (not reverse and high <= value):
            return None
        active.append((axis, value, reverse))
        box[axis, 1 if reverse else 0] = value
    return tuple(active)


def _orient_shells(surface):
    """Orient connected shells outwards, then reverse shells inside an odd number of others."""
    orient = vtkOrientPolyData()
    orient.SetInputData(surface)
    orient.ConsistencyOn()
    orient.AutoOrientNormalsOn()
    orient.NonManifoldTraversalOff()
    orient.Update()
    oriented = pv.wrap(orient.GetOutput())
    components = vtkPolyDataConnectivityFilter()
    components.SetInputData(oriented)
    components.SetExtractionModeToAllRegions()
    components.ColorRegionsOn()
    components.Update()
    count = components.GetNumberOfExtractedRegions()
    if count <= 1:
        return oriented

    labeled = pv.wrap(components.GetOutput())
    faces = labeled.regular_faces
    labels = np.asarray(labeled.point_data['RegionId'])[faces[:, 0]]
    groups = np.split(np.argsort(labels, kind='stable'), np.cumsum(np.bincount(labels))[:-1])
    parts, lows, highs = [], [], []
    for group in groups:
        ids, local_faces = np.unique(faces[group].ravel(), return_inverse=True)
        vertices = labeled.points[ids]
        parts.append(pv.PolyData.from_regular_faces(vertices, local_faces.reshape(-1, 3)))
        lows.append(vertices.min(0))
        highs.append(vertices.max(0))
    lows, highs = np.array(lows), np.array(highs)
    depth = np.zeros(count, dtype=int)
    for i, part in enumerate(parts):
        inside_bounds = np.all(lows >= lows[i], axis=1) & np.all(highs <= highs[i], axis=1)
        inside_bounds[i] = False
        if np.any(inside_bounds):
            selector = vtkSelectEnclosedPoints()
            selector.Initialize(part)
            for child in np.flatnonzero(inside_bounds):
                depth[child] += selector.IsInsideSurface(parts[child].points[0])
            selector.Complete()
    if np.any(depth % 2):
        order = faces.copy()
        flip = (depth[labels] % 2).astype(bool)
        order[flip] = order[flip, ::-1]
        return pv.PolyData.from_regular_faces(labeled.points, order)
    return oriented


def _prepare(source):
    if source.GetNumberOfLines() or source.GetNumberOfVerts() or not source.n_cells:
        return None
    mesh = source if source.is_all_triangles else source.triangulate()
    if mesh.n_open_edges:
        # STL and CAD surfaces may split vertices at sharp edges. Weld exact
        # coincidences only, so a genuinely open surface or thin gap stays open.
        mesh = mesh.clean(tolerance=0., lines_to_points=False, polys_to_lines=False)
        if not mesh.is_all_triangles or mesh.n_open_edges:
            return None
    return _orient_shells(mesh)


class SectionCache:
    """Bound the extra surface data retained while a user moves a cutting plane."""
    def __init__(self, private_inputs=False):
        self.entries = OrderedDict()
        self.kib = 0
        self.private_inputs = private_inputs

    def surface(self, source):
        key = id(source)
        old = self.entries.pop(key, None)
        if old is not None:
            if old[0]() is source and old[1] == source.GetMTime():
                self.entries[key] = old
                return old[2]
            self.kib -= old[3]
        # A background filter gets its own connectivity, links and VTK scratch state.
        # Only immutable coordinates and attributes are read from the scene mesh.
        base = source.copy(deep=True) if self.private_inputs else source
        closed = _prepare(base)
        surface = closed if closed is not None else base if self.private_inputs else None
        result = (surface, closed is not None)
        size = surface.GetActualMemorySize() if surface is not None else 0
        limit = 64 * 1024
        if size <= limit:
            while self.entries and (self.kib + size > limit or len(self.entries) >= 256):
                self.kib -= self.entries.popitem(last=False)[1][3]
            self.entries[key] = (weakref.ref(source), source.GetMTime(), result, size)
            self.kib += size
        return result

    def prepared(self, source):
        surface, closed = self.surface(source)
        return surface if closed else None


def _transformed(mesh, matrix):
    if matrix is None:
        return mesh
    transform = vtkTransform()
    transform.SetMatrix(matrix.ravel())
    apply = vtkTransformPolyDataFilter()
    apply.SetTransform(transform)
    apply.SetInputData(mesh)
    # Transform to a separate data object. In particular, integer input points
    # remain untouched and their rotated output can retain fractional values.
    if not np.issubdtype(mesh.points.dtype, np.floating):
        apply.SetOutputPointsPrecision(vtkAlgorithm.DOUBLE_PRECISION)
    apply.Update()
    return pv.wrap(apply.GetOutput())


def clip_solid(source, matrix, planes, cache=None):
    transform = None if matrix is None or np.array_equal(matrix, np.eye(4)) else matrix
    active = crossing_planes(source.bounds, transform, planes)
    if active is None or not source.n_points:
        return pv.PolyData()
    if not active:
        return _transformed(source, transform)
    if cache is None:
        surface = _prepare(source)
        closed = surface is not None
    else:
        surface, closed = cache.surface(source)
    mesh = _transformed(surface if surface is not None else source, transform)
    if closed and transform is not None and np.linalg.det(transform[:3, :3]) < 0:
        mesh = mesh.flip_faces()
    if closed:
        collection = vtkPlaneCollection()
        for axis, value, reverse in active:
            direction = np.eye(3)[axis]
            plane = vtkPlane()
            plane.SetOrigin(value * direction)
            plane.SetNormal(-direction if reverse else direction)
            collection.AddItem(plane)
        clip = vtkClipClosedSurface()
        clip.SetInputData(mesh)
        clip.SetClippingPlanes(collection)
        clip.SetGenerateFaces(True)
        clip.SetTolerance(max(mesh.length * 1e-12, np.finfo(float).tiny))
        clip.Update()
        result = pv.wrap(clip.GetOutput())
        if not result.n_cells or not result.n_open_edges:
            result.field_data.update(source.field_data)
            return result
    # Preserve genuine open surfaces, and retain the original clipped shells
    # if VTK cannot triangulate a particular cap as a closed manifold.
    for axis, value, reverse in active:
        direction = np.eye(3)[axis]
        mesh = mesh.clip(normal=direction, origin=direction*value, invert=reverse)
        if not mesh.n_cells:
            break
    mesh.field_data.update(source.field_data)
    return mesh
