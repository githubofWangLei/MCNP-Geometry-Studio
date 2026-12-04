"""Stable HiGHS invocation for many short-lived Qt/process workers.

The 3/4-variable boundary LPs use exactly the existing solver, constraints and
tolerances. Parallelism belongs to independent geometry processes, not nested
HiGHS worker schedulers on every Qt loading thread.
"""
import threading,warnings
_lock=threading.RLock()

def linprog(*args,**kwargs):
    from scipy.optimize import linprog as solve,OptimizeWarning
    options=dict(kwargs.pop('options',{}) or {});options.update(threads=1,parallel=False)
    with _lock,warnings.catch_warnings():
        warnings.filterwarnings('ignore',message='Unrecognized options detected:.*',category=OptimizeWarning)
        return solve(*args,options=options,**kwargs)
