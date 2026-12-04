"""Reusable local prototypes for repeated cells whose ancestors fully contain them."""
import copy
from dataclasses import replace
from collections import OrderedDict
import numpy as np
from advanced import build_mesh,positive_constraints,necessary_halfspaces
from scene_planner import definition_box,transformed

class SceneMesher:
    def __init__(self,model,bounds,resolution):
        self.model=model;self.bounds=bounds;self.resolution=resolution;self.prototypes=OrderedDict();self.reused=0;self._prototype_keys={}
        self._prototype_kib=0
        from collections import Counter
        self.uses=Counter(model.cells[item.source].tree for item in model.scene.values() if item.tree is not None)
    def prototype_key(self,cid):
        if cid in self._prototype_keys:return self._prototype_keys[cid]
        model=self.model;item=model.scene[cid];local_box=definition_box(model,item.source);matrix=item.chain[-1][1]
        eligible=np.isfinite(np.r_[local_box[0],local_box[1]]).all() and np.all(local_box[0]<local_box[1])
        if eligible:
            world_box=transformed(local_box,matrix);lo,hi=world_box;center=(lo+hi)/2;half=(hi-lo)/2
            eligible=np.all(lo>=np.array(self.bounds[::2])) and np.all(hi<=np.array(self.bounds[1::2]))
            for source,parent_matrix in item.chain[:-1]:
                if not eligible:break
                def convex(t):return t[0]=='surface' or (t[0]=='and' and convex(t[1]) and convex(t[2]))
                if not convex(model.cells[source].tree):eligible=False;break
                for ref in positive_constraints(model,model.cells[source].tree):
                    planes,exact=necessary_halfspaces(model.surfaces[abs(ref)],ref)
                    if not exact:eligible=False;break
                    for p in planes:
                        n=parent_matrix[:3,:3]@p[:3];d=p[3]-n@parent_matrix[:3,3]
                        if n@center+np.abs(n)@half+d>1e-9:eligible=False;break
        key=model.cells[item.source].tree if eligible else None
        self._prototype_keys[cid]=key;return key

    def remember(self,key,mesh):
        """Retain reusable shapes within each worker's bounded RAM allowance."""
        size=mesh.GetActualMemorySize()
        capacity=128*1024
        if size>capacity:return False
        old=self.prototypes.pop(key,None)
        if old is not None:self._prototype_kib-=old.GetActualMemorySize()
        while self.prototypes and self._prototype_kib+size>capacity:
            _,discarded=self.prototypes.popitem(last=False)
            self._prototype_kib-=discarded.GetActualMemorySize()
        self.prototypes[key]=mesh;self._prototype_kib+=size
        return True

    def build(self,cid):
        model=self.model;item=model.scene[cid];matrix=item.chain[-1][1];key=self.prototype_key(cid)
        if key is None:
            # Cross-cell fallback history must not make geometry depend on worker order.
            proxy=copy.copy(model);proxy._adaptive_strategy={}
            return build_mesh(proxy,cid,self.bounds,self.resolution)
        local_box=definition_box(model,item.source)
        if key not in self.prototypes:
            proxy=copy.copy(model);proxy.scene={cid:replace(item,chain=((item.source,np.eye(4)),))};proxy._adaptive_strategy={}
            lo,hi=local_box;pad=np.maximum((hi-lo)*.02,1e-5);bounds=[v for pair in zip(lo-pad,hi+pad) for v in pair]
            mesh,cut=build_mesh(proxy,cid,bounds,self.resolution)
            if self.uses[key]<=1 or not self.remember(key,mesh):
                return (mesh if np.array_equal(matrix,np.eye(4)) else mesh.transform(matrix,inplace=False)),cut
        else:
            self.reused+=1
            self.prototypes.move_to_end(key)
        mesh=self.prototypes[key]
        # Each display object has independent metadata, sharing no mutable field arrays.
        result=mesh.copy(deep=True) if np.allclose(matrix,np.eye(4),atol=0,rtol=0) else mesh.transform(matrix,inplace=False)
        return result,False
