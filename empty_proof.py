"""Conservative exclusion only. Unknown boxes always reach the original mesher."""
import numpy as np


def refine_window(program,low,high,checkpoint,max_boxes=768):
    """Bisect the longest live edge. Budget exhaustion keeps every surviving box."""
    lows=low[None,:];highs=high[None,:]
    for depth in range(56):
        checkpoint()
        half=(highs-lows)*.5;centers=lows+half
        (minimum,maximum),_=program.intervals(centers,half)
        guard=np.maximum(1,np.maximum(abs(minimum),abs(maximum)))*1e-10
        keep=~(maximum < -guard)
        if not np.any(keep):return False,None
        lows,highs,centers=lows[keep],highs[keep],centers[keep]
        if len(lows)*2>max_boxes or (depth>=6 and np.any(minimum[keep]>guard[keep])):break
        axis=np.argmax(highs-lows,axis=1);idx=np.arange(len(axis))
        upper=highs.copy();lower=lows.copy()
        upper[idx,axis]=lower[idx,axis]=centers[idx,axis]
        lows=np.concatenate((lows,lower));highs=np.concatenate((upper,highs))
    return True,(lows.min(0),highs.max(0))

def prove_empty(model,cid,lo,hi,checkpoint=lambda:None,max_depth=4,max_candidates=128):
    from csg_intervals import SceneBounds
    program=SceneBounds(model,cid)
    lows=np.asarray(lo,float)[None,:];highs=np.asarray(hi,float)[None,:]
    signs=np.array([[x,y,z] for x in (0,1) for y in (0,1) for z in (0,1)])
    for depth in range(max_depth+1):
        checkpoint();center=(lows+highs)/2;half=(highs-lows)/2
        (lower,upper),_=program.intervals(center,half)
        # Do not treat roundoff around a boundary as proof of empty geometry.
        guard=np.maximum(1,np.maximum(abs(lower),abs(upper)))*1e-10
        if np.any(lower>guard):return False
        keep=~(upper < -guard)
        if not np.any(keep):return True
        if depth==max_depth or np.sum(keep)>max_candidates:return False
        lows=lows[keep];half=half[keep]/2
        lows=(lows[:,None,:]+2*half[:,None,:]*signs).reshape(-1,3)
        highs=lows+np.repeat(2*half,8,axis=0)
    return False
