"""Bound worker XML payload memory without re-meshing or changing numeric data."""
import tempfile
from pathlib import Path

class PayloadReference:
    def __init__(self,file,offset,length):self.file=file;self.offset=offset;self.length=length
    def exists(self):return not self.file.closed
    is_file=exists
    def read_bytes(self):self.file.seek(self.offset);return self.file.read(self.length)
    def write_archive(self,archive,name):
        self.file.seek(self.offset);remaining=self.length
        with archive.open(name,'w') as target:
            while remaining:
                chunk=self.file.read(min(1024*1024,remaining))
                if not chunk:raise OSError('暂存网格数据不完整')
                target.write(chunk);remaining-=len(chunk)

class PayloadSpool:
    def __enter__(self):
        self.paths={};self.bytes=0;self.count=0;self.worker_directory=None
        try:self.file=tempfile.TemporaryFile(prefix='mcnp-payload-')
        except OSError:
            self.file=None
            from diagnostics import record
            record('payload_spool_unavailable',reason='temporary directory unavailable; cache will serialize one mesh at a time')
        return self
    def open_worker_directory(self):
        try:
            self.worker_directory=tempfile.TemporaryDirectory(prefix='mcnp-workers-')
        except OSError:
            return None
        return Path(self.worker_directory.name)
    def __setitem__(self,cid,payload):
        from diagnostics import record
        if isinstance(payload,Path):
            length=payload.stat().st_size
            self.paths[cid]=payload;self.bytes+=length;self.count+=1
            return
        if self.file is None:return
        try:
            data=payload.encode('utf-8') if isinstance(payload,str) else payload
            self.file.seek(0,2);offset=self.file.tell();self.file.write(data)
            self.paths[cid]=PayloadReference(self.file,offset,len(data));self.bytes+=len(data);self.count+=1
        except OSError as e:
            self.paths.pop(cid,None);record('payload_spool_unavailable',reason=str(e))
    def get(self,cid):return self.paths.get(cid)
    def __exit__(self,*args):
        self.paths.clear()
        if self.file:self.file.close()
        if self.worker_directory:self.worker_directory.cleanup()
