"""Export the active CAD display from its vector section or layered VTK scene."""
import os
import tempfile
from pathlib import Path

from PIL import Image
from PySide6 import QtCore, QtGui, QtWidgets
from vtkmodules.util.numpy_support import vtk_to_numpy
from vtkmodules.vtkCommonCore import vtkUnsignedCharArray
from vtkmodules.vtkRenderingCore import vtkCamera, vtkLight, vtkRenderer, vtkRenderWindow


FORMATS = {
    'PNG': ('.png',),
    'JPEG': ('.jpg', '.jpeg'),
    'TIFF': ('.tif', '.tiff'),
}
MAX_PIXELS = 32 * 1024 * 1024
MAX_SIDE = 8192


def _viewport_size(window):
    if window.is_section_view():
        widget = window.section_canvas
    else:
        size = window.view.render_window.GetSize()
        if min(size) > 0:
            return size
        widget = window.view.interactor
    ratio = widget.devicePixelRatioF()
    return round(widget.width() * ratio), round(widget.height() * ratio)


def _output_size(base, scale):
    if isinstance(scale, bool) or scale not in (1, 2, 3, 4):
        raise ValueError('请选择 1 至 4 倍的导出倍率。')
    width, height = (int(dimension * scale) for dimension in base)
    if min(width, height) < 1:
        raise ValueError('当前视口尚未就绪。')
    if max(width, height) > MAX_SIDE or width * height > MAX_PIXELS:
        raise ValueError('图像过大，请降低倍率。单边上限为 8192 像素，总像素上限为 3355 万。')
    return width, height


def _section_image(canvas, size, transparent):
    image = QtGui.QImage(*size, QtGui.QImage.Format_ARGB32_Premultiplied)
    if image.isNull():
        raise MemoryError('没有足够的内存绘制切面。')
    image.setDotsPerMeterX(round(canvas.logicalDpiX() / .0254))
    image.setDotsPerMeterY(round(canvas.logicalDpiY() / .0254))
    image.fill(QtCore.Qt.transparent)
    painter = QtGui.QPainter(image)
    center, scale = canvas.center, canvas.scale
    try:
        painter.setFont(canvas.font())
        painter.scale(size[0] / canvas.width(), size[1] / canvas.height())
        canvas.draw_section(painter, transparent)
    finally:
        painter.end()
        canvas.center, canvas.scale = center, scale
    rgba = image.convertToFormat(QtGui.QImage.Format_RGBA8888)
    result = Image.frombytes('RGBA', size, rgba.constBits())
    return result if transparent else result.convert('RGB')


def _export_prop(source, scale):
    # VTK ruler labels are positioned in display pixels after the interactive
    # camera projection. Preserve the chosen ticks and label collision layout.
    if source.IsA('vtkTextActor'):
        actor = source.NewInstance()
        actor.SetInput(source.GetInput())
        actor.GetTextProperty().ShallowCopy(source.GetTextProperty())
        actor.SetTextScaleMode(source.GetTextScaleMode())
        coordinate = source.GetPositionCoordinate()
        actor.GetPositionCoordinate().SetCoordinateSystem(coordinate.GetCoordinateSystem())
        factor = scale if coordinate.GetCoordinateSystemAsString() in ('Display', 'Viewport') else 1
        actor.SetPosition(*(v * factor for v in source.GetPosition()))
        return actor
    if source.IsA('vtkBillboardTextActor3D'):
        actor = source.NewInstance()
        actor.ShallowCopy(source)
        actor.SetInput(source.GetInput())
        actor.SetTextProperty(source.GetTextProperty())
        actor.SetDisplayOffset(*(round(v * scale) for v in source.GetDisplayOffset()))
        return actor
    if source.IsA('vtkActor') and source.GetMapper() is not None:
        actor = source.NewInstance()
        actor.ShallowCopy(source)
        # OpenGL vertex buffers belong to the rendering context. Reuse the
        # geometry inputs and make the export mapper own its GPU resources.
        mapper = source.GetMapper().NewInstance()
        mapper.ShallowCopy(source.GetMapper())
        mapper.SetInputConnection(source.GetMapper().GetInputConnection(0, 0))
        actor.SetMapper(mapper)
        prop = source.GetProperty().NewInstance()
        prop.DeepCopy(source.GetProperty())
        prop.SetLineWidth(prop.GetLineWidth() * scale)
        prop.SetPointSize(prop.GetPointSize() * scale)
        actor.SetProperty(prop)
        return actor
    # Composite CAD guides (world axes and vtkCubeAxesActor) manage their own
    # internal primitives; rendering the same prop preserves their full style.
    return source


def _export_renderer(source, scale, transparent):
    renderer = vtkRenderer()
    renderer.SetLayer(source.GetLayer())
    renderer.SetViewport(source.GetViewport())
    renderer.SetPreserveColorBuffer(source.GetPreserveColorBuffer())
    renderer.SetPreserveDepthBuffer(source.GetPreserveDepthBuffer())
    renderer.SetBackground((0., 0., 0.) if transparent else source.GetBackground())
    renderer.SetBackgroundAlpha(0. if transparent else 1.)
    renderer.SetAmbient(source.GetAmbient())
    renderer.SetTwoSidedLighting(source.GetTwoSidedLighting())
    renderer.SetLightFollowCamera(source.GetLightFollowCamera())
    renderer.SetUseDepthPeeling(source.GetUseDepthPeeling())
    renderer.SetMaximumNumberOfPeels(source.GetMaximumNumberOfPeels())
    renderer.SetOcclusionRatio(source.GetOcclusionRatio())
    camera = vtkCamera()
    camera.DeepCopy(source.GetActiveCamera())
    renderer.SetActiveCamera(camera)
    for light in source.GetLights():
        copied = vtkLight()
        copied.DeepCopy(light)
        renderer.AddLight(copied)
    for prop in source.GetViewProps():
        if prop.GetVisibility():
            renderer.AddViewProp(_export_prop(prop, scale))
    return renderer


def _scene_image(window, size, scale, transparent):
    source = window.view.render_window
    output = vtkRenderWindow()
    output.SetOffScreenRendering(True)
    output.SetSize(*size)
    output.SetDPI(round(source.GetDPI() * scale))
    output.SetAlphaBitPlanes(1)
    # Keep multi-sample edges in the alpha plane. At poster sizes the output
    # pixels already oversample the display and single sampling bounds VRAM.
    output.SetMultiSamples(4 if size[0] * size[1] <= 8 * 1024 * 1024 else 0)
    output.SetNumberOfLayers(source.GetNumberOfLayers())
    try:
        for renderer in source.GetRenderers():
            if renderer.GetDraw():
                output.AddRenderer(_export_renderer(renderer, scale, transparent))
        output.Render()
        pixels = vtkUnsignedCharArray()
        read = output.GetRGBACharPixelData if transparent else output.GetPixelData
        if not read(0, 0, size[0] - 1, size[1] - 1, 0, pixels, 0):
            raise RuntimeError('无法读取离屏渲染图像。')
        # OpenGL stores the bottom line first. RGBa is Pillow's associated
        # alpha format; converting it removes black fringes on light pages.
        mode = 'RGBa' if transparent else 'RGB'
        result = Image.frombytes(mode, size, vtk_to_numpy(pixels), 'raw', mode, 0, -1)
        return result.convert('RGBA') if transparent else result
    finally:
        output.Finalize()


def save_cad_image(window, path, scale=2, transparent=False):
    """Render and atomically save the current CAD view. Return its file path."""
    path = Path(path)
    format_name = next((name for name, suffixes in FORMATS.items()
                        if path.suffix.lower() in suffixes), None)
    if format_name is None:
        raise ValueError('请选择 PNG、JPEG 或 TIFF 文件扩展名。')
    if transparent and format_name == 'JPEG':
        raise ValueError('透明背景请选择 PNG 或 TIFF 格式。')
    size = _output_size(_viewport_size(window), scale)
    if window.is_section_view():
        image = _section_image(window.section_canvas, size, transparent)
    else:
        image = _scene_image(window, size, scale, transparent)
    options = {'quality': 95, 'subsampling': 0} if format_name == 'JPEG' else {}
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.cad-image-',
                                         suffix='.tmp', delete=False) as stream:
            temporary = Path(stream.name)
            image.save(stream, format=format_name, **options)
        os.replace(temporary, path)
    finally:
        image.close()
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return path


class CadImageOptions(QtWidgets.QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.setWindowTitle('导出 CAD 图像')
        self.base = _viewport_size(window)
        self.formats = QtWidgets.QComboBox()
        self.formats.addItems(FORMATS.keys())
        self.scales = QtWidgets.QComboBox()
        for scale in (1, 2, 3, 4):
            self.scales.addItem(f'{scale}×', scale)
        self.scales.setCurrentIndex(1)
        self.transparent = QtWidgets.QCheckBox('透明背景')
        self.dimensions = QtWidgets.QLabel()
        self.dimensions.setWordWrap(True)
        self.buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Save | QtWidgets.QDialogButtonBox.Cancel)
        self.buttons.button(QtWidgets.QDialogButtonBox.Save).setText('选择保存位置…')
        self.buttons.button(QtWidgets.QDialogButtonBox.Cancel).setText('取消')
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        form = QtWidgets.QFormLayout(self)
        form.addRow('图像格式', self.formats)
        form.addRow('分辨率倍率', self.scales)
        form.addRow('输出尺寸', self.dimensions)
        form.addRow(self.transparent)
        form.addRow(self.buttons)
        self.formats.currentIndexChanged.connect(self.update_options)
        self.scales.currentIndexChanged.connect(self.update_options)
        self.update_options()
        self.setMinimumWidth(300)

    def update_options(self):
        self.transparent.setEnabled(self.formats.currentText() != 'JPEG')
        if not self.transparent.isEnabled():
            self.transparent.setChecked(False)
        save = self.buttons.button(QtWidgets.QDialogButtonBox.Save)
        try:
            width, height = _output_size(self.base, self.scales.currentData())
            self.dimensions.setText(f'{width} × {height} 像素')
            save.setEnabled(True)
        except ValueError as error:
            self.dimensions.setText(str(error))
            save.setEnabled(False)


def choose_cad_image(window):
    """Choose export options and a destination, including overwrite confirmation."""
    dialog = CadImageOptions(window)
    try:
        if not dialog.exec():
            return
        name = dialog.formats.currentText()
        suffixes = FORMATS[name]
        scale = dialog.scales.currentData()
        transparent = dialog.transparent.isChecked()
    finally:
        dialog.deleteLater()
    source_path = getattr(window, 'path', None)
    base = Path(source_path).parent if source_path else Path.home() / 'Pictures'
    if not base.is_dir():
        base = Path.home()
    stem = 'section' if window.is_section_view() else 'preview'
    picker = QtWidgets.QFileDialog(window, '保存 CAD 图像', str(base),
                                   f'{name} ({" ".join("*" + suffix for suffix in suffixes)})')
    picker.setAcceptMode(QtWidgets.QFileDialog.AcceptSave)
    picker.setFileMode(QtWidgets.QFileDialog.AnyFile)
    picker.setDefaultSuffix(suffixes[0][1:])
    picker.selectFile(stem + suffixes[0])
    try:
        while picker.exec():
            path = Path(picker.selectedFiles()[0])
            if path.suffix.lower() in suffixes:
                break
            QtWidgets.QMessageBox.warning(window, '文件扩展名', '请选择以下扩展名：' + '、'.join(suffixes))
        else:
            return
    finally:
        picker.deleteLater()
    try:
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            save_cad_image(window, path, scale, transparent)
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
    except Exception as error:
        QtWidgets.QMessageBox.warning(window, '导出图像失败', str(error))
        return
    window.statusBar().showMessage(f'图像已保存至 {path}', 8000)
    return path
