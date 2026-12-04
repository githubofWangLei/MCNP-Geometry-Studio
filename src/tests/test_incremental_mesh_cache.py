import os
import sqlite3
import tempfile
import threading
import unittest
import zlib
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pyvista as pv

import mesh_cache
from mesh_cache import MeshCache
from payload_spool import PayloadSpool
from studio_runtime.mesh_io import encode


def noop(*args):
    pass


class IncrementalCacheTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(mesh_cache, 'ROOT', Path(folder)))
        self.enterContext(patch.object(mesh_cache, 'record'))
        self.cache = MeshCache('source', [-5, 5] * 3, 150, True)
        self.model = SimpleNamespace(scene={1: None, 2: None, 3: None})

    def write(self, meshes, result, **kwargs):
        self.cache.write(meshes, result, noop, noop, **kwargs)

    def read(self, ids=None):
        return self.cache.read(self.model, noop, noop, ids)

    def test_delta_preserves_unmodified_payload_and_replaces_negative_result(self):
        spheres = {i: pv.Sphere(center=(i, 0, 0)) for i in (1, 2)}
        self.write(spheres, dict(done=[1, 2, 3], truncated=[2], elapsed_by_id={'2': 1.5, '3': None},
                                cell_status={'3': 'unresolved'}, logs=['first']))
        with closing(sqlite3.connect(self.cache.path)) as db:
            for action in ('INSERT', 'DELETE', 'UPDATE'):
                row = 'NEW' if action == 'INSERT' else 'OLD'
                db.execute(f"""CREATE TRIGGER guard_{action} BEFORE {action} ON parts WHEN {row}.cid=2
                               BEGIN SELECT RAISE(ABORT,'unmodified geometry rewritten'); END""")
        self.write({3: pv.Cube()}, dict(done=[1, 3], elapsed_by_id={'1': .2, '3': 7.},
                                        cell_status={'1': 'placement_empty'}, logs=['new']), merge=True)
        meshes, saved = self.read()
        self.assertEqual(set(meshes), {2, 3})
        np.testing.assert_array_equal(meshes[2].points, spheres[2].points)
        self.assertEqual(saved, dict(done=[1, 2, 3], truncated=[2], elapsed_by_id={'1': .2, '2': 1.5, '3': 7.},
                                     cell_status={'1': 'placement_empty'}, logs=['new']))

    def test_cancel_rolls_back_meshes_and_statuses_and_propagates_on_read(self):
        self.write({1: pv.Cube()}, {'done': [1]})
        def cancel(*args):
            raise InterruptedError('cancel')
        with self.assertRaises(InterruptedError):
            self.cache.write({1: pv.Sphere(), 2: pv.Cube()}, {'done': [1, 2]}, noop, cancel, merge=True)
        meshes, result = self.read()
        self.assertEqual(meshes[1].n_cells, 6)
        self.assertEqual(result, {'done': [1]})
        with self.assertRaises(InterruptedError):
            self.cache.read(self.model, cancel, noop)
        self.write({2: pv.Cube()}, {'done': [2]}, merge=True)
        self.assertEqual(set(self.read()[0]), {1, 2})

    def test_two_writers_merge_while_reader_observes_the_previous_commit(self):
        self.write({1: pv.Cube()}, {'done': [1]})
        first_writing = threading.Event()
        second_started = threading.Event()
        release = threading.Event()
        def hold(*args):
            first_writing.set()
            self.assertTrue(release.wait(5))
        def second():
            second_started.set()
            self.write({3: pv.Sphere()}, {'done': [3]}, merge=True)
        with ThreadPoolExecutor(2) as executor:
            first = executor.submit(self.cache.write, {2: pv.Sphere()}, {'done': [2]}, noop, hold, True)
            try:
                self.assertTrue(first_writing.wait(5))
                later = executor.submit(second)
                self.assertTrue(second_started.wait(5))
                self.assertEqual(set(self.read()[0]), {1})
            finally:
                release.set()
            first.result(timeout=5)
            later.result(timeout=5)
        self.assertEqual(self.read()[1]['done'], [1, 2, 3])

    def test_spool_payload_split_on_disk_with_crc_and_no_whole_payload_read(self):
        mesh = pv.Sphere()
        mesh.field_data['mcnp_instance_id'] = [1]
        data = encode(mesh)
        data = data.encode() if isinstance(data, str) else data
        with PayloadSpool() as spool, patch.object(mesh_cache, 'CHUNK_SIZE', 333), patch.object(mesh_cache, 'IN_MEMORY_LIMIT', 200):
            spool[2] = b'prior offset'
            spool[1] = data
            with patch.object(spool.get(1), 'read_bytes', side_effect=AssertionError('copied entire spool payload')):
                self.write({1: mesh}, {'done': [1]}, serialized=spool)
            loaded, _ = self.read({1})
            np.testing.assert_array_equal(loaded[1].faces, mesh.faces)
            with closing(sqlite3.connect(self.cache.path)) as db:
                size, checksum = db.execute('SELECT length,crc FROM cells WHERE cid=1').fetchone()
                self.assertEqual((size, checksum), (len(data), zlib.crc32(data)))
                self.assertGreater(db.execute('SELECT COUNT(*) FROM parts').fetchone()[0], 1)
                db.execute('UPDATE parts SET data=zeroblob(length(data)) WHERE cid=1 AND part=0')
                db.commit()
            self.assertIsNone(self.read({1}))

    def test_old_zip_is_cold_and_counts_toward_disk_budget(self):
        old = self.cache.folder / ('0' * 64 + '.zip')
        old.write_bytes(b'x' * 62_000)
        os.utime(old, (100, 100))
        self.assertIsNone(self.read())
        with patch.object(mesh_cache, 'CACHE_BUDGET', 64_000):
            self.write({1: pv.Cube()}, {'done': [1]})
        self.assertFalse(old.exists())
        self.assertEqual(set(self.read()[0]), {1})

    def test_truncated_database_is_rebuilt_instead_of_permanently_disabling_cache(self):
        self.write({1: pv.Sphere()}, {'done': [1]})
        with self.cache.path.open('r+b') as stream:
            stream.truncate(101)
        self.assertIsNone(self.read())
        self.write({2: pv.Cube()}, {'done': [2]}, merge=True)
        self.assertEqual(self.read()[1], {'done': [2]})

    def test_optional_assembly_key_separates_different_instance_numbering(self):
        args = ('source', [-5, 5] * 3, 150, True)
        self.assertEqual(self.cache.key, MeshCache(*args, assembly=None).key)
        other = MeshCache(*args, assembly={'prune': False})
        self.assertNotEqual(self.cache.key, other.key)
        self.assertNotEqual(other.key, MeshCache(*args, assembly={'prune': True}).key)


if __name__ == '__main__':
    unittest.main()
