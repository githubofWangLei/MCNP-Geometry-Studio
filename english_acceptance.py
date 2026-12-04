"""Windows smoke test for the separately packaged English edition."""
import hashlib
import json
from pathlib import Path
import re
import sys
import traceback
from unittest.mock import patch

from PIL import Image
from PySide6 import QtCore, QtWidgets as W
from PySide6.QtTest import QTest

from builtin_materials_ui import BuiltinMaterialsDialog
from cad_image_export import CadImageOptions, save_cad_image
from cell_scope import ScopeDialog
from fullscreen_display_acceptance import _pump_until
from software_credits import CreditsDialog, donation_available
from studio_edition import ENGLISH
from viewport_section_acceptance import DECK, _mesh_hash


HAN = re.compile(r'[\u3400-\u9fff]')


def strings(widget):
    for action in widget.findChildren(W.QMenu):
        yield action.title()
        for entry in action.actions():
            yield entry.text()
    for item in widget.findChildren(W.QWidget):
        if isinstance(item,W.QTabWidget):
            yield from (item.tabText(i) for i in range(item.count()))
        elif isinstance(item,W.QComboBox):
            yield from (item.itemText(i) for i in range(item.count()))
        elif isinstance(item,W.QGroupBox):
            yield item.title()
        elif isinstance(item,(W.QLabel,W.QAbstractButton)):
            yield item.text()


def english(widget):
    found = [s for s in strings(widget) if HAN.search(s)]
    assert not found, found[:12]


def verify(window, output, report):
    assert ENGLISH and QtCore.QLocale().name() == 'en_US'
    assert QtCore.QCoreApplication.testAttribute(QtCore.Qt.AA_DontUseNativeDialogs)
    menus = [action.text() for action in window.menuBar().actions()]
    assert menus == ['File','Edit','View','Geometry','Help','About'], menus
    assert window.ruler_action.text() == 'Grid Ruler'
    english(window)
    captions = [window.details_tabs.tabText(i) for i in range(window.details_tabs.count())]
    assert captions == ['Cell Information','Material Information','Parse and Rebuild Report'], captions
    expected_about = ['Software Information', 'Acknowledgments', 'Contact the Author']
    if donation_available():
        expected_about.append('Donate')
    assert [entry.text() for entry in window.menus['About'].actions()] == expected_about
    for cls in (ScopeDialog,BuiltinMaterialsDialog,CreditsDialog,CadImageOptions):
        dialog = cls(window)
        english(dialog)
        if cls is BuiltinMaterialsDialog:
            assert any(row['name'] == 'Water' for row in dialog.templates)
        if cls is CreditsDialog:
            assert [dialog.tabs.tabText(i) for i in range(dialog.tabs.count())] == expected_about
            if donation_available():
                assert len(dialog.donation_images) == 2
                assert all(not image.pixmap().isNull() for image in dialog.donation_images)
        dialog.deleteLater()

    source = output / 'geometry.i'
    authored = 'c 原始输入注释\n'
    source.write_text(DECK.replace('\n1 1','\n'+authored+'1 1',1),encoding='utf-8')
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    scope_result = []
    with patch.object(W.QFileDialog,'getOpenFileName',return_value=(str(source),'')):
        def accept_scope():
            scope = W.QApplication.activeModalWidget()
            try:
                assert isinstance(scope,ScopeDialog)
                english(scope)
                scope.validate()
            except Exception as error:
                scope_result.append(error)
                if scope is not None:
                    scope.reject()
        QtCore.QTimer.singleShot(0,accept_scope)
        window.open_file()
    assert not scope_result, scope_result
    _pump_until(lambda: not window.busy(),'loading fixture')
    assert set(window.meshes) == {1,2,3}
    assert authored in window.original_input.toPlainText()
    assert not HAN.search(window.log.toPlainText()),window.log.toPlainText()
    english(window)
    fingerprints = {cid:_mesh_hash(mesh) for cid,mesh in window.meshes.items()}
    window.table.setCurrentItem(window.cell_items[1])
    assert '48 cm³' in window.cell_info.toPlainText(), window.cell_info.toPlainText()
    assert not HAN.search(window.cell_info.toPlainText()), window.cell_info.toPlainText()
    window.clear_selection()
    window.iso()
    window.fit()
    window.input_dock.hide()
    QTest.qWait(150)
    window.grab().save(str(output/'English-workbench.png'))
    window.solid_cut_action.setChecked(True)
    window._clip_controls[1][1].setValue(0.)
    _pump_until(window.clip_is_settled,'3D clip')
    assert abs(abs(window._displayed_meshes[1].volume)-24.) < 1e-6
    window.geometry_fullscreen_button.click()
    assert window.isFullScreen()
    with patch('cad_image_export.choose_cad_image') as choose:
        QTest.mouseClick(window.image_export_button,QtCore.Qt.LeftButton)
        choose.assert_called_once_with(window)
    save_cad_image(window,output/'3D-clip.png',1,True)
    window.geometry_fullscreen_button.click()
    window.section_axis.setCurrentIndex(2)
    window.section_position.setValue(2.)
    window.show_section()
    _pump_until(lambda: not window.busy(),'2D section')
    assert window.is_section_view() and window._section_result['records']
    english(window.section_page)
    save_cad_image(window,output/'2D-section.png',1,False)
    for name in ('3D-clip.png','2D-section.png'):
        with Image.open(output/name) as image:
            assert min(image.size)>100
            assert image.getbbox()
            if name.startswith('3D'):
                assert image.getextrema()[3] == (0,255)
    window.show_3d_view()
    window.solid_cut_action.setChecked(False)
    _pump_until(window.clip_is_settled,'end clip')
    window.details_tabs.setCurrentWidget(window.material_info)
    portable = output/'english.mgstate'
    window.save_state_path(portable)
    _pump_until(lambda: not window.busy(),'save state')
    window.details_tabs.setCurrentWidget(window.cell_info_page)
    window.load_state_path(portable)
    _pump_until(lambda: not window.busy(),'restore state')
    assert window.details_tabs.currentWidget() is window.material_info
    assert {cid:_mesh_hash(mesh) for cid,mesh in window.meshes.items()} == fingerprints
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before
    report.update(menus=menus,tabs=captions,mesh_hashes=fingerprints,fixture_sha256=before,
                  reports_in_english=True,state_roundtrip=True,image_export=True,
                  donation_available=donation_available())


def schedule(window, folder):
    output = Path(folder)
    output.mkdir(exist_ok=True,parents=True)
    app = W.QApplication.instance()
    app.setQuitOnLastWindowClosed(False)
    def unexpected_warning(*args):
        raise AssertionError(args[1:])
    def run():
        report = dict(passed=False, frozen=bool(getattr(sys,'frozen',False)))
        try:
            with patch.object(W.QMessageBox,'warning',side_effect=unexpected_warning):
                verify(window,output,report)
            report['passed'] = True
        except Exception:
            report['error'] = traceback.format_exc()
        (output/'verification.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
        window.dirty = False
        window.close()
        app.exit(0 if report['passed'] else 1)
    QtCore.QTimer.singleShot(250,run)
