"""One background solid-cut batch and one replaceable request per viewport."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import numpy as np
from PySide6 import QtCore
from vtkmodules.vtkCommonDataModel import vtkPlane, vtkPlaneCollection

from solid_section import SectionCache, clip_solid, crossing_planes


IDENTITY = np.eye(4)
IDENTITY_BYTES = IDENTITY.tobytes()


def instance_mesh(cid, source, matrix, planes, cache=None):
    mesh = clip_solid(source, matrix, planes, cache)
    if not mesh.GetFieldData().HasArray('mcnp_instance_id'):
        if mesh is source:
            mesh = mesh.copy(deep=False)
        mesh.field_data['mcnp_instance_id'] = [cid]
    return mesh


def _cut_batch(requests, cancelled, surfaces):
    result = {}
    for cid, (key, source, matrix, planes) in requests.items():
        if cancelled.is_set():
            break
        result[cid] = key, instance_mesh(cid, source, matrix, planes, surfaces)
    return result


class ClipController:
    """The GUI owns mappers, timers and result installation; the worker owns its VTK filters."""
    def __init__(self, window):
        self.window = window
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='solid-cut')
        self.surfaces = SectionCache(private_inputs=True)
        self.future = None
        self.cancelled = None
        self.wanted = {}
        self.running = {}
        self.world_meshes = {}
        self.poll = QtCore.QTimer(window)
        self.poll.setInterval(16)
        self.poll.timeout.connect(self._collect)
        self.base_scene = False
        self.preview = False
        self.failure = None
        self.closed = False
        self.mapper_planes = vtkPlaneCollection()

    def cancel(self):
        self.wanted = {}
        self.failure = None
        if self.cancelled is not None:
            self.cancelled.set()

    def new_model(self):
        self.cancel()
        self.world_meshes.clear()
        self.surfaces = SectionCache(private_inputs=True)
        self.base_scene = False

    def close(self):
        self.closed = True
        self.cancel()
        self.poll.stop()
        self.pool.shutdown(wait=False, cancel_futures=True)

    def _submit(self, requests):
        self.wanted = requests
        keys = {cid: entry[0] for cid, entry in requests.items()}
        if self.future is not None:
            if keys != self.running:
                self.cancelled.set()
            return
        if not keys or keys == self.failure:
            return
        self.running = keys
        self.cancelled = Event()
        self.future = self.pool.submit(_cut_batch, requests, self.cancelled, self.surfaces)
        self.window.statusBar().showMessage('正在生成精确剖切面…')
        self.poll.start()

    def _collect(self):
        if self.future is None or not self.future.done():
            return
        current = bool(self.wanted)
        try:
            results = self.future.result()
        except Exception as error:
            if not self.cancelled.is_set():
                from diagnostics import failure
                failure('三维剖切计算失败')
                self.failure = self.running
                self.window._after_clip = None
                self.window.statusBar().showMessage(f'当前显示剖切预览，精确切面计算失败：{error}。可单击模型重试或清除剖切。')
            results = {}
        # Source identity, MTime, placement and effective planes all belong to the key.
        for cid, (key, mesh) in results.items():
            if cid in self.wanted and self.wanted[cid][0] == key:
                self.window._clip_cache[cid] = key, mesh
        self.future = self.cancelled = None
        self.poll.stop()
        if current and not self.closed and not self.window.busy():
            self.window.refresh()

    def _world_mesh(self, cid, source, matrix, matrix_bytes):
        key = id(source), source.GetMTime(), matrix_bytes
        old = self.world_meshes.get(cid)
        if old is None or old[0] != key:
            mesh = instance_mesh(cid, source, matrix, ())
            self.world_meshes[cid] = key, mesh
        return self.world_meshes[cid][1]

    def scene(self, checked, use_overview, planes, preview_only):
        window = self.window
        meshes, navigation, requests = {}, {}, {}
        for hidden in self.world_meshes.keys() - checked:
            del self.world_meshes[hidden]
        for hidden in window._clip_cache.keys() - checked:
            del window._clip_cache[hidden]
        simplified = set()
        for cid in checked:
            source = window.meshes[cid]
            matrix = window.transforms.get(cid, IDENTITY)
            matrix_bytes = matrix.tobytes()
            matrix = None if matrix_bytes == IDENTITY_BYTES else matrix
            proxy = (getattr(source, '_navigation_mesh', None)
                     if use_overview and cid != getattr(window, '_detail_cell', None) else None)
            navigation[cid] = self._world_mesh(cid, proxy if proxy is not None else source, matrix, matrix_bytes)
            if proxy is not None:
                simplified.add(cid)
            if preview_only:
                continue
            active = crossing_planes(source.GetBounds(), matrix, planes) if planes else ()
            if active is None:
                continue
            if not active:
                meshes[cid] = navigation[cid]
                continue
            key = id(source), source.GetMTime(), matrix_bytes, active
            old = window._clip_cache.get(cid)
            if old is not None and old[0] == key:
                if old[1].n_points:
                    meshes[cid] = old[1]
            else:
                requests[cid] = key, source, matrix.copy() if matrix is not None else None, active
        self._submit(requests)
        self.preview = bool(planes and (preview_only or requests))
        self.base_scene = self.preview or not planes
        if self.preview:
            return navigation, len(simplified)
        count = sum(cid in simplified and meshes[cid] is navigation[cid] for cid in meshes)
        return meshes, count

    def apply_mapper_planes(self, planes):
        collection = self.mapper_planes
        if collection.GetNumberOfItems() != len(planes):
            collection.RemoveAllItems()
            for _ in planes:
                collection.AddItem(vtkPlane())
        for index, (axis, value, reverse) in enumerate(planes):
            normal = [0., 0., 0.]
            origin = [0., 0., 0.]
            normal[axis] = -1. if reverse else 1.
            origin[axis] = value
            plane = collection.GetItem(index)
            plane.SetNormal(normal)
            plane.SetOrigin(origin)
        collection.Modified()
        for actor in self.window.render_actors:
            mapper = actor.GetMapper()
            if planes:
                mapper.SetClippingPlanes(collection)
            elif mapper.GetNumberOfClippingPlanes():
                mapper.RemoveAllClippingPlanes()
