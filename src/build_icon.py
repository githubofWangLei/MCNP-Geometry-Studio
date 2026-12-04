"""Render the vector identity into multi-resolution Windows icon assets."""
import io
from pathlib import Path
from PySide6 import QtCore,QtGui,QtWidgets
from PySide6.QtSvg import QSvgRenderer
from PIL import Image

app=QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
root=Path(__file__).resolve().parent/'assets';renderer=QSvgRenderer(str(root/'studio.svg'))
canvas=QtGui.QImage(512,512,QtGui.QImage.Format_ARGB32);canvas.fill(QtCore.Qt.transparent)
painter=QtGui.QPainter(canvas);renderer.render(painter);painter.end();canvas.save(str(root/'studio.png'))
Image.open(root/'studio.png').save(root/'studio.ico',sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])
