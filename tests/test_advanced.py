import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import numpy as np
from advanced import Model,ExtendedSurface,build_mesh,transform_values

class AdvancedTests(unittest.TestCase):
    def test_dollar_comment_not_separator(self):
        m=Model('t\n1 0 -1\n$ comment\n2 0 1\n\n1 so 2\n\nmode n')
        self.assertEqual(len(m.cells),2);self.assertFalse(m.diagnostics)
    def test_cone_sheet(self):
        s=ExtendedSurface('kz',[0,1,1])
        self.assertEqual((s.field(np.array([[0.,0,1],[0,0,-1],[2,0,1]]))<0).tolist(),[True,False,False])
    def test_torus(self):
        s=ExtendedSurface('tz',[0,0,0,10,2,3])
        self.assertEqual((s.field(np.array([[10.,0,0],[0,0,0],[10,0,3],[14,0,0]]))<0).tolist(),[True,False,False,False])
    def test_transformed_surface(self):
        m=Model('t\n1 0 -1\n\n1 31 so 2\n\ntr31 10 0 0')
        self.assertEqual(m.evaluate(1,np.array([[10.,0,0],[0,0,0]])).tolist(),[True,False])
    def test_fill_ancestor_clipping(self):
        m=Model('t\n1 0 -1 fill=7 (10 0 0)\n2 1 -1 -2 u=7\n\n1 rpp 9 11 -1 1 -1 1\n2 so 5\n\nmode n')
        self.assertFalse(m.diagnostics)
        cid=next(iter(m.scene))
        self.assertEqual(m.evaluate(cid,np.array([[10.,0,0],[12,0,0],[0,0,0]])).tolist(),[True,False,False])
    def test_exact_thin_box(self):
        m=Model('t\n1 1 -1 1 -2 3 -4 5 -6\n\n1 px 1000\n2 px 1000.001\n3 py 0\n4 py 2\n5 pz 0\n6 pz 3\n\nmode n')
        mesh,cut=build_mesh(m,1,[0,1500,-5,5,-5,5],24)
        self.assertFalse(cut);self.assertAlmostEqual(mesh.volume,.006,places=5)
    def test_rotation(self):
        matrix=transform_values(['0','0','0','90','0','90','180','90','90','90','90','0'],True)
        self.assertTrue(np.allclose(matrix[:3,:3]@np.array([1,0,0]),[0,1,0]))
    def test_generated_universe_cards(self):
        cells = ['1 0 -1 fill=7 (10 0 0)', '2 1 -1 -2 u=7', '3 0 2 u=7']
        surfaces = ['1 rpp 9 11 -1 1 -1 1', '2 so 0.75']
        offset = 100
        for index in range(300):
            number = offset + index
            cells.append(f'{number} 0 -{number}')
            surfaces.append(f'{number} s {number} 0 0 0.25')
        deck = 'Generated many-card geometry\n' + '\n'.join(cells)
        deck += '\n\n' + '\n'.join(surfaces) + '\n\nm1 26056 1\nmode n\n'
        model = Model(deck)
        self.assertEqual(len(model.cells), 303)
        self.assertEqual(len(model.surfaces), 302)
        self.assertEqual(set(model.universes), {0, 7})
        self.assertFalse(model.diagnostics)


if __name__=='__main__':unittest.main()
