"""Analytic section geometry, hole preservation and rendered material RGB."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import numpy as np
import pyvista as pv
from PySide6 import QtCore,QtGui,QtWidgets as W
from section_view import SectionWorker,SectionCanvas
app=W.QApplication([])
matrix=np.eye(4);matrix[:3,3]=[10,20,30]
cube=pv.Cube(bounds=(-1,1,-2,2,-3,3)).triangulate()
for axis,position,expected in [(0,10,(-2+20,2+20,-3+30,3+30)),
                               (1,20,(-1+10,1+10,-3+30,3+30)),
                               (2,30,(-1+10,1+10,-2+20,2+20))]:
    job=SectionWorker([(1,5,cube,matrix)],axis,position,())
    job.run();assert not job.error and len(job.result['records'])==1
    loops=job.result['records'][0]['loops'];assert all(closed for closed,_ in loops)
    points=np.concatenate([p for _,p in loops]);bounds=(points[:,0].min(),points[:,0].max(),points[:,1].min(),points[:,1].max())
    assert np.allclose(bounds,expected),(axis,bounds,expected)
job=SectionWorker([(1,5,cube,matrix)],0,100,());job.run();assert not job.result['records']
torus=pv.ParametricTorus(ringradius=3,crosssectionradius=1,u_res=80,v_res=80).triangulate()
job=SectionWorker([(2,7,torus,np.eye(4))],2,0,());job.run();assert not job.error
assert len(job.result['records'])==1
canvas=SectionCanvas();canvas.resize(640,420);canvas.show();canvas.set_result(job.result,{7:'#e65235'});canvas.repaint()
path=canvas.paths[0][2]
assert not path.contains(QtCore.QPointF(0,0)),'annular hole was incorrectly filled'
assert path.contains(QtCore.QPointF(3,0)),'annular material missing'
image=canvas.grab().toImage();point=canvas.mapping().map(QtCore.QPointF(3,0))
image.save(str(Path(__file__).resolve().parents[1]/'section_canvas_test.png'))
ratio=image.devicePixelRatio();rgb=image.pixelColor(round(point.x()*ratio),round(point.y()*ratio)).getRgb()[:3]
assert rgb==(230,82,53),rgb
hole=canvas.mapping().map(QtCore.QPointF(0,0));assert image.pixelColor(round(hole.x()*ratio),round(hole.y()*ratio)).getRgb()[:3]!=(230,82,53)
plane=pv.Plane(i_size=2,j_size=2).triangulate()
job=SectionWorker([(3,7,plane,np.eye(4))],0,0,());job.run()
assert job.result['open_contours'] and not any(closed for r in job.result['records'] for closed,_ in r['loops'])
canvas.set_result(job.result,{7:'#e65235'});canvas.repaint();image=canvas.grab().toImage()
point=canvas.mapping().map(QtCore.QPointF(0,0));ratio=image.devicePixelRatio()
color=image.pixelColor(round(point.x()*ratio),round(point.y()*ratio)).getRgb()
assert color[0]>80 and color[1]<170,('open contour was not drawn',color)
canvas.close();print('PASS: X/Y/Z world-position sections, translated geometry, empty plane, annular hole, open contour and actual material RGB')
