"""Exercise cancellation via the real cancel button, including delayed/stale jobs."""
import time,threading,json
from PySide6 import QtCore,QtWidgets as W


def validate_cancellation(window,output):
    import viewer_interaction as vi
    app=W.QApplication.instance();model=window.model;meshes=window.meshes
    original=vi.Model;first_started=threading.Event();second_started=threading.Event()
    first_release=threading.Event();second_release=threading.Event();ticks=[]
    timer=QtCore.QTimer();timer.setInterval(20);timer.timeout.connect(lambda:ticks.append(time.monotonic()));timer.start()
    def pump_until(predicate,timeout=15):
        deadline=time.monotonic()+timeout
        while not predicate():
            app.processEvents();time.sleep(.005)
            if time.monotonic()>deadline:raise TimeoutError('Cancellation acceptance timeout')
        app.processEvents()
    def blocked(started,released):
        def parse(source):
            started.set()
            if not released.wait(10):raise TimeoutError('simulated native parse timeout')
            return original(source)
        return parse
    try:
        vi.Model=blocked(first_started,first_release);window.rebuild();first=window.worker
        pump_until(first_started.is_set)
        count=len(ticks);start=time.monotonic();window._load_dialog.findChild(W.QPushButton).click();latency=time.monotonic()-start
        assert not window.busy() and window.centralWidget().isEnabled() and window._load_dialog is None
        assert window.model is model and window.meshes is meshes and latency<1
        pump_until(lambda:len(ticks)>=count+3)
        vi.Model=blocked(second_started,second_release);window.rebuild();second=window.worker
        pump_until(second_started.is_set);first_release.set()
        pump_until(lambda:first not in window._retired_workers)
        assert window.worker is second and window.busy() and not window.centralWidget().isEnabled()
        assert window.model is model and window.meshes is meshes
        window._load_dialog.findChild(W.QPushButton).click();second_release.set();vi.Model=original
        pump_until(lambda:not window._retired_workers)
        assert not window.busy() and window.model is model and window.meshes is meshes
        result=dict(passed=True,cancel_return_seconds=latency,heartbeat_ticks=len(ticks),
                    checks=['cancel button unlocks UI immediately','previous geometry preserved','heartbeat continues during cancellation',
                            'restart before previous job finishes','late result cannot overwrite or unlock a newer job','repeated cancellation'])
        (output/'cancel_verification.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
        return result
    finally:
        timer.stop();vi.Model=original;first_release.set();second_release.set()

