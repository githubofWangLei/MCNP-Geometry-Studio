"""World-coordinate planar sections with a lightweight, pan/zoom 2-D canvas."""
from studio_runtime.tasks import BackgroundTask
import math
import numpy as np
from PySide6 import QtCore,QtGui,QtWidgets as W
from vtkmodules.vtkCommonDataModel import vtkPlane
from vtkmodules.vtkFiltersCore import vtkCutter,vtkStripper
from vtkmodules.util.numpy_support import vtk_to_numpy
from cad_display import CAD_BACKGROUND


class SectionWorker(BackgroundTask):
    error_message='二维切面计算失败'
    def __init__(self,items,axis,position,signature,clip_specs=()):
        super().__init__();self.items=items;self.axis=axis;self.position=position;self.signature=signature
        self.clip_specs=clip_specs

    def execute(self):
        normal=np.eye(3)[self.axis];origin=normal*self.position
        plane=vtkPlane();plane.SetNormal(*normal);plane.SetOrigin(*origin)
        cutter=vtkCutter();cutter.SetCutFunction(plane)
        stripper=vtkStripper();stripper.SetInputConnection(cutter.GetOutputPort())
        stripper.JoinContiguousSegmentsOn();stripper.SetMaximumLength(10000000)
        other=[i for i in range(3) if i!=self.axis];records=[];open_count=0
        for i,(cid,material,raw,matrix) in enumerate(self.items):
            self.checkpoint()
            mesh=raw if np.array_equal(matrix,np.eye(4)) else raw.transform(matrix,inplace=False)
            bounds=mesh.GetBounds()
            if bounds[2*self.axis]<=self.position<=bounds[2*self.axis+1]:
                cutter.SetInputData(mesh);stripper.Update();section=stripper.GetOutput()
                if section.GetNumberOfPoints() and section.GetNumberOfLines():
                    points=vtk_to_numpy(section.GetPoints().GetData());lines=vtk_to_numpy(section.GetLines().GetData())
                    loops=[];offset=0
                    while offset<len(lines):
                        n=int(lines[offset]);ids=lines[offset+1:offset+1+n];offset+=n+1
                        if n<2:continue
                        coords=points[ids][:,other].copy()
                        closed=bool(ids[0]==ids[-1] or np.linalg.norm(coords[0]-coords[-1])<=1e-8*max(1,float(np.ptp(coords,axis=0).max())))
                        if not closed:open_count+=1
                        loops.append((closed,coords))
                    if self.clip_specs:
                        from section_clip import clip_section_loops
                        loops=clip_section_loops(loops,self.axis,self.position,self.clip_specs)
                    if loops:records.append(dict(cid=cid,material=material,loops=loops))
            if i%20==0:self.stage.emit(int(95*(i+1)/max(1,len(self.items))),f'正在计算 {"XYZ"[self.axis]} = {self.position:g} cm 剖面 · {i+1}/{len(self.items)}…')
        self.checkpoint()
        self.result=dict(axis=self.axis,position=self.position,records=records,open_contours=sum(not closed for record in records for closed,_ in record['loops']),signature=self.signature)


class SectionCanvas(W.QWidget):
    def __init__(self,parent=None):
        super().__init__(parent);self.setMinimumHeight(170)
        self.setToolTip('滚轮缩放，按住左键拖动平移。')
        self.setFocusPolicy(QtCore.Qt.StrongFocus)
        self.paths=[];self.colors={};self.result=None;self.stale=False;self.center=np.zeros(2)
        self.scale=1.;self.manual=False;self.drag=None;self.bounds=None

    def set_result(self,result,colors):
        self.result=result;self.colors=dict(colors);self.paths=[];all_bounds=[]
        for record in sorted(result['records'],key=lambda r:(r['material']!=0,r['cid'])):
            filled=QtGui.QPainterPath();filled.setFillRule(QtCore.Qt.OddEvenFill)
            opened=QtGui.QPainterPath()
            for closed,points in record['loops']:
                polygon=QtGui.QPolygonF([QtCore.QPointF(float(x),float(y)) for x,y in points])
                path=filled if closed else opened
                path.addPolygon(polygon)
                if closed:path.closeSubpath()
            rect=filled.boundingRect().united(opened.boundingRect())
            all_bounds.append(rect)
            margin=1e-9*max(1,abs(rect.left()),abs(rect.right()),abs(rect.top()),abs(rect.bottom()))
            self.paths.append((record['cid'],record['material'],filled,opened,rect.adjusted(-margin,-margin,margin,margin)))
        if all_bounds:
            self.bounds=all_bounds[0]
            for rect in all_bounds[1:]:self.bounds=self.bounds.united(rect)
        else:self.bounds=None
        self.stale=False;self.fit()

    def fit(self):self.manual=False;self.update()

    def plot_rect(self):
        # Reserve the top row for the camera button and section annotations.
        return QtCore.QRectF(self.rect()).adjusted(65,45,-22,-42)

    def mapping(self):
        rect=self.plot_rect()
        if not self.manual and self.bounds is not None:
            self.center=np.array([self.bounds.center().x(),self.bounds.center().y()])
            self.scale=max(1e-8,min(rect.width()/max(self.bounds.width()*1.1,1e-6),rect.height()/max(self.bounds.height()*1.1,1e-6)))
        return QtGui.QTransform(self.scale,0,0,-self.scale,rect.center().x()-self.center[0]*self.scale,rect.center().y()+self.center[1]*self.scale)

    def paintEvent(self,event):
        painter=QtGui.QPainter(self)
        try:
            self.draw_section(painter)
        finally:
            painter.end()

    def draw_section(self,painter,transparent=False):
        """Draw in widget coordinates, also used with a scaled image painter."""
        if not transparent:
            painter.fillRect(self.rect(),QtGui.QColor(CAD_BACKGROUND))
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        painter.setRenderHint(QtGui.QPainter.TextAntialiasing)
        rect=self.plot_rect();mapping=self.mapping()
        if not self.paths:
            painter.setPen(QtGui.QColor('#334155'))
            message='该位置没有剖面，请调整位置或栅元显隐。' if self.result else '选择轴和坐标后，点击“更新切面”。'
            if self.stale:message='切面设置已更改，请点击“更新切面”。'
            painter.drawText(self.rect(),QtCore.Qt.AlignCenter,message)
            return
        inverse,_=mapping.inverted();world=inverse.mapRect(rect)
        target=90/max(self.scale,1e-12);power=10**math.floor(math.log10(target))
        step=next((f*power for f in (1,2,5,10) if f*power>=target),10*power)
        painter.setPen(QtGui.QPen(QtGui.QColor('#a5b4c1'),1))
        for axis in range(2):
            low=world.left() if axis==0 else world.top();high=world.right() if axis==0 else world.bottom()
            for value in np.arange(math.ceil(low/step)*step,high+step*.001,step):
                point=mapping.map(QtCore.QPointF(value,0) if axis==0 else QtCore.QPointF(0,value))
                if axis==0:painter.drawLine(QtCore.QPointF(point.x(),rect.top()),QtCore.QPointF(point.x(),rect.bottom()))
                else:painter.drawLine(QtCore.QPointF(rect.left(),point.y()),QtCore.QPointF(rect.right(),point.y()))
        stroke_scale=painter.deviceTransform().m11()
        painter.save();painter.setClipRect(rect);painter.setWorldTransform(mapping,True)
        for cid,material,filled,opened,bounds in self.paths:
            if not bounds.intersects(world):continue
            color=QtGui.QColor(self.colors.get(material,'#e5e7eb'))
            edge=QtGui.QPen(QtGui.QColor('#1c2938'));edge.setCosmetic(True);edge.setWidthF(.7*stroke_scale)
            painter.setPen(edge);painter.setBrush(color);painter.drawPath(filled)
            edge.setColor(color);edge.setWidthF(1.2*stroke_scale);painter.setPen(edge);painter.setBrush(QtCore.Qt.NoBrush);painter.drawPath(opened)
        painter.restore();painter.setPen(QtGui.QColor('#334155'))
        for axis in range(2):
            low=world.left() if axis==0 else world.top();high=world.right() if axis==0 else world.bottom()
            for value in np.arange(math.ceil(low/step)*step,high+step*.001,step):
                point=mapping.map(QtCore.QPointF(value,0) if axis==0 else QtCore.QPointF(0,value))
                text=f'{0 if abs(value)<step*1e-7 else value:.5g}'
                label=QtCore.QRectF(point.x()-38,rect.bottom()+3,76,20) if axis==0 else QtCore.QRectF(0,point.y()-10,60,20)
                painter.drawText(label,QtCore.Qt.AlignCenter if axis==0 else QtCore.Qt.AlignRight|QtCore.Qt.AlignVCenter,text)
        axes=[a for a in 'XYZ' if a!='XYZ'[self.result['axis']]]
        painter.drawText(QtCore.QRectF(rect.left(),rect.bottom()+22,rect.width(),18),QtCore.Qt.AlignCenter,axes[0]+' (cm)')
        painter.drawText(QtCore.QRectF(43,12,60,18),QtCore.Qt.AlignLeft,axes[1]+' (cm)')
        if self.stale:
            painter.setPen(QtGui.QColor('#805009'));painter.drawText(QtCore.QRectF(112,12,max(0,rect.right()-112),18),QtCore.Qt.AlignLeft,'待更新：点击“更新切面”')

    def wheelEvent(self,event):
        if self.bounds is None:return
        mapping=self.mapping();inverse,_=mapping.inverted();anchor=inverse.map(event.position())
        self.manual=True;self.scale=float(np.clip(self.scale*1.2**(event.angleDelta().y()/120),1e-8,1e9))
        rect=self.plot_rect();self.center=np.array([anchor.x()-(event.position().x()-rect.center().x())/self.scale,
            anchor.y()+(event.position().y()-rect.center().y())/self.scale]);self.update();event.accept()

    def mousePressEvent(self,event):
        if event.button()==QtCore.Qt.LeftButton:self.mapping();self.drag=event.position();event.accept()

    def mouseMoveEvent(self,event):
        if self.drag is None:return
        delta=event.position()-self.drag;self.drag=event.position();self.manual=True
        self.center+=np.array([-delta.x(),delta.y()])/max(self.scale,1e-12);self.update();event.accept()

    def mouseReleaseEvent(self,event):self.drag=None;event.accept()


class SectionMixin:
    def __init__(self):
        self._section_result=None
        super().__init__()
        self.section_page=W.QWidget()
        layout=W.QVBoxLayout(self.section_page)
        layout.setContentsMargins(0,0,0,0)
        self.section_canvas=SectionCanvas()
        layout.addWidget(self.section_canvas,1)
        self.section_controls=W.QWidget()
        bar=W.QHBoxLayout(self.section_controls)
        bar.setContentsMargins(4,0,4,0)
        self.section_axis=W.QComboBox();self.section_axis.addItems(['X','Y','Z']);self.section_axis.setCurrentIndex(1)
        self.section_position=W.QDoubleSpinBox();self.section_position.setRange(-1e7,1e7);self.section_position.setDecimals(6)
        self.section_position.setSuffix(' cm');self.section_position.setValue(0)
        self.section_follow=W.QCheckBox('跟随栅元显隐');self.section_follow.setChecked(True)
        self.section_follow.setParent(self.section_page)
        self.section_follow.hide()
        self.section_update_button=W.QPushButton('更新切面')
        self.section_update_button.clicked.connect(self.show_section)
        self.section_fit_button=W.QPushButton('适应切面')
        self.section_fit_button.clicked.connect(self.section_canvas.fit)
        self.section_return_button=W.QPushButton('返回三维')
        self.section_return_button.clicked.connect(self.show_3d_view)
        for widget in [W.QLabel('切面'),self.section_axis,W.QLabel('='),self.section_position,
                       self.section_update_button,self.section_fit_button]:bar.addWidget(widget)
        bar.addStretch()
        bar.addWidget(self.section_return_button)
        layout.addWidget(self.section_controls)
        self.section_status=W.QLabel('选择切面轴和世界坐标（cm）。')
        self.section_status.setWordWrap(True)
        layout.addWidget(self.section_status)
        self.section_axis.currentIndexChanged.connect(self.mark_section_stale)
        self.section_position.valueChanged.connect(self.mark_section_stale);self.section_follow.toggled.connect(self.mark_section_stale)
        self.section_position.lineEdit().returnPressed.connect(self.show_section)
        self.section_action=QtGui.QAction('二维切面',self)
        self.section_action.setCheckable(True)
        self.section_action.setToolTip('在主视图显示指定坐标的二维切面，再次点击返回三维')
        self.section_action.toggled.connect(self.toggle_section_view)
        self.menus['视图'].addAction(self.section_action)
        self.menus['几何'].addAction('显示二维切面…',self.show_section)
        self._restore_section_timer=QtCore.QTimer(self)
        self._restore_section_timer.setSingleShot(True)
        self._restore_section_timer.timeout.connect(self.restore_section)

    def is_section_view(self):
        return hasattr(self,'cad_stack') and self.cad_stack.currentWidget() is self.section_page

    def set_section_view(self,active):
        target=self.section_page if active else self.view.interactor
        if self.cad_stack.currentWidget() is not target:
            self.cad_stack.setCurrentWidget(target)
            (self.section_canvas if active else target).setFocus()
        with QtCore.QSignalBlocker(self.section_action):self.section_action.setChecked(active)
        if hasattr(self,'solid_cut_action') and self.solid_cut_action.isChecked():
            self.clip_editor.setVisible(not active)

    def show_3d_view(self):
        self._restore_section_timer.stop()
        self.set_section_view(False)

    def toggle_section_view(self,active):
        if not active:
            self.show_3d_view()
        elif self.busy():
            with QtCore.QSignalBlocker(self.section_action):self.section_action.setChecked(self.is_section_view())
        elif self._section_result is not None and self._section_result['signature']==self.section_signature():
            self.set_section_view(True)
        else:
            self.show_section()

    def section_signature(self):
        # The 3-D renderer may still be applying an earlier clipping request.
        ids=[cid for cid in self.meshes if cid in self.cell_items and self.cell_items[cid].checkState(0)==QtCore.Qt.Checked]
        return (id(self.meshes),self.section_axis.currentIndex(),self.section_position.value(),True,self.section_clip_specs(),
                tuple((cid,id(self.meshes[cid]),self.transforms.get(cid,np.eye(4)).tobytes()) for cid in ids))

    def section_clip_specs(self):
        specs=[(axis,value,reverse) for axis,(enabled,value,reverse) in enumerate(self.clip_state()) if enabled]
        if self.clip.isChecked():specs.insert(0,(self.axis.currentIndex(),self.position.value(),self.invert.isChecked()))
        return tuple(specs)

    def mark_section_stale(self,*_):
        if self._section_result is not None:
            self.section_canvas.stale=self._section_result['signature']!=self.section_signature();self.section_canvas.update()

    def refresh(self,*args):
        super().refresh(*args)
        if not hasattr(self,'section_canvas'):return
        self.section_canvas.colors=dict(self.material_colors)
        if self._section_result is not None:
            if self._section_result['signature'][0]!=id(self.meshes):
                self.clear_section_result()
            else:self.section_canvas.stale=self._section_result['signature']!=self.section_signature()
            self.section_canvas.update()

    def clear_section_result(self):
        self._section_result=None
        self.section_canvas.paths.clear()
        self.section_canvas.bounds=None
        self.section_canvas.result=None
        self.section_canvas.stale=False
        self.section_canvas.fit()
        self.section_status.setText('选择切面轴和世界坐标（cm）。')

    def loaded(self,result):
        if hasattr(self,'cad_stack'):
            self.show_3d_view()
            self.clear_section_result()
        super().loaded(result)

    def fit(self):
        if self.is_section_view():
            self.section_canvas.fit()
        else:super().fit()

    def standard_view(self,plane):
        if self.is_section_view():self.show_3d_view()
        super().standard_view(plane)

    def show_section(self):
        if self.busy():return
        self._restore_section_timer.stop()
        self.set_section_view(True)
        if not self.meshes:
            self.section_status.setText('请先加载要查看的几何。')
            return
        signature=self.section_signature()
        items=[(cid,self.model.scene[cid].material,self.meshes[cid],self.transforms.get(cid,np.eye(4)).copy()) for cid,_,_ in signature[-1]]
        job=SectionWorker(items,self.section_axis.currentIndex(),self.section_position.value(),signature,self.section_clip_specs())
        self.tasks.start(job,'正在计算二维切面…',self.finish_section_job,title='二维切面',button_text='取消')

    def finish_section_job(self,job):
        if job.cancelled:self.cancel_build();return
        if job.error:
            self.end_loading();W.QMessageBox.warning(self,'剖面失败',job.error);return
        self._section_result=job.result;job.result=None
        self.section_canvas.set_result(self._section_result,self.material_colors)
        result=self._section_result;axes=[a for a in 'XYZ' if a!='XYZ'[result['axis']]]
        text=f'{"XYZ"[result["axis"]]} = {result["position"]:g} cm · {len(result["records"])} 个栅元截面 · 横轴 {axes[0]} / 纵轴 {axes[1]}'
        if result['open_contours']:text+=f' · {result["open_contours"]} 条开放轮廓仅显示边界'
        self.section_status.setText(text);self.end_loading();self.statusBar().showMessage(text)

    def capture_state(self):
        state=super().capture_state()
        if hasattr(self,'section_axis'):
            state['cad_view']='2d' if self.is_section_view() else '3d'
            state['section_settings']=dict(axis=self.section_axis.currentIndex(),position=self.section_position.value(),follow=True)
        return state

    def apply_state_settings(self,state):
        restored=dict(state)
        if hasattr(self,'cad_stack'):
            name=state.get('lower_tab_name','栅元信息' if state.get('lower_tab',0)==0 else '解析与重建报告')
            legacy_section=name in ('二维切面','二维剖面')
            # Before v0.53 the section tab was below a permanently visible 3D viewport.
            active=state.get('cad_view','3d')=='2d'
            restored['lower_tab_name']='栅元信息' if legacy_section else name
            self.show_3d_view()
            settings=state.get('section_settings',{})
            self.section_axis.setCurrentIndex(settings.get('axis',1));self.section_position.setValue(settings.get('position',0))
            self.section_follow.setChecked(True);self.mark_section_stale()
        super().apply_state_settings(restored)
        if hasattr(self,'cad_stack') and active:
            self.set_section_view(True)
            self._restore_section_timer.start(0)

    def restore_section(self):
        if not self.is_section_view():return
        if self.busy():self._restore_section_timer.start(50)
        else:self.show_section()
