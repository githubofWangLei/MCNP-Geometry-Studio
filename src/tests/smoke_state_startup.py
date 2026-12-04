"""Open a portable state as the startup argument, without a default model load."""
import sys,json
from pathlib import Path
from unittest.mock import patch
from PySide6 import QtCore,QtWidgets as W
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
state=Path(sys.argv[1]).resolve()
sys.argv=['state-startup',str(state)]
from app import Window
from state_io import StateWorker
app=W.QApplication([]);app.setStyle('Fusion')
with patch('viewer_interaction.LoadWorker.__init__',side_effect=AssertionError('must skip the default model')), \
     patch('app.build_mesh',side_effect=AssertionError('must not rebuild geometry')), \
     patch('viewer_interaction.build_mesh',side_effect=AssertionError('must not rebuild geometry')):
    w=Window();w.show()
    assert isinstance(w.worker,StateWorker) and not w.worker.saving
    def verify():
        if w.busy():QtCore.QTimer.singleShot(100,verify);return
        try:
            assert w.model is not None and len(w.meshes)==2157
            assert not w.worker.error and w.centralWidget().isEnabled()
            result=dict(passed=True,mesh_count=len(w.meshes),default_model_skipped=True,reconstruction_forbidden=True)
            (state.parent/'state_startup_verification.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
            print('PASS: state startup directly restored 2157 meshes without default model or reconstruction',flush=True)
            w.dirty=False;w.close();app.quit()
        except Exception:
            import traceback
            traceback.print_exc();w.dirty=False;w.close();app.exit(1)
    QtCore.QTimer.singleShot(100,verify)
    QtCore.QTimer.singleShot(180000,lambda:app.exit(2))
    code=app.exec()
sys.exit(code)
