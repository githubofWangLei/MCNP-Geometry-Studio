"""File menu export workflow with cooperative cancellation and atomic output."""
from studio_runtime.tasks import BackgroundTask
from pathlib import Path
import numpy as np
from PySide6 import QtCore,QtWidgets as W
from geometry_export import export_geometry,ExportCancelled

class ExportWorker(BackgroundTask):
    error_message='几何导出失败'
    def __init__(self,path,kind,records,source,clips):
        super().__init__();self.path=path;self.kind=kind;self.records=records;self.source=source;self.clips=clips
    def execute(self):
        from solid_section import clip_solid
        prepared=[]
        for i,r in enumerate(self.records):
            if self.isInterruptionRequested():raise ExportCancelled()
            self.stage.emit(0,f'准备导出 {i+1}/{len(self.records)} · 栅元 {r["id"]}')
            record=dict(r)
            mesh=clip_solid(record['mesh'], record.pop('matrix'), self.clips)
            if mesh.n_cells:
                prepared.append(dict(record,mesh=mesh if mesh.is_all_triangles else mesh.triangulate()))
        self.result=export_geometry(self.path,self.kind,prepared,self.source,self.isInterruptionRequested,self.stage.emit)

    def cleanup(self):
        self.records=[]

class GeometryExportMixin:
    def __init__(self):
        super().__init__()
        self.export_menu=self.menus['文件'].addMenu('导出')
        for label,kind in [('STEP 分面几何…','step'),('STL 三角网格…','stl'),('MonteCarloStudio 工程（.mcsp）…','mcsp'),('VTK 几何与材料…','vtk'),('VTP 几何与材料…','vtp'),('PLY 彩色几何…','ply')]:
            self.export_menu.addAction(label,lambda checked=False,k=kind:self.export_scene(k))
    def export_scene(self,kind):
        if self.busy():return
        if not self.meshes:W.QMessageBox.information(self,'导出几何','请先加载几何。');return
        dialog=W.QDialog(self);dialog.setWindowTitle('导出几何');layout=W.QVBoxLayout(dialog)
        form=W.QFormLayout();scope=W.QComboBox();scope.addItems(['当前显示的栅元','全部已生成的栅元（含隐藏）','选中的栅元'])
        form.addRow('导出范围',scope);layout.addLayout(form)
        clipping=W.QCheckBox('应用当前三维剖切');clipping.setChecked(True);layout.addWidget(clipping)
        label=W.QLabel('导出单位为 mm。应用三维剖切时，闭合栅元的切口面随网格导出，开放曲面保留边界。\nSTEP 保存分面几何。MCSP 同时保存颜色和 MCNP 材料原文。')
        label.setWordWrap(True);layout.addWidget(label)
        estimate=W.QLabel();estimate.setWordWrap(True);layout.addWidget(estimate)
        def update_estimate():
            ids=self.export_ids(scope.currentIndex());n=sum(self.meshes[c].n_cells for c in ids)
            factor={'stl':50,'step':900,'mcsp':55}.get(kind,100)
            estimate.setText(f'{len(ids)} 个栅元，约 {n:,} 个三角面。预计文件约 {n*factor/1024**2:.0f} MB；STEP 大模型可能较慢。')
        scope.currentIndexChanged.connect(update_estimate);update_estimate()
        buttons=W.QDialogButtonBox(W.QDialogButtonBox.Ok|W.QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept);buttons.rejected.connect(dialog.reject);layout.addWidget(buttons)
        if dialog.exec()!=W.QDialog.Accepted:return
        ids=self.export_ids(scope.currentIndex())
        if not ids:W.QMessageBox.information(self,'导出几何','所选范围没有已生成的栅元。');return
        filters={'step':'STEP (*.step *.stp)','stl':'STL (*.stl)','mcsp':'MonteCarloStudio (*.mcsp)','vtk':'VTK (*.vtk)','vtp':'VTP (*.vtp)','ply':'PLY (*.ply)'}
        path,_=W.QFileDialog.getSaveFileName(self,'导出几何',f'geometry.{kind}',filters[kind])
        if not path:return
        if not Path(path).suffix:path+='.'+kind
        self.start_geometry_export(path,kind,ids,clipping.isChecked())
    def export_ids(self,scope):
        if scope==0:return [c for c in self.meshes if c in self.cell_items and self.cell_items[c].checkState(0)==QtCore.Qt.Checked]
        if scope==1:return list(self.meshes)
        return [c for c in self.selected_cell_ids() if c in self.meshes]
    def start_geometry_export(self,path,kind,ids,apply_clip=True):
        records=[]
        for cid in ids:
            cell=self.model.scene[cid]
            records.append({'id':int(cid),'sourceCell':int(cell.source),'material':int(cell.material),
                'density':cell.density,'path':cell.path,'color':self.cell_color(cid),
                'visible':self.cell_items[cid].checkState(0)==QtCore.Qt.Checked,
                'mesh':self.meshes[cid],'matrix':self.transforms.get(cid,np.eye(4)).copy()})
        clips=[]
        if apply_clip:
            if self.clip.isChecked():clips.append((self.axis.currentIndex(),self.position.value(),self.invert.isChecked()))
            clips.extend((i,value,reverse) for i,(enabled,value,reverse) in enumerate(self.clip_state()) if enabled)
        job=ExportWorker(path,kind,records,getattr(self,'built_source',''),clips)
        self.tasks.start(job,'正在准备几何导出…',self.finish_export_job,title='导出几何',button_text='取消导出',
                         wait_on_cancel=True,cancel_message='正在取消导出…')
    def finish_export_job(self,job):
        self.last_export_result=job.result;self.last_export_error=job.error
        self.end_loading()
        if job.error:W.QMessageBox.warning(self,'导出失败',job.error)
        elif job.cancelled:self.statusBar().showMessage('已取消导出；目标文件未更改。')
        else:
            detail=job.result['note']
            if job.result.get('degenerate_triangles_ignored'):detail+=f' 已忽略面积为零的退化面 {job.result["degenerate_triangles_ignored"]} 个。'
            if job.result.get('skipped_empty_cells'):detail+=' 无有效表面的栅元：'+str(job.result['skipped_empty_cells'])
            self.message(f'已导出 {job.path} · {job.result["objects"]} 个栅元 · {job.result["triangles"]:,} 个三角面 · 单位 mm。'+detail)
