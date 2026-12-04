"""GUI entry point with persistent diagnostics if startup fails."""
import os,sys,traceback
from pathlib import Path

# Spawned geometry workers execute independent cells. Configure native math
# before NumPy/SciPy load so they need only one BLAS thread's work buffers.
if '--multiprocessing-fork' in sys.argv or __name__=='__mp_main__':
    for variable in ('OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','OMP_NUM_THREADS'):
        os.environ[variable]='1'

if __name__=='__main__':
    from studio_edition import configure_data_directory
    configure_data_directory()
    import multiprocessing
    multiprocessing.freeze_support()
    if '--studio-gui' not in sys.argv:
        from crash_monitor import supervise
        code=supervise(sys.argv[1:])
        sys.exit(code-0x100000000 if os.name=='nt' and code>0x7fffffff else code)
    sys.argv.remove('--studio-gui')
    try:
        from diagnostics import setup,phase,mark_clean
        setup();phase('startup')
        if '--diagnostic-test-exit' in sys.argv:
            code=int(sys.argv[sys.argv.index('--diagnostic-test-exit')+1]);phase('diagnostic_test_before_exit',test=True)
            if code==0:mark_clean();sys.exit(0)
            if os.name=='nt' and code>0x7fffffff:
                import ctypes
                from ctypes import wintypes
                kernel=ctypes.WinDLL('kernel32');kernel.GetCurrentProcess.restype=wintypes.HANDLE
                kernel.TerminateProcess.argtypes=[wintypes.HANDLE,wintypes.UINT]
                kernel.TerminateProcess(kernel.GetCurrentProcess(),code)
            os._exit(code)
        from app import main
        main()
        mark_clean()
    except SystemExit as exit:
        if exit.code in (None,0):mark_clean()
        raise
    except Exception:
        try:
            from diagnostics import failure
            failure('软件启动失败')
        except Exception:pass
        folder=Path(os.environ.get('MCNP_STUDIO_DATA_DIR',
                    Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'MCNPGeometryStudio'))
        folder.mkdir(parents=True,exist_ok=True)
        log=folder/'startup_error.txt';log.write_text(traceback.format_exc(),encoding='utf-8')
        import ctypes
        ctypes.windll.user32.MessageBoxW(None,'启动失败，详细记录已保存至：\n'+str(log),'MCNP Geometry Studio',0x10)
        sys.exit(1)
