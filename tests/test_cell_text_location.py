import unittest
from cell_text_location import cell_line_range

class CellTextLocationTests(unittest.TestCase):
    def test_continuation_comments_and_number_collision(self):
        text='title 🧭\n12 0 -1 & $ header\nc inside\n     2\n$ after\n123 0 -2\n\n12 so 1\n\nm12 1001 1\n'
        self.assertEqual(cell_line_range(text,12),(1,3))
        self.assertEqual(cell_line_range(text,123),(5,5))
        self.assertIsNone(cell_line_range(text,1))
    def test_like_message_and_final_card(self):
        text='MESSAGE: note\n\n标题\n7 0 -1\n9 like 7 but rho=-1\nc tail\n'
        self.assertEqual(cell_line_range(text,9),(4,4))
    def test_deleted_cell_does_not_match_surface(self):
        self.assertIsNone(cell_line_range('t\n1 0 -2\n\n2 so 1\n\nm2 1001 1',2))
    def test_duplicate_is_ambiguous(self):
        with self.assertRaisesRegex(ValueError,'重复'):
            cell_line_range('t\n1 0 -1\n1 0 -2\n\n1 so 1\n2 so 2',1)

