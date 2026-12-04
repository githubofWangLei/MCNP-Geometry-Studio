"""Developer smoke checks that use only the public example or generated inputs."""
import json
from pathlib import Path
import sys
import traceback

from PySide6 import QtCore


def schedule_demo(window, app, folder):
    from fullscreen_display_acceptance import _pump_until

    output = Path(folder)
    output.mkdir(parents=True, exist_ok=True)
    app.setQuitOnLastWindowClosed(False)

    def verify():
        report = {'passed': False, 'frozen': bool(getattr(sys, 'frozen', False))}
        try:
            assert window.model is None and not window.meshes
            assert not window.image_export_action.icon().isNull()
            assert not window.geometry_fullscreen_action.icon().isNull()
            window.example()
            _pump_until(lambda: not window.busy(), 'reconstructing the public demo')
            assert window.model is not None and window.meshes
            assert not window.model.diagnostics, window.model.diagnostics
            assert {1, 3, 4} <= window.meshes.keys(), window.meshes.keys()
            assert len(window.model.cells) == 5 and len(window.model.surfaces) == 4
            window.iso()
            window.fit()
            window.view.screenshot(str(output / 'demo.png'))
            report.update(passed=True, cells=len(window.model.cells),
                          surfaces=len(window.model.surfaces), mesh_ids=sorted(window.meshes))
        except Exception:
            report['error'] = traceback.format_exc()
        (output / 'verification.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
        window.dirty = False
        window.close()
        app.exit(0 if report['passed'] else 1)

    QtCore.QTimer.singleShot(250, verify)


def schedule(window, app):
    if '--verify-demo' in sys.argv:
        schedule_demo(window, app, sys.argv[sys.argv.index('--verify-demo') + 1])
    if '--verify-english' in sys.argv:
        from english_acceptance import schedule as verify_english
        verify_english(window, sys.argv[sys.argv.index('--verify-english') + 1])
    if '--verify-cad-images' in sys.argv:
        from cad_image_acceptance import schedule as verify_images
        verify_images(window, *sys.argv[sys.argv.index('--verify-cad-images') + 1:])
    if '--verify-fullscreen-display' in sys.argv:
        from fullscreen_display_acceptance import schedule as verify_fullscreen
        verify_fullscreen(window, *sys.argv[sys.argv.index('--verify-fullscreen-display') + 1:])
    if '--verify-cut-motion' in sys.argv:
        from section_motion_acceptance import schedule as verify_motion
        verify_motion(window, *sys.argv[sys.argv.index('--verify-cut-motion') + 1:])
    if '--verify-viewport-section' in sys.argv:
        from viewport_section_acceptance import schedule as verify_viewport
        verify_viewport(window, sys.argv[sys.argv.index('--verify-viewport-section') + 1])
    if '--verify-task-control' in sys.argv:
        from task_controller_acceptance import schedule as verify_tasks
        verify_tasks(window, sys.argv[sys.argv.index('--verify-task-control') + 1])
    if '--verify-parallel-load' in sys.argv:
        from parallel_settings_acceptance import verify_file_load
        verify_file_load(window, *sys.argv[sys.argv.index('--verify-parallel-load') + 1:])
    if '--verify-ruler-range' in sys.argv:
        from ruler_range_acceptance import schedule as verify_ruler_range
        verify_ruler_range(window, *sys.argv[sys.argv.index('--verify-ruler-range') + 1:])
    if '--residency-smoke' in sys.argv:
        from residency_acceptance import schedule as verify_residency
        verify_residency(window, sys.argv[sys.argv.index('--residency-smoke') + 1])
