"""Camera-calibrated ruler and an interactive FreeCAD-style view cube."""
import itertools
import numpy as np
from PySide6 import QtCore,QtGui,QtWidgets as W
from vtkmodules.vtkRenderingAnnotation import vtkCubeAxesActor
from vtkmodules.vtkCommonCore import vtkStringArray
from cad_display import GUIDE_COLORS


class ViewCube(W.QWidget):
    def __init__(self, window):
        super().__init__(window.view.interactor)
        self.window = window
        self.setFixedSize(100, 110)
        self.right_inset = 7
        self.below_controls = 7
        self.setAttribute(QtCore.Qt.WA_TranslucentBackground)
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.setToolTip('点击面切换标准视图；点击棱或角切换斜视图；ISO 为等轴测。')
        self.vertices = np.array(list(itertools.product((-1., 1.), repeat=3)))
        self.faces = []
        for axis, labels in enumerate([('LEFT', 'RIGHT'), ('FRONT', 'BACK'), ('BOTTOM', 'TOP')]):
            other = [a for a in range(3) if a != axis]
            for sign, label in zip((-1, 1), labels):
                normal = np.eye(3)[axis] * sign
                ids = []
                for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                    coords = normal.copy()
                    coords[other] = x, y
                    ids.append(int(np.flatnonzero(np.all(self.vertices == coords, axis=1))[0]))
                self.faces.append((ids, normal, label))
        self.iso_rect = QtCore.QRectF(32, 89, 36, 18)
        self.rotation = None
        self.update_projection()
        self.parentWidget().installEventFilter(self)
        self.reposition()
        self.show()

    def reposition(self):
        surface_width = self.parentWidget().width()
        x = surface_width - self.width() - self.right_inset
        if x >= 0:
            self.move(x, 7)
        else:
            self.move(max(0, surface_width - self.width() - 7), self.below_controls)
        self.raise_()

    def eventFilter(self, obj, event):
        if event.type() in (QtCore.QEvent.Resize, QtCore.QEvent.Show):
            self.reposition()
        return False

    def update_projection(self):
        matrix = self.window.view.camera.GetViewTransformMatrix()
        rotation = np.array([[matrix.GetElement(i, j) for j in range(3)] for i in range(3)])
        if np.array_equal(self.rotation, rotation):
            return
        self.rotation = rotation
        transformed = self.vertices @ rotation.T
        projected = np.c_[50 + 24 * transformed[:, 0], 44 - 24 * transformed[:, 1]]
        self.hit_faces = []
        self.face_labels = []
        vertices, edges = set(), set()
        outline = QtGui.QPainterPath()
        for ids, normal, label in self.faces:
            view_normal = rotation @ normal
            if view_normal[2] <= .001:
                continue
            polygon = QtGui.QPolygonF([QtCore.QPointF(*projected[i]) for i in ids])
            self.hit_faces.append((polygon, normal))
            self.face_labels.append((label, view_normal))
            face = QtGui.QPainterPath()
            face.addPolygon(polygon)
            face.closeSubpath()
            outline = outline.united(face)
            vertices.update(ids)
            edges.update(tuple(sorted((a, b))) for a, b in zip(ids, ids[1:] + ids[:1]))
        self.hit_vertices = [(projected[i], self.vertices[i]) for i in sorted(vertices)]
        self.hit_edges = [(projected[a], projected[b], (self.vertices[a] + self.vertices[b]) / 2)
                          for a, b in sorted(edges)]
        # Limit mouse input to the cube silhouette (with edge tolerance) and ISO.
        stroke = QtGui.QPainterPathStroker()
        stroke.setWidth(9)
        silhouette = outline.united(stroke.createStroke(outline))
        region = QtGui.QRegion(silhouette.toFillPolygon().toPolygon())
        region |= QtGui.QRegion(self.iso_rect.adjusted(-1, -1, 1, 1).toAlignedRect())
        self.setMask(region)
        self.update()

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        font = QtGui.QFont('Arial')
        font.setBold(True)
        font.setPixelSize(9)
        painter.setFont(font)
        for (polygon, _), (label, normal) in zip(self.hit_faces, self.face_labels):
            shade = int(186 + 36 * np.dot(normal, [-.35, .8, .45]))
            painter.setBrush(QtGui.QColor(shade, shade + 6, shade + 12))
            painter.setPen(QtGui.QPen(QtGui.QColor('#526678'), 1.2))
            painter.drawPolygon(polygon)
            clip = QtGui.QPainterPath()
            clip.addPolygon(polygon)
            painter.save()
            painter.setClipPath(clip)
            painter.setPen(QtGui.QColor('#192d3d'))
            painter.drawText(polygon.boundingRect(), QtCore.Qt.AlignCenter, label)
            painter.restore()
        painter.setBrush(QtCore.Qt.NoBrush)
        painter.setPen(QtGui.QPen(QtGui.QColor('#526678'), 1))
        painter.drawRoundedRect(self.iso_rect, 4, 4)
        painter.setPen(QtGui.QColor('#253c4e'))
        painter.drawText(self.iso_rect, QtCore.Qt.AlignCenter, 'ISO')

    def mousePressEvent(self, event):
        event.accept()

    def mouseReleaseEvent(self, event):
        event.accept()
        if event.button() != QtCore.Qt.LeftButton or self.window.busy():
            return
        pos = event.position()
        if self.iso_rect.contains(pos):
            self.window.snap_camera((1, 1, 1))
            return
        point = np.array((pos.x(), pos.y()))
        vertex, direction = min(self.hit_vertices, key=lambda hit: np.linalg.norm(hit[0] - point))
        if np.linalg.norm(vertex - point) <= 4.5:
            self.window.snap_camera(direction)
            return
        closest = 3.5
        direction = None
        for a, b, edge_direction in self.hit_edges:
            segment = b - a
            t = np.clip(np.dot(point - a, segment) / np.dot(segment, segment), 0, 1)
            distance = np.linalg.norm(a + t * segment - point)
            if distance < closest:
                closest, direction = distance, edge_direction
        if direction is not None:
            self.window.snap_camera(direction)
            return
        for polygon, normal in self.hit_faces:
            if polygon.containsPoint(pos, QtCore.Qt.OddEvenFill):
                self.window.snap_camera(normal)
                return


class NavigationMixin:
    def __init__(self):
        self.ruler_range_mode='auto'
        self.ruler_manual_bounds=None
        super().__init__()
        self.view.hide_axes()
        self.orientation_axes=self.view.add_axes(interactive=False,viewport=(0,.025,.14,.22),
            color='#344758',x_color=GUIDE_COLORS[0],y_color=GUIDE_COLORS[1],z_color=GUIDE_COLORS[2],line_width=2)
        self.view.enable_parallel_projection()
        self.ruler=vtkCubeAxesActor();self.ruler.SetCamera(self.view.camera)
        self.ruler.SetFlyModeToClosestTriad();self.ruler.SetGridLineLocation(self.ruler.VTK_GRID_LINES_FURTHEST)
        self.ruler.SetTickLocationToOutside();self.ruler.SetLabelOffset(9);self.ruler.SetTitleOffset((16,16))
        self.ruler.SetScreenSize(10);self.ruler.SetUseTextActor3D(False)
        self.ruler.SetLabelScaling(False,0,0,0);self._axis_label_signature={};self._updating_labels=False
        self.ruler.SetXTitle('X (cm)');self.ruler.SetYTitle('Y (cm)');self.ruler.SetZTitle('Z (cm)')
        self.ruler.SetXLabelFormat('%.4g');self.ruler.SetYLabelFormat('%.4g');self.ruler.SetZLabelFormat('%.4g')
        self.ruler.DrawXGridlinesOn();self.ruler.DrawYGridlinesOn();self.ruler.DrawZGridlinesOn()
        self.ruler.XAxisMinorTickVisibilityOff();self.ruler.YAxisMinorTickVisibilityOff();self.ruler.ZAxisMinorTickVisibilityOff()
        self.ruler.SetEnableDistanceLOD(False);self.ruler.SetEnableViewAngleLOD(False)
        self.ruler.PickableOff();self.ruler.UseBoundsOff();self.ruler.SetVisibility(False)
        for i,axis in enumerate('XYZ'):
            for prop in [self.ruler.GetLabelTextProperty(i),self.ruler.GetTitleTextProperty(i)]:
                prop.SetColor(*GUIDE_COLORS[i]);prop.SetFontSize(13);prop.BoldOff();prop.ShadowOff()
            getattr(self.ruler,'Get'+axis+'AxesLinesProperty')().SetColor(.32,.39,.46)
            grid=getattr(self.ruler,'Get'+axis+'AxesGridlinesProperty')();grid.SetColor(.69,.74,.79);grid.SetOpacity(1)
        from vtkmodules.vtkRenderingCore import vtkRenderer
        self._ruler_renderer=vtkRenderer();rw=self.view.render_window
        layer=rw.GetNumberOfLayers();rw.SetNumberOfLayers(layer+1)
        self._ruler_renderer.SetLayer(layer);self._ruler_renderer.SetPreserveColorBuffer(True)
        self._ruler_renderer.SetPreserveDepthBuffer(False);self._ruler_renderer.InteractiveOff()
        self._ruler_renderer.SetActiveCamera(self.view.camera)
        self._ruler_renderer.AddViewProp(self.ruler);rw.AddRenderer(self._ruler_renderer)
        # vtkCubeAxesActor's internal followers can disappear even with LOD
        # disabled. Project explicit world-coordinate labels into the overlay.
        from vtkmodules.vtkRenderingCore import vtkTextActor
        self._ruler_text=[]
        for axis in range(3):
            self.ruler.GetLabelTextProperty(axis).SetOpacity(0)
            self.ruler.GetTitleTextProperty(axis).SetOpacity(0)
            row=[]
            for index in range(8):
                actor=vtkTextActor();actor.PickableOff()
                prop=actor.GetTextProperty();prop.SetColor(*GUIDE_COLORS[axis]);prop.SetFontSize(14)
                prop.SetJustificationToCentered();prop.SetVerticalJustificationToCentered()
                self._ruler_renderer.AddActor2D(actor);row.append(actor)
            self._ruler_text.append(row)
        toolbar=self.findChildren(W.QToolBar)[0]
        self.ruler_action=QtGui.QAction('网格标尺',self);self.ruler_action.setCheckable(True);self.ruler_action.setChecked(True)
        self.ruler_action.toggled.connect(self.set_ruler_visible);toolbar.addAction(self.ruler_action)
        self.ruler_settings_action=QtGui.QAction('标尺范围…',self)
        self.ruler_settings_action.triggered.connect(self.edit_ruler_range)
        self.ruler_auto_action=QtGui.QAction('恢复自动范围',self)
        self.ruler_auto_action.triggered.connect(lambda:self.set_ruler_range('auto',self.ruler_manual_bounds,fit=True))
        self.ruler_button=toolbar.widgetForAction(self.ruler_action)
        menu=W.QMenu(self.ruler_button)
        menu.addAction(self.ruler_settings_action);menu.addAction(self.ruler_auto_action)
        self.ruler_button.setMenu(menu)
        self.ruler_button.setPopupMode(W.QToolButton.MenuButtonPopup)
        self.update_ruler_tooltip()
        from origin_axes import OriginAxes
        self.origin_axes=OriginAxes(self.view)
        self.origin_axes_action=QtGui.QAction('坐标轴',self);self.origin_axes_action.setCheckable(True)
        self.origin_axes_action.setToolTip('显示/隐藏世界原点 (0, 0, 0) 的 XYZ 坐标轴；开启时将模型和原点一起纳入视野。')
        self.origin_axes_action.toggled.connect(self.set_origin_axes_visible)
        self.origin_axes_action.triggered.connect(lambda checked:self.fit() if checked else None)
        toolbar.addAction(self.origin_axes_action)
        self.input_action=self.input_dock.toggleViewAction()
        self.input_action.setText('输入文件')
        self.input_action.setToolTip('显示/隐藏右侧输入文件编辑区；编辑后需重建几何。启动时默认显示。')
        toolbar.addAction(self.input_action)
        self.view_cube=ViewCube(self)
        self._guide_camera_observer=self.view.camera.AddObserver('ModifiedEvent',self.camera_guide_changed)
        self._guide_render_observer=self.view.renderer.AddObserver('StartEvent',self.prepare_ruler)
        self.view.interactor.installEventFilter(self)

    def eventFilter(self,obj,event):
        return False

    def geometry_bounds(self):
        if hasattr(self,'_geometry_bounds_cached'):return self._geometry_bounds_cached
        bounds=getattr(self,'_display_bounds',[])
        if not bounds:return None
        a=np.asarray(bounds,dtype=float)
        return tuple(v for lo,hi in zip(a[:,::2].min(0),a[:,1::2].max(0)) for v in (float(lo),float(hi)))

    def ruler_bounds(self):
        return self.ruler_manual_bounds if self.ruler_range_mode=='manual' else self.geometry_bounds()

    def edit_ruler_range(self):
        if self.busy():return
        from ruler_settings import RulerRangeDialog
        dialog=RulerRangeDialog(self)
        dialog.exec()
        dialog.deleteLater()

    def set_ruler_range(self,mode,bounds,fit=False):
        from ruler_settings import read_range
        self.ruler_range_mode,self.ruler_manual_bounds=read_range(dict(ruler_mode=mode,ruler_bounds=bounds))
        self.update_ruler_tooltip()
        self.update_geometry_ruler()
        if fit and self.ruler_action.isChecked() and self.ruler_bounds() is not None:self.fit()
        else:self.view.render()

    def update_ruler_tooltip(self):
        mode='自动适应可见几何' if self.ruler_range_mode=='auto' else '手动范围'
        detail=''
        if self.ruler_range_mode=='manual':
            detail='\n'+'\n'.join(f'{axis}  {self.ruler_manual_bounds[2*i]:g} ～ {self.ruler_manual_bounds[2*i+1]:g} cm' for i,axis in enumerate('XYZ'))
        self.ruler_action.setToolTip('点击显示/隐藏标尺；右侧箭头可设置范围。\n当前为'+mode+detail)

    def load_text(self,path):
        if self.busy():return
        super().load_text(path)
        if self.worker is not None:self.worker.reset_ruler_on_install=True

    def loaded(self,result):
        if getattr(self.worker,'reset_ruler_on_install',False):
            self.ruler_range_mode='auto';self.ruler_manual_bounds=None
            self.update_ruler_tooltip()
        super().loaded(result)

    def update_geometry_ruler(self):
        if not hasattr(self,'ruler'):return
        bounds=self.ruler_bounds()
        if bounds is not None:
            self.ruler.SetBounds(bounds);self.ruler.SetXAxisRange(bounds[:2]);self.ruler.SetYAxisRange(bounds[2:4]);self.ruler.SetZAxisRange(bounds[4:])
            self.ruler.SetCamera(self.view.camera)
            self.update_ruler_labels()
        self.ruler.SetVisibility(bounds is not None and self.ruler_action.isChecked())
        self.update_origin_axes()

    def update_origin_axes(self):
        if hasattr(self,'origin_axes_action'):
            self.origin_axes.update(self.geometry_bounds() or getattr(self,'built_bounds',None),self.origin_axes_action.isChecked())

    def guide_geometry_bounds(self):
        bounds=self.geometry_bounds()
        if self.ruler_range_mode=='manual' and self.ruler_action.isChecked():
            manual=self.ruler_manual_bounds
            bounds=manual if bounds is None else tuple(v for i in (0,2,4) for v in (min(bounds[i],manual[i]),max(bounds[i+1],manual[i+1])))
        if not hasattr(self,'origin_axes_action') or not self.origin_axes_action.isChecked():return bounds
        self.update_origin_axes();guide=self.origin_axes.bounds
        if bounds is None:return guide
        return tuple(v for i in (0,2,4) for v in (min(bounds[i],guide[i]),max(bounds[i+1],guide[i+1])))

    def set_origin_axes_visible(self,visible):
        self.update_origin_axes();self.view.render()

    def camera_guide_changed(self,*_):
        self.view_cube.update_projection()

    def prepare_ruler(self,*_):
        if not hasattr(self,'ruler_action'):return
        if self.ruler_range_mode=='manual' and self.ruler_action.isChecked():
            # Include the user frame in the depth range after standard-view
            # navigation resets clipping against the geometry actors alone.
            self.view.renderer.ResetCameraClippingRange(self.guide_geometry_bounds())
        self._ruler_renderer.SetActiveCamera(self.view.camera)
        self._ruler_renderer.SetViewport(self.view.renderer.GetViewport())
        self.update_ruler_labels()
        self.project_ruler_text()
        for axis in 'XYZ':getattr(self.ruler,'Set'+axis+'AxisVisibility')(True)

    def project_ruler_text(self):
        from ruler_settings import labels_for
        bounds=self.ruler_bounds();visible=bounds is not None and self.ruler_action.isChecked()
        for row in self._ruler_text:
            for actor in row:actor.SetVisibility(False)
        if not visible:return
        renderer=self.view.renderer
        def project(point):
            renderer.SetWorldPoint(*point,1);renderer.WorldToDisplay()
            return np.asarray(renderer.GetDisplayPoint()[:2])
        center=project([(bounds[i]+bounds[i+1])/2 for i in (0,2,4)])
        occupied=[];width,height=self.view.render_window.GetSize()
        def place(actor,text,anchor,normal,distance):
            actor.SetInput(text)
            half=np.array([max(18,len(text)*5.5),12.])
            tangent=np.array([-normal[1],normal[0]])
            for extra,side in [(e,s) for e in (0,24,48,72) for s in (0,28,-28,56,-56)]:
                xy=anchor+normal*(distance+extra)+tangent*side
                xy=np.clip(xy,half+4,np.maximum(half+4,np.array([width,height])-half-4))
                lo,hi=xy-half-3,xy+half+3
                if any(np.all(hi>a) and np.all(lo<b) for a,b in occupied):continue
                occupied.append((lo,hi));actor.SetDisplayPosition(int(xy[0]),int(xy[1]));actor.SetVisibility(True);return
        for axis,row in enumerate(self._ruler_text):
            other=[i for i in range(3) if i!=axis];edges=[]
            for ends in itertools.product((0,1),repeat=2):
                point=np.zeros(3)
                for a,end in zip(other,ends):point[a]=bounds[2*a+end]
                point[axis]=bounds[2*axis];p=project(point)
                point[axis]=bounds[2*axis+1];q=project(point)
                edges.append((float(np.linalg.norm((p+q)/2-center)),p,q))
            _,p,q=max(edges,key=lambda e:e[0]);length=np.linalg.norm(q-p)
            if length<40:continue
            offset=(p+q)/2-center;norm=np.linalg.norm(offset)
            if norm<1:offset=np.array([-(q-p)[1],(q-p)[0]]);norm=np.linalg.norm(offset)
            offset=offset/max(norm,1)
            count=max(2,min(7,int(length/100)+1))
            labels=labels_for(np.linspace(bounds[2*axis],bounds[2*axis+1],count))
            for i,t in enumerate(np.linspace(0,1,count)):
                place(row[i],labels[i],p*(1-t)+q*t,offset,20)
            place(row[7],'XYZ'[axis]+' (cm)',(p+q)/2,offset,78)

    def update_ruler_labels(self):
        if not hasattr(self,'ruler') or self._updating_labels:return
        from ruler_settings import labels_for
        self._updating_labels=True
        try:
            bounds=self.ruler.GetBounds();center=np.array([(bounds[i]+bounds[i+1])/2 for i in (0,2,4)])
            for axis in range(3):
                points=[]
                for value in bounds[axis*2:axis*2+2]:
                    p=center.copy();p[axis]=value;self.view.renderer.SetWorldPoint(*p,1);self.view.renderer.WorldToDisplay()
                    points.append(np.array(self.view.renderer.GetDisplayPoint()[:2]))
                length=float(np.linalg.norm(points[1]-points[0]));count=max(2,min(7,int(length/100)+1))
                getattr(self.ruler,'Set'+'XYZ'[axis]+'AxisLabelVisibility')(length>=40)
                getattr(self.ruler,'Set'+'XYZ'[axis]+'Title')('XYZ'[axis]+' (cm)' if length>=35 else '')
                signature=(bounds[axis*2],bounds[axis*2+1],count)
                if self._axis_label_signature.get(axis)!=signature:
                    labels=vtkStringArray()
                    for text in labels_for(np.linspace(signature[0],signature[1],count)):labels.InsertNextValue(text)
                    self.ruler.SetAxisLabels(axis,labels);self._axis_label_signature[axis]=signature
        finally:self._updating_labels=False

    def fit(self):
        manual=hasattr(self,'ruler_action') and self.ruler_action.isChecked() and self.ruler_range_mode=='manual'
        if manual or (hasattr(self,'origin_axes_action') and self.origin_axes_action.isChecked()):
            self.view.reset_camera(bounds=self.guide_geometry_bounds())
        else:super().fit()
        if hasattr(self,'ruler'):self.view.camera.zoom(.85);self.view.render()

    def standard_view(self,plane):
        super().standard_view(plane)
        if self.ruler_range_mode=='manual' and self.ruler_action.isChecked():self.fit()

    def iso(self):
        self.standard_view('isometric')

    def set_ruler_visible(self,visible):
        self.update_geometry_ruler();self.view.render()

    def snap_camera(self,direction):
        if self.busy():return
        direction=np.asarray(direction,dtype=float);direction=direction/np.linalg.norm(direction)
        center=np.array(self.view.camera.focal_point);distance=max(self.view.camera.distance,1e-6)
        self.view.camera.position=center+direction*distance
        self.view.camera.up=(0,1,0) if abs(direction[2])>.999 else (0,0,1)
        self.view.reset_camera_clipping_range();self.view.render();self.view_cube.update()

    def guide_state(self):
        return dict(ruler=self.ruler_action.isChecked(),origin_axes=self.origin_axes_action.isChecked(),parallel_projection=bool(self.view.camera.parallel_projection),
                    ruler_mode=self.ruler_range_mode,ruler_bounds=self.ruler_manual_bounds,
                    parallel_scale=float(self.view.camera.parallel_scale))

    def apply_scene(self,state):
        from ruler_settings import read_range
        guide=state.get('view_guides',{})
        self.ruler_range_mode,self.ruler_manual_bounds=read_range(guide)
        self.update_ruler_tooltip()
        super().apply_scene(state)
        self.ruler_action.setChecked(guide.get('ruler',True))
        self.origin_axes_action.setChecked(guide.get('origin_axes',False))
        self.view.camera.parallel_projection=guide.get('parallel_projection',True)
        if 'parallel_scale' in guide:self.view.camera.parallel_scale=float(guide['parallel_scale'])
        self.update_geometry_ruler()
        self.view.render();self.view_cube.update()


def validate_guides(window):
    """Check geometry-attached world-coordinate bounds and camera following."""
    window.update_geometry_ruler();window.view.render()
    before=tuple(window.ruler.GetBounds());actual=window.geometry_bounds()
    assert actual is not None and np.allclose(before,actual)
    for axis,values in zip('XYZ',[actual[:2],actual[2:4],actual[4:]]):
        assert np.allclose(getattr(window.ruler,'Get'+axis+'AxisRange')(),values)
    original_scale=window.view.camera.parallel_scale;window.view.camera.zoom(2);window.view.render()
    assert np.allclose(window.ruler.GetBounds(),before) # World coordinates must NOT change with zoom.
    window.ruler_action.setChecked(False);assert not window.ruler.GetVisibility()
    window.ruler_action.setChecked(True);assert window.ruler.GetVisibility()
    window.view.camera.parallel_scale=original_scale
    # Deliver an actual Qt mouse event to a rendered cube face, then to its ISO control.
    window.snap_camera((1,1,1));window.view_cube.repaint()
    polygon,normal=next((p,n) for p,n in window.view_cube.hit_faces if n[2]==1)
    point=QtCore.QPointF(sum(p.x() for p in polygon)/len(polygon),sum(p.y() for p in polygon)/len(polygon))
    event=QtGui.QMouseEvent(QtCore.QEvent.MouseButtonRelease,point,QtCore.Qt.LeftButton,QtCore.Qt.NoButton,QtCore.Qt.NoModifier)
    W.QApplication.sendEvent(window.view_cube,event)
    direction=np.array(window.view.camera.position)-window.view.camera.focal_point;direction/=np.linalg.norm(direction)
    assert np.allclose(direction,normal)
    event=QtGui.QMouseEvent(QtCore.QEvent.MouseButtonRelease,window.view_cube.iso_rect.center(),QtCore.Qt.LeftButton,QtCore.Qt.NoButton,QtCore.Qt.NoModifier)
    W.QApplication.sendEvent(window.view_cube,event)
    direction=np.array(window.view.camera.position)-window.view.camera.focal_point;direction/=np.linalg.norm(direction)
    assert np.allclose(direction,np.ones(3)/np.sqrt(3))
    viewport=window.view.renderer.axes_widget.GetViewport();assert viewport[0]==0 and viewport[2]<.2 and viewport[3]<.3
    return dict(passed=True,unit='cm',geometry_bounds=list(actual),ruler_bounds=list(before),
                checks=['geometry-attached XYZ grid','world coordinate labels match visible geometry','world bounds stable on zoom',
                        'manual grid hide/show','bottom-left XYZ axes','Qt view-cube face click','Qt ISO click'])
