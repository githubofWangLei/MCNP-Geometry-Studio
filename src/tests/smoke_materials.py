"""Exercise grouping, real actor colors, user color dialog, visibility and project reload."""
import sys,json
import time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6 import QtCore,QtGui,QtWidgets as W
from unittest.mock import patch
from app import Window,ROOT
app=W.QApplication([]);w=Window();w.show()
project=ROOT/'tests/materials_roundtrip.mgview'

def start():
    w.editor.setPlainText(w.editor.toPlainText().replace('4 3 -2.7','4 1 -2.7'));w.rebuild()
    

def verify():
    try:
        assert set(w.material_items)=={0,1,2}
        assert w.material_items[1].childCount()==2
        assert w.cell_items[1].parent()==w.material_items[1]
        assert w.cell_items[4].parent()==w.material_items[1]
        assert w.actors[1].prop.color.hex_rgb==w.actors[4].prop.color.hex_rgb
        w.table.setCurrentItem(w.material_items[1])
        with patch.object(W.QColorDialog,'getColor',return_value=QtGui.QColor('#123abc')):w.change_color()
        assert w.cell_color(1)==w.cell_color(4)=='#123abc'
        assert w.actors[1].prop.color.hex_rgb==w.actors[4].prop.color.hex_rgb=='#123abc'
        assert w.cell_color(3)!='#123abc'
        w.material_items[1].setCheckState(0,QtCore.Qt.Unchecked)
        assert 1 not in w.actors and 4 not in w.actors and 3 in w.actors
        w.material_items[1].setCheckState(0,QtCore.Qt.Checked)
        assert 1 in w.actors and 4 in w.actors
        w.cell_items[1].setCheckState(0,QtCore.Qt.Unchecked)
        assert w.material_items[1].checkState(0)==QtCore.Qt.PartiallyChecked
        w.set_material_color(1,'#123abc')
        assert w.cell_items[1].checkState(0)==QtCore.Qt.Unchecked # color edits must not alter visibility
        w.cell_items[1].setCheckState(0,QtCore.Qt.Checked)
        w.search.setText('M1');assert not w.material_items[1].isHidden() and w.material_items[2].isHidden()
        w.search.clear();w.dirty=False
        with patch.object(W.QFileDialog,'getSaveFileName',return_value=(str(project),'')):w.save_project()
        state=json.loads(project.read_text(encoding='utf-8'));assert state['material_colors']['1']=='#123abc'
        w.set_material_color(1,'#ff0000')
        with patch.object(W.QFileDialog,'getOpenFileName',return_value=(str(project),'')):w.load_project()
        
    except Exception:fail()

def finish():
    try:
        assert w.cell_color(1)==w.cell_color(4)=='#123abc'
        assert w.actors[1].prop.color.hex_rgb==w.actors[4].prop.color.hex_rgb=='#123abc'
        project.unlink();(ROOT/'material_verification.txt').write_text('PASS: material grouping, same-material actor colors, color dialog propagation, group visibility, partial check state, search, material colors save/reload.',encoding='utf-8')
        w.dirty=False;w.close();app.quit()
    except Exception:fail()

def fail():
    import traceback
    traceback.print_exc();raise RuntimeError('material verification failed')

def wait_worker():
    deadline=time.monotonic()+20
    while w.busy():
        app.processEvents();time.sleep(.02)
        if time.monotonic()>deadline:raise TimeoutError('GUI worker timeout')
    app.processEvents()
wait_worker();start();wait_worker();verify();wait_worker();finish()

