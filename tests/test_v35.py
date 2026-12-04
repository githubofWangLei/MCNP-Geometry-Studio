import unittest
from cell_scope import parse_ids,scene_ids
from advanced import Model

class ScopeTests(unittest.TestCase):
    def test_ranges(self):
        self.assertEqual(parse_ids('1, 3-5，9;3'),{1,3,4,5,9})
    def test_invalid(self):
        for text in ('','0','3-1','1-a','1-999999999'):
            with self.assertRaises(ValueError):parse_ids(text)
    def test_fill_dependency(self):
        model=Model('scope\n1 0 -1 fill=7\n2 1 -1 -2 u=7\n\n1 so 4\n2 so 2\n\nm1 1001 1\n')
        before=model.source
        self.assertEqual(scene_ids(model,{1}),scene_ids(model,{2}))
        self.assertEqual(model.source,before)
        with self.assertRaises(ValueError):scene_ids(model,{999})
