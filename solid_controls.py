"""Additional CAD and vacuum workflows; existing mesh exports remain available."""
import json
import numpy as np
from PySide6 import QtCore,QtGui,QtWidgets as W
from solid_jobs import SolidWorker

class SolidControlsMixin:
    def __init__(self):
        super().__init__()
        self._cad_menu_action=self.export_menu.addAction('STEP 解析 CAD 实体…',self.analytic_cad_dialog)
        self.menus['几何'].addAction('自动补真空…',self.void_dialog)

    def analytic_cad_dialog(self):
        if self.busy() or self.model is None:return
        dialog=W.QDialog(self);dialog.setWindowTitle('导出解析 CAD 实体');layout=W.QVBoxLayout(dialog)
        label=W.QLabel('从原始 CSG 曲面构造封闭实体，保留材料与颜色；导出单位 mm。\n按当前采样范围截取无界几何。完成拓扑、空间归属和 STEP 回读检查后保存。')
        label.setWordWrap(True);layout.addWidget(label)
        scope=W.QComboBox();scope.addItems(['当前显示栅元','全部已解析实例（包含未生成显示网格的栅元）','选中栅元']);layout.addWidget(scope)
        clip=W.QCheckBox('应用当前平移、旋转及三维剖切');clip.setChecked(True);layout.addWidget(clip)
        buttons=W.QDialogButtonBox(W.QDialogButtonBox.Ok|W.QDialogButtonBox.Cancel);buttons.accepted.connect(dialog.accept);buttons.rejected.connect(dialog.reject);layout.addWidget(buttons)
        if dialog.exec()!=W.QDialog.Accepted:return
        if scope.currentIndex()==0:ids=self.export_ids(0)
        elif scope.currentIndex()==2:ids=self.selected_cell_ids()
        else:
            from reconstruction import is_exterior
            ids=[i for i,c in self.model.scene.items() if not is_exterior(c,self.model)]
        if not ids:return
        path,_=W.QFileDialog.getSaveFileName(self,'保存解析 CAD 实体','geometry.step','STEP 实体 (*.step *.stp)')
        if path:self.start_analytic_cad(path,ids,clip.isChecked())

    def start_analytic_cad(self,path,ids,display=True):
        records=[]
        for cid in ids:
            cell=self.model.scene[cid];matrix=self.transforms.get(cid,np.eye(4)) if display else np.eye(4)
            records.append(dict(id=cid,source_cell=cell.source,path=cell.path,color=self.cell_color(cid),matrix=matrix.tolist()))
        clips=[]
        if display:
            if self.clip.isChecked():clips.append((self.axis.currentIndex(),self.position.value(),self.invert.isChecked()))
            clips.extend((i,v,r) for i,(enabled,v,r) in enumerate(self.clip_state()) if enabled)
        values=dict(source=self.built_source,bounds=list(self.built_bounds),records=records,clips=clips,assembly_bounds=self.model.view_bounds)
        self.start_solid_job(SolidWorker('cad',values,path),'正在构造并验证 CAD 实体…')

    def void_dialog(self):
        if self.busy() or self.model is None:return
        dialog=W.QDialog(self);dialog.setWindowTitle('自动补真空');layout=W.QFormLayout(dialog);spins=[]
        label=W.QLabel('在指定范围内补齐根 universe 空隙，并补齐各子 universe 内部空隙。\n现有真空、材料和容器均参与排除；隐藏状态不影响结果。\n生成后先查看新增栅元，再应用到工作输入。原文件由您决定是否保存。');label.setWordWrap(True);layout.addRow(label)
        for name,value in zip(('X 最小 / cm','X 最大 / cm','Y 最小 / cm','Y 最大 / cm','Z 最小 / cm','Z 最大 / cm'),self.built_bounds):
            spin=W.QDoubleSpinBox();spin.setDecimals(9);spin.setRange(-1e12,1e12);spin.setValue(value);spins.append(spin);layout.addRow(name,spin)
        buttons=W.QDialogButtonBox(W.QDialogButtonBox.Ok|W.QDialogButtonBox.Cancel);buttons.accepted.connect(dialog.accept);buttons.rejected.connect(dialog.reject);layout.addRow(buttons)
        if dialog.exec()==W.QDialog.Accepted:self.start_void_fill([s.value() for s in spins])

    def start_void_fill(self,bounds,preview=True):
        self._void_preview=preview
        self.start_solid_job(SolidWorker('void',dict(source=self.editor.toPlainText(),bounds=bounds)),'正在计算精确真空补集…')

    def start_solid_job(self,job,title):
        self.tasks.start(job,title,self.finish_solid_job,title='CAD 实体 / 自动补真空',
                         wait_on_cancel=True,cancel_message='正在取消…')



    def apply_void_result(self,result,rebuild=True):
        cursor=QtGui.QTextCursor(self.editor.document());cursor.beginEditBlock();cursor.select(QtGui.QTextCursor.Document);cursor.insertText(result['source']);cursor.endEditBlock()
        self.dirty=True;self.message(result['note']+' 新增栅元：'+', '.join(str(r['cell']) for r in result['generated']))
        if rebuild:self.rebuild()

    def finish_solid_job(self,job):
        self.last_solid_result=job.result;self.last_solid_error=job.error;self.end_loading()
        if job.error:
            self.message(job.error);W.QMessageBox.warning(self,'操作未完成',job.error)
        elif job.cancelled:self.statusBar().showMessage('已取消；现有几何与输入未更改。')
        elif job.kind=='cad':self.message(f'解析 CAD 已导出：{job.path}；{job.result["objects"]} 个栅元，验证报告位于 STEP 旁。')
        elif self._void_preview and not getattr(self,'_closing_requested',False):
            dialog=W.QDialog(self);dialog.setWindowTitle('补真空结果');layout=W.QVBoxLayout(dialog)
            info=W.QPlainTextEdit();info.setReadOnly(True);info.setPlainText(job.result['note']+'\n\n'+'\n'.join(f'新增栅元 {r["cell"]} · universe {r["universe"]} · M0 真空' for r in job.result['generated']));layout.addWidget(info)
            apply=W.QPushButton('应用到工作输入并重建');apply.clicked.connect(dialog.accept);layout.addWidget(apply)
            close=W.QPushButton('暂不应用');close.clicked.connect(dialog.reject);layout.addWidget(close)
            if dialog.exec()==W.QDialog.Accepted:self.apply_void_result(job.result)
