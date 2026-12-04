"""Local rotating diagnostics. No network transmission and no input-deck logging."""
import datetime,faulthandler,hashlib,json,logging,logging.handlers,os,platform,sys,threading
from pathlib import Path
ROOT=Path(os.environ.get('MCNP_STUDIO_DATA_DIR',str(Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'MCNPGeometryStudio')))
LOG_DIR=ROOT/'logs';LOGGER=logging.getLogger('MCNPGeometryStudio');_fault=None;_vtk_output=None
SESSION_ID=os.environ.get('MCNP_STUDIO_SESSION_ID',datetime.datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+str(os.getpid()))
SESSION_LOG=f'studio-{SESSION_ID}-{os.getpid()}.log';FAULT_LOG=f'native_fault-{SESSION_ID}-{os.getpid()}.log'
_phase_lock=threading.Lock();_phase_data={}

def setup():
    global _fault
    if LOGGER.handlers:return
    LOG_DIR.mkdir(parents=True,exist_ok=True)
    # Windows cannot rotate a log held open by another running application instance.
    handler=logging.handlers.RotatingFileHandler(LOG_DIR/SESSION_LOG,maxBytes=4*1024**2,backupCount=3,encoding='utf-8')
    handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(threadName)s %(message)s'));LOGGER.addHandler(handler);LOGGER.setLevel(logging.INFO);LOGGER.propagate=False
    _fault=open(LOG_DIR/FAULT_LOG,'a',encoding='utf-8');faulthandler.enable(_fault,all_threads=True)
    sessions=sorted(LOG_DIR.glob('studio-[0-9]*.log'),key=lambda p:p.stat().st_mtime,reverse=True)
    for old in sessions[16:]:
        if old.name==SESSION_LOG:continue
        pid=old.name.removeprefix('studio-').removesuffix('.log')
        if not pid.isdigit():continue
        for candidate in [old,*[old.with_name(old.name+'.'+str(i)) for i in range(1,4)],LOG_DIR/f'native_fault-{pid}.log']:
            try:
                if candidate.resolve().parent==LOG_DIR.resolve():candidate.unlink(missing_ok=True)
            except OSError:pass # A live session retains its own files.
    def exception(kind,value,tb):LOGGER.error('未处理的功能异常',exc_info=(kind,value,tb))
    sys.excepthook=exception;threading.excepthook=lambda args:exception(args.exc_type,args.exc_value,args.exc_traceback)
    from software_credits import VERSION
    LOGGER.info('session_start version=%s platform=%s frozen=%s',VERSION,platform.platform(),bool(getattr(sys,'frozen',False)))

def phase(stage,**details):
    from runtime_health import memory_snapshot
    from crash_monitor import atomic_json
    record('runtime_stage',stage=stage,**details)
    with _phase_lock:
        _phase_data.update(stage=stage,time=datetime.datetime.now().isoformat(),pid=os.getpid(),memory=memory_snapshot(),**details)
        try:atomic_json(LOG_DIR/f'{SESSION_ID}-phase.json',_phase_data)
        except OSError:LOGGER.exception('阶段日志写入失败')

def mark_clean():phase('normal_exit',clean_exit=True)

def crash_reports():return sorted(LOG_DIR.glob('crash-*.log'),key=lambda p:p.stat().st_mtime,reverse=True)

def setup_vtk_log():
    global _vtk_output
    from vtkmodules.vtkCommonCore import vtkFileOutputWindow
    _vtk_output=vtkFileOutputWindow();_vtk_output.SetFileName(str(LOG_DIR/f'vtk-{SESSION_ID}-{os.getpid()}.log'))
    _vtk_output.AppendOn();_vtk_output.FlushOn();vtkFileOutputWindow.SetInstance(_vtk_output)

def record(event,**details):
    if not LOGGER.handlers:setup()
    LOGGER.info('%s %s',event,json.dumps(details,ensure_ascii=False,default=str))

def failure(event):
    if not LOGGER.handlers:setup()
    LOGGER.exception(event)

def export_log(path,window=None):
    if not LOGGER.handlers:setup()
    for handler in LOGGER.handlers:handler.flush()
    from software_credits import VERSION
    metadata={'software':'MCNP Geometry Studio','version':VERSION,'time':datetime.datetime.now().isoformat(),'platform':platform.platform(),'frozen':bool(getattr(sys,'frozen',False))}
    if window is not None:
        source=getattr(window,'built_source','');model=getattr(window,'model',None)
        metadata.update(source_sha256=hashlib.sha256(source.encode()).hexdigest(),bounds=getattr(window,'built_bounds',None),resolution=getattr(window,'built_resolution',None),meshes=len(getattr(window,'meshes',{})),statistics=getattr(model,'stats',{}))
    chunks=['MCNP Geometry Studio 诊断日志\n不包含完整输入文件；请检查内容后自行发送。\n',json.dumps(metadata,ensure_ascii=False,indent=2)]
    for name in [SESSION_LOG+'.1',SESSION_LOG,FAULT_LOG]:
        p=LOG_DIR/name
        if p.exists():chunks.extend(['\n--- '+name+' ---\n',p.read_bytes()[-4*1024**2:].decode('utf-8',errors='replace')])
    for p in sorted(LOG_DIR.glob(f'vtk-{SESSION_ID}-*.log')):chunks.extend(['\n--- '+p.name+' ---\n',p.read_text(encoding='utf-8',errors='replace')[-2000000:]])
    for p in crash_reports()[:1]:chunks.extend(['\n--- 最近一次异常退出：'+p.name+' ---\n',p.read_text(encoding='utf-8',errors='replace')])
    if window is not None and hasattr(window,'log'):chunks.extend(['\n--- 当前解析与重建报告 ---\n',window.log.toPlainText()[-200000:]])
    Path(path).write_text('\n'.join(chunks),encoding='utf-8')
