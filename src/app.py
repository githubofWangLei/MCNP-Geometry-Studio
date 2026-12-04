import os
os.environ['QT_API'] = 'pyside6'
import sys
import json
import hashlib
from pathlib import Path
import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets as W
from pyvistaqt import QtInteractor
from advanced import Model, build_mesh
from cad_display import CAD_BACKGROUND

ASSETS = Path(__file__).resolve().parent
ROOT = Path(sys.executable).parent if getattr(sys,'frozen',False) else ASSETS


class Builder(QtCore.QThread):
    ready = QtCore.Signal(object, object)
    progress = QtCore.Signal(str)
    chunk = QtCore.Signal(object)
    def __init__(self, model, ids, bounds, resolution,read_cache=True,existing_meshes=None):
        super().__init__()
        self.model, self.ids, self.bounds, self.resolution = model, ids, bounds, resolution
        self.completed_ids=set();self.result=None
        self.read_cache=read_cache
        self.expanded_bounds=None
        self.existing_bytes=sum(m.GetActualMemorySize()*1024 for m in (existing_meshes or {}).values())
    def run(self):
        from reconstruction import run
        from diagnostics import failure,record
        def checkpoint():
            if self.isInterruptionRequested():raise InterruptedError('已取消重建')
        try:
            import copy
            self.model=copy.copy(self.model)
            self.model._checkpoint=checkpoint
            scope=getattr(self.model,'deferred_scope_ids',None)
            if scope and np.allclose(self.bounds,self.model.deferred_scope_bounds,rtol=0,atol=.000500001):
                self.bounds=self.model.deferred_scope_bounds
                if not scope.issuperset(self.ids):
                    self.progress.emit('正在计算补建栅元所需的全模型范围…')
                    self.bounds=self.model.default_bounds()
                    self.expanded_bounds=self.bounds
            result=run(self.model,self.bounds,self.resolution,self.model.source,ids=self.ids,read_cache=self.read_cache,checkpoint=checkpoint,progress=lambda value,text:self.progress.emit(text),existing_bytes=self.existing_bytes)
            self.completed_ids=result['done'];self.quality=result['quality'];self.statuses=result['cell_status']
            self.result=(result['meshes'],result['logs']);self.ready.emit(*self.result)
        except InterruptedError:
            self.result=None;record('supplement_cancelled')
        except Exception:
            self.expanded_bounds=None
            failure('统一补建任务失败');self.result=({},['重建失败，详细信息已记录到诊断日志。']);self.ready.emit(*self.result)


class BaseWindow(W.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('MCNP Geometry Studio · 本地几何工作台')
        self.resize(1480, 920)
        self.model = None; self.meshes = {}; self.actors = {}; self.transforms = {};self.render_actors=[]
        self._displayed_meshes={}
        self.path = None; self.worker = None; self.dirty = False
        self.cell_items={};self.material_items={};self.material_colors={};self.empty_cells=set()
        toolbar = self.addToolBar('三维视图'); toolbar.setMovable(False)
        for label, slot in [('重建几何', self.rebuild),
                            ('适应窗口', self.fit), ('等轴测', self.iso),
                            ('XY', lambda:self.standard_view('xy')), ('XZ',lambda:self.standard_view('xz')),
                            ('YZ',lambda:self.standard_view('yz'))]:
            toolbar.addAction(label, slot)
        split = W.QSplitter(); self.setCentralWidget(split)
        left = W.QWidget(); form = W.QVBoxLayout(left)
        scroll=W.QScrollArea();scroll.setWidgetResizable(True);scroll.setWidget(left);split.addWidget(scroll)
        title = W.QLabel('MCNP 几何'); title.setStyleSheet('font-size:22px;font-weight:600'); form.addWidget(title)
        form.addWidget(W.QLabel('坐标单位 cm · 三维模型为采样预览'))
        self.model_summary=W.QLabel('打开输入文件后显示栅元与曲面数量');self.model_summary.setWordWrap(True);form.addWidget(self.model_summary)
        self.table = W.QTreeWidget(); self.table.setHeaderLabels(['材料 → 栅元','状态']); form.addWidget(self.table, 2)
        self.table.setMinimumHeight(190);self.table.setColumnWidth(0,230)
        self.table.itemChanged.connect(self.visibility); self.table.currentItemChanged.connect(self.selection)
        self.table.itemDoubleClicked.connect(lambda item,column:self.change_color() if item.parent() is None else None)
        self.search=W.QLineEdit();self.search.setPlaceholderText('搜索栅元号、材料、路径或状态');form.insertWidget(2,self.search)
        self.search.textChanged.connect(self.filter_rows)
        buttons = W.QHBoxLayout()
        for text, fn in [('全显',lambda:self.show_all(True)),('全隐',lambda:self.show_all(False)),('隔离选中',self.isolate)]:
            b=W.QPushButton(text); b.clicked.connect(fn); buttons.addWidget(b)
        form.addLayout(buttons)
        box = W.QGroupBox('采样范围与精度'); grid = W.QGridLayout(box); self.bounds=[]
        for i, axis in enumerate('XYZ'):
            grid.addWidget(W.QLabel(axis),i,0)
            for j, value in enumerate((-15.,15.)):
                s=self.spin(-1e7,1e7,value); grid.addWidget(s,i,j+1); self.bounds.append(s)
        grid.addWidget(W.QLabel('参考精度 / 均匀点数'),3,0)
        self.res=W.QSpinBox(); self.res.setRange(24,180); self.res.setValue(150); grid.addWidget(self.res,3,1,1,2)
        self.adaptive=W.QCheckBox('自适应细分（壁厚／曲率）');self.adaptive.setChecked('--uniform-mesh' not in sys.argv)
        self.adaptive.setToolTip('按局部曲率、薄层与插值误差加密；每轴采样点作为参考质量。达到预算时在报告注明，无法安全重建时回退均匀网格。')
        grid.addWidget(self.adaptive,4,0,1,3)
        from cell_scope import WorkerChoice
        self.parallel_workers=WorkerChoice()
        data_dir=os.environ.get('MCNP_STUDIO_DATA_DIR')
        self._performance_settings=(QtCore.QSettings(str(Path(data_dir)/'performance.ini'),QtCore.QSettings.IniFormat)
            if data_dir else QtCore.QSettings('MCNPGeometryStudio','Performance'))
        preferred=self._performance_settings.value('workers',0,type=int)
        self.parallel_workers.setValue(preferred)
        self.parallel_workers.valueChanged.connect(self.parallel_setting_changed)
        grid.addWidget(W.QLabel('加载并行'),5,0);grid.addWidget(self.parallel_workers,5,1,1,2)
        b=W.QPushButton('按当前设置重建'); b.clicked.connect(self.rebuild); grid.addWidget(b,6,0,1,2)
        self.cancel=W.QPushButton('取消'); self.cancel.clicked.connect(self.cancel_build); grid.addWidget(self.cancel,6,2)
        form.addWidget(box)
        box=W.QGroupBox('显示与选中栅元操作'); g=W.QGridLayout(box)
        self.opacity=self.spin(0.05,1,1,0.05); g.addWidget(W.QLabel('全局不透明度'),0,0); g.addWidget(self.opacity,0,1)
        self.opacity.valueChanged.connect(self.appearance)
        self.wire=W.QCheckBox('线框'); self.wire.toggled.connect(self.appearance); g.addWidget(self.wire,0,2)
        self.color=W.QPushButton('修改材料颜色'); self.color.clicked.connect(self.change_color); g.addWidget(self.color,1,0,1,2)
        self.xyz=[]; self.angles=[]
        for row,label,target in [(2,'平移 cm',self.xyz),(3,'旋转 °',self.angles)]:
            g.addWidget(W.QLabel(label),row,0)
            for col in range(3):
                s=self.spin(-1e6,1e6,0); g.addWidget(s,row,col+1); target.append(s)
        b=W.QPushButton('对选中几何应用增量'); b.clicked.connect(self.transform); g.addWidget(b,4,0,1,4)
        b=W.QPushButton('恢复选中原始几何'); b.clicked.connect(self.reset_transform); g.addWidget(b,5,0,1,4)
        form.addWidget(box)
        box=W.QGroupBox('全局剖切（世界坐标）'); g=W.QHBoxLayout(box)
        self.clip=W.QCheckBox('启用'); self.axis=W.QComboBox(); self.axis.addItems(['X','Y','Z']); self.position=self.spin(-1e7,1e7,0)
        self.invert=W.QCheckBox('反向')
        for w in [self.clip,self.axis,self.position,self.invert]: g.addWidget(w)
        self.clip.toggled.connect(self.refresh); self.axis.currentIndexChanged.connect(self.refresh)
        self.position.valueChanged.connect(self.refresh); self.invert.toggled.connect(self.refresh); form.addWidget(box)
        hint=W.QLabel('平移、旋转和剖切仅修改视图工程及导出网格；\n不会改写 MCNP 曲面卡。滚轮缩放，拖动旋转。'); hint.setWordWrap(True); form.addWidget(hint)
        right=W.QSplitter(QtCore.Qt.Vertical); split.addWidget(right)
        self.view=QtInteractor(self); right.addWidget(self.view.interactor)
        self.view.set_background(CAD_BACKGROUND); self.view.add_axes(); self.view.enable_trackball_style()
        self.details_tabs=tabs=W.QTabWidget(); right.addWidget(tabs)
        self.editor=W.QPlainTextEdit(); self.editor.setFont(QtGui.QFont('Consolas',10))
        self.input_dock=W.QDockWidget('输入文件（编辑后重建）',self)
        self.input_dock.setObjectName('inputEditorDock')
        self.input_dock.setAllowedAreas(QtCore.Qt.RightDockWidgetArea)
        self.input_dock.setFeatures(W.QDockWidget.DockWidgetClosable)
        self.input_dock.setMinimumWidth(260);self.input_dock.setWidget(self.editor)
        self.addDockWidget(QtCore.Qt.RightDockWidgetArea,self.input_dock)
        self.resizeDocks([self.input_dock],[380],QtCore.Qt.Horizontal)
        self.input_dock.show()
        self.editor.textChanged.connect(self.edited)
        self.log=W.QPlainTextEdit(); self.log.setReadOnly(True); tabs.addTab(self.log,'解析与重建报告')
        split.setSizes([440,1040]); right.setSizes([620,230])
        self.statusBar().showMessage('就绪 · 不依赖 MCNP 安装 · 仅支持已列明的几何子集')
        if len(sys.argv)>1 and Path(sys.argv[1]).is_file():
            if Path(sys.argv[1]).suffix.lower()=='.mgstate':self.load_state_path(Path(sys.argv[1]))
            else:self.load_text(Path(sys.argv[1]))

    def spin(self,lo,hi,v,step=1):
        s=W.QDoubleSpinBox(); s.setRange(lo,hi); s.setDecimals(3); s.setValue(v); s.setSingleStep(step)
        s.setMinimumWidth(60);s.setMaximumWidth(125);s.setSizePolicy(W.QSizePolicy.Ignored,W.QSizePolicy.Fixed)
        return s
    def edited(self): self.dirty=True
    def filter_rows(self,text):
        text=text.strip().lower();self.table.setUpdatesEnabled(False)
        menu=getattr(self,'show_clipped_placements',None)
        hide_repeats=not text and menu is not None and not menu.isChecked()
        built_sources=getattr(self,'_built_by_source',{})
        for mat,group in self.material_items.items():
            group_match=text in f'材料 m{mat}'
            matches=False
            for i in range(group.childCount()):
                item=group.child(i)
                match=not text or group_match or text in (item.text(0)+' '+item.text(1)+' '+item.toolTip(0)).lower()
                if hide_repeats:
                    key=item.data(0,QtCore.Qt.UserRole)
                    if getattr(self,'cell_status',{}).get(key)=='placement_empty' and built_sources.get(self.model.scene[key].source):
                        match=False
                item.setHidden(not match);matches |= match
            group.setHidden(not matches)
            if text and matches:group.setExpanded(True)
        self.table.setUpdatesEnabled(True)
    def message(self,s): self.log.appendPlainText(str(s))
    def parallel_setting_changed(self,*_):
        value=self.parallel_workers.currentData()
        self._performance_settings.setValue('workers',value)
        if self.model is not None:self.model.parallel_workers=value
    def selected(self):
        item=self.table.currentItem()
        return item.data(0,QtCore.Qt.UserRole) if item else None
    def selected_material(self):
        item=self.table.currentItem()
        return item.data(0,QtCore.Qt.UserRole+1) if item else None
    def material_color(self,mat):
        if mat not in self.material_colors:
            self.material_colors[mat]='#89949f' if mat==0 else QtGui.QColor.fromHsvF((mat*0.61803398875)%1,0.52,0.88).name()
        return self.material_colors[mat]
    def cell_color(self,cid):return self.material_color(self.model.scene[cid].material)
    def set_material_color(self,mat,color,render=True):
        c=QtGui.QColor(color)
        if not c.isValid():raise ValueError('无效的材料颜色')
        self.material_colors[int(mat)]=c.name()
        group=self.material_items.get(int(mat))
        if group:
            blocked=self.table.blockSignals(True)
            pix=QtGui.QPixmap(16,16);pix.fill(c);group.setIcon(0,QtGui.QIcon(pix))
            group.setToolTip(0,f'材料 M{mat} · {c.name()}\n双击材料行或点击“修改材料颜色”可调整整组颜色。')
            self.table.blockSignals(blocked)
        if render:self.refresh()
    def sync_groups(self,groups=None):
        blocked=self.table.blockSignals(True)
        for group in self.material_items.values() if groups is None else groups:
            n=sum(group.child(i).checkState(0)==QtCore.Qt.Checked for i in range(group.childCount()))
            group.setCheckState(0,QtCore.Qt.Checked if n==group.childCount() else QtCore.Qt.PartiallyChecked if n else QtCore.Qt.Unchecked)
        self.table.blockSignals(blocked)
    def busy(self): return self.worker is not None and self.worker.isRunning()
    def confirm_discard(self):
        return not self.dirty or W.QMessageBox.question(self,'未保存的输入','输入编辑尚未保存，是否放弃这些修改？') == W.QMessageBox.Yes
    def load_text(self,path):
        raw=Path(path).read_bytes()
        try: text=raw.decode('utf-8-sig')
        except UnicodeDecodeError: text=raw.decode('gb18030')
        self.path=Path(path); self.editor.setPlainText(text); self.dirty=False; self.rebuild()
    def example(self):
        if not self.busy() and self.confirm_discard(): self.load_text(ASSETS/'examples'/'demo.i')
    def open_file(self):
        if self.busy() or not self.confirm_discard(): return
        p,_=W.QFileDialog.getOpenFileName(self,'打开 MCNP 输入','','MCNP 输入 (*.i *.inp *.mcnp *.txt);;全部文件 (*)')
        if p:
            try:self.load_text(p)
            except Exception as e: W.QMessageBox.warning(self,'读取失败',str(e))
    def save_input(self):
        p,_=W.QFileDialog.getSaveFileName(self,'另存 MCNP 输入',str(self.path or ROOT/'model.i'),'MCNP 输入 (*.i);;全部文件 (*)')
        if p:
            try:Path(p).write_text(self.editor.toPlainText(),encoding='utf-8'); self.path=Path(p); self.dirty=False
            except Exception as e:W.QMessageBox.warning(self,'保存失败',str(e))
    def rebuild(self):
        if self.busy(): return
        try:
            bounds=[s.value() for s in self.bounds]
            if any(bounds[i]>=bounds[i+1] for i in (0,2,4)): raise ValueError('范围上界必须大于下界')
            model=Model(self.editor.toPlainText())
        except Exception as e: W.QMessageBox.warning(self,'无法解析',str(e)); return
        self.model=model; self.built_source=self.editor.toPlainText(); self.built_bounds=bounds;self.built_resolution=self.res.value(); self.log.clear()
        if getattr(self,'previous_source',None)!=self.built_source and len(model.surfaces)>100:
            bounds=model.default_bounds()
            for s,v in zip(self.bounds,bounds):s.setValue(v)
            self.built_bounds=bounds
        self.previous_source=self.built_source
        self.message(f'{model.title}\n{len(model.cells)} 个栅元，{len(model.surfaces)} 个可解析曲面')
        for d in model.diagnostics:self.message(d)
        self.message(f'宇宙数 {len(model.universes)}；展开后 {len(model.scene)} 个实例；包含父容器截断及 FILL 变换。')
        self.message('平面凸体直接重建；其他栅元使用连续曲面场，按设置的每轴精度重建，无大型装配 36 点上限。')
        self.table.blockSignals(True);self.table.setUpdatesEnabled(False); self.table.clear()
        self.cell_items={};self.material_items={};self.empty_cells=set()
        for mat in sorted({c.material for c in model.scene.values()}):
            group=W.QTreeWidgetItem([f'材料 M{mat}'+('（空区）' if mat==0 else ''),''])
            group.setData(0,QtCore.Qt.UserRole+1,mat);group.setCheckState(0,QtCore.Qt.Unchecked)
            self.table.addTopLevelItem(group);self.material_items[mat]=group
            self.set_material_color(mat,self.material_color(mat),render=False)
        ids=[]
        for cid,c in model.scene.items():
            outside=bool(__import__('re').search(r'(?i)imp\s*:[nphe,]+\s*=\s*0(?:\s|$)',c.parameters))
            outside=outside or (len(model.scene)>100 and c.material==0)
            item=W.QTreeWidgetItem([f'栅元 {c.source}',c.error or ('默认隐藏：空区/外部' if outside else '待重建')])
            item.setData(0,QtCore.Qt.UserRole,cid); item.setToolTip(0,'装配路径 '+c.path+'\n'+c.expression+'\n'+c.parameters)
            item.setData(0,QtCore.Qt.UserRole+1,c.material)
            item.setCheckState(0,QtCore.Qt.Unchecked if c.error or outside else QtCore.Qt.Checked)
            self.material_items[c.material].addChild(item);self.cell_items[cid]=item
            if not c.error and not outside:ids.append(cid)
        for mat,group in self.material_items.items():
            source_count=len({model.scene[group.child(i).data(0,QtCore.Qt.UserRole)].source for i in range(group.childCount())})
            group.setText(1,f'{source_count} 栅元 / {group.childCount()} 实例');group.setExpanded(len(model.scene)<100)
        self.table.blockSignals(False);self.sync_groups();self.table.setUpdatesEnabled(True)
        self.filter_rows(self.search.text())
        self.meshes={}; self.transforms={}; self.refresh()
        self.worker=Builder(model,ids,bounds,self.res.value()); self.worker.ready.connect(self.built)
        self.worker.chunk.connect(self.partial_built)
        self.worker.progress.connect(self.statusBar().showMessage); self.worker.start()
    def cancel_build(self):
        if self.busy():self.worker.requestInterruption()
    def built(self,meshes,logs):
        self.worker.wait()
        self.meshes=meshes
        self.empty_cells.update(self.worker.completed_ids-set(meshes))
        for cid in meshes:self.transforms[cid]=np.eye(4)
        for s in logs:self.message(s)
        self.update_rows()
        self.refresh(); self.fit()
        self.statusBar().showMessage(f'完成：{len(meshes)} 个非空栅元 · 平面精确相交 / 曲面局部采样')
    def update_rows(self):
        self.table.setUpdatesEnabled(False)
        for cid,item in self.cell_items.items():
            if cid in self.meshes:item.setText(1,f'{self.meshes[cid].n_cells:,} 三角面')
            elif item.checkState(0)==QtCore.Qt.Checked:item.setText(1,'范围内为空 / 未重建')
        self.table.setUpdatesEnabled(True)
    def partial_built(self,meshes):
        self.meshes.update(meshes)
        for cid in meshes:self.transforms[cid]=np.eye(4)
        self.refresh()
    def current_mesh(self,cid):
        return self.transform_and_clip(cid,self.meshes[cid])

    def transform_and_clip(self,cid,source):
        matrix=self.transforms.get(cid,np.eye(4))
        mesh=source if np.array_equal(matrix,np.eye(4)) else source.transform(matrix,inplace=False)
        if self.clip.isChecked():
            normal=np.eye(3)[self.axis.currentIndex()]; origin=normal*self.position.value()
            mesh=mesh.clip(normal=normal,origin=origin,invert=self.invert.isChecked())
        return mesh
    def refresh(self,*_):
        if not hasattr(self,'view'):return
        from mesh_residency import OVERVIEW_TRIANGLES
        checked=[cid for cid in self.meshes if cid in self.cell_items and self.cell_items[cid].checkState(0)==QtCore.Qt.Checked]
        use_overview=len(checked)>1 and sum(self.meshes[c].n_cells for c in checked)>OVERVIEW_TRIANGLES
        from solid_section import active_planes
        planes=active_planes(self)
        controller=self._solid_clip
        display,simplified=controller.scene(checked,use_overview,planes,self._clip_preview_only)
        keys=list(display);visible=list(display.values());colors=[self.cell_color(cid) for cid in keys]
        if len(visible)>20:
            import pyvista as pv
            scene=getattr(self,'_persistent_scene',None)
            if getattr(self,'_scene_meshes',None) is not self.meshes:
                scene=None;self._scene_meshes=self.meshes
            if scene is None:
                for a in self.render_actors:self.view.remove_actor(a,render=False)
                blocks=pv.MultiBlock([visible[0]])
                actor,mapper=self.view.add_composite(blocks,color='#ffffff',opacity=self.opacity.value(),
                    smooth_shading=False,show_scalar_bar=False,reset_camera=False,render=False)
                # MCNP sampling arrays (e.g. "inside") are geometry data, not a color source.
                # Block material colors only take effect when scalar coloring is disabled.
                mapper.ScalarVisibilityOff()
                mapper.dataset.Initialize()
                scene=self._persistent_scene=(actor,mapper,{}, {})
            actor,mapper,indices,previous=scene
            blocks=mapper.dataset;attrs=mapper.GetCompositeDataDisplayAttributes()
            active=set(keys)
            for cid,(mesh,color) in list(previous.items()):
                if cid not in active:
                    attrs.RemoveBlockVisibility(mesh);attrs.RemoveBlockColor(mesh)
                    blocks.SetBlock(indices[cid],None);del previous[cid]
            for cid,mesh,color in zip(keys,visible,colors):
                old=previous.get(cid)
                if old is None:
                    if cid not in indices:indices[cid]=blocks.GetNumberOfBlocks()
                    blocks.SetBlock(indices[cid],mesh)
                elif old[0] is not mesh:
                    attrs.RemoveBlockVisibility(old[0]);attrs.RemoveBlockColor(old[0])
                    blocks.SetBlock(indices[cid],mesh)
                if old is None or old[0] is not mesh or old[1]!=color:
                    attrs.SetBlockColor(mesh,QtGui.QColor(color).getRgbF()[:3])
                if not attrs.GetBlockVisibility(mesh):attrs.SetBlockVisibility(mesh,True)
                previous[cid]=(mesh,color)
            if actor.prop.opacity!=self.opacity.value():actor.prop.opacity=self.opacity.value()
            style='wireframe' if self.wire.isChecked() else 'surface'
            if actor.prop.style!=style:actor.prop.style=style
            self.render_actors=[actor];self.actors={cid:actor for cid in keys}
            self._block_keys=[None]*blocks.GetNumberOfBlocks()
            for cid,index in indices.items():self._block_keys[index]=cid
        else:
            if getattr(self,'_persistent_scene',None) is not None:
                for a in self.render_actors:self.view.remove_actor(a,render=False)
                self.actors={}
            elif not self.render_actors:
                self.actors={}
            self._persistent_scene=None;self._block_keys=keys
            self._scene_meshes=None
            for cid in self.actors.keys()-display.keys():
                self.view.remove_actor(self.actors.pop(cid),render=False)
            style='wireframe' if self.wire.isChecked() else 'surface'
            for cid,mesh,color in zip(keys,visible,colors):
                actor=self.actors.get(cid)
                if actor is None:
                    actor=self.view.add_mesh(mesh,color=color,opacity=self.opacity.value(),style=style,smooth_shading=False,reset_camera=False,render=False)
                    self.actors[cid]=actor
                else:
                    if self._displayed_meshes.get(cid) is not mesh:
                        actor.GetMapper().SetInputData(mesh)
                    actor.prop.color=color
                    actor.prop.opacity=self.opacity.value()
                    actor.prop.style=style
                actor.GetMapper().ScalarVisibilityOff()
            self.render_actors=list(self.actors.values())
        controller.apply_mapper_planes(planes if controller.preview else ())
        self._displayed_meshes=display
        picker=getattr(self,'_visible_picker',None)
        if picker is not None:
            picker.locators={k:v for k,v in picker.locators.items() if self._displayed_meshes.get(k) is v[0]}
        if hasattr(self,'overview_label'):
            self.overview_label.setVisible(bool(simplified))
        self._display_bounds=[mesh.GetBounds() for mesh in visible]
        if self._display_bounds:
            a=np.asarray(self._display_bounds)
            self._geometry_bounds_cached=tuple(v for pair in zip(a[:,::2].min(0),a[:,1::2].max(0)) for v in pair)
        else:self._geometry_bounds_cached=None
    def visibility(self,item,column):
        if column!=0:return
        cid=item.data(0,QtCore.Qt.UserRole)
        if cid is None:
            state=QtCore.Qt.Unchecked if item.checkState(0)==QtCore.Qt.Unchecked else QtCore.Qt.Checked
            self.table.blockSignals(True)
            targets=[]
            for i in range(item.childCount()):
                child=item.child(i);key=child.data(0,QtCore.Qt.UserRole)
                if self.model.scene[key].error:continue
                child.setCheckState(0,state);targets.append(key)
            self.table.blockSignals(False)
        else:targets=[cid]
        missing=[key for key in targets if self.cell_items[key].checkState(0)==QtCore.Qt.Checked and key not in self.meshes and self.can_retry_cell(key)]
        if missing and not self.busy():
            self.worker=Builder(self.model,missing,[s.value() for s in self.bounds],self.res.value(),existing_meshes=self.meshes)
            self.worker.ready.connect(self.add_built);self.worker.chunk.connect(self.partial_built)
            self.worker.progress.connect(self.statusBar().showMessage);self.worker.start()
        self.sync_groups([item.parent() if cid is not None else item]);self.refresh()
    def add_built(self,meshes,logs):
        self.worker.wait()
        self.meshes.update(meshes)
        self.empty_cells.update(self.worker.completed_ids-set(meshes))
        self.empty_cells.difference_update(meshes)
        for cid in meshes:self.transforms[cid]=np.eye(4)
        for s in logs:self.message(s)
        self.update_rows();self.refresh(); self.statusBar().showMessage('重建完成')
    def selection(self,*_):
        cid=self.selected()
        mat=self.selected_material()
        if cid is not None:self.statusBar().showMessage(f'材料 M{mat} · 装配路径 '+self.model.scene[cid].path)
        elif mat is not None:self.statusBar().showMessage(f'选中材料 M{mat} · 修改颜色将应用到该材料所有栅元')
    def appearance(self,*_): self.refresh()
    def change_color(self):
        mat=self.selected_material()
        if mat is None:return
        c=W.QColorDialog.getColor(QtGui.QColor(self.material_color(mat)),self,f'修改材料 M{mat} 的颜色')
        if c.isValid():self.set_material_color(mat,c.name())
    def show_all(self,visible):
        # Only already reconstructed cells, prevents accidentally building exterior universe.
        self.table.blockSignals(True)
        for cid,item in self.cell_items.items():
            item.setCheckState(0,QtCore.Qt.Checked if visible and cid in self.meshes else QtCore.Qt.Unchecked)
        self.table.blockSignals(False);self.sync_groups(); self.refresh()
    def isolate(self):
        cid=self.selected()
        mat=self.selected_material()
        if cid is None and mat is None:return
        self.show_all(False)
        if cid is None:
            self.table.blockSignals(True)
            for key,item in self.cell_items.items():
                if key in self.meshes and self.model.scene[key].material==mat:item.setCheckState(0,QtCore.Qt.Checked)
            self.table.blockSignals(False);self.sync_groups();self.refresh()
        else:self.table.currentItem().setCheckState(0,QtCore.Qt.Checked)
    def transform(self):
        cid=self.selected()
        if cid not in self.meshes:return
        rx,ry,rz=np.radians([s.value() for s in self.angles])
        def rot(axis,a):
            r=np.eye(4); i,j=[x for x in range(3) if x!=axis]; r[i,i]=r[j,j]=np.cos(a); r[i,j]=-np.sin(a); r[j,i]=np.sin(a)
            if axis==1:r[i,j],r[j,i]=np.sin(a),-np.sin(a)
            return r
        r=rot(2,rz)@rot(1,ry)@rot(0,rx)
        center=np.array(self.meshes[cid].transform(self.transforms[cid],inplace=False).center)
        r[:3,3]=center-r[:3,:3]@center+np.array([s.value() for s in self.xyz])
        self.transforms[cid]=r@self.transforms[cid]; self.refresh()
        self.message(f'栅元 {cid}: 已更新显示变换，MCNP 原始文本未修改。')
    def reset_transform(self):
        cid=self.selected()
        if cid in self.transforms:self.transforms[cid]=np.eye(4); self.refresh()
    def fit(self):self.view.reset_camera()
    def standard_view(self,plane):getattr(self.view,'view_'+plane)()
    def iso(self):self.view.view_isometric()
    def screenshot(self):
        if self.busy():return
        from cad_image_export import choose_cad_image
        choose_cad_image(self)
    def export(self):
        cid=self.selected()
        if cid not in self.meshes:W.QMessageBox.information(self,'导出','请先选择已重建栅元。');return
        p,_=W.QFileDialog.getSaveFileName(self,'导出采样网格（cm）',str(ROOT/f'cell_{cid}.stl'),'STL (*.stl);;VTK PolyData (*.vtp)')
        if p:
            try:self.current_mesh(cid).extract_surface().triangulate().save(p);self.message('已导出当前显示网格（cm）：'+p)
            except Exception as e:W.QMessageBox.warning(self,'导出失败',str(e))
    def save_project(self):
        if self.busy():return
        if self.editor.toPlainText()!=getattr(self,'built_source',''):
            W.QMessageBox.information(self,'请先重建','输入已修改，请重建几何后保存工程。');return
        if [s.value() for s in self.bounds]!=self.built_bounds or self.res.value()!=self.built_resolution:
            W.QMessageBox.information(self,'请先重建','范围或分辨率已修改，请重建后保存工程。');return
        p,_=W.QFileDialog.getSaveFileName(self,'保存视图工程',str(ROOT/'scene.mgview'),'视图工程 (*.mgview)')
        if not p:return
        # Bind exact source to scene, avoiding stale meshes after editor changes.
        state={'version':2,'source':self.editor.toPlainText(),'bounds':[s.value() for s in self.bounds],
               'resolution':self.res.value(),'transforms':{str(k):v.tolist() for k,v in self.transforms.items()},
               'visible':[str(k) for k in self.actors],'camera':[list(v) for v in self.view.camera_position],
               'material_colors':{str(mat):color for mat,color in self.material_colors.items()},
               'clip_xyz':self.clip_state() if hasattr(self,'clip_state') else [],
               'view_guides':self.guide_state() if hasattr(self,'guide_state') else {},
               'opacity':self.opacity.value(),'wire':self.wire.isChecked(),'clip':[self.clip.isChecked(),self.axis.currentIndex(),self.position.value(),self.invert.isChecked()]}
        try:Path(p).write_text(json.dumps(state,ensure_ascii=False,indent=2),encoding='utf-8')
        except Exception as e:W.QMessageBox.warning(self,'保存失败',str(e))
    def load_project(self):
        if self.busy() or not self.confirm_discard():return
        p,_=W.QFileDialog.getOpenFileName(self,'打开视图工程',str(ROOT),'视图工程 (*.mgview)')
        if not p:return
        try:
            state=json.loads(Path(p).read_text(encoding='utf-8'))
            if state.get('version') not in (1,2):raise ValueError('未知工程版本')
            from ruler_settings import read_range
            read_range(state.get('view_guides',{}))
            model=Model(state['source']); bounds=state['bounds']; resolution=int(state['resolution'])
            if len(bounds)!=6 or not all(np.isfinite(bounds)) or any(bounds[i]>=bounds[i+1] for i in (0,2,4)) or not 24<=resolution<=180:raise ValueError('工程范围或精度无效')
            for v in state['transforms'].values():
                if np.asarray(v).shape!=(4,4) or not np.all(np.isfinite(v)):raise ValueError('变换矩阵错误')
            for s,v in zip(self.bounds,bounds):s.setValue(v)
            self.res.setValue(resolution);self.editor.setPlainText(state['source']);self.previous_source=state['source'];self.dirty=False;self.path=None
            self.rebuild()
            self.queue_scene_restore(state)
        except Exception as e:W.QMessageBox.warning(self,'工程打开失败',str(e))
    def restore_scene(self,state):
        # All previously built cells including hidden/exterior cells are restored.
        missing=[int(k) for k in state['transforms'] if int(k) not in self.meshes and int(k) in self.model.scene and not self.model.scene[int(k)].error]
        if missing:
            QtCore.QTimer.singleShot(50,lambda:self.restore_missing(state,missing));return
        self.apply_scene(state)
    def restore_missing(self,state,missing):
        if self.busy():QtCore.QTimer.singleShot(50,lambda:self.restore_missing(state,missing));return
        self.worker=Builder(self.model,missing,[s.value() for s in self.bounds],self.res.value(),existing_meshes=self.meshes)
        self.worker.ready.connect(self.add_built);self.worker.start()
        self._supp_scene=state
    def apply_scene(self,state):
        self.transforms.update({int(k):np.array(v) for k,v in state['transforms'].items() if int(k) in self.meshes})
        saved_colors=state.get('material_colors',{})
        if state.get('version')==1:
            for key,color in state.get('colors',{}).items():
                if color and int(key) in self.model.scene:
                    saved_colors.setdefault(str(self.model.scene[int(key)].material),color)
        self.table.blockSignals(True)
        for mat,color in saved_colors.items():self.set_material_color(int(mat),color,render=False)
        self.table.blockSignals(False)
        self.opacity.setValue(state.get('opacity',1));self.wire.setChecked(state.get('wire',False))
        c=state.get('clip',[False,0,0,False]);self.clip.setChecked(c[0]);self.axis.setCurrentIndex(c[1]);self.position.setValue(c[2]);self.invert.setChecked(c[3])
        self.table.blockSignals(True)
        for cid,item in self.cell_items.items():
            k=str(cid)
            item.setCheckState(0,QtCore.Qt.Checked if k in state['visible'] else QtCore.Qt.Unchecked)
        self.table.blockSignals(False);self.sync_groups();self.refresh();self.view.camera_position=state['camera']
    def closeEvent(self,event):
        if self.busy():
            self.worker.requestInterruption();self.statusBar().showMessage('正在取消，请在当前栅元完成后关闭。');event.ignore();return
        if not self.confirm_discard():event.ignore();return
        self.view.close();event.accept()


from viewer_interaction import InteractionMixin

from view_guides import NavigationMixin
from workspace_menus import WorkspaceMixin
from section_view import SectionMixin
from material_library import MaterialLibraryMixin
from cell_properties import CellPropertiesMixin
from material_catalog import MaterialCatalogMixin
from original_input import OriginalInputMixin
from cad_display import CadDisplayMixin
from collapsible_panels import CollapsiblePanelsMixin
from view_layout import ViewLayoutMixin

from export_controls import GeometryExportMixin

from geometry_queries_ui import GeometryQueriesMixin
from solid_controls import SolidControlsMixin
from cell_scope import CellScopeMixin
from workspace_v36 import Workspace36Mixin
class Window(Workspace36Mixin,CellScopeMixin,SolidControlsMixin,GeometryQueriesMixin,GeometryExportMixin,ViewLayoutMixin,CollapsiblePanelsMixin,CadDisplayMixin,OriginalInputMixin,MaterialCatalogMixin,CellPropertiesMixin,MaterialLibraryMixin,SectionMixin,WorkspaceMixin,NavigationMixin,InteractionMixin,BaseWindow):
    pass

def main():
    from studio_edition import configure_qt
    configure_qt()
    from diagnostics import setup,LOGGER,LOG_DIR
    setup()
    from diagnostics import setup_vtk_log
    setup_vtk_log()
    app=W.QApplication(sys.argv);app.setStyle('Fusion')
    QtCore.qInstallMessageHandler(lambda level,context,message:LOGGER.warning('Qt: %s',message))
    window=Window();window.show()
    from diagnostics import phase,crash_reports,record
    from runtime_health import memory_snapshot
    phase('window_ready',environment={'cpu':os.environ.get('PROCESSOR_IDENTIFIER',''),'logical_cpus':os.cpu_count()})
    try:
        capabilities=window.view.render_window.ReportCapabilities()
        record('graphics_capabilities',capabilities=capabilities)
        phase('graphics_ready',graphics_capabilities=capabilities)
    except Exception:LOGGER.exception('显卡能力记录失败')
    if crash_reports():window.statusBar().showMessage('检测到历史异常退出记录，可从“帮助 → 运行日志”查看并导出。')
    from validation_entry import schedule
    schedule(window,app)
    sys.exit(app.exec())

if __name__=='__main__':main()
