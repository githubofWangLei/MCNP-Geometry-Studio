"""Model-coordinate ruler ranges and their Qt editor."""
import math
from PySide6 import QtWidgets as W


LIMIT = 1e12


def read_range(guide):
    if not isinstance(guide, dict):
        raise ValueError('标尺设置无效')
    mode = guide.get('ruler_mode', 'auto')
    bounds = guide.get('ruler_bounds')
    if mode not in ('auto', 'manual'):
        raise ValueError('标尺范围模式无效')
    if bounds is not None:
        if not isinstance(bounds, (list, tuple)) or len(bounds) != 6:
            raise ValueError('请填写 X、Y、Z 的最小值和最大值')
        if any(type(v) not in (int, float) or not math.isfinite(v) or abs(v) > LIMIT for v in bounds):
            raise ValueError('标尺坐标必须是 ±10¹² cm 内的有限数值')
        if any(bounds[i] >= bounds[i + 1] for i in (0, 2, 4)):
            raise ValueError('每个方向的最大值必须大于最小值')
        bounds = tuple(float(v) for v in bounds)
    if mode == 'manual' and bounds is None:
        raise ValueError('手动标尺缺少范围')
    return mode, bounds


def labels_for(values):
    """Keep nearby world coordinates distinguishable even far from the origin."""
    tolerance=abs(float(values[-1])-float(values[0]))/max(1,len(values)-1)*.005
    for precision in range(4, 18):
        labels = [format(float(v), f'.{precision}g') for v in values]
        if len(set(labels)) == len(values) and all(abs(float(text)-value)<=tolerance for text,value in zip(labels,values)):
            return labels
    return labels


class RulerRangeDialog(W.QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.setWindowTitle('几何标尺范围')
        self.setMinimumWidth(500)
        layout = W.QVBoxLayout(self)
        self.automatic = W.QRadioButton('自动适应当前可见几何')
        self.manual = W.QRadioButton('手动指定范围（cm）')
        layout.addWidget(self.automatic)
        layout.addWidget(self.manual)
        self.fields = W.QWidget()
        grid = W.QGridLayout(self.fields)
        grid.setContentsMargins(0, 6, 0, 6)
        grid.addWidget(W.QLabel('方向'), 0, 0)
        grid.addWidget(W.QLabel('最小值'), 0, 1)
        grid.addWidget(W.QLabel('最大值'), 0, 2)
        bounds = window.ruler_manual_bounds or window.geometry_bounds() or (-100., 100.) * 3
        self.spins = []
        for axis, name in enumerate('XYZ'):
            grid.addWidget(W.QLabel(name), axis + 1, 0)
            for end in range(2):
                spin = W.QDoubleSpinBox()
                spin.setDecimals(8)
                spin.setRange(-LIMIT, LIMIT)
                spin.setSuffix(' cm')
                spin.setKeyboardTracking(False)
                spin.setValue(bounds[axis * 2 + end])
                grid.addWidget(spin, axis + 1, end + 1)
                self.spins.append(spin)
        layout.addWidget(self.fields)
        self.use_geometry = W.QPushButton('使用当前几何范围')
        self.use_geometry.setEnabled(window.geometry_bounds() is not None)
        self.use_geometry.clicked.connect(self.copy_geometry)
        layout.addWidget(self.use_geometry)
        note = W.QLabel('坐标使用模型的世界坐标。应用后会调整视野以显示完整标尺。')
        note.setWordWrap(True)
        layout.addWidget(note)
        self.error = W.QLabel()
        self.error.setStyleSheet('color: #b42318;')
        self.error.setWordWrap(True)
        layout.addWidget(self.error)
        self.buttons = W.QDialogButtonBox(W.QDialogButtonBox.Ok | W.QDialogButtonBox.Apply | W.QDialogButtonBox.Cancel)
        self.buttons.button(W.QDialogButtonBox.Ok).setText('确定')
        self.buttons.button(W.QDialogButtonBox.Apply).setText('应用')
        self.buttons.button(W.QDialogButtonBox.Cancel).setText('取消')
        self.buttons.accepted.connect(self.accept_range)
        self.buttons.rejected.connect(self.reject)
        self.buttons.button(W.QDialogButtonBox.Apply).clicked.connect(self.apply_range)
        layout.addWidget(self.buttons)
        self.manual.toggled.connect(self.fields.setEnabled)
        self.manual.setChecked(window.ruler_range_mode == 'manual')
        self.automatic.setChecked(window.ruler_range_mode == 'auto')
        self.fields.setEnabled(self.manual.isChecked())

    def copy_geometry(self):
        bounds = self.window.geometry_bounds()
        if bounds is None:
            return
        self.manual.setChecked(True)
        for spin, value in zip(self.spins, bounds):
            spin.setValue(value)
        self.error.clear()

    def apply_range(self):
        mode = 'manual' if self.manual.isChecked() else 'auto'
        bounds = self.window.ruler_manual_bounds
        if mode == 'manual':
            for spin in self.spins:
                spin.interpretText()
            bounds = tuple(spin.value() for spin in self.spins)
        try:
            self.window.set_ruler_range(mode, bounds, fit=True)
        except ValueError as error:
            self.error.setText(str(error))
            return False
        self.error.clear()
        return True

    def accept_range(self):
        if self.apply_range():
            self.accept()
