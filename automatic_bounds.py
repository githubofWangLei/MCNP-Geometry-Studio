"""World-space display bounds from the complete CSG, without a preset crop.

Fast primitive AABBs remain the first path. Unbounded AABBs are refined by
linear outer enclosures of Boolean branches. These enclosures are used only
for choosing a display domain, never as a new empty-cell/pruning proof.
"""
import numpy as np
from scene_planner import UNBOUNDED, intersect, transformed

BRANCH_LIMIT = 32


def _box_planes(box):
    rows = []
    for axis in range(3):
        for value, sign in ((box[0][axis], -1), (box[1][axis], 1)):
            if np.isfinite(value):
                rows.append(np.r_[np.eye(3)[axis]*sign, -value*sign])
    return rows


def _enclose(rows, checkpoint):
    """Six support LPs; failure/unboundedness retains infinity, not emptiness."""
    from linear_program import linprog
    if not rows:
        return UNBOUNDED
    rows = np.asarray(rows, float)
    lengths = np.linalg.norm(rows[:, :3], axis=1)
    rows = rows[lengths > 0] / lengths[lengths > 0, None]
    if not len(rows) or not np.isfinite(rows).all():
        return UNBOUNDED
    rows = np.unique(rows, axis=0)
    lo, hi = np.full(3, -np.inf), np.full(3, np.inf)
    # Most primitive branches need no numerical solver.
    if np.all(np.count_nonzero(rows[:, :3], axis=1) == 1):
        for row in rows:
            axis = np.flatnonzero(row[:3])[0]
            value = -row[3]/row[axis]
            if row[axis] > 0: hi[axis] = min(hi[axis], value)
            else: lo[axis] = max(lo[axis], value)
    else:
        for axis in range(3):
            for sign in (1, -1):
                checkpoint()
                result = linprog(np.eye(3)[axis]*sign, A_ub=rows[:, :3],
                                 b_ub=-rows[:, 3], bounds=[(None, None)]*3,
                                 method='highs')
                if result.success:
                    # Outward slack rather than using a rounded optimum as a cut.
                    value = result.x[axis]
                    slack = 1e-7 * max(1., abs(value))
                    if sign == 1: lo[axis] = value - slack
                    else: hi[axis] = value + slack
    return (lo, hi) if np.all(lo <= hi) else UNBOUNDED


def detailed_box(model, cid, chain=None, work=None, global_support=False):
    """Cache in definition coordinates so FILL/TRCL instances reuse the work."""
    cache_name = '_global_definition_boxes' if global_support else '_display_definition_boxes'
    cache = getattr(model,cache_name,None)
    if cache is None:
        cache = {}
        setattr(model,cache_name,cache)
    key = cid if chain is None else tuple((source, matrix.tobytes()) for source, matrix in chain)
    if key in cache:
        return cache[key]
    from advanced import necessary_halfspaces
    enclosure_cache,surface_cache=({}, {}) if work is None else work

    def project(rows):
        # Identical constraints occur in sibling universes and Boolean branches.
        # For parallel constraints only the tightest offset can affect this LP.
        unique={}
        for row in rows:
            normal=tuple(row[:3]);unique[normal]=max(unique.get(normal,-np.inf),row[3])
        signature=tuple(sorted((*n,d) for n,d in unique.items()))
        if signature not in enclosure_cache:
            if len(enclosure_cache)>=2048:enclosure_cache.clear()
            if global_support:
                from placement_domain import contract
                enclosure_cache[signature]=contract(signature)
            else:
                enclosure_cache[signature]=_enclose(signature,model._checkpoint)
        return enclosure_cache[signature]

    def merge(left, right, intersection):
        size = len(left)*len(right) if intersection else len(left)+len(right)
        if size > BRANCH_LIMIT:
            # Every common direction gives an enclosing half-space for the union.
            # Use the weakest offset across alternatives and keep a single
            # conjunction. This avoids doing six LPs for every partial product.
            def envelope(branches):
                if len(branches)==1:return branches
                common=None
                for rows in branches:
                    supports={}
                    for row in rows:
                        normal=tuple(row[:3])
                        supports[normal]=max(supports.get(normal,-np.inf),row[3])
                    common=supports if common is None else {
                        n:min(d,supports[n]) for n,d in common.items() if n in supports}
                    if not common:break
                return [[np.array((*n,d)) for n,d in common.items()]]
            if not intersection:
                # A union of differently oriented finite bodies may have no
                # shared normals. Project each bounded alternative before
                # collapsing it, so remote components remain in the preview.
                branches=left+right
                return [envelope(branches)[0]+_box_planes(union_boxes(branches))]
            left=envelope(left);right=envelope(right)
        return [a+b for a in left for b in right] if intersection else left+right

    def union_boxes(branches):
        boxes = [project(rows) for rows in branches]
        return np.min([b[0] for b in boxes], axis=0), np.max([b[1] for b in boxes], axis=0)

    def expr(tree, matrix, neg=False, stack=(), common_only=False):
        model._checkpoint()
        op = tree[0]
        if op == 'surface':
            ref = -tree[1] if neg else tree[1]
            surface = model.surfaces[abs(ref)]
            # The older GQ display envelope has a finite radius assumption.
            # It cannot establish a global exclusion.
            if global_support and surface.kind=='gq':
                if common_only:return [[]]
                from placement_domain import quadric_branches
                leaf_key=(ref,matrix.tobytes())
                if leaf_key not in surface_cache:
                    surface_cache[leaf_key]=quadric_branches(surface,ref,matrix)
                return surface_cache[leaf_key]
            if global_support and ref<0 and surface.kind in ('rec','trc','ell'):
                from macrobody import facets
                from advanced import ExtendedSurface
                from placement_domain import quadric_branches
                branches=[[]]
                for kind,values in facets(surface.kind,surface.values):
                    facet=ExtendedSurface(kind,values,surface.transform)
                    if kind=='gq':
                        if not common_only:branches=merge(branches,quadric_branches(facet,-1,matrix),True)
                    else:
                        constraints=[]
                        for row in necessary_halfspaces(facet,-1)[0]:
                            n=matrix[:3,:3]@row[:3]
                            constraints.append(np.r_[n,row[3]-n@matrix[:3,3]])
                        branches=merge(branches,[constraints],True)
                return branches
            if ref < 0 and surface.kind in ('kx','ky','kz','k/x','k/y','k/z') and not common_only:
                index = 4 if '/' in surface.kind else 2
                if len(surface.values) <= index or surface.values[index] == 0:
                    from advanced import ExtendedSurface
                    sheets = []
                    for sheet in (-1, 1):
                        primitive = ExtendedSurface(surface.kind, list(surface.values[:index])+[sheet], surface.transform)
                        rows, _ = necessary_halfspaces(primitive, -1)
                        part = []
                        for row in rows:
                            n = matrix[:3, :3] @ row[:3]
                            part.append(np.r_[n, row[3]-n@matrix[:3,3]])
                        sheets.append(part)
                    return sheets
            leaf_key=(ref,matrix.tobytes())
            if leaf_key in surface_cache:return [surface_cache[leaf_key]]
            rows, _ = necessary_halfspaces(surface, ref)
            output = []
            for row in rows:
                n = matrix[:3, :3] @ row[:3]
                output.append(np.r_[n, row[3] - n @ matrix[:3, 3]])
            if len(surface_cache)>=16384:surface_cache.clear()
            surface_cache[leaf_key]=output
            return [output]
        if op == 'not':
            return expr(tree[1], matrix, not neg, stack, common_only)
        if op == 'cellnot':
            key = tree[1]
            if key in stack or key not in model.cells or model.cells[key].error:
                return [[]]
            return expr(model.cells[key].tree, matrix @ model.meta[key]['cellmatrix'],
                        not neg, stack+(key,), common_only)
        left = expr(tree[1], matrix, neg, stack, common_only)
        right = expr(tree[2], matrix, neg, stack, common_only)
        intersection = (op == 'and') != neg
        if common_only and not intersection:
            shared = {tuple(row) for row in right[0]}
            return [[row for row in left[0] if tuple(row) in shared]]
        return merge(left, right, intersection)

    if model.cells[cid].error:
        return UNBOUNDED
    # A common outer enclosure is sufficient. Avoid distributing thousands of
    # subtractive/union clauses when a container already supplies all six bounds.
    common = []
    for source, matrix in chain or ((cid, np.eye(4)),):
        common.extend(expr(model.cells[source].tree, matrix, stack=(source,), common_only=True)[0])
    quick = project(common)
    if np.isfinite(np.r_[quick[0], quick[1]]).all():
        cache[key] = quick
        return quick
    if global_support and chain is None and model.cells[cid].tree[0]=='or':
        # Project complete alternatives independently. Flattening every branch
        # into a single shared set of normals discards differently oriented caps.
        pending=[model.cells[cid].tree]
        boxes=[]
        while pending:
            tree=pending.pop()
            if tree[0]=='or':pending.extend(tree[1:])
            else:boxes.append(union_boxes(expr(tree,np.eye(4),stack=(cid,))))
        cache[key]=(np.min([b[0] for b in boxes],axis=0),np.max([b[1] for b in boxes],axis=0))
        return cache[key]
    branches = [[]]
    for source, matrix in chain or ((cid, np.eye(4)),):
        branches = merge(branches, expr(model.cells[source].tree, matrix, stack=(source,)), True)
    box = union_boxes(branches)
    cache[key] = box
    return box


def scoped_bounds(model, targets, progress=None):
    """Defer unrelated bounds only for complete, window-independent prototypes."""
    from scene_mesher import SceneMesher
    if not targets or len(targets)==len(model.scene):
        return default_bounds(model,progress)
    boxes=[]
    for cid in targets:
        model._checkpoint()
        box=model.instance_bounds[cid]
        if model.scene[cid].error or not np.isfinite(box).all() or np.any(box[0]>=box[1]):
            return default_bounds(model,progress)
        boxes.append(box)
    lo=np.min([box[0] for box in boxes],axis=0)
    hi=np.max([box[1] for box in boxes],axis=0)
    margin=np.maximum((hi-lo)*.02,1e-3)
    bounds=np.column_stack((lo-margin,hi+margin)).ravel().tolist()
    mesher=SceneMesher(model,bounds,0)
    for cid in targets:
        model._checkpoint()
        if mesher.prototype_key(cid) is None:
            return default_bounds(model,progress)
    model.deferred_scope_ids=frozenset(targets)
    model.deferred_scope_bounds=bounds
    return bounds


def default_bounds(model,progress=None):
    from reconstruction import is_exterior
    boxes = []
    unresolved = []
    pending_disjoint=set()
    work=({}, {})
    total=len(model.instance_bounds)
    for index,(cid, coarse) in enumerate(model.instance_bounds.items()):
        model._checkpoint()
        if progress:progress(index,total,cid)
        if model.scene[cid].error or is_exterior(model.scene[cid], model):
            continue
        box = coarse
        if not np.isfinite(np.r_[box[0], box[1]]).all():
            for source, matrix in model.scene[cid].chain:
                box = intersect(box, transformed(detailed_box(model, source,work=work), matrix))
                if np.isfinite(np.r_[box[0], box[1]]).all():
                    break
            if len(model.scene[cid].chain)>1 and not np.isfinite(np.r_[box[0],box[1]]).all():
                box = intersect(box, detailed_box(model, model.scene[cid].source, model.scene[cid].chain,work))
        if np.any(box[0]>box[1]) or not np.isfinite(box).all():
            from placement_domain import enclosure
            certified=enclosure(model,cid)
            if np.any(certified[0]>certified[1]):
                pending_disjoint.add(cid)
                continue
            combined=intersect(box,certified)
            box=combined if np.all(combined[0]<=combined[1]) else certified
        boxes.append(box)
        if not np.isfinite(np.r_[box[0], box[1]]).all():
            unresolved.append(cid)
    model.globally_disjoint_instances=pending_disjoint
    model.auto_bounds_unresolved = unresolved
    model.auto_bounds_notes = []
    if not boxes:
        return list(model.view_bounds or [-100, 100]*3)
    # Include partial bounds too: a small finite cell must not suppress a remote
    # cell whose enclosure is still unbounded on one axis.
    fallback = np.asarray(model.view_bounds or [-100, 100]*3, float)
    span = np.maximum(fallback[1::2]-fallback[::2], 1.)
    previews = []
    for low, high in boxes:
        # Complete each partial box before taking the union, so that a remote
        # half-bounded instance cannot be masked by another finite instance.
        low_known, high_known = np.isfinite(low), np.isfinite(high)
        lower = np.where(low_known, low, np.where(high_known, high-span, fallback[::2]))
        upper = np.where(high_known, high, np.where(low_known, low+span, fallback[1::2]))
        previews.append((lower, upper))
    lo = np.min([b[0] for b in previews], axis=0)
    hi = np.max([b[1] for b in previews], axis=0)
    hi = np.maximum(hi, lo + 1e-3)
    margin = np.maximum((hi-lo)*.02, 1e-3)
    if unresolved:
        model.auto_bounds_notes.append('自动范围尚未获得完整有限包围盒：'
            + ', '.join(str(cid) for cid in unresolved[:20])
            + (' …' if len(unresolved)>20 else '')
            + '。当前仅显示有限预览范围；范围内为空不表示原始栅元为空，可在采样范围中手动设置。')
    return [value for pair in zip(lo-margin, hi+margin) for value in pair]
