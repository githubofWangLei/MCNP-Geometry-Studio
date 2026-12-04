"""Keep Qt Core binaries while omitting translation catalogs the app never loads.

The application supplies its Chinese UI strings directly and does not install a
QTranslator. Qt catalogs are activated by QCoreApplication.installTranslator:
https://doc.qt.io/qt-6/qtranslator.html
This does not remove Unicode, fonts, input methods, or platform plugins.
"""
from PyInstaller.utils.hooks.qt import add_qt6_dependencies

hiddenimports, binaries, datas = add_qt6_dependencies(__file__)
datas = [(source, destination) for source, destination in datas
         if not source.lower().endswith('.qm')]
