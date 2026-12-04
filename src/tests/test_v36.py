import unittest,tempfile,json
from pathlib import Path
from material_catalog import inventory,plan_import,insert_material_cards
from material_cards import comment_densities
from builtin_materials import database,recipe_card,read_index

class MaterialTests(unittest.TestCase):
    def test_comments_and_conflict(self):
        s='test\n1 2 -8 -1\n\n1 so 1\n\nc M2 steel\nc mass density [g/cc] - 7.93\nm2 26056 1\n'
        e=inventory(s)[2];self.assertEqual([p['raw'] for p in e['densities']],['-8','-7.93']);self.assertIn('steel',e['comments'][0])
    def test_no_inferred_density(self):
        self.assertEqual(comment_densities(['c density 8','c H2O volume fraction [%] - 10','c 26056.31c -0.95']),[])
        self.assertEqual(comment_densities(['c density [kg/m3] = 1000'])[0]['raw'],'-1')
        self.assertEqual([p['raw'] for p in comment_densities(['c density = 7.93 g/cm3','c density [g/cc] - 7.93','c 材料密度：1.04 g/cm³'])],['-7.93','-1.04'])
    def test_rename_preserves_comments(self):
        r=plan_import('c mass density [g/cc] - 7.93\nm111 26056.31c 1\n',{111})[0]
        self.assertNotEqual(r['new'],111);self.assertEqual(r['densities'][0]['raw'],'-7.93');self.assertTrue(r['comments'])
    def test_import_preserves_comment_ownership(self):
        source='test\n1 0 -1\n\n1 so 1\n\nc mass density [g/cc] - 1\nm3 1001 1\n'
        for i in range(4,7):
            source=insert_material_cards(source,[f'c mass density [g/cc] - {i}',f'm{i} 26056 1'])
        data=inventory(source)
        self.assertEqual([p['raw'] for p in data[3]['densities']],['-1'])
        for i in range(4,7):self.assertEqual([p['raw'] for p in data[i]['densities']],['-'+str(i)])
    def test_all_templates(self):
        for row in database()['materials']:
            s=recipe_card(row['name'],row['density'],row['elements'],1,reference=row['reference']);e=inventory(s)[1]
            self.assertAlmostEqual(sum(abs(float(c[1])) for c in e['components']),1,places=12)
            self.assertAlmostEqual(abs(float(e['densities'][0]['raw'])),row['density'])
            self.assertTrue(e['comments']);self.assertEqual(e['name'],row['name'])
    def test_xsdir_and_missing(self):
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory);(p/'al.ace').write_text('fixture');(p/'xsdir').write_text('directory\n13027.71c 26.0 al.ace 0 1 1 100 0 0 2.5e-8\n')
            index=read_index(p/'xsdir');self.assertTrue(index['tables']['13027.71c']['exists'])
            profile=dict(path=str(p/'xsdir'),family='ENDF/B',version='VII.1')
            self.assertIn('13027.71c',recipe_card('Al',2.7,{'Al':1},4,profile,'71c'))
            with self.assertRaises(ValueError):recipe_card('water',1,{'H':2,'O':1},4,profile,'71c')
            (p/'al.ace').unlink()
            with self.assertRaises(ValueError):recipe_card('Al',2.7,{'Al':1},4,profile,'71c')
    def test_openmc_is_not_ace(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'cross_sections.xml';path.write_text('<cross_sections><library materials="H1 O16" type="neutron" path="data.h5"/></cross_sections>')
            self.assertEqual(read_index(path)['nuclides'],['H1','O16'])
            with self.assertRaises(ValueError):recipe_card('w',1,{'H':2,'O':1},1,dict(path=str(path),family='FENDL',version='3.2'),'32c')
