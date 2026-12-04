import unittest
from unittest.mock import patch

import numpy as np

from advanced import Model
from mcnp_syntax import scan_cards
from reconstruction import is_exterior


class LoaderRegressionTests(unittest.TestCase):
    def test_enclosed_zero_importance_vacuum(self):
        source = ('t\n1 0 -1 fill=7\n2 1 -1 -2 u=7\n3 0 2 u=7 imp:n=0\n'
                  '4 0 1 imp:n=0\n\n1 rpp -2 2 -2 2 -2 2\n2 so 1\n\nmode n')
        model = Model(source)
        vacuum = next(item for item in model.scene.values() if item.source == 3)
        self.assertFalse(is_exterior(vacuum, model))
        self.assertTrue(is_exterior(model.scene[4], model))
        np.testing.assert_allclose(model.default_bounds(), [-2.08, 2.08] * 3)

    def test_oblique_vacuum_has_finite_bounds(self):
        source = ('t\n1 0 -1 -2 -3 -4 imp:n=0\n\n1 p 1 1 1 1\n'
                  '2 p 1 -1 -1 1\n3 p -1 1 -1 1\n4 p -1 -1 1 1\n\nmode n')
        model = Model(source)
        self.assertFalse(is_exterior(model.scene[1], model))
        np.testing.assert_allclose(model.default_bounds(), [-1.04, 1.04] * 3, atol=1e-6)

    def test_input_scanned_once_with_like_and_tr(self):
        source = 't\n1 0 -1\n2 like 1 but trcl=1\n\n1 so 1\n\ntr1 5 0 0'
        with patch('mcnp_syntax.scan_cards', wraps=scan_cards) as scanner:
            model = Model(source)
        self.assertEqual(scanner.call_count, 1)
        self.assertTrue(model.evaluate(2, np.array([[5., 0., 0.]]))[0])

    def test_pruned_dag_counts_and_next_visible_id(self):
        depth=18
        cards=['1 0 -1 fill=1','2 0 -2 fill=2 u=1','3 1 -1 -1 u=1']
        for u in range(2, depth+2):
            cards.extend(f'{2*u+i} 0 -1 fill={u+1} u={u}' for i in (0,1))
        leaf=2*(depth+2)
        cards.append(f'{leaf} 0 -1 u={depth+2}')
        deck='DAG\n'+'\n'.join(cards)+'\n\n1 so 1\n2 s 10 0 0 1\n\nmode n'
        model=Model(deck)
        self.assertEqual(model.assembly_stats['pruned_instances'],2**depth)
        self.assertEqual(model.assembly_stats['candidate_instances'],2**depth+1)
        self.assertEqual(list(model.scene),[leaf+1+2**depth])
        self.assertEqual(next(iter(model.scene.values())).path,'1 / 3')

    def test_partial_open_then_supplement_matches_full_mesh(self):
        import tempfile
        from pathlib import Path
        from app import Builder
        from viewer_interaction import LoadWorker
        from reconstruction import one
        from scene_mesher import SceneMesher
        from automatic_bounds import default_bounds
        deck='scope\n1 1 -1 -1\n2 1 -1 -2\n\n1 so 2\n2 s 500 0 0 1\n\nm1 1001 1'
        initial=LoadWorker(deck,[-100.,100.]*3,48,True,Path('.'))
        initial.source_ids={1}
        with tempfile.TemporaryDirectory() as tmp, patch('mesh_cache.ROOT',Path(tmp)):
            with patch('automatic_bounds.default_bounds',side_effect=AssertionError('unrelated bounds evaluated')):
                initial.execute()
            result=initial.result
            self.assertEqual(set(result['meshes']),{1})
            model=result['model']
            self.assertEqual(set(model.scene),{1,2})
            complete=Model(deck)
            complete.adaptive_enabled=True
            full_bounds=default_bounds(complete)
            for cid in (1,2):
                reference,_=one(SceneMesher(complete,full_bounds,48),cid,lambda:None)
                if cid==1:
                    actual=result['meshes'][1]
                else:
                    job=Builder(model,[2],result['bounds'],48,read_cache=False)
                    job.run()
                    self.assertEqual(job.expanded_bounds,full_bounds)
                    actual=job.result[0][2]
                np.testing.assert_array_equal(actual.points,reference.points)
                np.testing.assert_array_equal(actual.faces,reference.faces)

    def test_clipped_child_uses_full_window(self):
        from automatic_bounds import scoped_bounds
        model=Model('clipped\n1 0 -1 fill=3\n2 1 -1 -2 u=3\n3 1 -1 -3\n\n'
                    '1 rpp 0 1 -1 1 -1 1\n2 so 2\n3 s 99 0 0 1\n\nmode n')
        cid=next(k for k,v in model.scene.items() if v.source==2)
        self.assertEqual(scoped_bounds(model,[cid]),model.default_bounds())
        self.assertFalse(getattr(model,'deferred_scope_ids',None))
