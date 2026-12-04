"""Regression checks for edits, portable states and CAD worker diagnostics."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import pyvista as pv

from advanced import Model
from material_catalog import insert_material_cards
from mcnp_syntax import scan_cards
from solid_jobs import SolidWorker
from state_io import StateWorker


def state_for(source):
    return dict(source=source, bounds=[-15, 15] * 3, resolution=150, transforms={},
                visible=['1'], camera=[[2, 2, 2], [0, 0, 0], [0, 0, 1]],
                clip_xyz=[[False, 0, False]] * 3, assembly_version=28)


class ProductRoundtrips(unittest.TestCase):
    def test_edit_like_card_does_not_change_interleaved_comment_assignments(self):
        from cell_properties import replace_cell_materials
        source = ('Model\n1 1 -1 -1\n2 like 1 but trcl=(2 0 0) &\n'
                  'c mat=17 rho=-93 comment only\n     MAT=3 RHO= & $ old data\n'
                  '     -5\n\n1 so 3\n\nmode n\n')
        for mat, rho in ((2, '-2'), (0, '')):
            changed = replace_cell_materials(source, [2], mat, rho)
            self.assertIn('c mat=17 rho=-93 comment only', changed)
            self.assertIn('$ old data', changed)
            cell = Model(changed).cells[2]
            self.assertEqual((cell.material, cell.density), (mat, rho))

    def test_material_inheritance_in_the_actual_window(self):
        from PySide6.QtWidgets import QApplication
        from PySide6.QtCore import Qt
        from app import Window
        source = ('Inheritance\n1 1 -1 -1\n2 like 1 but trcl=(4 0 0)\n'
                  '3 like 2 but trcl=(8 0 0)\n4 like 2 but rho=-4 trcl=(12 0 0)\n'
                  '5 like 1 but mat=3 trcl=(16 0 0)\n'
                  '6 like 1 but mat=3 rho=-6 trcl=(20 0 0)\n'
                  '\n1 so 1\n\nm1 1001 1\nm2 8016 1\nm3 13027 1\n')
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        app = QApplication.instance() or QApplication([])
        window = Window()
        try:
            window._requested_source = source
            window.editor.setPlainText(source)
            meshes = {i: pv.Sphere(center=(4 * (i - 1), 0, 0)) for i in range(1, 7)}
            window.loaded(dict(model=Model(source), bounds=[-30, 30] * 3,
                               meshes=meshes, done=set(meshes), truncated=set(), logs=[]))
            window.apply_cells_material([1], 2, '-2')
            expected = {1: (2, '-2'), 2: (2, '-2'), 3: (2, '-2'),
                        4: (2, '-4'), 5: (3, '-2'), 6: (3, '-6')}
            parsed = Model(window.editor.toPlainText())
            for cid, value in expected.items():
                for cells in (window.model.cells, window.model.scene, parsed.cells):
                    self.assertEqual((cells[cid].material, cells[cid].density), value)
                group = window.cell_items[cid].parent().data(0, Qt.UserRole + 1)
                self.assertEqual(group, value[0])
                self.assertEqual(window.actors[cid].prop.color.hex_rgb, window.material_color(value[0]))
            self.assertIs(window.meshes, meshes)
            self.assertEqual(window.material_library_data[2]['cells'], 4)
            self.assertEqual(window.material_library_data[3]['cells'], 2)
            self.assertEqual(window.built_source, window.model.source)
            self.assertEqual(window.original_source, source)
            # An explicit MAT inherited from a newly void parent needs a RHO.
            before = window.editor.toPlainText()
            with self.assertRaisesRegex(ValueError, 'RHO'):
                window.apply_cells_material([1], 0, '')
            self.assertEqual(window.editor.toPlainText(), before)
            self.assertEqual(window.model.cells[1].material, 2)
        finally:
            window.dirty = False
            window.close()
            app.processEvents()

    def test_roundtrip_partial_model_and_warning_with_real_vtp(self):
        source = 'Demo\n1 0 -1\n2 0 -99\n\n1 so 1\n\nu 0 0 0\n'
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'partial.mgstate'
            state = state_for(source)
            StateWorker(path, state, {1: pv.Sphere()}).write_state()
            reader = StateWorker(path)
            reader.read_state()
            self.assertEqual(set(reader.result['meshes']), {1})
            self.assertTrue(reader.result['model'].diagnostics)
            self.assertTrue(reader.result['model'].scene[2].error)
            for cid in (2, 42):
                with self.subTest(bad_id=cid):
                    StateWorker(path, state, {cid: pv.Sphere()}).write_state()
                    with self.assertRaises(ValueError):
                        StateWorker(path).read_state()
            wrong_label = pv.Sphere()
            wrong_label.field_data['mcnp_instance_id'] = [2]
            StateWorker(path, state, {1: wrong_label}).write_state()
            with self.assertRaises(ValueError):
                StateWorker(path).read_state()

    def test_append_data_after_pure_geometry(self):
        for ending in ('', '\n', '\n\n', '\nc trailing comment', '\nc trailing comment\n'):
            for eol in ('\n', '\r\n'):
                with self.subTest(ending=ending, eol=eol):
                    source = ('Model\n1 0 -1\n\n1 so 3' + ending).replace('\n', eol)
                    updated = insert_material_cards(source, ['M4 1001 2 8016 1'])
                    self.assertTrue(updated.startswith(source))
                    self.assertNotIn('\n', updated.replace(eol, ''))
                    self.assertEqual([s for s, _, _ in scan_cards(updated)[1]], [0, 1, 2])
        with self.assertRaises(ValueError):
            insert_material_cards('title\n1 0 -1\n', ['M4 1001 1'])

    def test_failed_step_writes_all_cell_errors_and_preserves_previous_export(self):
        source = (Path(__file__).resolve().parents[1] / 'examples' / 'demo.i').read_text()
        ids = [1, 2, 3, 4, 99]
        values = dict(source=source, bounds=[-15, 15] * 3,
                      records=[dict(id=cid, path='wrong path') for cid in ids])
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, MCNP_STUDIO_DATA_DIR=folder):
            path = Path(folder) / 'model.step'
            path.write_bytes(b'previous STEP')
            good_report = Path(str(path) + '.report.json')
            good_report.write_bytes(b'previous report')
            with self.assertRaisesRegex(ValueError, 'failed.report.json'):
                SolidWorker('cad', values, path).execute()
            report = json.loads(Path(str(path) + '.failed.report.json').read_text('utf-8'))
            self.assertFalse(report['passed'])
            self.assertEqual([row['id'] for row in report['failures']], ids)
            self.assertEqual(path.read_bytes(), b'previous STEP')
            self.assertEqual(good_report.read_bytes(), b'previous report')
