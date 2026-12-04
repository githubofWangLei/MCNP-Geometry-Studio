from PySide6 import QtCore,QtWidgets as W


class ViewLayoutMixin:
    def __init__(self):
        super().__init__()
        self.geometry_splitter=self.details_tabs.parentWidget()
        sizes=self.geometry_splitter.sizes()
        self.geometry_panel=W.QWidget();layout=W.QVBoxLayout(self.geometry_panel)
        layout.setContentsMargins(0,0,0,0);layout.setSpacing(3)
        self.cad_stack=W.QStackedWidget()
        self.cad_stack.addWidget(self.view.interactor)
        self.cad_stack.addWidget(self.section_page)
        layout.addWidget(self.cad_stack,1)
        self.selection_bar=W.QWidget();selection_layout=W.QHBoxLayout(self.selection_bar)
        selection_layout.setContentsMargins(4,0,4,0)
        bar=self.cell_info_page.layout().takeAt(0).layout()
        while bar.count():selection_layout.addWidget(bar.takeAt(0).widget())
        bar.deleteLater();layout.addWidget(self.selection_bar)
        self.geometry_toolbar=next(t for t in self.findChildren(W.QToolBar) if self.ruler_action in t.actions())
        self.geometry_toolbar.removeAction(self.input_action)
        self.removeToolBar(self.geometry_toolbar);self.geometry_toolbar.setParent(self.geometry_panel)
        layout.addWidget(self.geometry_toolbar)
        self.geometry_toolbar.show()
        self.solid_cut_action=self.geometry_toolbar.addAction('三维剖切')
        self.solid_cut_action.setCheckable(True)
        self.solid_cut_action.setToolTip('在主视图切开实体，可同时启用 X、Y、Z 方向，再次点击恢复')
        self.solid_cut_action.toggled.connect(self.set_solid_cut_mode)
        self.menus['视图'].addAction(self.solid_cut_action)
        self.geometry_toolbar.addAction(self.section_action)
        self.clip_return_button=W.QPushButton('结束视图区剖切')
        self.clip_home_layout.addWidget(self.clip_return_button)
        self.clip_return_button.hide()
        self.clip_return_button.clicked.connect(lambda:self.solid_cut_action.setChecked(False))
        self.geometry_splitter.insertWidget(0,self.geometry_panel)
        self.geometry_lower_panel=W.QWidget();lower=W.QVBoxLayout(self.geometry_lower_panel)
        lower.setContentsMargins(0,0,0,0);lower.setSpacing(3)
        lower.addWidget(self.details_tabs,1)
        self.geometry_splitter.addWidget(self.geometry_lower_panel)
        self.geometry_panel.setMinimumHeight(180)
        self.geometry_lower_panel.setMinimumHeight(160)
        self.details_tabs.setMinimumHeight(110)
        self.section_canvas.setMinimumHeight(60);self.cell_info.setMinimumHeight(50)
        self.geometry_splitter.setChildrenCollapsible(False)
        self.geometry_splitter.setHandleWidth(max(5,self.geometry_splitter.style().pixelMetric(W.QStyle.PM_SplitterWidth)+2))
        handle=self.geometry_splitter.handle(1)
        line=W.QFrame(handle);line.setFrameShape(W.QFrame.HLine);line.setFrameShadow(W.QFrame.Sunken)
        line.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
        line_layout=W.QVBoxLayout(handle);line_layout.setContentsMargins(0,0,0,0);line_layout.setSpacing(0);line_layout.addWidget(line)
        handle.setCursor(QtCore.Qt.SplitVCursor)
        handle.setToolTip('上下拖动，调整主视图与信息区域的高度')
        self.geometry_splitter.setSizes(sizes)
        self.input_toggle_button=W.QToolButton();self.input_toggle_button.setDefaultAction(self.input_action)
        self.input_toggle_button.setToolButtonStyle(QtCore.Qt.ToolButtonTextOnly)
        self.geometry_tools_row=W.QWidget();tools_layout=W.QHBoxLayout(self.geometry_tools_row)
        tools_layout.setContentsMargins(0,0,0,0);tools_layout.setSpacing(3)
        layout.removeWidget(self.geometry_toolbar);tools_layout.addWidget(self.geometry_toolbar,1)
        tools_layout.addWidget(self.input_toggle_button,0,QtCore.Qt.AlignRight)
        layout.addWidget(self.geometry_tools_row)
        # Keep the CAD pages on one child HWND. When the fullscreen top-level
        # switches between a raster page and Qt's OpenGL composition, Windows
        # can keep presenting the previous raster frame after the page switch.
        if W.QApplication.platformName() == 'windows':
            self.cad_stack.setAttribute(QtCore.Qt.WA_DontCreateNativeAncestors)
            self.cad_stack.setAttribute(QtCore.Qt.WA_NativeWindow)
        from viewport_fullscreen import install_geometry_fullscreen
        install_geometry_fullscreen(self)

    def set_solid_cut_mode(self,active):
        if self.is_section_view() and not self.busy() and self.meshes:
            self.show_3d_view()
            if not active:
                # An existing cut was still in effect while the section was displayed.
                with QtCore.QSignalBlocker(self.solid_cut_action):self.solid_cut_action.setChecked(True)
                self.clip_editor.show()
                return
        if active:
            if self.busy() or not self.meshes:
                with QtCore.QSignalBlocker(self.solid_cut_action):self.solid_cut_action.setChecked(False)
                self.statusBar().showMessage('请先加载要剖切的栅元。')
                return
            # The sidebar and the main view operate the same widgets and clip state.
            self.geometry_panel.layout().addWidget(self.clip_editor)
            self.clip_editor.show()
            self.clip_return_button.show()
            bounds=self.geometry_bounds()
            cutting=any(enabled for enabled,_,_ in self.clip_state()) or self.clip.isChecked()
            if not cutting and bounds is not None:
                self.update_clip_ranges(bounds)
                for i,(_,spin,_,_) in enumerate(self._clip_controls):
                    low,high=bounds[2*i:2*i+2]
                    if not low<spin.value()<high:spin.setValue((low+high)/2)
                self._clip_controls[1][0].setChecked(True)
            elif not cutting:
                self.statusBar().showMessage('请先显示要剖切的栅元，再启用所需方向。')
        else:
            self.clip_home_layout.insertWidget(0,self.clip_editor)
            self.clip_editor.show()
            self.clip_return_button.hide()
            self.clear_clips()
