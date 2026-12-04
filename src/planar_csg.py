"""Independent bounded plane arrangement for non-convex CSG.

Split a box into convex regions, classify their interiors with the original
CSG program, then remove paired internal polygon faces. No voxel sampling.
"""
import json
import numpy as np

def planar_mesh(program,lo,hi,max_regions=384):
    from meshing_runtime import checkpoint
    import pyvista as pv
    if program.nonlinear or np.any(program.qnorm!=0):return None
    if len(program.polys)>48:return None
    lo=np.asarray(lo)-program.origin;hi=np.asarray(hi)-program.origin
    scale=max(float(np.max(hi-lo)),1e-12);tol=scale*2e-12
    corners=np.array([[lo[0],lo[1],lo[2]],[hi[0],lo[1],lo[2]],
        [hi[0],hi[1],lo[2]],[lo[0],hi[1],lo[2]],
        [lo[0],lo[1],hi[2]],[hi[0],lo[1],hi[2]],
        [hi[0],hi[1],hi[2]],[lo[0],hi[1],hi[2]]])
    pieces=[[corners[list(f)] for f in ((3,2,1,0),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7))]]
    planes=[]
    for b,c in zip(program.b,program.c):
        norm=np.linalg.norm(b)
        if norm==0:continue
        n=b/norm;d=c/norm
        if n[np.argmax(abs(n))]<0:n=-n;d=-d
        identical=False
        for a,e in planes:
            if np.allclose(n,a,rtol=0,atol=1e-14) and abs(d-e)<tol:
                if not np.array_equal(n,a) or d!=e:return None
                identical=True
        if not identical:planes.append((n,d))
    def unique(points):
        found={}
        for p in points:found.setdefault(tuple(np.rint(p/tol).astype(np.int64)),p)
        return np.array(list(found.values()))
    def clip(faces,n,d):
        result=[];cut=[]
        for polygon in faces:
            output=[]
            for a,b in zip(polygon,np.roll(polygon,-1,axis=0)):
                fa=a@n+d;fb=b@n+d
                if fa<=0:output.append(a)
                if (fa<0<fb) or (fb<0<fa):
                    p=a+(b-a)*(fa/(fa-fb));output.append(p);cut.append(p)
                if abs(fa)<=tol:cut.append(a)
            if len(output)>=3:
                points=unique(output)
                if len(points)>=3:result.append(points)
        cap=unique(cut)
        if len(cap)>=3:
            center=cap.mean(0);u=np.eye(3)[np.argmin(abs(n))];u=np.cross(u,n);u/=np.linalg.norm(u);v=np.cross(n,u)
            angle=np.arctan2((cap-center)@v,(cap-center)@u);result.append(cap[np.argsort(angle)])
        return result
    for n,d in planes:
        checkpoint();next_pieces=[]
        for faces in pieces:
            vertices=np.concatenate(faces);values=vertices@n+d
            if values.min()<-tol and values.max()>tol:
                next_pieces.extend([clip(faces,n,d),clip(faces,-n,-d)])
            else:next_pieces.append(faces)
        pieces=next_pieces
        if len(pieces)>max_regions:return None
    centers=np.array([np.concatenate(p).mean(0) for p in pieces]);inside=program.values(centers)>0
    boundary={};selected=0
    for faces,keep in zip(pieces,inside):
        if not keep:continue
        selected+=1
        for face in faces:
            key=tuple(sorted(tuple(np.rint(p/tol).astype(np.int64)) for p in face))
            if key in boundary:del boundary[key]
            else:boundary[key]=face
    if not boundary:return pv.PolyData(),False
    vertices=[];indices={};triangles=[]
    def vertex(p):
        key=tuple(np.rint(p/tol).astype(np.int64))
        if key not in indices:indices[key]=len(vertices);vertices.append(p)
        return indices[key]
    for face in boundary.values():
        center=vertex(face.mean(0));ids=[vertex(p) for p in face]
        for a,b in zip(ids,ids[1:]+ids[:1]):
            if a!=b:triangles.append([3,center,a,b])
    mesh=pv.PolyData(np.asarray(vertices)+program.origin,np.asarray(triangles).ravel())
    # A tolerance-induced topology ambiguity must use the established fallback.
    if not mesh.is_manifold or mesh.volume<=0:return None
    points=mesh.points-program.origin
    cut=bool(np.any(points<=lo+tol*2) or np.any(points>=hi-tol*2))
    mesh.field_data['adaptive_stats_json']=[json.dumps(dict(method='analytic_planar_arrangement',regions=len(pieces),selected_regions=selected,
        sample_points=0,budget_limited=False,unresolved_nodes=0,numerical_tolerance=tol))]
    return mesh,cut
