"""Cancelable source-geometry inspection using the existing loading lifecycle."""
from studio_runtime.tasks import BackgroundTask
import json
import numpy as np
from PySide6 import QtCore,QtGui,QtWidgets as W
from csg_queries import classify,ray_segments,sample_audit,source_slice

class QueryWorker(BackgroundTask):
    error_message='CSG 查询失败'
    def __init__(self,model,kind,values,bounds):
        super().__init__();self.model=model;self.kind=kind;self.values=values;self.bounds=bounds
    def execute(self):
        def check():
            if self.isInterruptionRequested():raise InterruptedError()
        self.stage.emit(10,'正在查询原始 CSG 几何…')
        if self.kind=='point':
            hits,errors=classify(self.model,[self.values[:3]],check)
            self.result=dict(point_cm=self.values[:3],instances=[dict(id=i,source=self.model.scene[i].source,material=self.model.scene[i].material,path=self.model.scene[i].path) for i in hits[0]],errors=errors)
        elif self.kind=='ray':self.result=ray_segments(self.model,self.values[:3],self.values[3:],check)
        elif self.kind=='slice':self.result=source_slice(self.model,self.bounds,self.values[0],self.values[1],self.values[2],checkpoint=check)
        else:self.result=sample_audit(self.model,self.bounds,checkpoint=check)

class GeometryQueriesMixin:
    def __init__(self):
        super().__init__()
        menu=self.menus['几何'].addMenu('原始 CSG 验证')
        for label,kind in [('坐标点查询…','point'),('射线穿越 / 壁厚…','ray'),('重叠与未归属空间抽查…','audit'),('原始 CSG 剖面…','slice')]:
            menu.addAction(label,lambda checked=False,k=kind:self.query_dialog(k))
    def query_dialog(self,kind):
        if self.busy() or self.model is None:return
        values=[0.,0.,0.,1.,0.,0.]
        if kind=='slice':
            axis,ok=W.QInputDialog.getItem(self,'原始 CSG 剖面','剖面法向',['X','Y','Z'],self.section_axis.currentIndex(),False)
            if not ok:return
            position,ok=W.QInputDialog.getDouble(self,'原始 CSG 剖面',axis+' =（cm）',self.section_position.value(),-1e12,1e12,6)
            if not ok:return
            values=['XYZ'.index(axis),position,dict(self.material_colors)]
        elif kind!='audit':
            dialog=W.QDialog(self);dialog.setWindowTitle('原始输入坐标查询 · cm');layout=W.QFormLayout(dialog);spins=[]
            for i,name in enumerate(('X','Y','Z') if kind=='point' else ('起点 X','起点 Y','起点 Z','终点 X','终点 Y','终点 Z')):
                spin=W.QDoubleSpinBox();spin.setRange(-1e12,1e12);spin.setDecimals(9);spin.setValue(values[i]);layout.addRow(name,spin);spins.append(spin)
            layout.addRow(W.QLabel('按原始输入查询全部栅元，包含隐藏栅元；单位 cm。'))
            buttons=W.QDialogButtonBox(W.QDialogButtonBox.Ok|W.QDialogButtonBox.Cancel);buttons.accepted.connect(dialog.accept);buttons.rejected.connect(dialog.reject);layout.addRow(buttons)
            if dialog.exec()!=W.QDialog.Accepted:return
            values=[s.value() for s in spins]
        self.start_geometry_query(kind,values)
    def start_geometry_query(self,kind,values):
        job=QueryWorker(self.model,kind,values,self.built_bounds)
        self.tasks.start(job,'正在检查原始 CSG…',self.finish_query_job,wait_on_cancel=True)
    def finish_query_job(self,job):
        self.end_loading()
        if job.error:W.QMessageBox.warning(self,'几何查询失败',job.error)
        elif not job.cancelled:
            self.last_geometry_query=job.result;self.message('原始 CSG 验证：\n'+json.dumps({k:v for k,v in job.result.items() if k!='pixels'},ensure_ascii=False,indent=2));self.details_tabs.setCurrentWidget(self.log)
            if job.kind=='slice':self.show_source_slice(job.result)
    def show_source_slice(self,result):
        pixels=result['pixels'];image=QtGui.QImage(pixels.data,pixels.shape[1],pixels.shape[0],pixels.strides[0],QtGui.QImage.Format_RGB888).copy()
        dialog=W.QDialog(self);dialog.setAttribute(QtCore.Qt.WA_DeleteOnClose);dialog.setWindowTitle('原始 CSG 剖面 · '+ 'XYZ'[result['axis']]+' = '+str(result['position'])+' cm')
        axes=result['axes'];b=result['bounds'];width=b[2*axes[0]+1]-b[2*axes[0]];height=b[2*axes[1]+1]-b[2*axes[1]];scale=640/max(width,height)
        layout=W.QVBoxLayout(dialog);label=W.QLabel();pixmap=QtGui.QPixmap.fromImage(image).scaled(max(1,round(width*scale)),max(1,round(height*scale)),QtCore.Qt.IgnoreAspectRatio)
        label.setPixmap(pixmap);layout.addWidget(label)
        caption=W.QLabel(f"横轴 {'XYZ'[axes[0]]}: {b[2*axes[0]]:g} → {b[2*axes[0]+1]:g} cm；纵轴 {'XYZ'[axes[1]]}: {b[2*axes[1]]:g} → {b[2*axes[1]+1]:g} cm（向上）\n"+result['note']);caption.setWordWrap(True);layout.addWidget(caption)
        button=W.QPushButton('保存剖面 PNG');layout.addWidget(button)
        def save():
            path,_=W.QFileDialog.getSaveFileName(dialog,'保存剖面','csg_section.png','PNG (*.png)')
            if path and not pixmap.save(path):W.QMessageBox.warning(dialog,'保存失败','无法写入所选文件')
        button.clicked.connect(save);dialog.show();self._source_slice_dialog=dialog
