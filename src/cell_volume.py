"""Volumes of individual placed MCNP cells, evaluated before interactive cuts."""
from copy import copy
from dataclasses import dataclass
from itertools import product
from math import pi

import numpy as np


@dataclass(frozen=True)
class Volume:
    value: float | None
    method: str
    complete: bool = True
    interval: tuple | None = None

    def text(self, matrix):
        scale = abs(np.linalg.det(np.asarray(matrix)[:3, :3]))
        scope = '完整实例' if self.complete else '当前采样范围内'
        if self.value is None:
            line = f'栅元体积（{scope}）：{self.method}'
        else:
            line = f'栅元体积（{scope}，{self.method}）：{self.value * scale:.10g} cm³'
        if self.interval is not None:
            low, high = self.interval
            line += f'（几何包络区间 {low * scale:.7g}…{high * scale:.7g} cm³）'
        return line


_SPHERES = {'s', 'so', 'sx', 'sy', 'sz', 'sph'}


def _sphere(surface):
    values = surface.values
    center = np.zeros(3)
    if surface.kind in ('s', 'sph'):
        center[:] = values[:3]
    elif surface.kind != 'so':
        center['xyz'.index(surface.kind[-1])] = values[0]
    if surface.transform is not None:
        center = surface.transform[:3, :3] @ center + surface.transform[:3, 3]
    return center, abs(values[-1])


def _rcc_shell(outer, inner):
    # Compare in the common local frame. World coordinates may lose a small
    # offset when a large TR translation is added to both endpoints.
    first = outer.transform if outer.transform is not None else np.eye(4)
    second = inner.transform if inner.transform is not None else np.eye(4)
    if not np.array_equal(first, second):
        return None
    a, b = np.asarray(outer.values), np.asarray(inner.values)
    height = a[3:6]
    if np.array_equal(height, b[3:6]):
        same_axis_segment = np.array_equal(a[:3], b[:3])
    elif np.array_equal(height, -b[3:6]):
        # Prove that b starts at the far end of a, including when a rounded
        # floating-point sum would make different endpoints appear identical.
        from fractions import Fraction
        same_axis_segment = all(Fraction(x)+Fraction(h) == Fraction(y)
                                for x, h, y in zip(a[:3], height, b[:3]))
    else:
        return None
    if not same_axis_segment:
        return None
    radius, bore = a[6], b[6]
    value = pi * max(radius-bore, 0.) * (radius+bore) * np.linalg.norm(height)
    return Volume(float(value), '几何公式') if np.isfinite(value) else None


def primitive_volume(model, cid):
    item = model.scene[cid]
    if item.error or len(item.chain) != 1:
        return None
    tree = model.cells[item.source].tree
    if tree[0] == 'and' and all(child[0] == 'surface' for child in tree[1:]):
        neg, pos = sorted(child[1] for child in tree[1:])
        if neg < 0 < pos:
            outer, inner = model.surfaces[-neg], model.surfaces[pos]
            if outer.kind == inner.kind == 'rcc':
                return _rcc_shell(outer, inner)
            if outer.kind in _SPHERES and inner.kind in _SPHERES:
                c, r = _sphere(outer)
                d, s = _sphere(inner)
                if r >= s and np.linalg.norm(c - d) <= r - s:
                    # Difference of cubes in factored form for very thin walls.
                    return Volume(4*pi/3 * (r-s) * (r*r+r*s+s*s), '几何公式')
    if tree[0] != 'surface' or tree[1] >= 0:
        return None
    surface = model.surfaces[-tree[1]]
    k, v = surface.kind, np.asarray(surface.values, dtype=float)
    if k in _SPHERES:
        value = 4*pi/3 * abs(v[-1])**3
    elif k == 'rpp' and np.all(v[1::2] > v[::2]):
        value = np.prod(v[1::2] - v[::2])
    elif k in ('box', 'wed'):
        value = abs(np.linalg.det(v[3:].reshape(3, 3))) / (2 if k == 'wed' else 1)
    elif k == 'rcc':
        value = pi * v[6]**2 * np.linalg.norm(v[3:6])
    elif k == 'trc':
        a, b = v[6:]
        value = pi/3 * (a*a+a*b+b*b) * np.linalg.norm(v[3:6])
    elif k == 'rec':
        value = pi * abs(np.dot(v[3:6], np.cross(v[6:9], v[9:12])))
    elif k in ('tx', 'ty', 'tz') and v[3] >= v[5]:
        value = 2*pi**2 * np.prod(v[3:])
    else:
        return None
    if value > 0 and np.isfinite(value):
        return Volume(float(value), '几何公式')


def _estimate_domain(model, cid, sampling_bounds):
    """Use the full outer enclosure whenever one follows from the CSG."""
    from placement_domain import enclosure
    from automatic_bounds import detailed_box
    from scene_planner import UNBOUNDED, intersect

    box = model.instance_bounds.get(cid, UNBOUNDED)
    if not np.isfinite(box).all():
        box = intersect(box, enclosure(model, cid))
    if not np.isfinite(box).all() and len(model.scene[cid].chain) > 1:
        item = model.scene[cid]
        box = intersect(box, detailed_box(model, item.source, item.chain, global_support=True))
    lo, hi = np.asarray(box, dtype=float)
    if np.any(lo >= hi):
        return None, True
    complete = bool(np.isfinite(box).all())
    # Keep the physical boundary away from the OCCT world box, including
    # dimensions much smaller than a large world-coordinate offset.
    extent = np.subtract(hi, lo)
    pad = np.where(np.isfinite(extent), .02 * extent, 0.)
    for side in (lo, hi):
        pad = np.maximum(pad, 32*np.spacing(np.where(np.isfinite(side), abs(side), 0.)))
    pad = np.maximum(pad, 1e-5)
    lo, hi = lo-pad, hi+pad
    if not complete:
        sampling_bounds = np.asarray(sampling_bounds, dtype=float)
        if sampling_bounds.shape != (6,) or not np.isfinite(sampling_bounds).all() or np.any(sampling_bounds[::2] >= sampling_bounds[1::2]):
            raise ValueError('采样范围无效')
        lo = np.maximum(lo, sampling_bounds[::2])
        hi = np.minimum(hi, sampling_bounds[1::2])
    bounds = np.column_stack((lo, hi)).ravel() if np.all(lo < hi) else None
    return bounds, complete


def _cad_volume(model, cid, bounds, checkpoint):
    from analytic_cad import Converter, solids, volume
    from cad_export import verify_shape
    # Supply the enclosing box directly. Display-oriented local_domain can
    # use a tighter numerical crop which is unsuitable for a global volume.
    shape = Converter(model, bounds, checkpoint).convert(cid, _local=True)
    if not solids(shape):
        return None
    value = volume(shape)
    if not np.isfinite(value) or value <= 0:
        return None
    if verify_shape(model, cid, shape, bounds, checkpoint)['points']:
        return value


def _expression_cost(model, cid, limit):
    todo = [model.cells[source].tree for source, _ in model.scene[cid].chain]
    count = 0
    while todo and count <= limit:
        tree = todo.pop()
        count += 1
        if tree[0] == 'cellnot':
            todo.append(model.cells[tree[1]].tree)
        elif tree[0] != 'surface':
            todo.extend(tree[1:])
    return count


def _integrate(model, cid, bounds, complete, checkpoint):
    """Enclose the integral with interval arithmetic; sample only mixed boxes."""
    from csg_intervals import SceneBounds

    lo, hi = bounds[::2], bounds[1::2]
    half = (hi-lo)/2
    centers = (lo+half)[None, :]
    box_volume = float(np.prod(hi-lo))
    offsets = np.array(list(product((-1, 1), repeat=3)))
    field = SceneBounds(model, cid)
    inside = 0.
    for depth in range(12):
        remaining = []
        for start in range(0, len(centers), 1024):
            checkpoint()
            chunk = centers[start:start+1024]
            (low, high), _ = field.intervals(chunk, np.broadcast_to(half, chunk.shape))
            if not np.isfinite([low, high]).all():
                raise ValueError('区间计算出现非有限值')
            inside += np.count_nonzero(low > 0) * box_volume
            remaining.append(chunk[(low <= 0) & (high >= 0)])
        centers = np.concatenate(remaining)
        if not len(centers):
            return Volume(inside, 'CSG 区间积分', complete)
        if len(centers)*8 > 32768 or depth == 11:
            break
        half = half/2
        box_volume /= 8
        centers = (centers[:, None, :] + offsets*half).reshape(-1, 3)

    # The conservative geometric bounds remain valid even when all samples
    # miss a small component. A zero hit count is never an emptiness proof.
    unresolved = len(centers) * box_volume
    interval = (inside, inside+unresolved)
    rng = np.random.default_rng(5501)
    draws = 32
    hits = 0
    for start in range(0, len(centers), 128):
        checkpoint()
        chunk = centers[start:start+128]
        offsets = rng.uniform(-1, 1, (len(chunk), draws, 3))
        points = (chunk[:, None, :] + offsets*half).reshape(-1, 3)
        hits += np.count_nonzero(model.evaluate(cid, points))
    if inside == 0 and hits < 32:
        return Volume(None, '采样未能可靠分辨实体', complete, interval)
    return Volume(inside + hits * box_volume/draws, 'CSG 分层采样估算', complete, interval)


def estimate_volume(model, cid, sampling_bounds, checkpoint=lambda: None):
    """All expensive operations are on demand. No display mesh is required."""
    checkpoint()
    direct = primitive_volume(model, cid)
    if direct is not None:
        return direct
    if model.scene[cid].error:
        return Volume(None, '栅元几何定义无效')
    # The installed Model may still refer to the QThread that loaded it.
    # Bounds evaluation must use this task's checkpoint and private memo.
    model = copy(model)
    model._checkpoint = checkpoint
    model._global_definition_boxes = {}
    bounds, complete = _estimate_domain(model, cid, sampling_bounds)
    if bounds is None:
        return Volume(0., '几何包络无体积交集', complete)
    # Large Boolean trees can spend minutes inside a single native boolean.
    # Interval integration supports arbitrarily large expressions in batches.
    if _expression_cost(model, cid, 120) <= 120:
        try:
            value = _cad_volume(model, cid, bounds, checkpoint)
            if value is not None:
                return Volume(value, 'CSG 曲面积分', complete)
        except (InterruptedError, MemoryError):
            raise
        except Exception:
            pass
    checkpoint()
    return _integrate(model, cid, bounds, complete, checkpoint)
