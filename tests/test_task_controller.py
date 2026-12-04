import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PySide6 import QtCore
from shiboken6 import isValid
from studio_runtime.tasks import BackgroundTask
from studio_runtime.task_controller import TaskController


class GateTask(BackgroundTask):
    def __init__(self, value):
        super().__init__()
        self.value=value
        self.release=threading.Event()
        self.entered=threading.Event()

    def execute(self):
        self.entered.set()
        if not self.release.wait(5):raise TimeoutError('test gate')
        self.checkpoint()
        self.result=self.value


class Host(QtCore.QObject):
    def __init__(self):
        super().__init__()
        self.worker=None;self._loading=False;self._retired_workers=set()
        self._closing_requested=False;self.closed=False;self.received=[]
        self.status=Mock();self.tasks=TaskController(self)

    def busy(self):return self._loading or (self.worker is not None and self.worker.isRunning())
    def begin_loading(self,text):
        self._loading=True
        self._load_dialog=SimpleNamespace(setWindowTitle=Mock(),setLabelText=Mock(),button=Mock())
    def end_loading(self):self._loading=False;self._load_dialog=None
    def load_progress(self,value,text):pass
    def statusBar(self):return self.status
    def finish(self,job):self.received.append(job.result);self.end_loading()
    def cancel_build(self):self.tasks.cancel()
    def finish_pending_close(self):
        if self._closing_requested and not self._retired_workers and not self.busy():self.closed=True


class ControllerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QtCore.QCoreApplication.instance() or QtCore.QCoreApplication([])
    def setUp(self):self.host=Host();self.jobs=[]
    def task(self,value):
        job=GateTask(value);self.jobs.append(job);return job
    def pump(self,ready):
        deadline=time.monotonic()+5
        while not ready():
            self.app.processEvents();time.sleep(.002)
            if time.monotonic()>deadline:self.fail('controller timeout')
        self.app.processEvents()
    def tearDown(self):
        for job in self.jobs:
            job.release.set()
            if isValid(job):job.requestInterruption();job.wait(6000)
        self.app.processEvents()

    def test_direct_completion_and_duplicate_delivery(self):
        job=self.task('mesh');self.host.tasks.start(job,'load',self.host.finish)
        job.release.set();self.pump(lambda:not self.host.busy())
        self.host.tasks.complete(job)
        self.assertEqual(self.host.received,['mesh'])
        self.assertFalse(self.host.tasks._bindings)

    def test_retired_result_cannot_replace_new_model(self):
        old=self.task('old');self.host.tasks.start(old,'load',self.host.finish)
        self.assertTrue(old.entered.wait(3));self.host.tasks.cancel()
        self.assertFalse(self.host.busy());self.assertIn(old,self.host._retired_workers)
        new=self.task('new');self.host.tasks.start(new,'load',self.host.finish)
        new.release.set();self.pump(lambda:not self.host.busy())
        old.release.set();self.pump(lambda:not self.host._retired_workers)
        self.assertEqual(self.host.received,['new'])
        self.assertIs(self.host.worker,new)

    def test_transaction_cancel_waits_and_keeps_controls_locked(self):
        job=self.task('export');self.host.tasks.start(job,'export',self.host.finish,wait_on_cancel=True,cancel_message='cancel')
        self.assertTrue(job.entered.wait(3));dialog=self.host._load_dialog
        self.host.tasks.cancel()
        self.assertTrue(self.host.busy());self.assertIs(self.host.worker,job)
        dialog.button.setEnabled.assert_called_once_with(False)
        job.release.set();self.pump(lambda:not self.host.busy())
        self.assertTrue(job.cancelled);self.assertEqual(self.host.received,[None])

    def test_close_waits_for_both_active_and_retired_workers(self):
        old=self.task('old');self.host.tasks.start(old,'load',self.host.finish)
        self.assertTrue(old.entered.wait(3));self.host.tasks.cancel()
        current=self.task('export');self.host.tasks.start(current,'export',self.host.finish,wait_on_cancel=True)
        self.assertTrue(current.entered.wait(3));event=Mock()
        self.assertTrue(self.host.tasks.defer_close(event));event.ignore.assert_called_once()
        current.release.set();self.pump(lambda:not self.host.busy())
        self.assertFalse(self.host.closed)
        old.release.set();self.pump(lambda:self.host.closed)

    def test_adopt_already_finished_supplement_once(self):
        job=self.task('supplement');job.release.set();job.start();self.assertTrue(job.wait(3000))
        self.host.worker=job;self.host.tasks.adopt(job,'supplement',self.host.finish)
        self.pump(lambda:bool(self.host.received))
        self.host.tasks.complete(job)
        self.assertEqual(self.host.received,['supplement'])

    def test_completed_cancel_before_queued_signal_discards_result(self):
        job=self.task('discard');self.host.tasks.start(job,'load',self.host.finish)
        job.release.set();self.assertTrue(job.wait(3000))
        self.host.tasks.cancel();self.app.processEvents()
        self.assertEqual(self.host.received,[])
        self.assertFalse(self.host.tasks._bindings)

    def test_committed_export_cancel_before_signal_keeps_success(self):
        job=self.task('committed')
        self.host.tasks.start(job,'export',self.host.finish,wait_on_cancel=True)
        job.release.set();self.assertTrue(job.wait(3000))
        self.host.tasks.cancel()
        self.assertTrue(self.host.busy())
        self.pump(lambda:not self.host.busy())
        self.assertEqual(self.host.received,['committed'])
        self.assertFalse(job.cancelled)

    def test_result_handler_failure_unlocks_and_records_error(self):
        job=self.task('result')
        with patch('diagnostics.failure') as failure,patch('studio_runtime.task_controller.W.QMessageBox.warning') as warning:
            self.host.tasks.start(job,'load',Mock(side_effect=ValueError('invalid result')))
            job.release.set();self.pump(lambda:not self.host.busy())
        failure.assert_called_once();warning.assert_called_once()
        self.assertFalse(self.host.tasks._bindings)


if __name__=='__main__':unittest.main()
