"""Cancellation contract shared by Qt tasks and non-Qt exporters."""


class TaskCancelled(InterruptedError):
    """Cooperative cancellation; never reported as a computation failure."""
