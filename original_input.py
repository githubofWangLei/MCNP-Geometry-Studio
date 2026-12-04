"""Keep the loaded input snapshot independent of the working editor."""
from pathlib import Path
from PySide6 import QtCore,QtGui,QtWidgets as W


class OriginalInputMixin:
    def __init__(self):
        self.original_source='';self.original_name='';self._original_pending=None
        super().__init__()
        self.input_pages=W.QTabWidget()
        self.original_input=W.QPlainTextEdit();self.original_input.setReadOnly(True)
        self.original_input.setFont(QtGui.QFont('Consolas',10))
        # Reparent the existing working editor; all editing/saving behavior remains intact.
        self.editor.setParent(self.input_pages)
        self.input_dock.setWidget(self.input_pages)
        self.input_pages.addTab(self.original_input,'原始输入')
        self.input_pages.addTab(self.editor,'工作输入（可编辑）')
        self.input_dock.setWindowTitle('输入文件')
        self.input_action.setToolTip('显示/隐藏输入文件；默认查看载入时的原始输入，工作输入单独编辑和另存。')
        self.input_pages.setCurrentIndex(0)
        self.set_original_input(self.original_source,self.original_name)
        from app import ASSETS
        self.setWindowIcon(QtGui.QIcon(str(ASSETS/'assets'/'studio.ico')))
        self._cell_text_targets={}
        for editor in (self.original_input,self.editor):
            editor.setCenterOnScroll(True)
            editor.textChanged.connect(lambda editor=editor:self.clear_cell_text_location(editor))
        self.input_pages.currentChanged.connect(self.center_cell_text_location)

    def clear_cell_text_location(self,editor):
        self._cell_text_targets.pop(editor,None);editor.setExtraSelections([])

    def center_cell_text_location(self,*_):
        editor=self.input_pages.currentWidget()
        target=self._cell_text_targets.get(editor)
        if target is None or not editor.isVisible():return
        block=editor.document().findBlockByNumber(target)
        if block.isValid():
            editor.setTextCursor(QtGui.QTextCursor(block));editor.centerCursor()
            editor.horizontalScrollBar().setValue(0)

    def locate_cell_text(self):
        cid=self.selected()
        if self.busy() or self.model is None or cid not in self.model.scene:return
        from cell_text_location import cell_line_range
        source_id=self.model.scene[cid].source;messages=[];found=[]
        for label,editor in [('原始输入',self.original_input),('工作输入',self.editor)]:
            self.clear_cell_text_location(editor)
            try:lines=cell_line_range(editor.toPlainText(),source_id)
            except ValueError as error:messages.append(f'{label}：{error}');continue
            if lines is None:
                messages.append(f'{label}：未找到该栅元（可能已删除或改号）');continue
            first,last=lines;document=editor.document()
            cursor=QtGui.QTextCursor(document.findBlockByNumber(first))
            end=document.findBlockByNumber(last)
            cursor.setPosition(end.position()+end.length()-1,QtGui.QTextCursor.KeepAnchor)
            highlight=W.QTextEdit.ExtraSelection();highlight.cursor=cursor
            highlight.format.setBackground(QtGui.QColor('#ffe29a'))
            highlight.format.setForeground(QtGui.QColor('#202020'))
            highlight.format.setProperty(QtGui.QTextFormat.FullWidthSelection,True)
            editor.setExtraSelections([highlight])
            editor.setTextCursor(QtGui.QTextCursor(document.findBlockByNumber(first)))
            self._cell_text_targets[editor]=first;found.append(editor)
            messages.append(f'{label}：第 {first+1} 行'+(f'—{last+1} 行' if last!=first else ''))
        if found:
            self.input_dock.show();self.input_dock.raise_()
            if self.input_pages.currentWidget() not in found:self.input_pages.setCurrentWidget(found[0])
            self.center_cell_text_location()
            QtCore.QTimer.singleShot(0,self.center_cell_text_location)
        self.statusBar().showMessage(f'源栅元 {source_id} · '+'；'.join(messages))

    def set_original_input(self,source,name=''):
        self.original_source=source;self.original_name=name
        if hasattr(self,'original_input'):
            self.original_input.setPlainText(source)
            self.original_input.setToolTip('载入时的原始输入快照，不随材料修改或重建改变。\n'+name)

    def load_text(self,path):
        self.res.setValue(150)
        raw=Path(path).read_bytes()
        try:source=raw.decode('utf-8-sig')
        except UnicodeDecodeError:source=raw.decode('gb18030')
        source=source.replace('\r\n','\n').replace('\r','\n')
        self._original_pending=(source,str(path))
        super().load_text(path)

    def loaded(self,result):
        super().loaded(result)
        if self._original_pending and self._original_pending[0]==self.built_source:
            self.set_original_input(*self._original_pending);self._original_pending=None
            if hasattr(self,'input_pages'):self.input_pages.setCurrentIndex(0)
        elif not self.original_source:self.set_original_input(self.built_source,'载入的输入副本')

    def capture_state(self):
        state=super().capture_state();state['original_input']=dict(source=self.original_source,name=self.original_name)
        return state

    def apply_state_settings(self,state):
        super().apply_state_settings(state)
        saved=state.get('original_input')
        if saved is not None and isinstance(saved,dict) and isinstance(saved.get('source'),str):
            self.set_original_input(saved['source'],str(saved.get('name','')))
        else:self.set_original_input(state['source'],'旧版 state 未保存原始文件；此处为 state 内的输入副本。')
        self._original_pending=None
        if hasattr(self,'input_pages'):self.input_pages.setCurrentIndex(0)
