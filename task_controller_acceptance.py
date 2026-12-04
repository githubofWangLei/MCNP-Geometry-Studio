"""Actual Qt cancel/reopen and close-during-export acceptance."""
import json
import sys
import threading
import time
from pathlib import Path
from unittest.mock import patch
from PySide6 import QtCore, QtWidgets as W


def schedule(window,output):
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    app=W.QApplication.instance()
    app.setQuitOnLastWindowClosed(False)
    releases=[]

    def pump(ready,limit=60):
        deadline=time.monotonic()+limit
        while not ready():
            app.processEvents();time.sleep(.005)
            if time.monotonic()>deadline:raise TimeoutError('task lifecycle acceptance')
        app.processEvents()

    def verify():
        try:
            from app import ASSETS
            from section_view import SectionWorker
            from export_controls import ExportWorker
            window.load_text(ASSETS/'examples/demo.i');pump(lambda:not window.busy())
            assert window.meshes and not window.worker.error
            original_section=SectionWorker.execute
            entered=threading.Event();released=threading.Event();releases.append(released)
            def delayed_section(job):
                entered.set()
                if not released.wait(20):raise TimeoutError('section gate')
                original_section(job)
            with patch.object(SectionWorker,'execute',delayed_section):
                window.show_section();pump(entered.is_set)
                retired=window.worker
                window._load_dialog.button.click()
                assert not window.busy() and retired in window._retired_workers
                window.load_text(ASSETS/'examples/demo.i')
                active=window.worker
                released.set();pump(lambda:not window.busy() and not window._retired_workers)
                assert window.worker is active and not active.error and window.meshes
                assert window._section_result is None and not window.tasks._bindings

            path=output/'preserved.stl';path.write_bytes(b'keep original destination')
            original_export=ExportWorker.execute
            entered=threading.Event();released=threading.Event();releases.append(released)
            def delayed_export(job):
                entered.set()
                if not released.wait(20):raise TimeoutError('export gate')
                original_export(job)
            with patch.object(ExportWorker,'execute',delayed_export):
                window.start_geometry_export(str(path),'stl',[next(iter(window.meshes))],False)
                pump(entered.is_set);job=window.worker;window.dirty=False
                window.close();app.processEvents()
                assert window.isVisible() and window.busy() and job.isInterruptionRequested()
                released.set();pump(lambda:not window.isVisible())
                assert job.cancelled and not window._retired_workers and not window.tasks._bindings
                assert path.read_bytes()==b'keep original destination'
            report=dict(passed=True,frozen=bool(getattr(sys,'frozen',False)),
                        cancelled_section_cannot_replace_reopened_model=True,
                        close_waited_for_export=True,destination_preserved=True,
                        retired_workers=0,registered_jobs=0)
            (output/'task_controller_verification.json').write_text(json.dumps(report,indent=2),encoding='utf8')
            app.quit()
        except Exception:
            import traceback
            (output/'error.txt').write_text(traceback.format_exc(),encoding='utf8')
            for release in releases:release.set()
            app.exit(1)
    QtCore.QTimer.singleShot(200,verify)
