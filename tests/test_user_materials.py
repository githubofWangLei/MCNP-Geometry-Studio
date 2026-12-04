import unittest,tempfile,json,subprocess,sys
from pathlib import Path
from unittest.mock import patch
import user_materials as lib

class UserMaterialTests(unittest.TestCase):
    def test_reopen_another_process_and_duplicate(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'materials.json'
            with patch('user_materials.path',return_value=p):
                a=lib.save('钢','c note\nM9 26056.31c -1\nMT9 test.20t','-7.93');b=lib.save('钢','M1 1001 1','0.06')
                self.assertNotEqual(a['id'],b['id']);self.assertEqual(b['name'],'钢 (2)')
            code='import user_materials as m,json;from pathlib import Path;m.path=lambda:Path('+repr(str(p))+');print(json.dumps(m.load()))'
            rows=json.loads(subprocess.check_output([sys.executable,'-c',code],text=True))
            self.assertEqual(rows[0]['source'],a['source']);self.assertEqual(rows[1]['density'],'0.06')
    def test_invalid_source_and_density(self):
        for source in ['M1 1001 1\nM2 8016 1','M1 1001 NaN','M1 1001 1\n1 so 1','M1 1001 1\nMT2 test.20t']:
            with self.assertRaises(ValueError):lib.validate('bad',source,'-1')
        for raw in ['0','nan','inf']:
            with self.assertRaises(ValueError):lib.validate('bad','M1 1001 1',raw)
    def test_corrupt_library_not_overwritten(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'materials.json';p.write_bytes(b'broken')
            with patch('user_materials.path',return_value=p),self.assertRaises(ValueError):lib.save('x','M1 1001 1','-1')
            self.assertEqual(p.read_bytes(),b'broken')
    def test_empty_density_preserved(self):
        with tempfile.TemporaryDirectory() as d,patch('user_materials.path',return_value=Path(d)/'materials.json'):
            lib.save('未知密度','M1 1001.80c 1 nlib=80c')
            self.assertEqual(lib.load()[0]['density'],'')
