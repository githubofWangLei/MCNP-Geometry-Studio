import sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6 import QtWidgets as W
from app import Window,ROOT
from cancel_acceptance import validate_cancellation
app=W.QApplication([]);w=Window();w.show()
deadline=time.monotonic()+30
while w.busy():
    app.processEvents();time.sleep(.01)
    if time.monotonic()>deadline:raise TimeoutError('initial load')
app.processEvents()
result=validate_cancellation(w,ROOT)
assert result['passed']
w.dirty=False;w.close();print('PASS: cancel/retry/late-result race and GUI responsiveness')
