"""Optional bundled C evaluator; identical expression plan, NumPy fallback elsewhere."""
import ctypes,os
from pathlib import Path
import numpy as np
_function=None
if os.name=='nt':
    try:
        _library=ctypes.CDLL(str(Path(__file__).resolve().parent/'assets'/'csg_eval.dll'))
        _function=_library.csg_evaluate;pointer=ctypes.c_void_p
        _function.argtypes=[pointer,ctypes.c_int,pointer,ctypes.c_int,pointer,pointer,pointer,ctypes.c_int,pointer,pointer];_function.restype=ctypes.c_int
    except OSError:pass

def prepare(program):
    if _function is None:return None
    codes={'leaf':0,'neg':1,'min':2,'max':3}
    nodes=np.array([(codes[op],a,0 if b is None else b) for op,a,b in program.nodes],dtype=np.int32)
    kinds=np.zeros(len(program.polys),np.int32);nonlinear=np.zeros((len(kinds),16))
    for i,primitive in program.nonlinear.items():
        kinds[i]=primitive.axis+1;nonlinear[i,:9]=primitive.matrix[:3,:3].ravel()
        nonlinear[i,9:12]=(program.origin-primitive.matrix[:3,3])@primitive.matrix[:3,:3]-primitive.values[:3]
        nonlinear[i,12:]=[*primitive.values[3:],primitive.scale]
    return nodes,np.ascontiguousarray(program.coefficients),kinds,nonlinear

def evaluate(program,points,active):
    plan=program._native_plan
    if plan is None:return None
    nodes,coeff,kinds,nonlinear=plan;p=np.ascontiguousarray(points,dtype=np.float64)
    out=np.empty(len(p));ids=np.empty(len(p),np.int32) if active else None
    code=_function(p.ctypes.data,len(p),nodes.ctypes.data,len(nodes),coeff.ctypes.data,kinds.ctypes.data,nonlinear.ctypes.data,program.root,out.ctypes.data,ids.ctypes.data if active else None)
    if code:raise MemoryError('CSG 求值缓冲区分配失败')
    return (out,ids) if active else out
