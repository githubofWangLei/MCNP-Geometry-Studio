"""Lightweight supervisor stays alive when the GUI/native process terminates."""
import os,sys,time,json,datetime,subprocess,uuid
from pathlib import Path
from runtime_health import memory_snapshot

def atomic_json(path,data):
    path=Path(path);temp=path.with_suffix('.tmp');temp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8');temp.replace(path)

def read_json(path):
    try:return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError,ValueError):return {}

def make_crash_report(folder,session,code,samples):
    folder=Path(folder);phase=read_json(folder/f'{session}-phase.json')
    metadata=dict(session=session,exit_code=code,exit_hex=f'0x{code & 0xffffffff:08X}' if code is not None else 'unknown (recovered on next launch)',last_stage=phase,monitor=samples)
    pieces=['MCNP Geometry Studio 异常退出报告\n请将本文件发送给开发者。退出码只是诊断线索，不单独证明硬件或输入文件有错。',json.dumps(metadata,ensure_ascii=False,indent=2)]
    for path in sorted(folder.glob(f'*{session}*.log*')):
        if path.name.startswith('crash-'):continue
        try:
            with path.open('rb') as stream:
                stream.seek(0,2);size=stream.tell();stream.seek(max(0,size-2*1024**2));data=stream.read()
            pieces+=['\n--- '+path.name+' ---\n',data.decode('utf-8',errors='replace')]
        except OSError:pass
    report=folder/f'crash-{session}.log';report.write_text('\n'.join(pieces),encoding='utf-8');return report

def process_alive(pid):
    if os.name!='nt':
        try:os.kill(pid,0);return True
        except OSError:return False
    import ctypes
    from ctypes import wintypes as w
    k=ctypes.WinDLL('kernel32',use_last_error=True);k.OpenProcess.argtypes=[w.DWORD,w.BOOL,w.DWORD];k.OpenProcess.restype=w.HANDLE;k.CloseHandle.argtypes=[w.HANDLE]
    handle=k.OpenProcess(0x1000,False,pid)
    if not handle:return ctypes.get_last_error()==5
    try:
        code=w.DWORD();k.GetExitCodeProcess.argtypes=[w.HANDLE,ctypes.POINTER(w.DWORD)]
        return not k.GetExitCodeProcess(handle,ctypes.byref(code)) or code.value==259
    finally:k.CloseHandle(handle)

def recover_and_prune(folder):
    completed=[]
    for path in folder.glob('*-monitor.json'):
        metadata=read_json(path);session=path.name.removesuffix('-monitor.json')
        if not metadata.get('ended'):
            pid=metadata.get('gui_pid')
            if not isinstance(pid,int) or process_alive(pid):continue
            phase=read_json(folder/f'{session}-phase.json')
            if not phase.get('clean_exit'):make_crash_report(folder,session,None,metadata)
            metadata.update(ended=datetime.datetime.now().isoformat(),recovered=True);atomic_json(path,metadata)
        completed.append((path.stat().st_mtime,session))
    # Retain the most recent 20 finished sessions; never prune live processes.
    for _,session in sorted(completed,reverse=True)[20:]:
        import re
        if not re.fullmatch(r'\d{8}-\d{6}-[0-9a-f]{8}',session):continue
        for path in folder.glob(f'*{session}*'):
            try:
                if path.is_file() and path.resolve().parent==folder.resolve():path.unlink()
            except OSError:pass

def supervise(arguments):
    root=Path(os.environ.get('MCNP_STUDIO_DATA_DIR',str(Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'MCNPGeometryStudio')))
    folder=root/'logs';folder.mkdir(parents=True,exist_ok=True)
    recover_and_prune(folder)
    session=datetime.datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:8]
    env=dict(os.environ,MCNP_STUDIO_SESSION_ID=session)
    command=[sys.executable]+([] if getattr(sys,'frozen',False) else [str(Path(__file__).with_name('launcher.py'))])+['--studio-gui',*arguments]
    samples=dict(start=datetime.datetime.now().isoformat(),platform=sys.platform,peak_working_set=0,peak_private_bytes=0)
    # Inherit the onefile runtime: this parent outlives the GUI and all its workers.
    with (folder/f'stderr-{session}.log').open('ab',buffering=0) as errors:
        process=subprocess.Popen(command,env=env,stdin=subprocess.DEVNULL,stdout=errors,stderr=errors,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        samples['gui_pid']=process.pid
        while process.poll() is None:
            memory=memory_snapshot(process.pid);samples['latest_memory']=memory
            samples['peak_working_set']=max(samples['peak_working_set'],memory.get('working_set',0))
            samples['peak_private_bytes']=max(samples['peak_private_bytes'],memory.get('private_bytes',0))
            atomic_json(folder/f'{session}-monitor.json',samples)
            try:process.wait(timeout=2)
            except subprocess.TimeoutExpired:pass
        code=process.returncode
    samples.update(exit_code=code,ended=datetime.datetime.now().isoformat())
    atomic_json(folder/f'{session}-monitor.json',samples)
    phase=read_json(folder/f'{session}-phase.json')
    if code or not phase.get('clean_exit'):make_crash_report(folder,session,code,samples)
    return code
