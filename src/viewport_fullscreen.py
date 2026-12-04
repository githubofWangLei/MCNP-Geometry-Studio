"""Expand the active CAD display in place, keeping its render context alive."""
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets


class ViewportActionButton(QtWidgets.QToolButton):
    margin = 7
    size_hint = 28
    gap = 3

    def __init__(self, window, action, name, *, left_aligned=False):
        super().__init__(window.view.interactor)
        self.setObjectName(name)
        self.left_aligned = left_aligned
        # QtInteractor uses a QOpenGLWidget. Keep the icon in its Qt
        # composition tree, including across fullscreen surface changes.
        self.setDefaultAction(action)
        self.setAccessibleName(action.text())
        self.setAutoRaise(True)
        self.setToolButtonStyle(QtCore.Qt.ToolButtonIconOnly)
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.setIconSize(QtCore.QSize(22, 22))
        self.setFixedSize(self.size_hint, self.size_hint)
        self.setStyleSheet("""
            QToolButton {
                background: transparent; border: 1px solid transparent;
            }
            QToolButton:focus { border: 1px dotted #52687a; }
        """)
        window.cad_stack.currentChanged.connect(lambda _: self.attach_to(
            window.section_canvas if window.is_section_view() else window.view.interactor))
        self.attach_to(window.view.interactor)

    def attach_to(self, surface):
        old_surface = self.parentWidget()
        old_surface.removeEventFilter(self)
        if old_surface is not surface:
            self.setParent(surface)
        surface.installEventFilter(self)
        self.position_in_corner()
        self.show()
        self.raise_()

    def position_in_corner(self):
        x = self.margin if self.left_aligned else self.parentWidget().width() - self.width() - self.margin
        self.move(max(0, x), self.margin)

    def eventFilter(self, obj, event):
        if event.type() in (QtCore.QEvent.Resize, QtCore.QEvent.Show):
            self.position_in_corner()
        return False


def install_geometry_fullscreen(window):
    action = QtGui.QAction('几何全屏', window)
    action.setCheckable(True)
    action.setShortcut(QtGui.QKeySequence('F11'))
    assets = Path(__file__).resolve().parent / 'assets'
    expand_icon = QtGui.QIcon(str(assets / 'icons8-expand-64.png'))
    collapse_icon = QtGui.QIcon(str(assets / 'icons8-collapse-64.png'))
    action.setIcon(expand_icon)
    action.setToolTip('全屏显示当前视图（F11）')
    window.geometry_fullscreen_action = action
    window.addAction(action)
    window.menus['视图'].addAction(action)
    button = ViewportActionButton(window, action, 'cadFullscreenButton')
    window.geometry_fullscreen_button = button
    camera = ViewportActionButton(window, window.image_export_action, 'cadImageExportButton', left_aligned=True)
    window.image_export_button = camera
    window.view_cube.right_inset = button.margin + button.width() + button.gap
    window.view_cube.below_controls = button.margin + button.height() + button.gap
    window.view_cube.reposition()

    escape = QtGui.QShortcut(QtGui.QKeySequence('Escape'), window)
    escape.setEnabled(False)
    escape.activated.connect(lambda: action.setChecked(False))
    saved = None
    repaint = QtCore.QTimer(window.view.interactor)
    repaint.setSingleShot(True)
    def repaint_visible_view():
        view = window.view.interactor
        if not window.is_section_view() and view.isVisible():
            view.update()
    repaint.timeout.connect(repaint_visible_view)
    window.cad_stack.currentChanged.connect(lambda _: repaint.start(0))

    def toggle(fullscreen):
        nonlocal saved
        if fullscreen:
            if window.busy():
                action.setChecked(False)
                return
            outer = window.centralWidget()
            panels = [outer.widget(0), window.geometry_lower_panel, window.selection_bar,
                      window.input_dock, window.input_toggle_button,
                      window.menuBar(), window.statusBar()]
            splitters = [outer, window.geometry_splitter, window.left_splitter]
            saved = dict(panels={widget: not widget.isHidden() for widget in panels},
                         splitters=[(widget, widget.sizes()) for widget in splitters],
                         window_state=window.windowState(), geometry=window.geometry(),
                         dock_width=window.input_dock.width())
            window._fullscreen_input_visible = saved['panels'][window.input_dock]
            for widget in panels:
                widget.hide()
            action.setText('退出全屏')
            action.setIcon(collapse_icon)
            action.setToolTip('退出全屏（Esc 或 F11）')
            button.setAccessibleName(action.text())
            escape.setEnabled(True)
            window.showFullScreen()
            button.parentWidget().setFocus()
        elif saved is not None:
            previous, saved = saved, None
            del window._fullscreen_input_visible
            escape.setEnabled(False)
            action.setText('几何全屏')
            action.setIcon(expand_icon)
            action.setToolTip('全屏显示当前视图（F11）')
            button.setAccessibleName(action.text())
            window.setWindowState(previous['window_state'])
            if not previous['window_state'] & (QtCore.Qt.WindowMaximized | QtCore.Qt.WindowFullScreen):
                window.setGeometry(previous['geometry'])
            for widget, visible in previous['panels'].items():
                widget.setVisible(visible)
            window.layout().activate()
            if previous['panels'][window.input_dock]:
                window.resizeDocks([window.input_dock], [previous['dock_width']], QtCore.Qt.Horizontal)
                window.layout().activate()
            for splitter, sizes in previous['splitters']:
                splitter.setSizes(sizes)
        # Paint into the resized Qt framebuffer on the next event-loop turn.
        repaint.start(0)

    action.toggled.connect(toggle)

    # Locating a cell's source explicitly requests the input editor, including
    # when the user's original window layout had that dock closed.
    def editor_shown(visible):
        if visible and saved is not None:
            saved['panels'][window.input_dock] = True
            action.setChecked(False)

    window.input_dock.visibilityChanged.connect(editor_shown)
