import unittest
from advanced import logical_cards
from material_catalog import plan_import,insert_material_cards,inventory

SOURCE='foreign\n1 7 -5 -1\n2 90 0.05 1\n\n1 unsupported 4\n\nm7 26056 -1\nmt7 test.20t\nmx7:n 0\nm90 1001 2 8016 1\nm7 26054 -1\n'


class CatalogTests(unittest.TestCase):
    def test_collision_and_duplicate_records(self):
        records=plan_import(SOURCE,{0,7,1})
        self.assertEqual([(r['old'],r['new']) for r in records],[(7,2),(90,90),(7,3)])
        self.assertEqual(records[0]['related'],['mt2 test.20t','mx2:n 0'])
        self.assertEqual(records[0]['densities'][0]['raw'],'-5')

    def test_insert_before_existing_data_and_preserve_tokens(self):
        source='title\n1 0 -1\n\n1 so 5\n\nmode n\n\n'
        long='m90 '+' '.join(['1001 1']*50)
        changed=insert_material_cards(source,[long,'mt90 test.20t'])
        self.assertEqual(logical_cards(changed)[2][:2],[long,'mt90 test.20t'])
        self.assertLess(changed.index('m90'),changed.index('mode n'))
        self.assertTrue(all(len(line)<=78 for line in changed.splitlines()))
        self.assertEqual(inventory(changed)[90]['densities'],[])

    def test_no_materials_rejected(self):
        with self.assertRaises(ValueError):plan_import('title\n1 0 -1\n\n1 so 5\n\nmode n\n',set())
