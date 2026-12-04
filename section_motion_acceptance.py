"""Measure GUI event delivery during an actual slider drag and check the resulting meshes."""
import hashlib
import json
from pathlib import Path
import sys
import time
import traceback
from unittest.mock import patch

import numpy as np
from PySide6 import QtCore, QtWidgets
from PySide6.QtTest import QTest

from viewport_section_acceptance import _mesh_hash, _pump_until


def schedule(window, output, state_path):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    app = QtWidgets.QApplication.instance()
    app.setQuitOnLastWindowClosed(False)

    def exercise(report):
        errors = []
        with patch.object(QtWidgets.QMessageBox, 'warning', side_effect=lambda _, title, text: errors.append([title, text])):
            window.load_state_path(state_path)
            _pump_until(lambda: not window.busy(), "loading performance fixture", timeout=240)
        if errors or not window.actors:
            raise AssertionError(errors or "no visible cells in performance fixture")
        report["visible_cells"] = len(window.actors)
        report["source_triangles"] = sum(window.meshes[cid].n_cells for cid in window.actors)
        with open(state_path, "rb") as f:
            report["state_sha256"] = hashlib.file_digest(f, "sha256").hexdigest()
        window.resize(1240, 760)
        window.ruler_action.setChecked(False)
        window.plane_preview.setChecked(False)
        window.fit()
        settled = getattr(window, "clip_is_settled", lambda: not window._clip_timer.isActive())
        _pump_until(settled, "initial scene")
        QTest.qWait(120)
        timer = QtCore.QTimer(window)
        timer.setTimerType(QtCore.Qt.PreciseTimer)
        timer.setInterval(16)
        ticks = []
        timer.timeout.connect(lambda: ticks.append(time.perf_counter()))

        def measure(label, operation):
            ticks.clear()
            ticks.append(time.perf_counter())
            timer.start()
            try:
                operation()
                deadline = time.monotonic() + 180
                while not settled():
                    app.processEvents()
                    if time.monotonic() > deadline:
                        raise TimeoutError("exact cut completion")
                    time.sleep(.004)
                app.processEvents()
            finally:
                timer.stop()
            ticks.append(time.perf_counter())
            gaps = np.diff(ticks) * 1000
            report[label] = dict(elapsed_ms=round((ticks[-1]-ticks[0])*1000, 1),
                                 longest_gui_gap_ms=round(float(gaps.max()),1),
                                 gui_p95_ms=round(float(np.percentile(gaps,95)),1),
                                 heartbeat_events=len(ticks)-2)

        measure("enable", window.solid_cut_action.trigger)
        enabled, coordinate, slider, _ = window._clip_controls[1]
        assert enabled.isChecked()
        steps = list(range(slider.value()-6, slider.value()+7))
        positions = []
        def rendered(*_):
            if slider.isSliderDown() and window.render_actors:
                planes = window.render_actors[0].GetMapper().GetClippingPlanes()
                if planes and planes.GetNumberOfItems():
                    positions.append(round(planes.GetItem(0).GetOrigin()[1], 6))
        observer = window.view.render_window.AddObserver("EndEvent",rendered)
        end_position = None
        def drag():
            nonlocal end_position
            slider.setSliderDown(True)
            for step in steps:
                slider.setSliderPosition(step)
                until = time.monotonic() + .024
                while time.monotonic() < until:
                    app.processEvents()
                    time.sleep(.002)
            end_position = coordinate.value()
            slider.setSliderDown(False)
        try:
            measure("drag_and_settle", drag)
        finally:
            window.view.render_window.RemoveObserver(observer)
        report["distinct_visible_preview_positions"] = len(set(positions))
        if hasattr(window, "clip_is_settled"):
            assert len(set(positions)) >= 2, "no visible moving clip preview"
        assert coordinate.value() == end_position
        report["final_y_cm"] = end_position
        report["meshes"] = {str(cid):dict(geometry=_mesh_hash(m), triangles=m.n_cells, material=window.model.scene[cid].material)
                            for cid, m in window._displayed_meshes.items()}
        assert report["meshes"]
        window.grab().save(str(output / "section-motion.png"))

    def run():
        report = dict(passed=False, frozen=bool(getattr(sys, "frozen", False)))
        try:
            exercise(report)
            report["passed"] = True
        except Exception:
            report["error"] = traceback.format_exc()
        finally:
            (output / "section_motion.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
            window.dirty = False
            window.close()
            app.exit(0 if report["passed"] else 1)
    QtCore.QTimer.singleShot(150, run)
