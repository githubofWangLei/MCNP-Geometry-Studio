"""Build standalone Windows distributions from the bundled public example."""
import argparse
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
from tempfile import mkdtemp


ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--english', action='store_true', help='build the English edition')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--onedir', action='store_true', help='keep replaceable runtime libraries beside the executable')
    mode.add_argument('--onefile', action='store_true', help='bundle the runtime in one executable (default)')
    parser.add_argument('--name', help='name of the executable, without the .exe extension')
    parser.add_argument('--donation-assets', type=Path,
                        help='directory containing both optional donation QR images')
    parser.add_argument('--distpath', type=Path, default=ROOT / 'dist')
    parser.add_argument('--workpath', type=Path, default=ROOT / 'build')
    args = parser.parse_args()

    if os.name != 'nt':
        parser.error('The standalone build requires Windows.')
    name = args.name or ('MCNPGeometryStudio_EN' if args.english else 'MCNPGeometryStudio')
    if Path(name).name != name or Path(name).drive or name in {'.', '..'}:
        parser.error('--name must be a filename without a directory')
    donation_names = ('donation_alipay.jpg', 'donation_wechat.jpg')
    donation_dir = args.donation_assets.resolve() if args.donation_assets else None
    if donation_dir and not all((donation_dir / filename).is_file() for filename in donation_names):
        parser.error('--donation-assets must contain donation_alipay.jpg and donation_wechat.jpg')
    distpath = args.distpath.resolve()
    workpath = args.workpath.resolve()
    workpath.mkdir(parents=True, exist_ok=True)
    package_mode = '--onedir' if args.onedir else '--onefile'

    if args.english:
        from localize_english import stage

        source = Path(mkdtemp(prefix='english-', dir=workpath)) / 'source'
        stage(source)
        command = [sys.executable, '-X', 'utf8', str(source / 'build_exe.py'), package_mode,
                   '--name', name, '--distpath', str(distpath), '--workpath', str(workpath)]
        if donation_dir:
            command.extend(('--donation-assets', str(donation_dir)))
        subprocess.run(command, cwd=source, check=True)
        return

    from build_native import verify

    verify(ROOT)
    # Avoid resolving DLLs from unrelated applications on the host PATH.
    windows = Path(os.environ['SystemRoot'])
    os.environ['PATH'] = os.pathsep.join(
        [sys.exec_prefix, str(Path(sys.exec_prefix) / 'DLLs'), str(windows / 'System32'), str(windows)]
    )
    specs = workpath / 'specs'
    specs.mkdir(exist_ok=True)
    os.environ.setdefault('PYINSTALLER_CONFIG_DIR', str(workpath / 'pyinstaller-cache' / name))

    import PyInstaller.__main__

    cad_libs = Path(importlib.util.find_spec('OCP').origin).parent.parent / 'cadquery_ocp_novtk.libs'
    asset_files = ('builtin_materials.json', 'builtin_materials_sources.json', 'camera.png',
                   'csg_eval_build.json', 'csg_eval.dll', 'icons8-collapse-64.png',
                   'icons8-expand-64.png', 'studio.ico', 'studio.png', 'studio.svg')
    options = [
        str(ROOT / 'launcher.py'), '--name=' + name, package_mode, '--windowed',
        '--noconfirm', '--clean', '--noupx', '--icon=' + str(ROOT / 'assets' / 'studio.ico'),
        '--distpath=' + str(distpath), '--workpath=' + str(workpath), '--specpath=' + str(specs),
        '--add-data=' + str(ROOT / 'examples' / 'demo.i') + ';examples',
        '--add-data=' + str(ROOT / 'assets' / 'licenses') + ';assets/licenses',
        '--additional-hooks-dir=' + str(ROOT / 'packaging_hooks'),
        '--add-binary=' + str(cad_libs / '*.dll') + ';cadquery_ocp_novtk.libs',
    ]
    if args.onedir:
        options.append('--contents-directory=runtime')
    options.extend('--add-data=' + str(ROOT / 'assets' / filename) + ';assets' for filename in asset_files)
    if donation_dir:
        options.extend('--add-data=' + str(donation_dir / filename) + ';assets' for filename in donation_names)
    options.extend('--hidden-import=' + module for module in (
        'scipy.optimize', 'scipy.spatial', 'vtkmodules.vtkInteractionStyle',
        'vtkmodules.vtkRenderingOpenGL2', 'vtkmodules.vtkRenderingFreeType', 'vtkmodules.vtkIOXML',
    ))
    options.extend('--exclude-module=' + module for module in (
        'PyQt5', 'PyQt6', 'PySide2', 'IPython', 'jupyter', 'notebook',
        'sympy', 'mpmath', 'torch', 'tensorflow', 'pandas', 'matplotlib.tests', 'scipy.tests',
        'PySide6.QtWebEngineCore', 'PySide6.QtWebEngineWidgets', 'PySide6.QtWebEngineQuick',
        'PySide6.QtQml', 'PySide6.QtQuick', 'PySide6.QtPdf', 'PySide6.QtDataVisualization',
        'qtpy.tests', 'PIL.AvifImagePlugin', 'PIL._avif',
    ))
    PyInstaller.__main__.run(options)


if __name__ == '__main__':
    main()
