# MCNP Geometry Studio

**English** · [简体中文](README.zh-CN.md)

Open an MCNP input deck, explore its cells and materials in 3D, and export geometry to CAD. Everything runs locally on Windows.

## [⬇ Download v1.0 for Windows x64 · 下载双语版 EXE](https://github.com/githubofWangLei/MCNP-Geometry-Studio/releases/download/v1.0/MCNPGeometryStudio_v1.0.exe)

**One file · 193.9 MiB · 简体中文 / English** &nbsp; [Release notes](https://github.com/githubofWangLei/MCNP-Geometry-Studio/releases/tag/v1.0) · [SHA-256](https://github.com/githubofWangLei/MCNP-Geometry-Studio/releases/download/v1.0/SHA256SUMS.txt)

Double-click [`MCNPGeometryStudio_v1.0.exe`](https://github.com/githubofWangLei/MCNP-Geometry-Studio/releases/download/v1.0/MCNPGeometryStudio_v1.0.exe) to start. No setup, Python or MCNP installation is required. The app starts in Chinese. Choose **语言 → English** between Geometry and Help. It remembers your choice.

> **Looking for the source?** The [public source](src/) and illustrated manuals ([English](manuals/Manual_en-US.md) · [中文](manuals/Manual_zh-CN.md)) cover v0.56. GitHub’s automatic source archives contain that code. Use the EXE above for v1.0.

![A sample model in the 3D viewport alongside the material tree and cell details, from the v0.56 manual](manuals/images/en-US/workspace.png)

## Try it in a minute

1. **Open a model.** Choose **File → Load Example** or drop an MCNP input file onto the main window. You can also [inspect the example deck](src/examples/demo.i).
2. **Find a cell.** Expand a material in the tree and double-click a cell to zoom in. Select **Box Select** and drag left to right to enclose whole cells, or right to left to include cells touched by the box.
3. **Look inside.** Move a **3D Clip** plane through the model or choose **2D Section** for a slice at a specific coordinate.
4. **Keep your work.** Save a `.mgstate` snapshot to reopen the scene, or choose **File → Export** for CAD and mesh formats.

## What you can do

| Task | Tools |
| --- | --- |
| Reconstruct geometry | Load an assembly or selected cells. Check cell IDs, universe paths, bounds, rebuild time and estimated volume. |
| Inspect the model | Hide or isolate cells, measure against the grid, switch to full screen and save viewport images. |
| Edit materials | Drop material cards onto the material library. Assign densities and materials in batches, keep local recipes and locate source cards. |
| Check geometry | Query the original CSG at a point or along a ray. Sample for gaps and overlaps, then preview generated void cells. |
| Export | Write STL, VTK, VTP, PLY, MCSP previews, faceted STEP or analytic STEP solids for supported geometry. |

The 3D view uses a mesh preview. For thin walls or missing features, check the rebuild report and query the original CSG. Review the STEP validation report before using exported solids.

## Building the public v0.56 source

<details>
<summary>Windows · Python 3.11 x64 · PowerShell</summary>

Run these commands from the repository root to start the v0.56 Chinese edition.

```powershell
cd src
py -3.11 -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -c constraints-windows-v0.56.txt -r requirements.txt
& $py -X utf8 launcher.py
```

To run the English edition from source, stage the English UI in a fresh directory.

```powershell
& $py -X utf8 localize_english.py --stage build/english-source
& $py -X utf8 build/english-source/launcher.py
```

To run tests and build both portable Windows distributions.

```powershell
& $py -m unittest discover -s tests -v
& $py -m pip install -c constraints-windows-v0.56.txt -r requirements-build.txt
& $py -X utf8 build_exe.py --onedir --name MCNPGeometryStudio_v56
& $py -X utf8 build_exe.py --english --onedir --name MCNPGeometryStudio_v56_EN
```

The builds appear in `src/dist/MCNPGeometryStudio_v56/` and `src/dist/MCNPGeometryStudio_v56_EN/`. To redistribute a build, keep the complete output directory and include the project license and third-party notices.

</details>

## Support and licensing

[Report an issue](https://github.com/githubofWangLei/MCNP-Geometry-Studio/issues) or choose **About → Contact the Author**. Include your app and Windows versions, steps to reproduce the issue and any affected cell IDs. Remove sensitive data from logs and example files before sharing.

[Public source license · Apache-2.0](LICENSE) · [Third-party notices for v0.56](src/THIRD_PARTY_NOTICES.md)
