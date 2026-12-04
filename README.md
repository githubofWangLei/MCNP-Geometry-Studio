# MCNP Geometry Studio

English · [简体中文](README.zh-CN.md)

[Source code](src/) · [Manuals](manuals/) · [Windows downloads](executables/)

MCNP Geometry Studio is a Windows desktop workbench for opening MCNP input decks, inspecting constructive solid geometry (CSG) and materials, and exporting CAD solids and meshes. It runs locally and does not require MCNP to be installed.

![MCNP Geometry Studio v0.56 showing the sample model, cell tree, materials, and cell information](manuals/images/en-US/workspace.png)

## Download v0.56

| Windows x64 edition | Download | Launch after extraction |
| --- | --- | --- |
| English | [Windows ZIP](https://github.com/githubofWangLei/MCNP-Geometry-Studio/releases/download/v0.56/MCNPGeometryStudio_v56_EN_Windows_x64.zip) | `MCNPGeometryStudio_v56_EN.exe` |
| 简体中文 | [Windows ZIP](https://github.com/githubofWangLei/MCNP-Geometry-Studio/releases/download/v0.56/MCNPGeometryStudio_v56_Windows_x64.zip) | `MCNPGeometryStudio_v56.exe` |

Extract the entire ZIP to a local directory, keep the executable with its `runtime` directory, and double-click the executable. The package includes Python and the application libraries. File checksums and the offline manuals are available on the [v0.56 release page](https://github.com/githubofWangLei/MCNP-Geometry-Studio/releases/tag/v0.56).

## Quick start

1. Open **File → Load Example** to try the bundled deck, or **File → Open Input** to open your own. The bundled deck is also available as [`examples/demo.i`](src/examples/demo.i).
2. Expand a material group in **MCNP Geometry** and select a cell. Inspect its details below the viewport or right-click the cell to locate its input card.
3. Use **3D Clip** to look inside the model or **2D Section** to view a planar cut. Use **File → Save State File…** to save the workbench state.

Read the [illustrated English manual](manuals/Manual_en-US.md) or [中文图文说明书](manuals/Manual_zh-CN.md) for screenshots, full procedures, and troubleshooting.

## Features

- Open an MCNP text deck, reconstruct the whole assembly or selected cells, and inspect source cell IDs, material IDs, universe paths, bounds, density, rebuild time, and supported volume calculations.
- Navigate the 3D model with cell visibility, isolation, highlighting, an orientation cube, a grid ruler, clipping planes, 2D sections, and full screen. Export images of the viewport with optional transparency in supported formats.
- Locate MCNP cards, edit the working copy, import material cards, assign materials and densities to multiple cells, and keep reusable material recipes locally.
- Query original CSG point membership, ray crossings and sections, sample overlaps and gaps, and preview generated void cells before applying them to the working deck.
- Save and reopen `.mgstate` workbench snapshots. Export STL, VTK, VTP, PLY, faceted STEP, MCSP surface previews, and analytic STEP solids for supported CSG.

The 3D preview can use adaptive meshing. Use the parse and rebuild report and original CSG queries to investigate geometry that is missing, thin, or overlapped. Particle transport and nuclear data validation remain separate workflows.

## Run or build from source

Use 64-bit Python 3.11 on Windows. From the repository root in PowerShell, install the dependencies in a virtual environment and run the Chinese edition:

```powershell
cd src
py -3.11 -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -c constraints-windows-v0.56.txt -r requirements.txt
& $py -X utf8 launcher.py
```

To run the English edition from source, stage the English UI in a fresh directory:

```powershell
& $py -X utf8 localize_english.py --stage build/english-source
& $py -X utf8 build/english-source/launcher.py
```

To run tests and build both portable Windows distributions:

```powershell
& $py -m unittest discover -s tests -v
& $py -m pip install -c constraints-windows-v0.56.txt -r requirements-build.txt
& $py -X utf8 build_exe.py --onedir --name MCNPGeometryStudio_v56
& $py -X utf8 build_exe.py --english --onedir --name MCNPGeometryStudio_v56_EN
```

The builds appear in `src/dist/MCNPGeometryStudio_v56/` and `src/dist/MCNPGeometryStudio_v56_EN/`. To redistribute a build, keep the complete output directory and include the project license and third-party notices.

## Support and licensing

For a bug report, include the version, Windows version, the operation and any affected cell IDs. Attach a small input deck that you can share, and review any diagnostics before posting them. Open a [GitHub issue](https://github.com/githubofWangLei/MCNP-Geometry-Studio/issues) or use **About → Contact the Author**.

See [Apache-2.0](LICENSE) for the project license and [THIRD_PARTY_NOTICES.md](src/THIRD_PARTY_NOTICES.md) for bundled dependencies.
