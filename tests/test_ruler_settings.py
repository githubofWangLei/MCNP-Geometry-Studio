import unittest
import numpy as np
from ruler_settings import read_range, labels_for
from state_io import StateWorker


class RulerSettingsTests(unittest.TestCase):
    def test_old_states_default_to_automatic(self):
        self.assertEqual(read_range({'ruler': False}), ('auto', None))

    def test_manual_and_inactive_manual_ranges_roundtrip(self):
        bounds=[-20.,30.,-2.,5.,1000.,1000.001]
        for mode in ('auto','manual'):
            self.assertEqual(read_range(dict(ruler_mode=mode,ruler_bounds=bounds)), (mode,tuple(bounds)))

    def test_invalid_ranges_are_rejected_before_state_replaces_scene(self):
        invalid=[None, [0,1]*2, [0,0]*3, [1,0]*3, [float('nan'),1,0,1,0,1],
                 [0,float('inf'),0,1,0,1], [0,1,0,1,False,1], [0,1,0,1,0,2e12], ['0',1,0,1,0,1]]
        for bounds in invalid:
            with self.subTest(bounds=bounds), self.assertRaises(ValueError):
                StateWorker.validate({'view_guides':dict(ruler_mode='manual',ruler_bounds=bounds)})

    def test_nearby_coordinates_get_distinct_labels(self):
        for bounds in ((1000.,1000.001), (-.00000003,.00000003), (1e9,1e9+.01)):
            values=np.linspace(*bounds,7)
            labels=labels_for(values)
            self.assertEqual(len(set(labels)),7)
            np.testing.assert_allclose([float(x) for x in labels],values,rtol=0,atol=(bounds[1]-bounds[0])/6*.05)
