"""Cancellation shared by Qt workers and bounded background mesh processes."""
_event=None
def checkpoint():
    if _event is not None:
        if _event.is_set():raise InterruptedError('已取消几何重建')
    else:
        from PySide6.QtCore import QThread
        if QThread.currentThread().isInterruptionRequested():raise InterruptedError('已取消几何重建')
