from pathlib import Path
from PySide6 import QtCore,QtGui,QtWidgets as W
import diagnostics

class RuntimeLogDialog(W.QDialog):
    def __init__(self,parent):
        super().__init__(parent);self.window=parent;self.setWindowTitle('运行日志与异常退出记录');self.resize(940,650)
        layout=W.QVBoxLayout(self)
        tip=W.QLabel('日志自动记录，无需手动开启。异常退出后保留独立报告；重新打开软件即可查看或导出。\n日志保存在：'+str(diagnostics.LOG_DIR));tip.setWordWrap(True);tip.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse);layout.addWidget(tip)
        self.files=W.QComboBox();self.files.addItem('当前运行日志',str(diagnostics.LOG_DIR/diagnostics.SESSION_LOG))
        for p in diagnostics.crash_reports():self.files.addItem('异常退出 · '+p.name,str(p))
        layout.addWidget(self.files);self.text=W.QPlainTextEdit();self.text.setReadOnly(True);layout.addWidget(self.text,1)
        bar=W.QHBoxLayout()
        for title,slot in [('刷新',self.refresh),('打开日志目录',lambda:QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(diagnostics.LOG_DIR)))),('导出当前记录…',self.export)]:
            button=W.QPushButton(title);button.clicked.connect(slot);bar.addWidget(button)
        close=W.QPushButton('关闭');close.clicked.connect(self.accept);bar.addWidget(close);layout.addLayout(bar)
        self.files.currentIndexChanged.connect(self.refresh);self.refresh()
        self.timer=QtCore.QTimer(self);self.timer.setInterval(2000);self.timer.timeout.connect(self.refresh);self.timer.start()
    def refresh(self,*_):
        for h in diagnostics.LOGGER.handlers:h.flush()
        p=Path(self.files.currentData());bar=self.text.verticalScrollBar();at_end=bar.value()>=bar.maximum();old=bar.value()
        try:
            with p.open('rb') as f:f.seek(0,2);size=f.tell();f.seek(max(0,size-200000));value=f.read().decode('utf-8',errors='replace')
        except OSError as error:value=str(error)
        if value!=self.text.toPlainText():self.text.setPlainText(value);bar.setValue(bar.maximum() if at_end else old)
    def export(self):
        p=Path(self.files.currentData());target,_=W.QFileDialog.getSaveFileName(self,'导出运行日志',p.name,'日志 (*.log)')
        if not target:return
        try:
            if self.files.currentIndex()==0:diagnostics.export_log(target,self.window)
            else:Path(target).write_bytes(p.read_bytes())
        except OSError as e:W.QMessageBox.warning(self,'日志导出失败',str(e))
