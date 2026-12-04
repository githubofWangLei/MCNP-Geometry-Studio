import gc
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
import pyvista as pv
from mesh_residency import MeshResidency,MeshStorageError,file_backed
from mesh_cache import MeshCache
from runtime_health import check_display_budget


class ResidencyTests(unittest.TestCase):
    def test_exact_coordinates_topology_and_attributes_survive_source_release(self):
        original=pv.Sphere(theta_resolution=100,phi_resolution=80)
        original.points=original.points.astype(np.float64)+[10000.,2000.,-45.]
        original.field_data['mcnp_instance_id']=[173]
        original.cell_data['cell_label']=np.arange(original.n_cells,dtype=np.int32)
        points,faces,labels=original.points.copy(),original.faces.copy(),original.cell_data['cell_label'].copy()
        exact=file_backed(original)
        del original
        gc.collect()
        np.testing.assert_array_equal(exact.points,points)
        np.testing.assert_array_equal(exact.faces,faces)
        np.testing.assert_array_equal(exact.cell_data['cell_label'],labels)
        self.assertEqual(exact.field_data['mcnp_instance_id'][0],173)
        self.assertLess(exact._navigation_mesh.n_cells,exact.n_cells)
        self.assertEqual(exact.points.dtype,points.dtype)
        self.assertTrue(exact.is_manifold)

    def test_paging_threshold_also_converts_previous_results(self):
        mesh=pv.Sphere(theta_resolution=100,phi_resolution=80)
        limit=mesh.GetActualMemorySize()*1024+1
        residency=MeshResidency(limit);meshes={}
        residency.add(meshes,1,mesh,lambda:None)
        self.assertIs(meshes[1],mesh)
        residency.add(meshes,2,mesh.copy(),lambda:None)
        self.assertTrue(residency.paging)
        self.assertTrue(all(m._file_backed_geometry for m in meshes.values()))
        self.assertEqual(sum(m.n_cells for m in meshes.values()),2*mesh.n_cells)

    def test_cache_round_trip_preserves_exact_faces_when_paged(self):
        mesh=pv.Sphere(theta_resolution=100,phi_resolution=80);mesh.field_data['mcnp_instance_id']=[7]
        class Model:scene={7:None}
        with tempfile.TemporaryDirectory() as folder:
            c=MeshCache('residency-test',[-1,1]*3,150,True);c.folder=Path(folder);c.path=c.folder/'test.zip'
            c.write({7:mesh},{'done':[7]},lambda:None,lambda *args:None)
            meshes,_=c.read(Model(),lambda:None,lambda *args:None,residency=MeshResidency(1))
            self.assertTrue(meshes[7]._file_backed_geometry)
            np.testing.assert_array_equal(meshes[7].faces,mesh.faces)

    def test_guard_uses_visible_representation_and_keeps_emergency_stop(self):
        class Shape:
            def __init__(self,triangles,kib):self.n_cells=triangles;self.n_points=triangles//2;self.kib=kib
            def GetActualMemorySize(self):return self.kib
        meshes={i:Shape(4_000_000,2_000_000) for i in range(3)}
        for mesh in meshes.values():mesh._navigation_mesh=Shape(10_000,400)
        stats,_=check_display_budget(meshes,{'commit_available':64*1024**2},[0,1])
        self.assertEqual(stats['visible'],2)
        self.assertEqual(stats['display_bytes'],800*1024)
        with self.assertRaises(MemoryError):
            check_display_budget(meshes,{'commit_available':1024},[0,1])

    def test_full_temp_disk_does_not_turn_a_valid_cache_into_a_cold_rebuild(self):
        mesh=pv.Sphere(theta_resolution=90,phi_resolution=80)
        class Model:scene={7:None}
        with tempfile.TemporaryDirectory() as folder:
            cache=MeshCache('disk-failure',[-1,1]*3,150,True)
            cache.folder=Path(folder);cache.path=cache.folder/'test.zip'
            cache.write({7:mesh},{'done':[7]},lambda:None,lambda *args:None)
            with patch('mesh_residency.file_backed',side_effect=OSError('disk full')):
                with self.assertRaises(MeshStorageError):
                    cache.read(Model(),lambda:None,lambda *args:None,residency=MeshResidency(1))
            meshes,_=cache.read(Model(),lambda:None,lambda *args:None)
            self.assertEqual(meshes[7].n_cells,mesh.n_cells)

