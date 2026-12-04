"""Collect the Qt GUI runtime without unused PDF and virtual-keyboard plugins.

Filter plugin roots before binary dependency analysis. This lets PyInstaller
retain the transitive closure of the plugins that the application actually
ships, instead of deleting arbitrary Qt DLLs from a finished archive.
"""
from pathlib import Path
from PyInstaller.utils.hooks.qt import add_qt6_dependencies

hiddenimports, binaries, datas = add_qt6_dependencies(__file__)
binaries = [(source, dest) for source, dest in binaries
            if Path(source).name.lower() not in ('qpdf.dll', 'qtvirtualkeyboardplugin.dll')]
