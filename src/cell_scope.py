"""Source-cell scopes preserve the complete MCNP dependency graph."""
import re
from PySide6 import QtCore,QtWidgets as W

def parse_ids(text):
    result=set()
    for token in re.split(r'[,，;；\s]+',text.strip()):
        if not token:continue
        match=re.fullmatch(r'(\d+)(?:[-~至](\d+))?',token)
        if not match:raise ValueError('请输入栅元编号或编号范围，例如 12, 25, 100-120')
        start=int(match[1]);end=int(match[2] or start)
        if start<1 or end<start or end-start>1000000:raise ValueError('栅元编号范围无效或过大')
        result.update(range(start,end+1))
    if not result:raise ValueError('请至少输入一个栅元编号')
    return result

def scene_ids(model,sources):
    missing=sources-set(model.cells)
    if missing:raise ValueError('输入中不存在栅元：'+', '.join(map(str,sorted(missing))))
    ids=[cid for cid,item in model.scene.items() if any(source in sources for source,_ in item.chain)]
    if not ids:raise ValueError('这些栅元没有当前装配范围内的实例；请检查 universe 的引用与采样范围')
    return ids

class WorkerChoice(W.QWidget):
    valueChanged = QtCore.Signal(int)

    def __init__(self):
        super().__init__()
        from reconstruction_schedule import MAX_WORKERS
        row = W.QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.mode = W.QComboBox()
        self.mode.addItems(['自动（按任务和内存）', '固定进程数'])
        self.number = W.QSpinBox()
        self.number.setRange(1, MAX_WORKERS)
        self.number.setSuffix(' 个进程')
        self.number.setAccessibleName('固定重建进程数')
        self.number.setToolTip(f'输入 1 至 {MAX_WORKERS}。每个重建进程单独占用内存。')
        row.addWidget(self.mode);row.addWidget(self.number)
        self.number.setVisible(False)
        self.mode.currentIndexChanged.connect(self._changed)
        self.number.valueChanged.connect(self._changed)

    def _changed(self):
        self.number.setVisible(self.mode.currentIndex() == 1)
        self.valueChanged.emit(self.currentData())

    def currentData(self):
        return self.number.value() if self.mode.currentIndex() else 0

    def setValue(self, value):
        with QtCore.QSignalBlocker(self):
            if value > 0:
                self.number.setValue(value)
            self.mode.setCurrentIndex(int(value > 0))
        self.valueChanged.emit(self.currentData())


class ScopeDialog(W.QDialog):
    def __init__(self,parent,opening=True):
        super().__init__(parent);self.setWindowTitle('选择加载范围' if opening else '按编号批量显示栅元')
        layout=W.QVBoxLayout(self)
        self.mode=W.QComboBox();self.mode.addItems(['整个输入文件','指定栅元（一个、多个或范围）'] if opening else ['显示指定栅元','仅显示指定栅元','隐藏指定栅元'])
        layout.addWidget(self.mode)
        layout.addWidget(W.QLabel('原始栅元编号，例如 12, 25, 100-120。\n选择 FILL 容器时包含其子栅元；重复放置包含所有实例。\n完整输入和材料依赖保留，未加载栅元仍可随后补建。'))
        self.ids=W.QLineEdit();self.ids.setPlaceholderText('12, 25, 100-120');layout.addWidget(self.ids)
        self.error=W.QLabel();layout.addWidget(self.error);self.sources=None
        self.opening=opening
        if opening:
            self.ids.setEnabled(False);self.mode.currentIndexChanged.connect(lambda i:self.ids.setEnabled(i==1))
            row=W.QHBoxLayout();row.addWidget(W.QLabel('重建并行'))
            self.workers=WorkerChoice()
            self.workers.number.setValue(parent.parallel_workers.number.value())
            self.workers.setValue(parent.parallel_workers.currentData())
            row.addWidget(self.workers,1);layout.addLayout(row)
        buttons=W.QDialogButtonBox(W.QDialogButtonBox.Ok|W.QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.validate);buttons.rejected.connect(self.reject);layout.addWidget(buttons)
    def validate(self):
        try:self.sources=None if self.opening and self.mode.currentIndex()==0 else parse_ids(self.ids.text())
        except ValueError as e:self.error.setText(str(e));return
        self.accept()

class CellScopeMixin:
    def __init__(self):
        self._load_source_ids=None;self._next_open_scope=None
        super().__init__()
        self.menus['几何'].addAction('按编号批量显示栅元…',self.batch_scope)
    def open_file(self):
        if self.busy() or not self.confirm_discard():return
        path,_=W.QFileDialog.getOpenFileName(self,'打开 MCNP 输入','','MCNP 输入 (*.i *.inp *.mcnp *.txt);;全部文件 (*)')
        if not path:return
        dialog=ScopeDialog(self)
        if dialog.exec()!=W.QDialog.Accepted:return
        self.parallel_workers.setValue(dialog.workers.currentData())
        self._next_open_scope=dialog.sources
        try:self.load_text(path)
        except Exception as e:W.QMessageBox.warning(self,'读取失败',str(e))
    def load_text(self,path):
        self._load_source_ids=self._next_open_scope;self._next_open_scope=None
        super().load_text(path)
    def capture_state(self):
        state=super().capture_state();state['load_source_ids']=sorted(self._load_source_ids) if self._load_source_ids is not None else None
        state['deferred_scope']=bool(getattr(self.model,'deferred_scope_ids',None))
        return state
    def apply_state_settings(self,state):
        self._load_source_ids=set(state['load_source_ids']) if state.get('load_source_ids') is not None else None
        super().apply_state_settings(state)
        if state.get('deferred_scope') and self._load_source_ids and self.model is not None:
            self.model.deferred_scope_ids=frozenset(scene_ids(self.model,self._load_source_ids))
            self.model.deferred_scope_bounds=list(state['bounds'])
    def batch_scope(self):
        if self.busy() or self.model is None:return
        dialog=ScopeDialog(self,False)
        if dialog.exec()!=W.QDialog.Accepted:return
        try:ids=set(scene_ids(self.model,dialog.sources))
        except ValueError as e:W.QMessageBox.warning(self,'无法选择',str(e));return
        if dialog.mode.currentIndex()==1:
            self.table.blockSignals(True)
            for cid,item in self.cell_items.items():
                if cid not in ids:item.setCheckState(0,QtCore.Qt.Unchecked)
            self.table.blockSignals(False)
        self.table.clearSelection()
        for cid in ids:self.cell_items[cid].setSelected(True)
        self.set_selected_visible(dialog.mode.currentIndex()!=2)
        self.sync_groups();self.refresh()
