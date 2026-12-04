import sys,time,threading
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from unittest.mock import patch
from PySide6 import QtCore,QtWidgets as W
import pyvista as pv
from app import Window
app=W.QApplication([]);w=Window();w.show()
def pump(predicate,seconds=15):
    deadline=time.monotonic()+seconds
    while not predicate():
        app.processEvents();time.sleep(.005)
        if time.monotonic()>deadline:raise TimeoutError('supplement test')
    app.processEvents()
pump(lambda:not w.busy())
with patch('app.build_mesh',side_effect=lambda *args:(pv.Cube(),False)):
    w.cell_items[99].setCheckState(0,QtCore.Qt.Checked);pump(lambda:not w.busy())
assert 99 in w.meshes
w.cell_items[99].setCheckState(0,QtCore.Qt.Unchecked);w.meshes.pop(99);w.empty_cells.discard(99)
started=threading.Event();release=threading.Event()
def delayed(*args):
    started.set();release.wait(8);return pv.Cube(),False
with patch('app.build_mesh',side_effect=delayed):
    w.cell_items[99].setCheckState(0,QtCore.Qt.Checked);pump(started.is_set)
    w._load_dialog.findChild(W.QPushButton).click()
    assert not w.busy() and w.centralWidget().isEnabled()
    release.set();pump(lambda:not w._retired_workers)
assert 99 not in w.meshes
w.dirty=False;w.close();print('PASS: instant supplement completion and supplement cancellation')
