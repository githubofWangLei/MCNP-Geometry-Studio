"""Isolate CAD kernels from Qt; cancellation only terminates our own child."""
from studio_runtime.tasks import BackgroundTask
import datetime,hashlib,json,os,tempfile,traceback
from pathlib import Path


def write_report(path,report):
    descriptor,name=tempfile.mkstemp(prefix='.cad-report-',suffix='.tmp',dir=path.parent)
    temporary=Path(name)
    try:
        with os.fdopen(descriptor,'w',encoding='utf-8') as stream:
            json.dump(report,stream,ensure_ascii=False,indent=2)
        os.replace(temporary,path)
    finally:
        temporary.unlink(missing_ok=True)

def child(kind,values,folder):
    from diagnostics import setup,failure
    setup();folder=Path(folder)
    def progress(value,label):
        temp=folder/'progress.tmp';temp.write_text(json.dumps([value,label]),encoding='utf-8');os.replace(temp,folder/'progress.json')
    try:
        if kind=='cad':
            from cad_export import export_step
            result=export_step(folder/'geometry.step',progress=progress,**values)
        else:
            from void_fill import generate
            progress(10,'正在建立各 universe 的精确补集…');result=generate(**values)
        (folder/'result.json').write_text(json.dumps(dict(result=result),ensure_ascii=False),encoding='utf-8')
    except Exception as exc:
        failure(kind+' 任务失败');(folder/'result.json').write_text(json.dumps(dict(error=str(exc),traceback=traceback.format_exc()),ensure_ascii=False),encoding='utf-8')

class SolidWorker(BackgroundTask):
    error_message='CAD / 补真空失败'
    def __init__(self,kind,values,path=None):
        super().__init__();self.kind=kind;self.values=values;self.path=path

    def raise_failure(self,error,folder,details=None):
        if self.kind!='cad':raise ValueError(error)
        failed_path=Path(str(self.path)+'.failed.report.json')
        try:
            # Conversion failures already include every attempted cell. Later
            # failures (e.g. STEP read-back) can occur without a per-cell report.
            report_path=folder/'geometry.step.report.json'
            if report_path.exists():
                report=json.loads(report_path.read_text(encoding='utf-8'))
            else:
                report=dict(format='analytic STEP B-rep',
                            source_sha256=hashlib.sha256(self.values['source'].encode()).hexdigest(),
                            bounds_cm=self.values['bounds'],requested=len(self.values['records']),
                            requested_ids=[row['id'] for row in self.values['records']])
            report.update(passed=False,error=error,time_utc=datetime.datetime.now(datetime.timezone.utc).isoformat())
            if details:report['traceback']=details
            write_report(failed_path,report)
        except (OSError,ValueError) as report_error:
            raise ValueError(f'{error}\n保存失败报告时出错：{report_error}') from report_error
        raise ValueError(f'{error}\n完整失败报告：{failed_path}')

    def execute(self):
        import multiprocessing as mp
        process=None
        try:
            with tempfile.TemporaryDirectory(prefix='mgs-cad-') as directory:
                folder=Path(directory);process=mp.get_context('spawn').Process(target=child,args=(self.kind,self.values,directory));process.start();previous=None
                while process.is_alive():
                    if self.isInterruptionRequested():process.terminate();process.join();raise InterruptedError()
                    try:
                        progress=json.loads((folder/'progress.json').read_text(encoding='utf-8'))
                        if progress!=previous:self.stage.emit(*progress);previous=progress
                    except (OSError,ValueError):pass
                    process.join(.1)
                process.join()
                if self.isInterruptionRequested():raise InterruptedError()
                if process.exitcode or not (folder/'result.json').exists():
                    self.raise_failure(f'几何计算进程异常退出（{process.exitcode}），详细信息已记录到日志。',folder)
                result=json.loads((folder/'result.json').read_text(encoding='utf-8'))
                if 'error' in result:self.raise_failure(result['error'],folder,result.get('traceback'))
                if self.kind=='cad':
                    # Stage beside the destination so replace remains atomic on any drive.
                    import shutil
                    destination=Path(self.path);descriptor,temporary=tempfile.mkstemp(prefix='.cad-',suffix='.tmp',dir=destination.parent);os.close(descriptor)
                    try:
                        shutil.copyfile(folder/'geometry.step',temporary)
                        if self.isInterruptionRequested():raise InterruptedError()
                        os.replace(temporary,destination)
                    finally:Path(temporary).unlink(missing_ok=True)
                    write_report(Path(str(destination)+'.report.json'),result['result'])
                self.result=result['result']
        finally:
            if process is not None and process.is_alive():process.terminate();process.join()
            self.values={}
