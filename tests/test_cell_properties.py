import unittest
from advanced import Model
from cell_properties import cell_tokens, replace_cell_material
from cell_properties import replace_cell_materials
from material_library import read_materials


class CellPropertiesTests(unittest.TestCase):
    def test_batch_headers_and_density_profiles(self):
        source='title\n1 3 -7.93 -1\n2 3 -1.32167 1\n3 0 -1\n4 3 -7.9300 1\n\n1 so 5\n\nm3 26056 1\nm9 1001 1\n'
        data=read_materials(source,Model(source))
        self.assertEqual([(p['raw'],p['cells']) for p in data[3]['densities']],[('-7.93',2),('-1.32167',1)])
        self.assertEqual(data[9]['densities'],[])
        changed=replace_cell_materials(source,[1,2,3,3],9,'0.06')
        model=Model(changed)
        for cid in [1,2,3]:self.assertEqual((model.cells[cid].material,model.cells[cid].density),(9,'0.06'))
        self.assertEqual(model.cells[4].material,3)

    def test_vacuum_roundtrip_preserves_geometry_and_comments(self):
        source='title\n1 0 & $ header\n     -1 imp:n=1 $ tail\nc comment\n2 3 -7.93 1\n\n1 so 5\n\nm3 26056 1\n'
        changed=replace_cell_material(source,1,3,'-7.93')
        model=Model(changed)
        self.assertEqual(model.cells[1].density,'-7.93')
        self.assertEqual(model.cells[1].expression,Model(source).cells[1].expression)
        self.assertIn('& $ header\n     -1 imp:n=1 $ tail\nc comment',changed)
        vacuum=Model(replace_cell_material(changed,1,0,''))
        self.assertEqual(vacuum.cells[1].material,0)
        self.assertEqual(vacuum.cells[1].density,'')

    def test_density_on_continuation_and_other_cards_untouched(self):
        source='title\n1 3 &\n     -7.93 -1 imp:n=1\n2 0 1\n\n1 so 5\n\nm3 26056 1\n'
        changed=replace_cell_material(source,1,3,'0.092')
        self.assertEqual(Model(changed).cells[1].density,'0.092')
        self.assertTrue(changed.endswith('2 0 1\n\n1 so 5\n\nm3 26056 1\n'))

    def test_missing_cell_never_patches_other_sections(self):
        with self.assertRaises(ValueError):
            cell_tokens('title\n1 0 -2\n\n2 so 5\n\nm2 1001 1\n',2)
