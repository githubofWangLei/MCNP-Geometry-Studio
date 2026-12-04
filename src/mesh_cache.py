"""Transactional per-cell cache for lossless VTP payloads and reconstruction results."""
import hashlib
import io
import json
import os
import sqlite3
import tempfile
import zlib
from contextlib import closing, contextmanager, nullcontext, suppress
from itertools import islice
from pathlib import Path

from diagnostics import ROOT, record
from payload_spool import PayloadReference

ENGINE_VERSION = '51.0'
CHUNK_SIZE = 1024 ** 2
IN_MEMORY_LIMIT = 4 * CHUNK_SIZE
CACHE_BUDGET = 2 * 1024 ** 3


def _wait_sql(db, statement, checkpoint):
    """Recheck cancellation while another application owns the database lock."""
    while True:
        checkpoint()
        try:
            db.execute(statement)
            return
        except sqlite3.OperationalError as error:
            code = getattr(error, 'sqlite_errorcode', 0) & 255
            if code not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                raise


@contextmanager
def _payload_stream(mesh, payload):
    from studio_runtime.mesh_io import encode

    if isinstance(payload, PayloadReference):
        payload.file.seek(payload.offset)
        yield payload.file, payload.length
    elif isinstance(payload, Path):
        with payload.open('rb') as stream:
            yield stream, os.fstat(stream.fileno()).st_size
    elif payload is None and mesh.GetActualMemorySize() * 1024 > IN_MEMORY_LIMIT:
        with tempfile.TemporaryDirectory(prefix='mcnp-cache-write-') as directory:
            path = Path(directory) / 'mesh.vtp'
            encode(mesh, path)
            with path.open('rb') as stream:
                yield stream, os.fstat(stream.fileno()).st_size
    else:
        if payload is None:
            payload = encode(mesh)
        if isinstance(payload, str):
            payload = payload.encode('utf-8')
        with io.BytesIO(payload) as stream:
            yield stream, len(payload)


def _store_parts(db, cid, mesh, payload, checkpoint):
    checksum = 0
    with _payload_stream(mesh, payload) as (stream, length):
        remaining = length
        part = 0
        while remaining:
            checkpoint()
            data = stream.read(min(CHUNK_SIZE, remaining))
            if not data:
                raise OSError('暂存网格数据不完整')
            db.execute('INSERT INTO parts VALUES (?,?,?)', (cid, part, data))
            checksum = zlib.crc32(data, checksum)
            remaining -= len(data)
            part += 1
    return length, checksum


def _load_mesh(db, cid, length, expected_crc, checkpoint):
    from studio_runtime.mesh_io import decode
    from mesh_residency import MeshStorageError

    # Pass large VTP files directly to VTK instead of assembling them in Python RAM.
    memory = length <= IN_MEMORY_LIMIT
    try:
        directory = nullcontext() if memory else tempfile.TemporaryDirectory(prefix='mcnp-cache-read-')
        with directory as folder:
            path = None if memory else Path(folder) / 'mesh.vtp'
            target = io.BytesIO() if memory else path.open('wb')
            with target:
                checksum = 0
                for (data,) in db.execute('SELECT data FROM parts WHERE cid=? ORDER BY part', (cid,)):
                    checkpoint()
                    target.write(data)
                    checksum = zlib.crc32(data, checksum)
                if target.tell() != length or checksum != expected_crc:
                    raise ValueError(f'栅元 {cid} 的缓存网格校验失败')
                if memory:
                    return decode(target.getvalue())
            return decode(path)
    except InterruptedError:
        raise
    except OSError as error:
        raise MeshStorageError(f'无法暂存栅元 {cid} 的缓存网格，请检查临时目录空间和权限。{error}') from error


def _trim(folder, current):
    # Previous releases used ZIP archives. Include them in the same disk budget.
    files = []
    for pattern in ('*.sqlite3', '*.zip'):
        for path in folder.glob(pattern):
            with suppress(OSError):
                stat = path.stat()
                files.append((stat.st_mtime_ns, path, stat.st_size))
    files.sort(reverse=True)
    size = 0
    kept_large = False
    for _, path, length in files:
        if length > CACHE_BUDGET and not kept_large:
            kept_large = True
            continue
        size += length
        if size > CACHE_BUDGET and path != current:
            # Windows keeps active readers/writers open; retry on the next write.
            with suppress(OSError):
                path.unlink()
                size -= length


def _selected_rows(db, ids, count):
    if ids is None or len(ids) >= count // 2:
        for row in db.execute('SELECT * FROM cells ORDER BY cid'):
            if ids is None or row[0] in ids:
                yield row
        return
    remaining = iter(ids)
    while batch := list(islice(remaining, 400)):
        slots = ','.join('?' for _ in batch)
        yield from db.execute(f'SELECT * FROM cells WHERE cid IN ({slots}) ORDER BY cid', batch)


def _stamp(path):
    try:
        stat = path.stat()
    except FileNotFoundError:
        return None
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns


class MeshCache:
    def __init__(self, source, bounds, resolution, adaptive, *, assembly=None):
        self.config = dict(engine=ENGINE_VERSION, source=hashlib.sha256(source.encode()).hexdigest(),
                           bounds=bounds, resolution=resolution, adaptive=adaptive)
        if assembly is not None:
            self.config['assembly'] = assembly
        self._config_json = json.dumps(self.config, sort_keys=True)
        self.key = hashlib.sha256(self._config_json.encode()).hexdigest()
        self.folder = ROOT / 'geometry_cache'
        self.folder.mkdir(parents=True, exist_ok=True)
        self.path = self.folder / (self.key + '.sqlite3')

    def read(self, model, checkpoint, progress, ids=None, residency=None):
        if not self.path.is_file():
            return None
        try:
            # A read transaction keeps all returned cells on one committed revision.
            uri = self.path.absolute().as_uri() + '?mode=rw'
            with closing(sqlite3.connect(uri, uri=True, timeout=.25, isolation_level=None)) as db:
                db.execute('BEGIN')
                header = db.execute('SELECT config,result FROM header').fetchone()
                if header is None or header[0] != self._config_json:
                    return None
                result = json.loads(header[1])
                if residency is None:
                    from mesh_residency import MeshResidency
                    residency = MeshResidency()
                meshes = {}
                count, = db.execute('SELECT COUNT(*) FROM cells').fetchone()
                rows = _selected_rows(db, ids, count)
                count = count if ids is None else min(len(ids), count)
                for index, row in enumerate(rows):
                    cid, done, truncated, status, elapsed, length, checksum = row
                    checkpoint()
                    if cid not in model.scene:
                        return None
                    if done:
                        result['done'].append(cid)
                    if truncated:
                        result['truncated'].append(cid)
                    if status is not None:
                        result['cell_status'][str(cid)] = status
                    if elapsed is not None:
                        result['elapsed_by_id'][str(cid)] = json.loads(elapsed)
                    if length is not None:
                        mesh = _load_mesh(db, cid, length, checksum, checkpoint)
                        if 'mcnp_instance_id' in mesh.field_data:
                            label = mesh.field_data['mcnp_instance_id'].ravel()
                            if len(label) != 1 or int(label[0]) != cid:
                                raise ValueError(f'栅元 {cid} 与缓存网格标识不符')
                        residency.add(meshes, cid, mesh, checkpoint)
                    if index % 25 == 0:
                        progress(8 + int(78 * index / max(1, count)), f'读取本机缓存 {index+1}/{count} 个几何实例…')
            with suppress(OSError):
                os.utime(self.path, None)
            return meshes, result
        except InterruptedError:
            raise
        except (OSError, sqlite3.Error, ValueError, KeyError) as error:
            record('cache_read_failed', reason=str(error))
            return None

    def write(self, meshes, result, checkpoint, progress, merge=False, serialized=None):
        for attempt in range(2):
            stamp = _stamp(self.path)
            try:
                with closing(sqlite3.connect(self.path, timeout=.25, isolation_level=None)) as db:
                    self._write_transaction(db, meshes, result, checkpoint, progress, merge, serialized)
                break
            except sqlite3.Error as error:
                code = getattr(error, 'sqlite_errorcode', 0) & 255
                if attempt or code not in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB):
                    raise OSError(f'本机几何缓存写入失败：{error}') from error
                self._reset_damaged(stamp, checkpoint)
        _trim(self.folder, self.path)

    def _reset_damaged(self, stamp, checkpoint):
        # A failed reader never deletes a live cache. Serialize repairs so a
        # second application cannot remove the replacement created by the first.
        try:
            with closing(sqlite3.connect(self.folder / '.repair-lock', timeout=.25)) as guard:
                _wait_sql(guard, 'BEGIN EXCLUSIVE', checkpoint)
                if _stamp(self.path) == stamp and not Path(str(self.path) + '-journal').exists():
                    self.path.unlink(missing_ok=True)
        except sqlite3.Error as error:
            raise OSError(f'无法重置损坏的几何缓存：{error}') from error

    def _write_transaction(self, db, meshes, result, checkpoint, progress, merge, serialized):
        # Truncate free tail pages after a shrinking update. SQLite reclaims
        # space in proportion to deleted pages without rebuilding the database.
        _wait_sql(db, 'PRAGMA auto_vacuum=FULL', checkpoint)
        _wait_sql(db, 'BEGIN IMMEDIATE', checkpoint)
        db.execute('CREATE TABLE IF NOT EXISTS header (config TEXT, result TEXT)')
        db.execute('CREATE TABLE IF NOT EXISTS cells (cid INTEGER PRIMARY KEY, done, truncated, status, elapsed, length, crc)')
        db.execute('CREATE TABLE IF NOT EXISTS parts (cid INTEGER, part INTEGER, data BLOB, PRIMARY KEY(cid,part)) WITHOUT ROWID')
        previous = db.execute('SELECT config,result FROM header').fetchone()
        if not merge or not previous or previous[0] != self._config_json:
            db.execute('DELETE FROM parts')
            db.execute('DELETE FROM cells')
            previous = None

        done = set(result.get('done', ()))
        truncated = set(result.get('truncated', ()))
        statuses = {int(i): s for i, s in result.get('cell_status', {}).items()}
        elapsed = {int(i): json.dumps(t) for i, t in result.get('elapsed_by_id', {}).items()}
        touched = sorted(done | truncated | statuses.keys() | elapsed.keys() | meshes.keys())
        for index, cid in enumerate(touched):
            checkpoint()
            db.execute('DELETE FROM parts WHERE cid=?', (cid,))
            length = checksum = None
            if cid in meshes:
                payload = serialized.get(cid) if serialized is not None else None
                length, checksum = _store_parts(db, cid, meshes[cid], payload, checkpoint)
            db.execute('INSERT OR REPLACE INTO cells VALUES (?,?,?,?,?,?,?)',
                       (cid, cid in done, cid in truncated, statuses.get(cid), elapsed.get(cid), length, checksum))
            if index % 25 == 0:
                progress(88 + int(5 * index / max(1, len(touched))), f'保存本机缓存 {index+1}/{len(touched)}…')

        # Keep auxiliary result fields and which optional fields were present;
        # the potentially large per-cell maps live only in their indexed rows.
        header = dict(result)
        prior_fields = json.loads(previous[1]) if previous else {}
        for key, empty in (('done', []), ('truncated', []), ('cell_status', {}), ('elapsed_by_id', {})):
            if key in result or key in prior_fields:
                header[key] = empty
        db.execute('DELETE FROM header')
        db.execute('INSERT INTO header VALUES (?,?)', (self._config_json, json.dumps(header, ensure_ascii=False)))
        _wait_sql(db, 'COMMIT', checkpoint)
