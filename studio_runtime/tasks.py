"""One result/error/cancellation contract for background application tasks.

Subclasses implement execute(), set result only when ready, and retain their own
transaction boundaries. In particular there is no cancellation check after an
atomic output commit. Computational algorithms and process scheduling are not
part of this class.
"""
from PySide6 import QtCore
from .cancellation import TaskCancelled


class BackgroundTask(QtCore.QThread):
    stage = QtCore.Signal(int, str)
    error_message = '后台任务失败'
    cancel_exception = TaskCancelled

    def __init__(self):
        super().__init__()
        self.result = None
        self.error = None
        self.cancelled = False

    def checkpoint(self):
        if self.isInterruptionRequested():
            raise self.cancel_exception()

    def execute(self):
        raise NotImplementedError

    def on_cancel(self):
        pass

    def cleanup(self):
        pass

    def _cancel(self):
        self.cancelled = True
        self.result = None
        self.on_cancel()

    def run(self):
        try:
            self.checkpoint()
            self.execute()
        except InterruptedError:
            self._cancel()
        except Exception as error:
            if self.isInterruptionRequested():
                self._cancel()
            else:
                from diagnostics import failure
                failure(self.error_message)
                self.error = str(error)
                self.result = None
        finally:
            self.cleanup()
