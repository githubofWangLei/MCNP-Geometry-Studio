import unittest
import numpy as np
from advanced import Model,ExtendedSurface
from adaptive_mesh import FieldProgram
from placement_domain import quadric_branches,proof_status
from placement_recovery import tiled_contour
from cad_recovery import recover_cad


def make_model(cells, surfaces):
    return Model('placement regression\n'+cells+'\n\n'+surfaces+'\n\nmode n\n',prune=False)


class PlacementRecoveryTests(unittest.TestCase):
    def test_sheet_of_rounded_quadric_is_enclosed_arbitrarily_far_from_origin(self):
        # The small negative term makes this a widening tube, not a cylinder.
        surface=ExtendedSurface('gq',[-1e-12,1,1,0,0,0,0,0,0,-1])
        tr=np.eye(4);tr[:3,3]=[8000,-40,8]
        branches=quadric_branches(surface,-1,tr)
        for t in (-1e9,-10,0,20,1e9):
            r=.99*np.sqrt(1+1e-12*t*t)
            points=np.array([[t,r*np.cos(a),r*np.sin(a)] for a in np.arange(13)])+tr[:3,3]
            self.assertTrue(np.all(np.logical_or.reduce([np.all(points@np.array(rows)[:,:3].T+
                np.array(rows)[:,3]<=1e-7,axis=1) for rows in branches])))

    def test_one_source_in_two_distinct_fill_containers(self):
        m=make_model('1 0 -1 fill=2\n2 0 -2 fill=2\n3 5 -7.8 -3 u=2',
                     '1 rpp -1 1 -1 1 -1 1\n2 rpp 19 21 -1 1 -1 1\n3 s 20 0 0 .4')
        outcomes={item.path:proof_status(m,key,lambda:None) for key,item in m.scene.items()}
        self.assertEqual(outcomes,{'1 / 3':'placement_empty','2 / 3':''})

    def test_tiled_thin_wall_crossing_tile_boundaries_is_closed(self):
        m=make_model('1 4 -1 -1 2','1 rpp 10000 10011 -3 3 -4 4\n2 rpp 10000.05 10010.95 -2.95 2.95 -3.95 3.95')
        low=np.array([9999.,-4.,-5.]);high=np.array([10012.,4.,5.])
        mesh=tiled_contour(FieldProgram(m,1,(low+high)*.5),low,high,31,lambda:None)
        self.assertEqual(mesh.n_open_edges,0)
        self.assertTrue(np.isclose(mesh.volume,11*6*8-10.9*5.9*7.9,rtol=.08))

    def test_cad_fallback_preserves_tiny_separate_components(self):
        m=make_model('1 1 -2 (-1:-2)','1 rpp 1 1.0002 0 1 0 .03\n2 rpp 2 2.0002 0 1 0 .03')
        bounds=np.array([0.,3.,-1.,2.,-1.,1.])
        mesh,status=recover_cad(m,1,bounds,bounds,80,lambda:None)
        self.assertEqual(status,'')
        self.assertEqual(mesh.n_open_edges,0)
        self.assertEqual(len(mesh.field_data['component_witnesses']),2)
        self.assertTrue(m.evaluate(1,mesh.field_data['component_witnesses']).all())
