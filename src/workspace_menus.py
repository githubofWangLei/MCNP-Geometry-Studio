"""Organized menus and cached, portable state save/restore."""
from pathlib import Path
import numpy as np
from PySide6 import QtCore,QtGui,QtWidgets as W
from state_io import StateWorker
from state_tabs import LEGACY_TAB_NAMES, restored_tab_index


class WorkspaceMixin:
    def __init__(self):
        self._state_installing=False
        super().__init__()
        self.setup_menus()

    def setup_menus(self):
        bar=self.menuBar()
        self.menus={name:bar.addMenu(name) for name in ['文件','编辑','视图','几何','帮助','关于软件']}
        def add(menu,text,slot,shortcut=None):
            action=self.menus[menu].addAction(text,slot)
            if shortcut:action.setShortcut(shortcut)
            return action
        for text,slot in [('打开输入',self.open_file),('载入示例',self.example),('另存输入',self.save_input)]:
            add('文件',text,slot)
        self.menus['文件'].addSeparator()
        add('文件','打开 state…',self.open_state,'Ctrl+O')
        add('文件','保存 state…',self.save_state,'Ctrl+S')
        for text,slot,key in [('撤销输入编辑',self.editor.undo,'Ctrl+Z'),('重做输入编辑',self.editor.redo,'Ctrl+Y'),
                              ('剪切',self.editor.cut,None),('复制',self.editor.copy,None),('粘贴',self.editor.paste,None)]:
            add('编辑',text,slot,key)
        self.menus['编辑'].addSeparator();add('编辑','修改材料颜色',self.change_color)
        for text,slot in [('适应窗口',self.fit),('等轴测',self.iso),('XY 视图',lambda:self.standard_view('xy')),
                          ('XZ 视图',lambda:self.standard_view('xz')),('YZ 视图',lambda:self.standard_view('yz'))]:add('视图',text,slot)
        self.menus['视图'].addSeparator()
        self.menus['视图'].addAction(self.ruler_action);self.menus['视图'].addAction(self.origin_axes_action);self.menus['视图'].addAction(self.input_action)
        self.menus['视图'].addAction(self.ruler_settings_action)
        for text,slot in [('栅元信息',lambda:self.details_tabs.setCurrentWidget(self.cell_info_page)),
                          ('解析与重建报告',lambda:self.details_tabs.setCurrentWidget(self.log))]:add('视图',text,slot)
        self.image_export_action=add('视图','保存图片…',self.screenshot)
        self.image_export_action.setIcon(QtGui.QIcon(str(Path(__file__).resolve().parent/'assets'/'camera.png')))
        self.image_export_action.setToolTip('保存当前 CAD 视图为图片，可设置分辨率和透明背景')
        self.show_clipped_placements=self.menus['视图'].addAction('显示已裁空的重复放置')
        self.show_clipped_placements.setCheckable(True)
        self.show_clipped_placements.toggled.connect(lambda _:self.filter_rows(self.search.text()))
        legacy=self.menus['视图'].addMenu('旧版视图工程（不含几何）')
        legacy.addAction('打开视图工程',self.load_project);legacy.addAction('保存视图工程',self.save_project)
        for text,slot in [('重建几何',self.rebuild),('取消加载',self.cancel_build),
                          ('显示选中栅元',lambda:self.set_selected_visible(True)),
                          ('隐藏选中栅元',lambda:self.set_selected_visible(False)),
                          ('全显',lambda:self.show_all(True)),('全隐',lambda:self.show_all(False)),
                          ('隔离选中',self.isolate),('定位并高亮',self.focus_selected),('取消高亮',self.clear_selection),
                          ('应用当前平移/旋转',self.transform),('恢复选中原始几何',self.reset_transform),
                          ('导出选中 STL/VTP',self.export)]:add('几何',text,slot)
        clipping=self.menus['几何'].addMenu('三维剖切')
        for axis,(enabled,spin,slider,reverse) in zip('XYZ',self._clip_controls):
            action=clipping.addAction(axis+' 方向剖切');action.setCheckable(True);action.setChecked(enabled.isChecked())
            action.toggled.connect(enabled.setChecked);enabled.toggled.connect(action.setChecked)
        clipping.addAction('清除剖切',self.clear_clips)
        add('帮助','使用说明',self.show_help)
        add('关于软件','软件信息',self.show_about)
        add('关于软件','致谢',self.show_acknowledgements)
        add('关于软件','联系作者',self.show_contact)
        from software_credits import donation_available
        if donation_available():
            add('关于软件','捐赠支持',self.show_donation)
        add('帮助','导出诊断日志…',self.export_diagnostic_log)
        add('帮助','运行日志…',self.show_runtime_log)
        bar.setEnabled(not self.busy())

    def show_help(self):
        W.QMessageBox.information(self,'使用说明',
            '文件：打开 MCNP 输入，或打开/保存 state。\n'
            'state 包含输入副本、已生成的几何、材料颜色、显示状态、变换、剖切和视角；打开时直接恢复几何，不重新重建。\n'
            '可将 .mgstate 文件拖到 EXE 图标上启动，跳过默认模型。\n'
            '左侧或三维视图单击栅元查看信息；双击左侧栅元定位；右键显示/隐藏。\n'
            '鼠标拖动旋转，中键平移，滚轮缩放。右侧输入文件可通过视图菜单或工具栏开关显示/隐藏。\n'
            '点击 CAD 区右上角的展开图标进入全屏，再点同一位置的收起图标返回。F11 可切换全屏，Esc 可退出全屏。\n'
            '点击“三维剖切”，勾选 X、Y、Z 并拖动滑块或输入坐标，勾选“反向”可切换保留的一侧。拖动时预览剖切，停下后显示材料色切口。\n'
            '点击“二维切面”在 CAD 区查看截面。选轴、输入坐标后更新切面。点击“返回三维”可继续查看立体模型。\n'
            '网格标尺右侧箭头 → 标尺范围，可手动填写 XYZ 的上下限（cm），或恢复自动范围；设置随 state 保存。\n'
            '点击 CAD 区左上角的相机图标保存当前三维或二维视图，选择图片格式、分辨率和背景。\n'
            '旧版 .mgview 只保存设置，仍可从视图菜单打开。')

    def show_about(self):
        from software_credits import CreditsDialog
        CreditsDialog(self).exec()

    def show_acknowledgements(self):
        from software_credits import CreditsDialog
        CreditsDialog(self,tab=1).exec()

    def show_contact(self):
        from software_credits import CreditsDialog
        CreditsDialog(self,tab=2).exec()

    def show_donation(self):
        from software_credits import CreditsDialog
        CreditsDialog(self,tab=3).exec()

    def export_diagnostic_log(self):
        from diagnostics import export_log,failure
        path,_=W.QFileDialog.getSaveFileName(self,'导出诊断日志','MCNPGeometryStudio_diagnostic.log','诊断日志 (*.log)')
        if path:
            try:export_log(path,self);self.statusBar().showMessage('诊断日志已保存：'+path)
            except Exception as error:failure('导出诊断日志失败');W.QMessageBox.warning(self,'日志保存失败',str(error))

    def show_runtime_log(self):
        from runtime_log_ui import RuntimeLogDialog
        RuntimeLogDialog(self).exec()

    def capture_state(self):
        from state_assembly import capture_assembly
        tab=self.details_tabs.currentIndex()
        return dict(**capture_assembly(self.model),source=self.built_source,bounds=list(self.built_bounds),resolution=self.built_resolution,
            editor_source=self.editor.toPlainText(),editor_dirty=self.dirty,
            pending_bounds=[s.value() for s in self.bounds],pending_resolution=self.res.value(),
            adaptive_enabled=self.adaptive.isChecked(),parallel_workers=self.parallel_workers.currentData(),meshing_quality=getattr(self,'_quality_summary',{}),
            transforms={str(k):v.tolist() for k,v in self.transforms.items()},
            visible=[str(cid) for cid,item in self.cell_items.items() if item.checkState(0)==QtCore.Qt.Checked],
            camera=[list(v) for v in self.view.camera_position],material_colors={str(k):v for k,v in self.material_colors.items()},
            clip_xyz=self.clip_state(),view_guides=self.guide_state(),opacity=self.opacity.value(),wire=self.wire.isChecked(),
            clip=[self.clip.isChecked(),self.axis.currentIndex(),self.position.value(),self.invert.isChecked()],
            empty_ids=list(self.empty_cells),truncated=list(getattr(self,'_truncated',[])),
            cell_status={str(k):v for k,v in self.cell_status.items()},recovery_summary=self.recovery_summary,
            selected=self.selected(),input_visible=getattr(self,'_fullscreen_input_visible',not self.input_dock.isHidden()),
            lower_tab=tab,lower_tab_name=LEGACY_TAB_NAMES[tab])

    def save_state(self):
        if self.busy():return
        if self.model is None or not self.meshes:
            W.QMessageBox.information(self,'保存 state','请先载入几何。');return
        from app import ROOT
        path,_=W.QFileDialog.getSaveFileName(self,'保存 state（包含已生成几何）',str(ROOT/'scene.mgstate'),'几何 state (*.mgstate)')
        if path:self.save_state_path(path)

    def save_state_path(self,path):
        if self.busy():return
        if Path(path).suffix.lower()!='.mgstate':path=str(path)+'.mgstate'
        self.start_state_job(StateWorker(path,self.capture_state(),dict(self.meshes)),'正在保存 state…')

    def open_state(self):
        if self.busy():return
        from app import ROOT
        path,_=W.QFileDialog.getOpenFileName(self,'打开 state（直接恢复几何）',str(ROOT),'几何 state (*.mgstate)')
        if path:self.load_state_path(path)

    def load_state_path(self,path):
        if self.busy() or not self.confirm_discard():return
        self.start_state_job(StateWorker(path),'正在打开 state…')

    def start_state_job(self,job,text):
        self.tasks.start(job,text,self.finish_state_job,title='保存 state' if job.saving else '打开 state',
                         button_text='取消保存' if job.saving else '取消打开')

    def end_loading(self):
        if self._state_installing:return
        super().end_loading()

    def finish_state_job(self,job):
        if job.cancelled:self.cancel_build();return
        if job.error:
            self.end_loading();W.QMessageBox.warning(self,'state 操作失败',job.error);return
        result=job.result;job.result=None
        if job.saving:
            self.end_loading();self.statusBar().showMessage('state 已保存：'+result['saved_path']);return
        state=result['scene_state'];self._state_installing=True
        try:
            from runtime_health import prepare_display
            prepare_display(result)
            self._requested_source=state['source'];self.res.setValue(state['resolution'])
            self.loaded(result)
            self.apply_state_settings(state)
        except Exception as error:
            from diagnostics import failure,phase
            failure('state 显示安装失败');phase('state_display_failed',error=str(error))
            W.QMessageBox.warning(self,'state 显示失败',str(error)+'\n详细记录见“帮助 → 运行日志”。');return
        finally:
            self._state_installing=False;self._installing=False;self.end_loading()
        self.statusBar().showMessage(f'已恢复 state · {len(self.meshes)} 个网格 · 未重新生成几何')

    def apply_state_settings(self,state):
        installing=self._installing;self._installing=True
        try:
            self.adaptive.setChecked(state.get('adaptive_enabled',True))
            with QtCore.QSignalBlocker(self.parallel_workers):
                self.parallel_workers.setValue(state.get('parallel_workers',self.parallel_workers.currentData()))
            if self.model is not None:self.model.parallel_workers=self.parallel_workers.currentData()
            if self.model is not None:self.model.adaptive_enabled=self.adaptive.isChecked()
            self._quality_summary=state.get('meshing_quality',getattr(self,'_quality_summary',{}))
            self._quality_summary.setdefault('elapsed_by_id',{str(row['id']):row['seconds'] for row in self._quality_summary.get('cell_timings',[])})
            self._cached_timing_ids=set(self._quality_summary.get('cached_instance_ids',[]))
            self.cell_status={int(k):v for k,v in state.get('cell_status',{}).items()}
            self.recovery_summary=state.get('recovery_summary',{})
            self.apply_scene(state)
            self.editor.blockSignals(True);self.editor.setPlainText(state.get('editor_source',state['source']));self.editor.blockSignals(False)
            self.dirty=state.get('editor_dirty',False);self.path=None
            for widget,value in zip(self.bounds,state.get('pending_bounds',state['bounds'])):widget.setValue(value)
            self.res.setValue(state.get('pending_resolution',state['resolution']))
            self.input_dock.setVisible(state.get('input_visible',True))
            selected=state.get('selected')
            if selected in self.cell_items:self.table.setCurrentItem(self.cell_items[selected])
            tab=restored_tab_index(state,self.details_tabs)
            self.details_tabs.setCurrentIndex(tab);self._clip_timer.stop()
            self.refresh();self.view.render()
            self.update_rows()
        finally:self._installing=installing
