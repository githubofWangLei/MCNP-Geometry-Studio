import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from PIL import Image
from PySide6 import QtCore, QtWidgets
from vtkmodules.vtkFiltersSources import vtkSphereSource
from vtkmodules.vtkRenderingCore import (
    vtkActor, vtkPolyDataMapper, vtkRenderer, vtkRenderWindow, vtkTextActor,
)
import vtkmodules.vtkRenderingOpenGL2

from cad_display import CAD_BACKGROUND
from cad_image_export import CadImageOptions, _output_size, choose_cad_image, save_cad_image
from section_view import SectionCanvas


class CadImageExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)

    def section(self):
        window = QtWidgets.QWidget()
        window.is_section_view = lambda: True
        canvas = SectionCanvas(window)
        window.section_canvas = canvas
        canvas.resize(352, 240)
        records = [dict(cid=1, material=1, loops=[
            (True, np.array([(-1.3, -1.1), (1.5, -.8), (.8, 1.4), (-1., 1.5)]))])]
        canvas.set_result(dict(axis=2, records=records), {1: CAD_BACKGROUND})
        canvas.manual = True
        canvas.center = np.array([.2, .25])
        canvas.scale = 41.
        return window

    def test_section_alpha_matches_background_material_and_vector_pan_zoom(self):
        window = self.section()
        canvas = window.section_canvas
        marker = QtWidgets.QLabel('toolbar', canvas)
        marker.setStyleSheet('background: #ff00ff')
        marker.setGeometry(5, 4, 45, 34)
        marker.show()
        color = tuple(bytes.fromhex(CAD_BACKGROUND[1:]))
        center = canvas.center.copy()
        native = (round(canvas.width() * canvas.devicePixelRatioF()),
                  round(canvas.height() * canvas.devicePixelRatioF()))
        solid = canvas.mapping().map(QtCore.QPointF(.15, .5))
        ratio = canvas.devicePixelRatioF()
        for scale in (1, 3):
            path = self.folder / f'材料-{scale}.png'
            save_cad_image(window, path, scale, True)
            with Image.open(path) as image:
                self.assertEqual(image.size, tuple(n * scale for n in native))
                self.assertEqual(image.getpixel((6 * scale, 6 * scale))[3], 0)
                self.assertEqual(image.getpixel((round(solid.x() * ratio * scale),
                                                 round(solid.y() * ratio * scale))), (*color, 255))
                self.assertGreater(np.unique(np.asarray(image)[:, :, 3]).size, 20)
                if scale == 1:
                    coarse = image.copy()
                else:
                    enlarged = coarse.resize(image.size, Image.Resampling.NEAREST)
                    self.assertGreater(np.count_nonzero(np.asarray(enlarged) != np.asarray(image)), 800)
        self.assertEqual(canvas.scale, 41.)
        self.assertTrue(canvas.manual)
        np.testing.assert_array_equal(canvas.center, center)

    def test_formats_validation_and_failed_atomic_replacement(self):
        window = self.section()
        for suffix, name, scale, mode in [('JPEG', 'JPEG', 1, 'RGB'), ('tiff', 'TIFF', 4, 'RGBA'),
                                          ('tif', 'TIFF', 2, 'RGB')]:
            path = self.folder / ('带空格 的图.' + suffix)
            self.assertEqual(save_cad_image(window, path, scale, mode == 'RGBA'), path)
            with Image.open(path) as image:
                self.assertEqual((image.format, image.mode), (name, mode))
                image.load()
        for suffix, scale, alpha in [('jpg', 1, True), ('bmp', 2, False), ('png', 5, False)]:
            path = self.folder / ('error.' + suffix)
            with self.assertRaises(ValueError):
                save_cad_image(window, path, scale, alpha)
            self.assertFalse(path.exists())
        with self.assertRaises(ValueError):
            _output_size((4096, 2160), 4)
        with self.assertRaises(ValueError):
            _output_size((4500, 2500), 2)
        existing = self.folder / 'previous.png'
        existing.write_bytes(b'previous file')
        with patch.object(Image.Image, 'save', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                save_cad_image(window, existing)
        self.assertEqual(existing.read_bytes(), b'previous file')
        self.assertEqual(list(self.folder.glob('.cad-image-*')), [])

    def test_options_follow_format_and_cancel(self):
        window = self.section()
        dialog = CadImageOptions(window)
        dialog.transparent.setChecked(True)
        dialog.formats.setCurrentText('JPEG')
        self.assertFalse(dialog.transparent.isEnabled())
        self.assertFalse(dialog.transparent.isChecked())
        dialog.formats.setCurrentText('TIFF')
        self.assertTrue(dialog.transparent.isEnabled())
        dialog.base = (6000, 4000)
        dialog.scales.setCurrentIndex(3)
        self.assertFalse(dialog.buttons.button(QtWidgets.QDialogButtonBox.Save).isEnabled())
        dialog.scales.setCurrentIndex(0)
        self.assertTrue(dialog.buttons.button(QtWidgets.QDialogButtonBox.Save).isEnabled())
        with patch.object(CadImageOptions, 'exec', return_value=0), patch('cad_image_export.save_cad_image') as save:
            self.assertIsNone(choose_cad_image(window))
            save.assert_not_called()

    def test_offscreen_layers_translucent_material_and_camera(self):
        original = vtkRenderWindow()
        original.SetOffScreenRendering(True)
        original.SetSize(320, 200)
        original.SetNumberOfLayers(2)
        self.addCleanup(original.Finalize)
        renderer = vtkRenderer()
        original.AddRenderer(renderer)
        renderer.SetBackground(237 / 255, 241 / 255, 245 / 255)
        sphere = vtkSphereSource()
        sphere.SetThetaResolution(64)
        sphere.SetPhiResolution(32)
        mapper = vtkPolyDataMapper()
        mapper.SetInputConnection(sphere.GetOutputPort())
        actor = vtkActor()
        actor.SetMapper(mapper)
        actor.GetProperty().LightingOff()
        actor.GetProperty().SetColor(.22, .55, .78)
        actor.GetProperty().SetOpacity(.50)
        renderer.AddActor(actor)
        renderer.ResetCamera()
        overlay = vtkRenderer()
        overlay.SetLayer(1)
        original.AddRenderer(overlay)
        label = vtkTextActor()
        label.SetInput('X (cm)')
        label.SetDisplayPosition(20, 8)
        label.GetTextProperty().SetFontSize(15)
        label.GetTextProperty().SetColor(.8, .1, .2)
        overlay.AddViewProp(label)
        original.Render()
        window = SimpleNamespace(is_section_view=lambda: False,
                                 view=SimpleNamespace(render_window=original))
        camera = renderer.GetActiveCamera()
        before = (camera.GetPosition(), camera.GetFocalPoint(), camera.GetClippingRange(),
                  original.GetSize(), label.GetPosition(), actor.GetProperty().GetOpacity())
        masks = []
        for scale in (1, 2):
            path = self.folder / f'viewport-{scale}.png'
            save_cad_image(window, path, scale, True)
            with Image.open(path) as image:
                self.assertEqual(image.size, (320 * scale, 200 * scale))
                self.assertEqual(image.getpixel((0, 0)), (0, 0, 0, 0))
                pixel = image.getpixel((160 * scale, 100 * scale))
                self.assertTrue(0 < pixel[3] < 255)
                np.testing.assert_allclose(pixel[:3], (56, 140, 199), atol=2)
                roi = np.asarray(image)[150 * scale:, :90 * scale, 3]
                yy, xx = np.where(roi > 100)
                masks.append((np.ptp(xx) + 1, np.ptp(yy) + 1))
        np.testing.assert_allclose(masks[1], np.array(masks[0]) * 2, atol=3)
        self.assertEqual(before, (camera.GetPosition(), camera.GetFocalPoint(), camera.GetClippingRange(),
                                  original.GetSize(), label.GetPosition(), actor.GetProperty().GetOpacity()))
        with patch('cad_image_export._export_renderer', side_effect=RuntimeError('render error')):
            with self.assertRaises(RuntimeError):
                save_cad_image(window, self.folder / 'failure.png')
        self.assertFalse((self.folder / 'failure.png').exists())
        self.assertEqual(camera.GetPosition(), before[0])
        self.assertEqual(original.GetSize(), before[3])


if __name__ == '__main__':
    unittest.main()
