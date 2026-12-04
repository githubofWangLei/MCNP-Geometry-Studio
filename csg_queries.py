"""Independent source-CSG queries; no rendered mesh is used for membership."""
import numpy as np

def classify(model,points,checkpoint=lambda:None):
    points=np.asarray(points,float).reshape(-1,3);hits=[[] for _ in points];errors=[]
    for cid,item in model.scene.items():
        checkpoint()
        if item.error:errors.append(dict(id=cid,error=item.error));continue
        box=model.instance_bounds.get(cid)
        indices=np.arange(len(points)) if box is None else np.flatnonzero(np.all((points>=box[0])&(points<=box[1]),axis=1))
        if not len(indices):continue
        try:
            for index in indices[model.evaluate(cid,points[indices])]:hits[index].append(cid)
        except (ValueError,KeyError) as exc:errors.append(dict(id=cid,error=str(exc)))
    return hits,errors

def ray_segments(model,start,end,checkpoint=lambda:None):
    from adaptive_mesh import FieldProgram
    start=np.asarray(start,float);end=np.asarray(end,float);direction=end-start;length=float(np.linalg.norm(direction))
    if not np.isfinite(np.r_[start,end]).all() or length==0:raise ValueError('射线两端必须为不同的有限坐标')
    events=[0.,1.];unsupported=[]
    for cid,item in model.scene.items():
        checkpoint()
        if item.error:unsupported.append(dict(id=cid,error=item.error));continue
        box=model.instance_bounds.get(cid)
        if box is not None and (np.any(np.maximum(start,end)<box[0]) or np.any(np.minimum(start,end)>box[1])):continue
        try:program=FieldProgram(model,cid,start)
        except (ValueError,KeyError) as exc:unsupported.append(dict(id=cid,error=str(exc)));continue
        for i,(q,b,c) in enumerate(program.polys):
            if i in program.nonlinear:
                primitive=program.nonlinear[i];p=primitive.local(np.zeros((1,3)))[0];v=direction@primitive.matrix[:3,:3]
                axis=primitive.axis;radial=primitive.radial;major,axial,minor=primitive.values[3:]
                rr=np.array([p[radial]@p[radial],2*p[radial]@v[radial],v[radial]@v[radial]])
                zz=np.array([p[axis]**2,2*p[axis]*v[axis],v[axis]**2])
                a=rr+minor**2/axial**2*zz;a[0]+=major**2-minor**2
                coeff=np.polynomial.polynomial.polymul(a,a);coeff[:3]-=4*major**2*rr
                roots=np.polynomial.polynomial.polyroots(np.trim_zeros(coeff,'b'))
                real=[float(r.real) for r in roots if abs(r.imag)<1e-8 and 0<r.real<1]
                real=[r for r in real if abs(primitive.value_gradient(np.array([direction*r]))[0])<1e-7*max(1,primitive.scale)]
            else:
                a=float(direction@q@direction);linear=float(b@direction)
                if a==0:real=[] if linear==0 else [-c/linear]
                else:
                    disc=linear*linear-4*a*c
                    if disc<0:real=[]
                    else:
                        v=-.5*(linear+np.copysign(np.sqrt(disc),linear));real=[-linear/(2*a)] if v==0 else [v/a,c/v]
            events.extend(float(t) for t in real if np.isfinite(t) and 0<t<1)
        if len(events)>100000:raise ValueError('射线交点超过预算，请缩短射线范围')
    events=sorted(set(events));pairs=[(a,b) for a,b in zip(events,events[1:]) if b>a]
    points=np.array([start+direction*((a+b)/2) for a,b in pairs]);hits,errors=classify(model,points,checkpoint)
    result=[]
    for (a,b),ids in zip(pairs,hits):
        if result and result[-1]['instances']==ids:result[-1]['end_cm']=b*length;result[-1]['length_cm']=result[-1]['end_cm']-result[-1]['start_cm']
        else:result.append(dict(start_cm=a*length,end_cm=b*length,length_cm=(b-a)*length,instances=ids,
            source_cells=[model.scene[i].source for i in ids],materials=[model.scene[i].material for i in ids]))
    return dict(segments=result,errors=unsupported+errors,complete=not(unsupported or errors),units='cm',coordinates='原始输入坐标，不含显示平移/旋转',note='数值求根；相切点不形成有限厚度区间。')

def sample_audit(model,bounds,count=10000,checkpoint=lambda:None):
    bounds=np.asarray(bounds,float);rng=np.random.default_rng(3301)
    points=rng.uniform(bounds[::2],bounds[1::2],(count,3));hits,errors=classify(model,points,checkpoint)
    overlap=[i for i,h in enumerate(hits) if len(h)>1];empty=[i for i,h in enumerate(hits) if not h]
    return dict(samples=count,overlap_samples=len(overlap),unassigned_samples=len(empty),errors=errors,
        examples=[dict(point_cm=points[i].tolist(),instances=hits[i]) for i in (overlap[:50]+empty[:50])],
        note='固定种子随机抽查；未归属点可能位于模型外，零重叠样本不等于无重叠证明。使用原始输入坐标。')

def source_slice(model,bounds,axis,position,colors,resolution=256,checkpoint=lambda:None):
    axes=[i for i in range(3) if i!=axis];bounds=np.asarray(bounds);lo=bounds[::2];hi=bounds[1::2]
    u=lo[axes[0]]+(np.arange(resolution)+.5)/resolution*(hi[axes[0]]-lo[axes[0]])
    v=hi[axes[1]]-(np.arange(resolution)+.5)/resolution*(hi[axes[1]]-lo[axes[1]])
    x,y=np.meshgrid(u,v);points=np.full((resolution*resolution,3),position,dtype=float);points[:,axes[0]]=x.ravel();points[:,axes[1]]=y.ravel()
    hits,errors=classify(model,points,checkpoint);pixels=np.tile(np.array([21,34,49],np.uint8),(len(points),1));overlaps=0
    for i,ids in enumerate(hits):
        if len(ids)>1:pixels[i]=[255,40,70];overlaps+=1
        elif ids:
            color=colors.get(model.scene[ids[0]].material,'#e5e7eb').lstrip('#');pixels[i]=[int(color[k:k+2],16) for k in (0,2,4)]
    return dict(pixels=pixels.reshape(resolution,resolution,3),axis=axis,position=position,axes=axes,bounds=bounds.tolist(),errors=errors,overlap_pixels=overlaps,
        note='原始 CSG 像素中心判定，包含隐藏栅元；红色表示多个栅元归属，背景表示无归属。分辨率 256×256，不是连续空间完备验证。')
