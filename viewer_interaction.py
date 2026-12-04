"""Interactive selection, clipping, inspection and modal background loading."""
from studio_runtime.tasks import BackgroundTask
from pathlib import Path
import hashlib,json,re,time
import xml.etree.ElementTree as ET
import numpy as np
from PySide6 import QtCore,QtGui,QtWidgets as W
import pyvista as pv
from vtkmodules.vtkRenderingCore import vtkCellPicker
from advanced import Model,build_mesh
from geometry import number


def material_density_text(cell):
    if cell.material==0:return '0 g/cm³（真空）'
    if not cell.density:return '未指定（单位未知）'
    try:value=number(cell.density)
    except (ValueError,TypeError):return str(cell.density)+'（无法识别密度单位）'
    if not np.isfinite(value):return str(cell.density)+'（无效密度）'
    if value<0:return f'{abs(value):.15g} g/cm³'
    return f'{value:.15g} 原子/(barn·cm)（原子数密度）'


from reconstruction import is_exterior


class LoadCancelled(InterruptedError):
    pass


class VolumeWorker(BackgroundTask):
    error_message = '栅元体积计算失败'

    def __init__(self, model, cid, bounds):
        super().__init__()
        self.model, self.cid, self.bounds = model, cid, bounds

    def execute(self):
        from cell_volume import estimate_volume
        self.result = estimate_volume(self.model, self.cid, self.bounds, self.checkpoint)


class LoadDialog(W.QDialog):
    canceled=QtCore.Signal()
    def __init__(self,text,parent):
        super().__init__(parent);self.setWindowTitle('加载栅元');self.setWindowModality(QtCore.Qt.ApplicationModal)
        self.setMinimumWidth(390);layout=W.QVBoxLayout(self)
        self.label=W.QLabel(text);self.label.setWordWrap(True);layout.addWidget(self.label)
        self.bar=W.QProgressBar();self.bar.setRange(0,100);layout.addWidget(self.bar)
        self.button=W.QPushButton('取消加载');self.button.clicked.connect(self.reject);layout.addWidget(self.button)
    def setValue(self,value):self.bar.setValue(value)
    def setLabelText(self,text):self.label.setText(text)
    def reject(self):self.canceled.emit()


class LoadWorker(BackgroundTask):
    error_message='输入解析或重建任务失败'
    cancel_exception=LoadCancelled
    def __init__(self,source,bounds,resolution,auto_bounds,assets,adaptive=True):
        super().__init__();self.source=source;self.bounds=bounds;self.resolution=resolution
        self.auto_bounds=auto_bounds;self.assets=assets;self.cache_blocks_read=0
        self.adaptive=adaptive
    def execute(self):
        from diagnostics import record,phase
        from reconstruction import run
        started=time.perf_counter();self.checkpoint();phase('parsing_input',source_sha256=hashlib.sha256(self.source.encode()).hexdigest(),resolution=self.resolution);self.stage.emit(1,'正在解析 MCNP 栅元、曲面和层级结构…')
        model=Model(self.source,checkpoint=self.checkpoint,view_bounds=self.bounds);model.adaptive_enabled=self.adaptive
        model.parallel_workers=getattr(self,'parallel_workers',0)
        parse_seconds=time.perf_counter()-started;bounds_started=time.perf_counter()
        phase('input_cards_ready',cells=len(model.cells),instances=len(model.scene),seconds=parse_seconds)
        def bounds_progress(index,total,cid):
            now=time.perf_counter()
            if index and now-self._last_bounds_update<.15:return
            self._last_bounds_update=now
            self.stage.emit(2+int(3*index/max(1,total)),f'已解析 {len(model.cells)} 张栅元卡；正在确定装配范围 {index+1}/{total} · 实例 {cid}')
        self._last_bounds_update=0.
        sources=getattr(self,'source_ids',None)
        from cell_scope import scene_ids
        targets=scene_ids(model,sources) if sources is not None else None
        bounds=self.bounds
        if self.auto_bounds:
            from automatic_bounds import scoped_bounds
            bounds=scoped_bounds(model,targets,bounds_progress)
        bounds_seconds=time.perf_counter()-bounds_started
        record('load_parsed',source_sha256=hashlib.sha256(self.source.encode()).hexdigest(),statistics=model.stats,seconds=parse_seconds,bounds=bounds,resolution=self.resolution)
        self.stage.emit(5,f'已解析 {len(model.cells)} 张栅元卡；准备 {len(model.scene)} 个几何实例…')
        phase('reconstructing',statistics=model.stats,bounds=bounds)
        result=run(model,bounds,self.resolution,self.source,ids=targets,checkpoint=self.checkpoint,progress=self.stage.emit,read_cache=self.auto_bounds)
        result['explicit_scope']=sources is not None
        result['logs'][:0]=getattr(model,'auto_bounds_notes',[])
        if getattr(model,'deferred_scope_ids',None):
            result['logs'].append('当前自动范围覆盖指定栅元；补建其他栅元时会自动计算全模型范围。')
        self.cache_blocks_read=result['quality']['cached_meshes'];result['quality'].update(parse_seconds=parse_seconds,bounds_seconds=bounds_seconds,**model.parse_timings,adaptive_requested=self.adaptive,reconstruction_seconds=time.perf_counter()-started)
        result['logs'][:0]=[f'输入定义：{len(model.cells)} 张栅元卡、{model.defined_surface_count} 张曲面卡；装配 {len(model.scene)} 个几何实例。',
            f'解析及层级预检 {parse_seconds:.3f} 秒；提前排除 {model.stats["pruned_instances"]} 个无交集组合。']
        result.update(model=model,bounds=bounds,resolution=self.resolution,cancelled=False,recovery_summary={})
        self.checkpoint();phase('meshes_ready',meshes=len(result['meshes']));self.stage.emit(95,'正在整理材料、栅元信息和三维显示…');self.result=result
        record('load_complete',meshes=len(result['meshes']),seconds=time.perf_counter()-started,cache_hit=result['quality']['cache_hit'])

    def on_cancel(self):
        from diagnostics import record;record('load_cancelled')


class InteractionMixin:
    def __init__(self):
        self._loading=False;self._load_dialog=None;self._clip_cache={};self._extra_actors=[]
        self._focus_pending=None;self._volume_cache={};self._pressed=None;self._clip_controls=[]
        self._volume_job=None
        self._volume_bounds={}
        self.cell_status={};self.recovery_summary={}
        self._render_keys=[];self._installing=False;self._supplement=False
        self._retired_workers=set();self._pending_project=None;self._closing_requested=False;self._supp_finalizing=False
        super().__init__()
        from clip_interaction import ClipController
        self._solid_clip=ClipController(self)
        self._clip_preview_only=False
        self._clip_requested_planes=()
        self._after_clip=None
        self._clip_guides={}
        from studio_runtime.task_controller import TaskController
        self.tasks=TaskController(self)
        self.table.itemDoubleClicked.disconnect()
        self.table.itemDoubleClicked.connect(self.double_click_item)
        self.table.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(lambda p:self.context_menu(self.table.viewport().mapToGlobal(p)))
        # Keep the legacy plane controls for reading older projects, but show the new three-axis panel.
        old=self.clip.parentWidget();layout=old.parentWidget().layout();position=layout.indexOf(old);old.hide()
        box=W.QGroupBox('三维剖切 · 坐标单位 cm')
        self.clip_home_layout=W.QVBoxLayout(box)
        self.clip_home_layout.setContentsMargins(0,0,0,0)
        self.clip_editor=W.QWidget()
        self.clip_home_layout.addWidget(self.clip_editor)
        grid=W.QGridLayout(self.clip_editor)
        grid.setContentsMargins(4,2,4,2)
        grid.setColumnStretch(2,1)
        coordinate_width=self.clip_editor.fontMetrics().horizontalAdvance('-00000.000000 cm')+28
        grid.setColumnMinimumWidth(1,coordinate_width)
        for row,axis in enumerate('XYZ'):
            enabled=W.QCheckBox(axis);value=self.spin(-1e7,1e7,0);value.setDecimals(6);value.setSuffix(' cm')
            value.setSizePolicy(W.QSizePolicy.Fixed,W.QSizePolicy.Fixed)
            value.setFixedWidth(coordinate_width)
            value.setKeyboardTracking(False)
            value.setToolTip(f'{axis} 方向剖切位置（世界坐标）')
            slider=W.QSlider(QtCore.Qt.Horizontal);slider.setRange(0,1000);slider.setValue(500)
            reverse=W.QCheckBox('反向');reverse.setToolTip(f'勾选保留 {axis} 小于等于该值的一侧，取消勾选保留另一侧')
            for col,widget in enumerate([enabled,value,slider,reverse]):grid.addWidget(widget,row,col)
            self._clip_controls.append((enabled,value,slider,reverse))
            enabled.toggled.connect(self.request_clip_refresh);reverse.toggled.connect(self.request_clip_refresh)
            value.valueChanged.connect(lambda v,a=row:self.clip_value_changed(a,v));value.editingFinished.connect(self.request_clip_refresh)
            slider.valueChanged.connect(lambda v,a=row:self.clip_slider_changed(a,v));slider.sliderReleased.connect(self.clip_drag_finished)
        self.plane_preview=W.QCheckBox('显示参考平面');self.plane_preview.setChecked(True)
        self.plane_preview.toggled.connect(self.redraw_clip_guides);grid.addWidget(self.plane_preview,3,0,1,2)
        reset=W.QPushButton('清除剖切');reset.clicked.connect(self.clear_clips);grid.addWidget(reset,3,2,1,2)
        layout.insertWidget(position,box)
        self._clip_timer=QtCore.QTimer(self);self._clip_timer.setSingleShot(True);self._clip_timer.setInterval(180)
        self._clip_timer.timeout.connect(self.finish_clip_preview)
        self._clip_frame=QtCore.QTimer(self);self._clip_frame.setSingleShot(True);self._clip_frame.setInterval(16)
        self._clip_frame.timeout.connect(self.show_clip_preview)
        # Keep all lower-pane content in one tab widget, leaving more room for 3-D.
        panel=W.QWidget();panel_layout=W.QVBoxLayout(panel)
        self.cell_info_page=panel
        bar=W.QHBoxLayout()
        for label,slot in [('显示选中',lambda:self.set_selected_visible(True)),('隐藏选中',lambda:self.set_selected_visible(False)),
                           ('定位并高亮',self.focus_selected),('取消高亮',self.clear_selection)]:
            button=W.QPushButton(label);button.clicked.connect(slot);bar.addWidget(button)
        panel_layout.addLayout(bar)
        self.cell_info=W.QPlainTextEdit();self.cell_info.setReadOnly(True);self.cell_info.setMinimumHeight(125)
        self.cell_info.setPlainText('在三维视图中单击栅元，或在左侧对象树中选择栅元。\n右键菜单可显示/隐藏选中栅元；双击左侧栅元可定位并高亮。')
        panel_layout.addWidget(self.cell_info)
        self.details_tabs.insertTab(0,panel,'栅元信息')
        self.details_tabs.setCurrentWidget(panel)
        self.table.itemClicked.connect(self.show_cell_info_page)
        self.view.interactor.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.view.interactor.customContextMenuRequested.connect(lambda p:self.context_menu(self.view.interactor.mapToGlobal(p)))
        self.view.iren.add_observer('LeftButtonPressEvent',self.mouse_press)
        self.view.iren.add_observer('LeftButtonReleaseEvent',self.mouse_release)
        for key,slot in [('Ctrl+H',lambda:self.set_selected_visible(False)),('Ctrl+Shift+H',lambda:self.set_selected_visible(True)),('Ctrl+F',self.focus_selected)]:
            shortcut=QtGui.QShortcut(QtGui.QKeySequence(key),self);shortcut.activated.connect(slot)
        self.update_clip_ranges()

    def busy(self):return self._loading or super().busy()

    def begin_loading(self,text):
        self._loading=True
        self.centralWidget().setEnabled(False)
        self.input_dock.setEnabled(False)
        self.menuBar().setEnabled(False)
        for toolbar in self.findChildren(W.QToolBar):toolbar.setEnabled(False)
        dialog=LoadDialog(text,self);dialog.canceled.connect(self.cancel_build)
        self._load_dialog=dialog;dialog.show()

    def load_progress(self,value,text):
        sender=self.sender()
        if isinstance(sender,QtCore.QThread) and sender is not self.worker:return
        if self._load_dialog:self._load_dialog.setLabelText(text);self._load_dialog.setValue(value)
        self.statusBar().showMessage(text)

    def end_loading(self):
        self._loading=False
        if self._load_dialog:
            self._load_dialog.blockSignals(True);self._load_dialog.hide();self._load_dialog.deleteLater();self._load_dialog=None
        self.centralWidget().setEnabled(True)
        self.input_dock.setEnabled(True)
        self.menuBar().setEnabled(True)
        for toolbar in self.findChildren(W.QToolBar):toolbar.setEnabled(True)
        if hasattr(self,'_solid_clip') and self._solid_clip.preview and not self._solid_clip.closed:
            self._clip_timer.start()

    def rebuild(self):
        if self.busy():return
        from app import ASSETS
        bounds=[s.value() for s in self.bounds]
        if any(bounds[i]>=bounds[i+1] for i in (0,2,4)):
            W.QMessageBox.warning(self,'范围错误','显示范围上界必须大于下界');return
        source=self.editor.toPlainText();auto=getattr(self,'previous_source',None)!=source
        if not source.strip():
            self.statusBar().showMessage('请先打开或输入 MCNP 模型。');return
        self._requested_source=source
        job=LoadWorker(source,bounds,self.res.value(),auto,ASSETS,self.adaptive.isChecked())
        job.parallel_workers=self.parallel_workers.currentData()
        job.source_ids=getattr(self,'_load_source_ids',None)
        self.tasks.start(job,'正在解析 MCNP 输入…',self.finish_geometry_load)

    def finish_geometry_load(self,job):
        if getattr(job,'cancelled',False):self.cancel_build();return
        if getattr(job,'error',None):
            self._pending_project=None;self.end_loading();W.QMessageBox.warning(self,'加载失败',job.error);return
        result=job.result;job.result=None
        if result is not None:
            install_started=time.perf_counter()
            try:
                from runtime_health import prepare_display
                prepare_display(result);self.loaded(result)
            except Exception as error:
                from diagnostics import failure,phase
                failure('三维场景安装失败');phase('display_install_failed',error=str(error))
                self._pending_project=None;self.end_loading();W.QMessageBox.warning(self,'三维显示安装失败',str(error)+'\n详细记录见“帮助 → 运行日志”。');return
            seconds=time.perf_counter()-install_started;self._quality_summary['display_install_seconds']=seconds
            from diagnostics import record
            record('display_install_complete',seconds=seconds)
            q=self._quality_summary
            self.message(f'加载分段耗时：文本解析 {q.get("text_parse_seconds",0):.3f} 秒，层级展开 {q.get("assembly_seconds",0):.3f} 秒，范围计算 {q.get("bounds_seconds",0):.3f} 秒，任务规划 {q.get("planning_seconds",0):.3f} 秒，网格重建 {q.get("meshing_seconds",0):.3f} 秒，缓存读取 {q.get("cache_read_seconds",0):.3f} 秒，缓存写入 {q.get("cache_write_seconds",0):.3f} 秒，列表与三维显示 {seconds:.3f} 秒。')
        if self._pending_project and self._pending_project[0] is job:
            state=self._pending_project[1];self._pending_project=None;self.restore_scene(state)

    def queue_scene_restore(self,state):
        if self.busy():self._pending_project=(self.worker,state)
        else:self.restore_scene(state)

    def finish_pending_close(self):
        if self._closing_requested and not self._retired_workers and not self.busy():
            self._closing_requested=False;QtCore.QTimer.singleShot(0,self.close)

    def loaded(self,result):
        from runtime_health import prepare_display
        from diagnostics import phase
        if 'display_stats' not in result:prepare_display(result)
        stats=result['display_stats'];phase('display_install_begin',geometry=stats)
        self._detail_cell=None
        if self._volume_job is not None:self._volume_job.requestInterruption()
        self._volume_bounds.clear()
        self._volume_initial_bounds=tuple(result['bounds'])
        self._installing=True
        try:
            self.model=result['model'];self.built_source=self._requested_source;self.previous_source=self.built_source
            self._quality_summary=result.get('quality',{})
            self._cached_timing_ids=set(self._quality_summary.get('cached_instance_ids',[]))
            self.built_bounds=result['bounds'];self.built_resolution=result.get('resolution',self.res.value())
            for widget,value in zip(self.bounds,self.built_bounds):widget.setValue(value)
            self.meshes=result['meshes'];self.transforms={cid:np.eye(4) for cid in self.meshes}
            self.empty_cells=result['done']-set(self.meshes);self._truncated=result['truncated']
            self.cell_status=result.get('cell_status',{});self.recovery_summary=result.get('recovery_summary',{})
            self._solid_clip.new_model();self._after_clip=None
            self._clip_cache.clear();self._volume_cache.clear();self.log.clear()
            self.model_summary.setText(f'输入：{len(self.model.cells):,} 个栅元 · {getattr(self.model,"defined_surface_count",len(self.model.surfaces)):,} 个曲面\n装配：{len(self.model.scene):,} 个几何实例（重复放置单独计数）')
            self.message(self.model_summary.text())
            for s in self.model.diagnostics+result['logs']:self.message(s)
            if self.built_resolution!=self.res.value():
                self.message(f'当前几何使用已保存精度 {self.built_resolution}；设置中的精度 {self.res.value()} 在重新重建时生效。')
            self.message('真空栅元 M0 已纳入加载及对象列表；大型装配默认隐藏真空，颜色为灰白色。')
            self.table.blockSignals(True);self.table.setUpdatesEnabled(False);self.table.clear();self.cell_items={};self.material_items={}
            for mat in sorted({c.material for c in self.model.scene.values()}):
                group=W.QTreeWidgetItem([f'材料 M{mat}'+('（真空）' if mat==0 else ''),''])
                group.setData(0,QtCore.Qt.UserRole+1,mat);group.setCheckState(0,QtCore.Qt.Unchecked)
                self.table.addTopLevelItem(group);self.material_items[mat]=group
                self.set_material_color(mat,self.material_color(mat),render=False)
            from collections import Counter
            self._built_by_source=Counter(self.model.scene[key].source for key in self.meshes)
            for cid,c in self.model.scene.items():
                state=c.error or ('已加载' if cid in self.meshes else self.missing_status_text(cid) if cid in self.empty_cells else '未加载')
                item=W.QTreeWidgetItem([f'栅元 {c.source}',state]);item.setData(0,QtCore.Qt.UserRole,cid)
                item.setData(0,QtCore.Qt.UserRole+1,c.material);item.setToolTip(0,'装配路径 '+c.path+'\n'+c.expression)
                item.setToolTip(1,state+'\nFILL 会展开完整子 universe；子栅元仍须与每一级父容器相交。未捕获的实例请选中后点击“重新加载”。')
                visible=cid in result['initial_visible']
                item.setCheckState(0,QtCore.Qt.Checked if visible else QtCore.Qt.Unchecked)
                self.material_items[c.material].addChild(item);self.cell_items[cid]=item
            for group in self.material_items.values():
                sources={self.model.scene[group.child(i).data(0,QtCore.Qt.UserRole)].source for i in range(group.childCount())}
                group.setText(1,f'{len(sources)} 栅元 / {group.childCount()} 实例');group.setExpanded(len(self.model.scene)<100)
            self.table.blockSignals(False);self.sync_groups();self.table.setUpdatesEnabled(True)
            self.filter_rows(self.search.text());self.update_clip_ranges();self.load_progress(96,'正在绘制三维场景…')
            phase('display_first_render',geometry=stats)
            self.refresh();self.fit();self.selection();phase('display_ready',geometry=stats)
            self.statusBar().showMessage(f'加载完成 · 输入 {len(self.model.cells)} 个栅元 · 已重建 {len(self.meshes)} 个几何实例')
        finally:self._installing=False;self.end_loading()



    def cancel_build(self):
        self.tasks.cancel()

    def material_color(self,mat):
        if mat==0 and mat not in self.material_colors:self.material_colors[0]='#e5e7eb'
        return super().material_color(mat)

    def visibility(self,item,column):
        if self._loading and not self._installing:return
        if column!=0:return
        # For objects not in the normal load domain (e.g. IMP=0), retain on-demand construction.
        before=self.worker;super().visibility(item,column)
        if self.worker is not before:
            self.adopt_supplement('正在加载选中的栅元…')

    def missing_status_text(self,cid):
        if self.model is not None and self.model.scene[cid].error:return self.model.scene[cid].error
        if self.model is not None and self.cell_status.get(cid) in ('constraints_empty','interval_empty'):
            item=self.model.scene[cid]
            if len(item.chain)>1:
                count=getattr(self,'_built_by_source',{}).get(item.source,0)
                suffix=f' · 同源已建 {count} 处' if count else ''
                return '当前范围内此 FILL 放置无交集'+suffix
        if self.cell_status.get(cid)=='placement_empty':
            item=self.model.scene[cid]
            count=getattr(self,'_built_by_source',{}).get(item.source,0)
            return '父子裁剪后无实体'+(f' · 同源已建 {count} 处' if count else '')
        return {'definition_empty':'源栅元约束无实体','cad_no_solid':'当前范围 CAD 布尔运算无体积实体（可复核）','constraints_empty':'当前范围约束无交集','interval_empty':'当前范围内 CSG 无交集',
            'bounds_unresolved':'自动范围未确定（请设置采样范围）',
            'unresolved_sampling':'尚未捕获网格（可重试）','unresolved_topology':'网格未通过闭合检查（可重试）',
            'reconstruction_error':'重建受限（可重试）'}.get(self.cell_status.get(cid),'尚无网格（可补建）')

    def can_retry_cell(self,cid):
        if self.model.scene[cid].error:return False
        if self.cell_status.get(cid) in ('placement_empty','definition_empty'):return False
        certified=self.cell_status.get(cid) in ('constraints_empty','interval_empty')
        return not certified or [s.value() for s in self.bounds]!=list(self.built_bounds)

    def update_rows(self):
        from collections import Counter
        self._built_by_source=Counter(self.model.scene[c].source for c in self.meshes if self.model and c in self.model.scene)
        super().update_rows()
        for cid in self.empty_cells:
            if cid in self.cell_items:self.cell_items[cid].setText(1,self.missing_status_text(cid))
        self.filter_rows(self.search.text())

    def adopt_supplement(self,text):
        job=self.worker;job.managed=True
        job.ready.disconnect();job.chunk.disconnect();job.progress.disconnect()
        self.tasks.adopt(job,text,self.supplement_finished,progress_signal=job.progress,progress_slot=self.supplement_progress)

    def supplement_progress(self,text):
        if self.sender() is self.worker:self.load_progress(50,text)

    def supplement_finished(self,job=None):
        job=job or self.sender()
        if job is None:return
        if job is not self.worker:
            self._retired_workers.discard(job);job.result=None;job.deleteLater();self.finish_pending_close();return
        if getattr(job,'installed',False):return
        job.installed=True;self._supp_finalizing=True
        try:
            if job.result is not None:self.add_built(*job.result)
            else:self.end_loading()
        finally:self._supp_finalizing=False;job.result=None
        if getattr(self,'_supp_scene',None) is not None:
            state=self._supp_scene;self._supp_scene=None;self.apply_scene(state)

    def partial_built(self,meshes):
        if self.sender() is not self.worker or getattr(self.worker,'managed',False):return
        super().partial_built(meshes)

    def add_built(self,meshes,logs):
        if not self._supp_finalizing:return
        for cid in self.worker.completed_ids:
            self._volume_bounds[cid]=tuple(self.worker.bounds)
            self._volume_cache.pop(cid,None)
        if self._volume_job is not None and self._volume_job.cid in self.worker.completed_ids:
            self._volume_job.requestInterruption()
        expanded=getattr(self.worker,'expanded_bounds',None)
        if expanded is not None:
            self.built_bounds=expanded
            self.model.deferred_scope_ids=None
            self.model.auto_bounds_unresolved=self.worker.model.auto_bounds_unresolved
            self.model.globally_disjoint_instances=self.worker.model.globally_disjoint_instances
            for widget,value in zip(self.bounds,expanded):
                with QtCore.QSignalBlocker(widget):widget.setValue(value)
            self.update_clip_ranges()
        quality=getattr(self.worker,'quality',{})
        if quality:
            self._quality_summary.setdefault('elapsed_by_id',{}).update(quality['elapsed_by_id'])
            self._cached_timing_ids.difference_update(self.worker.completed_ids)
            self._cached_timing_ids.update(quality['cached_instance_ids'])
            self._quality_summary['cached_instance_ids']=sorted(self._cached_timing_ids)
        for cid in self.worker.completed_ids-set(meshes):self.cell_status[cid]='unresolved_sampling'
        for cid in meshes:self.cell_status.pop(cid,None)
        for cid,mesh in meshes.items():mesh.field_data['mcnp_instance_id']=[cid]
        self._installing=True
        try:super().add_built(meshes,logs)
        finally:self._installing=False;self.end_loading()
        if self._focus_pending is not None:
            cid=self._focus_pending;self._focus_pending=None
            if cid in self.meshes:self.focus_cell(cid)
            else:self.statusBar().showMessage('本次仍未捕获该栅元，可调整范围或精度后再试；未自动重复重建。')

    def restore_missing(self,state,missing):
        if self.busy():QtCore.QTimer.singleShot(50,lambda:self.restore_missing(state,missing));return
        before=self.worker;super().restore_missing(state,missing)
        if self.worker is not before:
            self.adopt_supplement('正在恢复工程中的附加栅元…')

    def update_clip_ranges(self,visible_bounds=None):
        if not self._clip_controls:return
        bounds=visible_bounds if visible_bounds is not None else getattr(self,'built_bounds',[s.value() for s in self.bounds])
        self._clip_slider_bounds=tuple(bounds)
        for axis,(_,value,slider,_) in enumerate(self._clip_controls):
            low,high=bounds[2*axis:2*axis+2]
            with QtCore.QSignalBlocker(value):
                value.setRange(min(-1e7,low,value.value()),max(1e7,high,value.value()))
                value.setSingleStep(max((high-low)/500,.000001))
            with QtCore.QSignalBlocker(slider):
                slider.setValue(round(1000*np.clip((value.value()-low)/max(high-low,1e-12),0,1)))

    def clip_value_changed(self,axis,value):
        enabled,spin,slider,reverse=self._clip_controls[axis]
        low,high=self._clip_slider_bounds[2*axis:2*axis+2]
        with QtCore.QSignalBlocker(slider):
            slider.setValue(round(1000*np.clip((value-low)/max(high-low,1e-12),0,1)))
        self.request_clip_refresh()

    def clip_slider_changed(self,axis,position):
        enabled,spin,slider,reverse=self._clip_controls[axis]
        low,high=self._clip_slider_bounds[2*axis:2*axis+2]
        with QtCore.QSignalBlocker(spin):spin.setValue(low+(high-low)*position/1000)
        self.request_clip_refresh()

    def request_clip_refresh(self,*_):
        if not hasattr(self,'_clip_timer'):return
        from solid_section import active_planes
        planes=active_planes(self)
        if self._clip_requested_planes==planes:return
        self._clip_requested_planes=planes
        self._after_clip=None
        self._solid_clip.cancel()
        if not self._clip_frame.isActive():self._clip_frame.start()
        if any(slider.isSliderDown() for _,_,slider,_ in self._clip_controls):
            self._clip_timer.stop()
        else:self._clip_timer.start()

    def clip_drag_finished(self):
        if self._solid_clip.preview or self._clip_frame.isActive():
            self._clip_timer.start(0)

    def clip_is_settled(self):
        return not (self._clip_frame.isActive() or self._clip_timer.isActive() or self._solid_clip.preview)

    def after_exact_clip(self,action):
        """Defer a geometry action until the current cap is available."""
        if self.clip_is_settled():return False
        self._after_clip=action
        if self._solid_clip.failure is not None:
            self._solid_clip.failure=None
            self._clip_timer.start(0)
        return True

    def redraw_clip_guides(self,*_):
        self.remove_overlays();self.draw_overlays();self.view.render()

    def show_clip_preview(self):
        if self.busy() or self._solid_clip.closed:return
        from solid_section import active_planes
        planes=active_planes(self)
        if planes and not self._solid_clip.preview:
            self.statusBar().showMessage('三维剖切预览')
        if not planes:
            self.finish_clip_preview()
        elif self._solid_clip.base_scene:
            self._solid_clip.preview=True
            self._solid_clip.apply_mapper_planes(planes)
            axes={axis for axis,(enabled,_,_) in enumerate(self.clip_state()) if enabled and self.plane_preview.isChecked()}
            if axes!=self._clip_guides.keys():
                self.remove_overlays();self.draw_overlays()
            else:
                for axis,(actor,original) in self._clip_guides.items():
                    offset=[0.,0.,0.];offset[axis]=self._clip_controls[axis][1].value()-original
                    actor.SetPosition(offset)
            self.view.render()
        else:
            self._clip_preview_only=True
            try:self.refresh()
            finally:self._clip_preview_only=False

    def finish_clip_preview(self):
        if self._solid_clip.closed:return
        self._clip_frame.stop()
        self._clip_timer.stop()
        self._clip_timer.setInterval(180)
        if self.busy() and not self._installing:
            self._clip_timer.start()
            return
        self.refresh()

    def clear_clips(self):
        for enabled,_,_,_ in self._clip_controls:enabled.setChecked(False)
        self.clip.setChecked(False);self.request_clip_refresh()

    def clip_state(self):
        return tuple((e.isChecked(),s.value(),r.isChecked()) for e,s,_,r in self._clip_controls)

    def current_mesh(self,cid):
        return self.filtered_mesh(cid,self.meshes[cid])

    def filtered_mesh(self,cid,source):
        from solid_section import SectionCache, active_planes, crossing_planes
        from clip_interaction import instance_mesh
        matrix=self.transforms.get(cid,np.eye(4))
        planes=active_planes(self)
        signature=(id(source),source.GetMTime(),matrix.tobytes(),crossing_planes(source.GetBounds(),matrix,planes))
        old=self._clip_cache.get(cid)
        if old and old[0]==signature:return old[1]
        if not hasattr(self,'_section_surface_cache'):self._section_surface_cache=SectionCache()
        mesh=instance_mesh(cid,source,matrix,planes,self._section_surface_cache)
        self._clip_cache[cid]=(signature,mesh);return mesh

    def refresh(self,*_):
        if self._loading and not self._installing:return
        if not hasattr(self,'view'):return
        if not hasattr(self,'_solid_clip') or self._solid_clip.closed:return
        from solid_section import active_planes
        self._clip_requested_planes=active_planes(self)
        if not self._clip_preview_only:
            self._clip_frame.stop();self._clip_timer.stop();self._clip_timer.setInterval(180)
        was_preview=self._solid_clip.preview
        self.remove_overlays();super().refresh();self._render_keys=getattr(self,'_block_keys',list(self.actors))
        if hasattr(self,'update_geometry_ruler'):self.update_geometry_ruler()
        self.draw_overlays();self.update_info();self.view.render()
        if was_preview and not self._solid_clip.preview and self.statusBar().currentMessage() in ('三维剖切预览','正在生成精确剖切面…'):
            self.statusBar().showMessage('三维剖切就绪' if self._clip_requested_planes else '已清除三维剖切',2000)
        if self.clip_is_settled() and self._after_clip is not None:
            action,self._after_clip=self._after_clip,None
            action()

    def remove_overlays(self):
        for actor in self._extra_actors:self.view.remove_actor(actor,render=False)
        self._extra_actors=[];self._clip_guides={}

    def draw_overlays(self):
        ids=self.selected_cell_ids() if hasattr(self,'selected_cell_ids') else [self.selected()]
        self._highlighted_cells=[];boxes=[]
        for cid in ids:
            if cid not in self.actors:continue
            mesh=self._displayed_meshes[cid]
            if not mesh.n_points:continue
            self._highlighted_cells.append(cid);boxes.append(mesh.bounds)
        if boxes:
            # All selection cages share one actor, even with thousands of selected cells.
            edges=[(0,1),(0,2),(0,4),(1,3),(1,5),(2,3),(2,6),(3,7),(4,5),(4,6),(5,7),(6,7)]
            points=[];lines=[]
            for b in boxes:
                offset=len(points);points.extend((b[x],b[2+y],b[4+z]) for x,y,z in [(0,0,0),(1,0,0),(0,1,0),(1,1,0),(0,0,1),(1,0,1),(0,1,1),(1,1,1)])
                for a,c in edges:lines.extend((2,offset+a,offset+c))
            outline=pv.PolyData(np.asarray(points),lines=np.asarray(lines))
            self._extra_actors.append(self.view.add_mesh(outline,color='#ffcf45',line_width=3,lighting=False,pickable=False,reset_camera=False,render=False))
        if hasattr(self,'plane_preview') and self.plane_preview.isChecked() and self._displayed_meshes:
            b=self.geometry_bounds()
            if b is None:return
            center=np.array([(b[i]+b[i+1])/2 for i in (0,2,4)])
            for axis,(enabled,value,reverse) in enumerate(self.clip_state()):
                if not enabled:continue
                origin=center.copy();origin[axis]=value;other=[i for i in range(3) if i!=axis]
                corners=[]
                for first,second in [(0,0),(1,0),(1,1),(0,1)]:
                    p=origin.copy();p[other[0]]=b[2*other[0]+first];p[other[1]]=b[2*other[1]+second];corners.append(p)
                plane=pv.PolyData(np.array(corners),lines=[5,0,1,2,3,0])
                actor=self.view.add_mesh(plane,color=['#f08b8b','#92d4a1','#89baf5'][axis],opacity=.75,
                    lighting=False,line_width=1,pickable=False,reset_camera=False,render=False)
                actor.SetUseBounds(False) # The guide plane must not make camera fitting shrink the model.
                self._extra_actors.append(actor)
                self._clip_guides[axis]=(actor,value)

    def selection(self,*_):
        if self._loading and not self._installing:return
        super().selection();self.update_info()
        self.show_cell_info_page()
        if hasattr(self,'view'):
            self.remove_overlays();self.draw_overlays();self.view.render()

    def show_cell_info_page(self,*_):
        if hasattr(self,'cell_info_page') and self.model is not None and self.selected() in self.model.scene:
            self.details_tabs.setCurrentWidget(self.cell_info_page)

    def volume_text(self,cid,matrix):
        from cell_volume import primitive_volume
        bounds=self._volume_bounds.get(cid,self._volume_initial_bounds)
        job=self._volume_job
        if job is not None and (job.model is not self.model or job.cid!=cid or job.bounds!=bounds):
            job.requestInterruption()
        cached=self._volume_cache.get(cid)
        if cached is not None and cached[0]==bounds:
            return cached[1].text(matrix)
        if self.model.scene[cid].error:
            return '栅元体积：栅元几何定义无效'
        result=primitive_volume(self.model,cid)
        if result is not None:
            self._volume_cache[cid]=(bounds,result)
            return result.text(matrix)
        if job is None and not self._closing_requested:
            self._volume_job=VolumeWorker(self.model,cid,bounds)
            self._volume_job.finished.connect(self.volume_finished,QtCore.Qt.QueuedConnection)
            self._volume_job.start()
        return '栅元体积：正在计算…'

    @QtCore.Slot()
    def volume_finished(self):
        # Only one job is in flight. Qt can return no sender for a Python
        # mixin slot in the packaged window's multiple-inheritance hierarchy.
        job=self._volume_job
        if job is None:return
        self._volume_job=None
        self._retired_workers.discard(job)
        if job.model is self.model and not job.cancelled and not job.isInterruptionRequested():
            from cell_volume import Volume
            result=job.result or Volume(None,'几何积分未能可靠完成')
            self._volume_cache[job.cid]=(job.bounds,result)
        job.deleteLater()
        if self._closing_requested:self.finish_pending_close()
        else:self.update_info()

    def update_info(self):
        if not hasattr(self,'cell_info') or self.model is None:return
        cid=self.selected()
        if cid not in self.model.scene:
            if self._volume_job is not None:self._volume_job.requestInterruption()
            mat=self.selected_material()
            self.cell_info.setPlainText(f'材料 M{mat}：可展开选择栅元，双击材料行修改颜色。' if mat is not None else '单击三维栅元或左侧列表，查看编号、材料、位置、universe 和体积估算。');return
        c=self.model.scene[cid];universe=self.model.meta[c.source]['u'];mesh=self.meshes.get(cid)
        lines=[f'栅元编号：{c.source}    装配实例：{cid}    材料：M{c.material}'+('（真空）' if c.material==0 else ''),
               f'所属 universe：U{universe}    层级：'+ ' → '.join('U'+str(self.model.meta[source]['u']) for source,m in c.chain),
               '装配路径：'+c.path+'    材料密度：'+material_density_text(c)]
        seconds=getattr(self,'_quality_summary',{}).get('elapsed_by_id',{}).get(str(cid))
        cached=cid in getattr(self,'_cached_timing_ids',set())
        if seconds is not None:
            label='上次重建耗时（本次读取缓存）' if cached else '重建耗时'
            lines.append(f'{label}：{seconds:.3f} 秒')
        elif cached:lines.append('本次读取缓存，旧缓存未记录重建耗时。')
        matrix=self.transforms.get(cid,np.eye(4))
        if mesh is not None and mesh.n_points:
            whole=mesh if np.array_equal(matrix,np.eye(4)) else mesh.transform(matrix,inplace=False)
            center=whole.center;b=whole.bounds
            lines.extend(['位置（世界坐标包围盒中心，cm）：'+', '.join(f'{v:.6g}' for v in center),
                          '包围盒（cm）：'+', '.join(f'{a:.6g}…{z:.6g}' for a,z in zip(b[::2],b[1::2])),
                          f'三角面：{mesh.n_cells:,}    当前状态：'+('显示' if cid in self.actors else '隐藏 / 已被剖切移除')])
        else:lines.append('几何：当前无重建网格。')
        lines.extend([self.volume_text(cid,matrix),'几何表达式：'+c.expression])
        self.cell_info.setPlainText('\n'.join(lines))

    def mouse_press(self,*_):
        if not self.busy():self._pressed=tuple(self.view.iren.interactor.GetEventPosition())

    def mouse_release(self,*_):
        if self.busy() or self._pressed is None:return
        pos=tuple(self.view.iren.interactor.GetEventPosition());start=self._pressed;self._pressed=None
        if np.linalg.norm(np.array(pos)-start)<=4:QtCore.QTimer.singleShot(0,lambda:self.pick_at(*pos))

    def pick_at(self,x,y):
        if self.busy():return None
        from visible_picker import VisiblePicker
        if not hasattr(self,'_visible_picker'):self._visible_picker=VisiblePicker()
        # VTK's composite cell picker can hit a hidden block before the visible one.
        # Use exactly the clipped/transformed datasets currently rendered, never hidden blocks.
        cid=self._visible_picker.pick(self.view.renderer,x,y,{key:self.current_mesh(key) for key in self.actors})
        if cid in self.cell_items:
            self.cell_items[cid].parent().setExpanded(True);self.table.setCurrentItem(self.cell_items[cid]);self.table.scrollToItem(self.cell_items[cid])
            self.show_cell_info_page()
            return cid
        return None

    def set_selected_visible(self,visible):
        if self.busy():return
        item=self.table.currentItem()
        if item:item.setCheckState(0,QtCore.Qt.Checked if visible else QtCore.Qt.Unchecked)
        self.update_info()

    def context_menu(self,position):
        if self.busy():return
        menu=W.QMenu(self)
        for name,slot in [('显示选中栅元',lambda:self.set_selected_visible(True)),('隐藏选中栅元',lambda:self.set_selected_visible(False)),('定位选中栅元',self.focus_selected),('修改材料颜色',self.change_color)]:menu.addAction(name,slot)
        menu.exec(position)

    def double_click_item(self,item,column=0):
        if self.busy():return
        if item.data(0,QtCore.Qt.UserRole) is None:self.change_color()
        else:self.focus_cell(item.data(0,QtCore.Qt.UserRole))

    def focus_selected(self):
        cid=self.selected()
        if cid is not None and not self.busy():self.focus_cell(cid)

    def focus_cell(self,cid):
        if self.busy():return
        item=self.cell_items[cid];self.table.setCurrentItem(item)
        if cid not in self.meshes:
            if not self.can_retry_cell(cid):
                self.statusBar().showMessage(self.missing_status_text(cid)+'；请检查父容器、范围及解析报告。');return
            self._focus_pending=cid
            if item.checkState(0)==QtCore.Qt.Checked:self.visibility(item,0)
            else:item.setCheckState(0,QtCore.Qt.Checked)
            return
        item.setCheckState(0,QtCore.Qt.Checked);self.refresh()
        if self.after_exact_clip(lambda:self.focus_cell(cid)):return
        mesh=self.current_mesh(cid)
        if not mesh.n_points:
            self.statusBar().showMessage('该栅元当前已被剖切移除，请调整剖切面或清除剖切。');return
        self.view.reset_camera(bounds=mesh.bounds);self.view.camera.focal_point=mesh.center;self.view.camera.zoom(1.25)
        self.view.reset_camera_clipping_range();self.view.render();self.update_info()

    def clear_selection(self):
        self.table.clearSelection();self.table.setCurrentItem(None);self.selection()

    def save_project(self):
        # Preserve the existing user dialog and file format; add the three-plane state at serialization.
        super().save_project()

    def apply_scene(self,state):
        for controls,saved in zip(self._clip_controls,state.get('clip_xyz',[])):
            enabled,value,slider,reverse=controls;enabled.setChecked(saved[0]);value.setValue(saved[1]);reverse.setChecked(saved[2])
        super().apply_scene(state)

    def closeEvent(self,event):
        if self._volume_job is not None:
            self._volume_job.requestInterruption()
            self._retired_workers.add(self._volume_job)
        if not self.tasks.defer_close(event):
            super().closeEvent(event)
            if event.isAccepted():
                self._clip_frame.stop();self._clip_timer.stop();self._solid_clip.close();self._after_clip=None
