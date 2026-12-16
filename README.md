<p align="center">
  <img src="src/assets/studio.svg" width="72" alt="MCNP Geometry Studio">
</p>

<h2 align="center">MCNP Geometry Studio</h2>

<p align="center">3D viewer and CAD exporter for MCNP models</p>

<p align="center">
  <strong><a href="https://github.com/githubofWangLei/MCNP-Geometry-Studio/releases/download/v1.0/MCNPGeometryStudio_v1.0.exe">↓ Download v1.0 EXE · 下载双语版</a></strong><br>
  Windows x64 · 193.9 MiB · English / 简体中文
</p>

<p align="center">
  <a href="README.zh-CN.md">简体中文</a> &nbsp;·&nbsp;
  <a href="manuals/Manual_en-US.md">Manual</a> &nbsp;·&nbsp;
  <a href="https://github.com/githubofWangLei/MCNP-Geometry-Studio/releases/tag/v1.0">Release</a> &nbsp;·&nbsp;
  <a href="https://github.com/githubofWangLei/MCNP-Geometry-Studio/releases/download/v1.0/SHA256SUMS.txt">SHA-256</a>
</p>

<p align="center">
  <img src="executables/images/workspace-en.png" width="760" alt="The v1.0 workspace with a color-coded 3D model, cell tree and material library">
</p>

### Quick start

1. **Launch.** Double-click the EXE. No separate Python or MCNP installation is required. Choose **语言 → English** on first launch. The app remembers your choice.
2. **Open a model.** Drag an input file into the window or choose **File → Load Example** to try the [sample deck](src/examples/demo.i).
3. **Select cells.** Double-click a cell in the tree to zoom in. With **Box Select**, drag right to enclose whole cells or left to include every cell the box touches.
4. **Look inside.** Move a **3D Clip** plane through the model or choose **2D Section** for a slice at a specific coordinate.
5. **Save your work.** Save a .mgstate snapshot to reopen the scene, or use **File → Export** to create CAD or mesh files.

### Features

| Task | What you can do |
| :--- | :--- |
| Geometry | Rebuild all or selected cells. View IDs, universe paths, bounds, timings and volume estimates. |
| Viewing | Hide or isolate cells, check dimensions on the grid, enter full screen and save images. |
| Materials | Drop material cards onto the library, edit densities in batches, save recipes and locate input cards. |
| Inspection | Query CSG at points or along rays, sample gaps and overlaps, and preview generated voids. |
| Export | Export STL, VTK, VTP, PLY, MCSP previews, faceted STEP or supported analytic STEP solids. |

The 3D view shows a mesh preview. For thin walls or missing features, check the rebuild report and query the original CSG. Review the validation report before using STEP solids.

### Source and manuals

The [public source](src/), GitHub source archives and illustrated manuals ([English](manuals/Manual_en-US.md) · [简体中文](manuals/Manual_zh-CN.md)) cover v0.56. For the bilingual Windows application, [download the v1.0 EXE](https://github.com/githubofWangLei/MCNP-Geometry-Studio/releases/download/v1.0/MCNPGeometryStudio_v1.0.exe).

<details>
<summary>Build v0.56 from source · Windows x64 · Python 3.11</summary>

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

Run the tests and build both portable Windows editions.

```powershell
& $py -m unittest discover -s tests -v
& $py -m pip install -c constraints-windows-v0.56.txt -r requirements-build.txt
& $py -X utf8 build_exe.py --onedir --name MCNPGeometryStudio_v56
& $py -X utf8 build_exe.py --english --onedir --name MCNPGeometryStudio_v56_EN
```

The builds appear in `src/dist/MCNPGeometryStudio_v56/` and `src/dist/MCNPGeometryStudio_v56_EN/`. To redistribute a build, keep the complete output directory and include the project license and third-party notices.

</details>

### Support and licensing

[Report an issue](https://github.com/githubofWangLei/MCNP-Geometry-Studio/issues) or choose **About → Contact the Author**. Include the app and Windows versions, steps to reproduce the issue and affected cell IDs. Remove sensitive information from logs and samples before sharing.

[Apache-2.0 license](LICENSE) · [Third-party notices for v0.56](src/THIRD_PARTY_NOTICES.md)
