"""Explicit rebuild, CAD selection semantics and resizable inspectors."""
from PySide6 import QtCore,QtGui,QtWidgets as W
import numpy as np

class Workspace36Mixin:
    def __init__(self):
        self._last_visible=set();self._explicit_reload=False
        super().__init__()
        self.overview_label=W.QLabel('大模型轻量全景 · 隔离单个栅元查看完整网格')
        self.statusBar().addPermanentWidget(self.overview_label);self.overview_label.hide()
        isolate=next(b for b in self.findChildren(W.QPushButton) if b.text()=='隔离选中')
        layout=isolate.parentWidget().layout()
        # The buttons sit in a nested row, not the body layout itself.
        def find_row(parent):
            for i in range(parent.count()):
                item=parent.itemAt(i)
                if item.widget() is isolate:return parent
                if item.layout():
                    row=find_row(item.layout())
                    if row:return row
        row=find_row(layout)
        self.reload_button=W.QPushButton('重新加载');self.reload_button.setToolTip('补建已勾选但尚无网格的栅元，并重建选中的行；无选中行且没有待补建项时重建已勾选栅元。保持勾选显示状态。')
        self.reload_button.clicked.connect(self.reload_selected);row.addWidget(self.reload_button)
        for i in range(row.count()):
            button=row.itemAt(i).widget();button.setMinimumWidth(0);button.setSizePolicy(W.QSizePolicy.Ignored,W.QSizePolicy.Fixed)
        self.model_summary.setMinimumHeight(self.model_summary.fontMetrics().lineSpacing()*2+6)
        self.menus['几何'].addAction('重新加载选中栅元',self.reload_selected)
        form=next(iter(self.collapsible_sections.values())).parentWidget().layout()
        self.left_splitter=W.QSplitter(QtCore.Qt.Vertical);self.left_splitter.setChildrenCollapsible(False);self.left_splitter.setHandleWidth(5)
        for section in self.collapsible_sections.values():
            form.removeWidget(section);self.left_splitter.addWidget(section)
        form.insertWidget(0,self.left_splitter,1)
        self.table.setMinimumHeight(70);self.table.setMaximumHeight(16777215)
        self.material_library.setMinimumHeight(60);self.material_library.setMaximumHeight(16777215)
        self.left_splitter.setSizes([400,250,35,35,35])
        for i in range(1,self.left_splitter.count()):self.left_splitter.handle(i).setToolTip('上下拖动调整相邻功能区大小')
        self.material_info=W.QPlainTextEdit();self.material_info.setReadOnly(True)
        self.details_tabs.insertTab(1,self.material_info,'材料信息')
        self.material_library.itemClicked.connect(self.show_material_info)
        self.material_library.header().setStretchLastSection(False)
        self.material_library.setIndentation(0)
        self.material_library.viewport().installEventFilter(self)
        QtCore.QTimer.singleShot(0,self.fit_material_columns)
        from builtin_materials_ui import BuiltinMaterialsDialog
        self.builtin_button=W.QPushButton('内置材料库…')
        self.builtin_button.clicked.connect(lambda:BuiltinMaterialsDialog(self).exec())
        self.material_library_box.layout().addWidget(self.builtin_button)
    def fit_material_columns(self):
        width=self.material_library.viewport().width()
        number=max(70,int(width*.22));count=max(40,int(width*.13));remaining=max(100,width-number-count)
        sizes=[number,int(remaining*.43),int(remaining*.57),count]
        for i,size in enumerate(sizes):self.material_library.setColumnWidth(i,size)
    def eventFilter(self,obj,event):
        if hasattr(self,'material_library') and obj is self.material_library.viewport() and event.type()==QtCore.QEvent.Resize:
            self.fit_material_columns()
        return super().eventFilter(obj,event)
    def visibility(self,item,column):
        if column!=0 or self.busy():return
        cid=item.data(0,QtCore.Qt.UserRole)
        targets=[item] if cid is not None else [item.child(i) for i in range(item.childCount())]
        checked=item.checkState(0)!=QtCore.Qt.Unchecked
        blocked=self.table.blockSignals(True)
        for child in targets:
            child.setCheckState(0,QtCore.Qt.Checked if checked else QtCore.Qt.Unchecked)
        self.table.blockSignals(blocked);self.sync_groups();self.refresh()
        if checked and any(child.data(0,QtCore.Qt.UserRole) not in self.meshes for child in targets):
            self.statusBar().showMessage('勾选仅设置显示状态；未生成网格请选中后点击“重新加载”。')
    def set_selected_visible(self,visible):
        if self.busy():return
        ids=self.selected_cell_ids()
        blocked=self.table.blockSignals(True)
        for cid in ids:
            self.cell_items[cid].setCheckState(0,QtCore.Qt.Checked if visible else QtCore.Qt.Unchecked)
        self.table.blockSignals(blocked);self.sync_groups();self.refresh()
    def show_all(self,visible):
        if self.busy():return
        blocked=self.table.blockSignals(True)
        for cid,item in self.cell_items.items():
            show=visible and cid in self.meshes
            item.setCheckState(0,QtCore.Qt.Checked if show else QtCore.Qt.Unchecked)
        self.table.blockSignals(blocked);self.sync_groups();self.refresh()
    def isolate(self):
        if self.busy():return
        ids=set(self.selected_cell_ids());material=self.selected_material()
        if not ids and material is None:return
        if not ids:ids={cid for cid,c in self.model.scene.items() if c.material==material}
        blocked=self.table.blockSignals(True)
        for cid,item in self.cell_items.items():
            show=cid in ids and cid in self.meshes
            item.setCheckState(0,QtCore.Qt.Checked if show else QtCore.Qt.Unchecked)
        self.table.blockSignals(blocked);self.sync_groups();self.refresh()
    def refresh(self,*args,**kwargs):
        super().refresh(*args,**kwargs)
        selected=self.table.selectedItems()
        if not selected:self.table.setCurrentItem(None)
        elif self.table.currentItem() not in selected:self.table.setCurrentItem(selected[0],0,QtCore.QItemSelectionModel.NoUpdate)
    def pick_at(self,x,y):
        if self.busy():return
        from visible_picker import VisiblePicker
        if not hasattr(self,'_visible_picker'):self._visible_picker=VisiblePicker()
        ctrl=bool(self.view.iren.interactor.GetControlKey())
        ray=self._visible_picker.display_ray(self.view.renderer,x,y)
        if self.after_exact_clip(lambda:self.pick_visible_ray(ray,ctrl)):return
        return self.pick_visible_ray(ray,ctrl)

    def pick_visible_ray(self,ray,ctrl):
        cid=self._visible_picker.ray(*ray,self._displayed_meshes)
        if cid not in self.actors:self.clear_selection();return
        if not ctrl:self.table.clearSelection()
        item=self.cell_items[cid];item.setSelected(not item.isSelected() if ctrl else True)
        self.table.setCurrentItem(item,0,QtCore.QItemSelectionModel.NoUpdate)
        item.parent().setExpanded(True);self.table.scrollToItem(item);self.selection();return cid
    def focus_cell(self,cid):
        if cid not in self.meshes:
            self.statusBar().showMessage('该栅元未加载，请选中后点击“重新加载”。');return
        self._detail_cell=cid
        if getattr(self.meshes[cid],'_navigation_mesh',None) is not None:self.refresh()
        return super().focus_cell(cid)
    def reload_selected(self):
        if self.busy() or self.model is None:return
        selected=set(self.selected_cell_ids())
        checked={cid for cid,item in self.cell_items.items() if item.checkState(0)==QtCore.Qt.Checked}
        targets=selected|{cid for cid in checked if cid not in self.meshes}
        if not targets:targets=checked
        ids=[cid for cid in self.model.scene if cid in targets and not self.model.scene[cid].error]
        if not ids:
            self.statusBar().showMessage('没有可重新加载的栅元；请勾选需要显示的栅元，或选中需要重建的行。');return
        bounds=[s.value() for s in self.bounds]
        if any(bounds[i]>=bounds[i+1] for i in (0,2,4)):return
        from app import Builder
        import copy
        self._supp_scene=self.capture_state()
        self._explicit_reload=True
        model=copy.copy(self.model);model.adaptive_enabled=self.adaptive.isChecked();model.parallel_workers=self.parallel_workers.currentData()
        job=Builder(model,ids,bounds,self.res.value(),read_cache=False,existing_meshes=self.meshes);job.managed=True
        self.tasks.start(job,'正在重新加载选中栅元…',self.supplement_finished,
                         progress_signal=job.progress,progress_slot=self.supplement_progress)
    def add_built(self,meshes,logs):
        if self._explicit_reload:
            for cid in self.worker.completed_ids:
                self.meshes.pop(cid,None);self._volume_cache.pop(cid,None)
            self._clip_cache.clear();self._persistent_scene=None
            for a in self.render_actors:self.view.remove_actor(a,render=False)
            self.render_actors=[];self._explicit_reload=False
        super().add_built(meshes,logs)
        self.cell_status.update(getattr(self.worker,'statuses',{}));self.update_rows()
    def show_material_info(self,item=None,column=0):
        item=item or self.material_library.currentItem()
        if item is None:return
        mid=item.data(0,QtCore.Qt.UserRole);e=self.material_library_data.get(mid,{})
        lines=[f'材料 M{mid}  '+e.get('name',''),f"源栅元数：{e.get('cells',0)}    装配实例：{e.get('instances',0)}",'来源：'+e.get('origin','当前输入')]
        lines+=['密度：'+p['text']+'  ['+p.get('origin','栅元卡')+']'+('\n  '+p['evidence'] if p.get('evidence') else '') for p in e.get('densities',[])]
        lines+=['\n组成（MCNP 原值，负数为质量份额，正数为原子份额）：']+[f'{a}    {b}    {c}' for a,b,c in e.get('components',[])]
        lines+=['\n材料卡及关联卡：']+e.get('cards',[])+e.get('related',[])+['\n原始注释：']+e.get('comments',[])
        self.material_info.setPlainText('\n'.join(lines));self.details_tabs.setCurrentWidget(self.material_info)
    def capture_state(self):
        s=super().capture_state()
        if hasattr(self,'left_splitter'):s['left_panel_sizes']=self.left_splitter.sizes()
        return s
    def apply_state_settings(self,state):
        super().apply_state_settings(state)
        if hasattr(self,'left_splitter') and len(state.get('left_panel_sizes',[]))==5:self.left_splitter.setSizes(state['left_panel_sizes'])
