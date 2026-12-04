from PySide6 import QtCore,QtWidgets as W


class CollapsibleSection(W.QWidget):
    def __init__(self,title,body,expanded=True,parent=None):
        super().__init__(parent)
        self.body=body
        layout=W.QVBoxLayout(self);layout.setContentsMargins(0,0,0,0);layout.setSpacing(3)
        self.toggle=W.QToolButton();self.toggle.setText(title);self.toggle.setCheckable(True)
        self.toggle.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
        self.toggle.setSizePolicy(W.QSizePolicy.Expanding,W.QSizePolicy.Fixed)
        self.toggle.setStyleSheet('QToolButton {text-align:left; padding:5px; font-weight:600; color:palette(text); background:palette(button); border:1px solid palette(midlight); border-radius:4px;} QToolButton:checked {color:palette(text); background:palette(button);}')
        layout.addWidget(self.toggle);layout.addWidget(body)
        self.toggle.toggled.connect(self.set_expanded);self.toggle.setChecked(expanded)
        self.set_expanded(expanded)

    def set_expanded(self,value):
        self.body.setVisible(value)
        self.toggle.setArrowType(QtCore.Qt.DownArrow if value else QtCore.Qt.RightArrow)
        if self.toggle.isChecked()!=value:self.toggle.setChecked(value)
        self.setSizePolicy(W.QSizePolicy.Preferred,W.QSizePolicy.Preferred if value else W.QSizePolicy.Fixed)
        self.updateGeometry()


class CollapsiblePanelsMixin:
    def __init__(self):
        super().__init__()
        form=self.material_library_box.parentWidget().layout()
        self.collapsible_sections={}
        # Move the existing geometry controls as a unit, retaining their order and layout items.
        body=W.QWidget();inner=W.QVBoxLayout(body);inner.setContentsMargins(0,0,0,0)
        count=form.indexOf(self.material_library_box)
        title=form.itemAt(0).widget()
        for _ in range(count):
            item=form.takeAt(0)
            if item.widget() is title:title.hide();title.deleteLater();continue
            if item.widget():
                widget=item.widget();widget.setParent(body);inner.addWidget(widget,2 if widget is self.table else 0)
            elif item.layout():
                child=item.layout();child.setParent(None);inner.addLayout(child)
            else:inner.addItem(item)
        section=CollapsibleSection('MCNP几何',body,True)
        section.toggle.setStyleSheet(section.toggle.styleSheet()+' QToolButton {font-size:22px; padding:0px;}')
        form.insertWidget(0,section,2);self.collapsible_sections['MCNP几何']=section
        groups=[self.material_library_box]+[w for w in self.findChildren(W.QGroupBox)
            if w.title() in ('采样范围与精度','显示与选中栅元操作','三维剖切 · 坐标单位 cm')]
        for box in groups:
            index=form.indexOf(box)
            if index<0:continue
            title=box.title();expanded=box is self.material_library_box
            box.setTitle('');box.setStyleSheet('QGroupBox {border:0; margin-top:0px;}')
            section=CollapsibleSection(title,box,expanded)
            form.removeWidget(box);form.insertWidget(index,section)
            self.collapsible_sections[title]=section
