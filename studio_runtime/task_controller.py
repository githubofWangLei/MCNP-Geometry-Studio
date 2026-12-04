"""Route task lifecycle directly, without traversing the window's mixin chain.

The window owns presentation and result installation. This controller owns signal
wiring, cancellation policy and retired workers. Computation remains in workers.
"""
from dataclasses import dataclass
from PySide6 import QtCore, QtWidgets as W


@dataclass
class TaskBinding:
    finish: object
    wait_on_cancel: bool = False
    cancel_message: str | None = None


class TaskController(QtCore.QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self._bindings = {}

    def start(self, job, text, finish, *, title=None, button_text=None,
              wait_on_cancel=False, cancel_message=None,
              progress_signal=None, progress_slot=None):
        window = self.window
        if window.busy():
            raise RuntimeError('上一项任务尚未结束')
        previous = window.worker
        if previous is not None and previous is not job:
            previous.deleteLater()
        window.worker = job
        self.adopt(job, text, finish, title=title, button_text=button_text,
                   wait_on_cancel=wait_on_cancel, cancel_message=cancel_message,
                   progress_signal=progress_signal, progress_slot=progress_slot)
        job.start()

    def adopt(self, job, text, finish, *, title=None, button_text=None,
              wait_on_cancel=False, cancel_message=None,
              progress_signal=None, progress_slot=None):
        """Also handles older supplement producers that already started a job."""
        if job in self._bindings:
            raise RuntimeError('任务已登记')
        window = self.window
        self._bindings[job] = TaskBinding(finish, wait_on_cancel, cancel_message)
        signal = job.stage if progress_signal is None else progress_signal
        signal.connect(window.load_progress if progress_slot is None else progress_slot)
        job.finished.connect(self._finished)
        window.begin_loading(text)
        if title is not None:
            window._load_dialog.setWindowTitle(title)
        if button_text is not None:
            window._load_dialog.button.setText(button_text)
        if job.isFinished():
            QtCore.QTimer.singleShot(0, lambda: self.complete(job))

    @QtCore.Slot()
    def _finished(self):
        self.complete(self.sender())

    def complete(self, job):
        binding = self._bindings.pop(job, None)
        if binding is None:
            return
        window = self.window
        if job is not window.worker:
            window._retired_workers.discard(job)
            job.result = None
            job.deleteLater()
            window.finish_pending_close()
            return
        try:
            binding.finish(job)
        except Exception as error:
            from diagnostics import failure
            failure('后台任务结果安装失败')
            window.end_loading()
            W.QMessageBox.warning(window, '任务结果处理失败', str(error)+'\n详细记录见“帮助 → 运行日志”。')
        finally:
            window.finish_pending_close()

    def cancel(self):
        window = self.window
        job = window.worker
        window._explicit_reload = False
        binding = self._bindings.get(job)
        if binding is not None and binding.wait_on_cancel:
            job.requestInterruption()
            if binding.cancel_message and window._load_dialog:
                window._load_dialog.setLabelText(binding.cancel_message)
                window._load_dialog.button.setEnabled(False)
            return
        window._pending_project = None
        window._focus_pending = None
        window._supp_scene = None
        if job is not None:
            job.requestInterruption()
            window.worker = None
            if job.isRunning():
                window._retired_workers.add(job)
            else:
                if binding is not None:
                    self.complete(job)
                else:
                    job.result = None
                    job.deleteLater()
        window.end_loading()
        window.statusBar().showMessage('已取消加载，保留原几何；编辑区修改尚未应用。')

    def defer_close(self, event):
        window = self.window
        if window.busy():
            window._closing_requested = True
            window.cancel_build()
        if window._retired_workers or window.busy():
            window._closing_requested = True
            window.statusBar().showMessage('正在结束已取消的后台任务…')
            event.ignore()
            return True
        window._closing_requested = False
        return False
