"""Build-time edition settings."""
from pathlib import Path
import os


ENGLISH = False


def configure_data_directory():
    if ENGLISH:
        local = Path(os.environ.get('LOCALAPPDATA', str(Path.home())))
        os.environ.setdefault('MCNP_STUDIO_DATA_DIR', str(local/'MCNPGeometryStudioEN'))


def configure_qt():
    if ENGLISH:
        from PySide6 import QtCore
        QtCore.QLocale.setDefault(QtCore.QLocale('en_US'))
        # Native Windows dialogs otherwise follow the OS display language.
        QtCore.QCoreApplication.setAttribute(QtCore.Qt.AA_DontUseNativeDialogs)
