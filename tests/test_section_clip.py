import unittest
import numpy as np
from PySide6 import QtCore,QtGui
from section_clip import clip_section_loops


def path_from(loops):
    path=QtGui.QPainterPath();path.setFillRule(QtCore.Qt.OddEvenFill)
    for closed,points in loops:
        if closed:path.addPolygon(QtGui.QPolygonF([QtCore.QPointF(*p) for p in points]));path.closeSubpath()
    return path


class SectionClipTests(unittest.TestCase):
    def test_multiple_planes_preserve_hole_and_material_fill(self):
        outer=np.array([[-3,-3],[3,-3],[3,3],[-3,3],[-3,-3]],float)
        hole=np.array([[-1,-1],[1,-1],[1,1],[-1,1],[-1,-1]],float)
        loops=clip_section_loops([(True,outer),(True,hole)],2,0,[(0,0,False),(1,2,True)])
        path=path_from(loops)
        self.assertTrue(path.contains(QtCore.QPointF(2,0)))
        self.assertFalse(path.contains(QtCore.QPointF(.5,0)))
        self.assertFalse(path.contains(QtCore.QPointF(-2,0)))
        self.assertFalse(path.contains(QtCore.QPointF(2,2.5)))

    def test_parallel_clip_can_remove_whole_slice(self):
        square=np.array([[-1,-1],[1,-1],[1,1],[-1,1]],float)
        self.assertEqual(clip_section_loops([(True,square)],1,0,[(1,1,False)]),[])

    def test_open_lines_remain_open(self):
        result=clip_section_loops([(False,np.array([[-2,0],[2,0]],float))],2,0,[(0,0,False)])
        self.assertEqual(len(result),1);self.assertFalse(result[0][0])
        np.testing.assert_allclose(result[0][1],[[0,0],[2,0]])
