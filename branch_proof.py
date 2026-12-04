"""Prove every Boolean alternative empty; exhausting a budget leaves the result open."""
import copy
from dataclasses import replace
import numpy as np


def branches_empty(model,cid,bounds,checkpoint):
    from advanced import ExtendedSurface
    from windowed_geometry import verified_empty
    from csg_intervals import surface_bounds
    chain=model.scene[cid].chain
    # This proof is a fallback for small unresolved Boolean expressions.
    if sum(len(model.cells[source].expression) for source,_ in chain)>1600:return False
    proxy=copy.copy(model);proxy.surfaces={};ids={}
    low=np.array(bounds[::2]);high=np.array(bounds[1::2])
    center=(low+high)[None,:]/2;half=(high-low)[None,:]/2
    fixed=set()
    def compile_node(tree,frame,neg=False):
        op=tree[0]
        if op=='surface':
            sid=abs(tree[1]);key=(sid,frame.tobytes())
            if key not in ids:
                index=len(ids)+1;ids[key]=index;s=model.surfaces[sid]
                world=frame if s.transform is None else frame@s.transform
                proxy.surfaces[index]=ExtendedSurface(s.kind,s.values,world)
                a,b=surface_bounds(proxy.surfaces[index],center,half)
                tol=1e-9*(1+abs(a[0])+abs(b[0]))
                if a[0]>tol:fixed.add(index)
                if b[0]<-tol:fixed.add(-index)
            return ids[key]*(1 if (tree[1]>0)!=neg else -1)
        if op=='not':return compile_node(tree[1],frame,not neg)
        if op=='cellnot':
            key=tree[1]
            return compile_node(model.cells[key].tree,frame@model.meta[key]['cellmatrix'],not neg)
        join='and' if (op=='and')!=neg else 'or'
        return (join,compile_node(tree[1],frame,neg),compile_node(tree[2],frame,neg))
    nodes=[compile_node(model.cells[source].tree,frame) for source,frame in chain]
    leaf=chain[-1][0]
    proxy.cells=dict(model.cells)
    proxy.scene={cid:replace(model.scene[cid],chain=((leaf,np.eye(4)),))}
    def simplify(tree,facts):
        if isinstance(tree,int):
            if tree in facts:return True
            if -tree in facts:return False
            return tree
        op,x,y=tree
        a=simplify(x,facts);b=simplify(y,facts)
        identity=op=='and'
        if a is (not identity) or b is (not identity):return not identity
        if a is identity:return b
        if b is identity:return a
        if a==b:return a
        return (op,a,b)
    def flatten(tree,op):
        if isinstance(tree,tuple) and tree[0]==op:
            yield from flatten(tree[1],op);yield from flatten(tree[2],op)
        else:yield tree
    def ast(t):
        return ('surface',t) if isinstance(t,int) else (t[0],ast(t[1]),ast(t[2]))
    attempts=0
    def check(todo,required):
        nonlocal attempts
        checkpoint()
        if attempts>=80:return False
        attempts+=1
        while True:
            candidates=[];facts=required|fixed;added=set()
            for tree in todo:
                node=simplify(tree,facts)
                if node is False:return True
                if node is True:continue
                for term in flatten(node,'and'):
                    if isinstance(term,int):added.add(term)
                    else:candidates.append(term)
            if any(-v in facts or -v in added for v in added):return True
            required=required|added;todo=candidates
            if not added:break
        conditions=[ast(t) for t in sorted(required)]+[ast(t) for t in todo]
        if not conditions:return False
        whole=conditions[0]
        for condition in conditions[1:]:whole=('and',whole,condition)
        proxy.cells[leaf]=replace(model.cells[leaf],tree=whole)
        from automatic_bounds import detailed_box
        from empty_proof import prove_empty
        proxy._global_definition_boxes={}
        a,b=detailed_box(proxy,leaf,global_support=True)
        lo=np.maximum(low,a);hi=np.minimum(high,b)
        if np.any(lo>hi):return True
        local=np.column_stack((lo,hi)).ravel()
        if np.all(hi>lo) and verified_empty(proxy,cid,local,checkpoint):return True
        if not todo and np.all(hi>lo):
            return prove_empty(proxy,cid,lo,hi,checkpoint,max_depth=16,max_candidates=32768)
        if not todo:return False
        options=[list(flatten(t,'or')) for t in todo]
        i=min(range(len(todo)),key=lambda n:len(options[n]))
        rest=todo[:i]+todo[i+1:]
        return all(check(rest+[child],required) for child in options[i])
    return check(nodes,set())
