"""Conservative hierarchy assembly: definition bounds once, clip before expansion."""
import numpy as np
from geometry import GeometryError
UNBOUNDED=(np.full(3,-np.inf),np.full(3,np.inf))

def intersect(a,b):return np.maximum(a[0],b[0]),np.minimum(a[1],b[1])
def empty(box):return bool(np.any(box[0]>box[1]+1e-8))
def transformed(box,matrix):
    lo=np.array(matrix[:3,3],float);hi=lo.copy()
    for i in range(3):
        for j in range(3):
            k=matrix[i,j]
            if k==0:continue
            lo[i]+=k*box[0 if k>0 else 1][j];hi[i]+=k*box[1 if k>0 else 0][j]
    return lo,hi

def definition_box(model,cid,stack=()):
    memo=model._definition_boxes
    if cid in memo:return memo[cid]
    if cid in stack or model.cells[cid].error:return UNBOUNDED
    from advanced import necessary_halfspaces,positive_constraints
    def expr(tree,neg=False):
        op=tree[0]
        if op=='surface':
            ref=-tree[1] if neg else tree[1]
            if ref in model._surface_boxes:return model._surface_boxes[ref]
            surface=model.surfaces.get(abs(ref))
            if surface is None:return UNBOUNDED
            from macrobody import primitive_box
            direct=primitive_box(surface,ref,legacy_arb=getattr(model,'assembly_version',51)<51)
            if direct is not None:model._surface_boxes[ref]=direct;return direct
            if surface.kind=='gq':return UNBOUNDED  # finite preview supports cannot prune a universe globally
            planes,_=necessary_halfspaces(surface,ref);lo=np.full(3,-np.inf);hi=-lo
            for row in planes:
                n=np.asarray(row[:3]);nonzero=np.flatnonzero(n!=0)
                if len(nonzero)==1:
                    a=nonzero[0];bound=-row[3]/n[a]
                    if n[a]>0:hi[a]=min(hi[a],bound)
                    else:lo[a]=max(lo[a],bound)
            value=(lo,hi);model._surface_boxes[ref]=value;return value
        if op=='not':return expr(tree[1],not neg)
        if op=='cellnot':
            if neg:return transformed(definition_box(model,tree[1],stack+(cid,)),model.meta[tree[1]]['cellmatrix'])
            return UNBOUNDED
        a,b=expr(tree[1],neg),expr(tree[2],neg)
        return intersect(a,b) if (op=='and')!=neg else (np.minimum(a[0],b[0]),np.maximum(a[1],b[1]))
    box=expr(model.cells[cid].tree)
    memo[cid]=box;return box

def assemble(model,prune):
    from advanced import Instance
    model._definition_boxes={};model._surface_boxes={};model.instance_bounds={}
    stats=dict(candidate_instances=0,pruned_instances=0,pruned_containers=0)
    counts={}
    def leaf_count(u,seen=()):
        model._checkpoint()
        if u in seen:raise GeometryError(f'FILL 循环：{seen} → {u}')
        if u in counts:return counts[u]
        if u not in model.universes:raise GeometryError(f'FILL 引用了未定义的 universe {u}')
        total=0
        for cid in model.universes[u]:
            model._checkpoint()
            meta=model.meta[cid]
            if meta.get('lattice'):
                counts[u]=None
                return None
            value=leaf_count(meta['fill'],seen+(u,)) if meta['fill'] is not None and not model.cells[cid].error else 1
            if value is None:
                counts[u]=None
                return None
            total+=value
        counts[u]=total
        return total
    def add(cid,chain,path,box,force_instance=False):
        c=model.cells[cid];key=cid if len(chain)==1 and not force_instance else model._next
        if len(chain)>1 or force_instance:model._next+=1
        stats['candidate_instances']+=1
        if prune and empty(box):stats['pruned_instances']+=1;return
        model.scene[key]=Instance(key,cid,c.material,c.density,c.expression,c.tree,c.error,c.parameters,chain,path)
        model.instance_bounds[key]=box
        if key!=cid:model.instances[key]=model.scene[key]
    def walk(u,ancestors,world,path,seen,parent_box):
        model._checkpoint()
        if u in seen:raise GeometryError(f'FILL 循环：{seen} → {u}')
        if u not in model.universes:raise GeometryError(f'FILL 引用了未定义的 universe {u}')
        for cid in model.universes[u]:
            model._checkpoint();c=model.cells[cid];meta=model.meta[cid];local=world@meta['cellmatrix']
            if meta.get('lattice') and not c.error:
                from lattice import placements
                for index,translation,target,fill_matrix in placements(model,cid,parent_box,local):
                    placed=local@translation;box=intersect(parent_box,transformed(definition_box(model,cid),placed));chain=ancestors+((cid,placed),)
                    p=path+(f'{cid}[{index[0]},{index[1]},{index[2]}]',)
                    if target==meta['u']:add(cid,chain,' / '.join(map(str,p)),box,True)
                    elif target!=0:walk(target,chain,placed@fill_matrix,p,seen+(u,),box)
                continue
            box=intersect(parent_box,transformed(definition_box(model,cid),local)) if prune else UNBOUNDED
            chain=ancestors+((cid,local),)
            if meta['fill'] is not None and not c.error:
                if prune and empty(box):
                    n=leaf_count(meta['fill'],seen+(u,))
                    if n is not None:
                        model._next+=n;stats['candidate_instances']+=n;stats['pruned_instances']+=n;stats['pruned_containers']+=1;continue
                walk(meta['fill'],chain,local@meta['matrix'],path+(cid,),seen+(u,),box)
            else:add(cid,chain,' / '.join(map(str,path+(cid,))),box)
    walk(0,(),np.eye(4),(),(),UNBOUNDED)
    model.assembly_stats=stats
