"""Intersect section regions with the same world-axis halfspaces used by 3-D."""
import numpy as np
from PySide6 import QtCore,QtGui


def clip_section_loops(loops,axis,position,specs):
    if not loops:return []
    other=[i for i in range(3) if i!=axis]
    points=np.concatenate([p for _,p in loops]);lo=points.min(0);hi=points.max(0)
    margin=max(float(np.max(hi-lo)),1.)*1e-8;lo-=margin;hi+=margin
    for direction,value,reverse in specs:
        if direction==axis:
            if (reverse and position>value+margin) or (not reverse and position<value-margin):return []
        else:
            index=other.index(direction)
            if reverse:hi[index]=min(hi[index],value)
            else:lo[index]=max(lo[index],value)
    if np.any(hi<=lo):return []
    filled=QtGui.QPainterPath();filled.setFillRule(QtCore.Qt.OddEvenFill)
    opened=[]
    for closed,coords in loops:
        if closed:
            filled.addPolygon(QtGui.QPolygonF([QtCore.QPointF(float(x),float(y)) for x,y in coords]));filled.closeSubpath()
        else:opened.append(coords)
    mask=QtGui.QPainterPath();mask.addRect(QtCore.QRectF(float(lo[0]),float(lo[1]),float(hi[0]-lo[0]),float(hi[1]-lo[1])))
    result=[]
    for polygon in filled.intersected(mask).toSubpathPolygons():
        if len(polygon)>2:result.append((True,np.array([[p.x(),p.y()] for p in polygon])))
    # Keep existing open contours as clipped lines, never invent filled material for them.
    for coords in opened:
        for a,b in zip(coords[:-1],coords[1:]):
            delta=b-a;low=0.;high=1.;valid=True
            for j in range(2):
                if abs(delta[j])<1e-15:
                    if a[j]<lo[j] or a[j]>hi[j]:valid=False;break
                else:
                    t0,t1=sorted(((lo[j]-a[j])/delta[j],(hi[j]-a[j])/delta[j]))
                    low=max(low,t0);high=min(high,t1)
            if valid and low<high:result.append((False,np.array([a+low*delta,a+high*delta])))
    return result
