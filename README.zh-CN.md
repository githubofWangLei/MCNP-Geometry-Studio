# MCNP Geometry Studio

简体中文 · [English](README.md)

[源码](src/) · [双语说明书](manuals/) · [Windows 下载](executables/)

MCNP Geometry Studio 是一个在 Windows 本地运行的桌面工具，用于打开 MCNP 输入文件、检查构造实体几何（CSG）和材料，以及导出 CAD 实体和网格。使用软件无需安装 MCNP。

![MCNP Geometry Studio v0.56 中文界面，显示示例几何、栅元列表、材料库和栅元信息](manuals/images/zh-CN/workspace.png)

## 下载 v0.56

| Windows x64 版本 | 下载 | 解压后运行 |
| --- | --- | --- |
| 简体中文 | [Windows ZIP](https://github.com/githubofWangLei/MCNP-Geometry-Studio/releases/download/v0.56/MCNPGeometryStudio_v56_Windows_x64.zip) | `MCNPGeometryStudio_v56.exe` |
| English | [Windows ZIP](https://github.com/githubofWangLei/MCNP-Geometry-Studio/releases/download/v0.56/MCNPGeometryStudio_v56_EN_Windows_x64.zip) | `MCNPGeometryStudio_v56_EN.exe` |

将 ZIP 完整解压到本机目录，保持 EXE 与 `runtime` 目录在一起，双击 EXE 即可启动。发布包自带 Python 和运行依赖。[v0.56 发布页](https://github.com/githubofWangLei/MCNP-Geometry-Studio/releases/tag/v0.56)也提供文件校验值和离线说明书。

## 快速上手

1. 点击 **文件 → 载入示例** 熟悉界面，或通过 **文件 → 打开输入** 打开自己的模型。示例输入也可以直接查看，见 [`examples/demo.i`](src/examples/demo.i)。
2. 在 **MCNP几何** 下展开材料组并选中一个栅元，在视图下方查看栅元信息。右键可定位其输入卡片。
3. 使用 **三维剖切** 观察模型内部，或使用 **二维切面** 查看平面截面。通过 **文件 → 保存 state…** 保存工作台状态。

点击打开带界面截图、逐步操作和故障排查的 [中文图文说明书](manuals/Manual_zh-CN.md) 或 [English user manual](manuals/Manual_en-US.md)。

## 主要功能

- 读取 MCNP 文本输入，重建整套装配或指定栅元，检查源栅元号、材料、universe 路径、包围盒、密度、重建耗时和可计算的体积。
- 在三维视图中显隐、隔离和高亮栅元，使用方向立方体、网格标尺、三维剖切、二维切面及全屏查看。可导出当前视图的图像，支持相应格式下的透明背景。
- 定位 MCNP 原始卡片，编辑工作副本，导入材料卡，批量调整材料与密度，并将可复用的材料配方保存到本地。
- 按原始 CSG 查询点归属、射线穿越和剖面，抽查重叠与未归属空间，预览自动补真空结果后再应用到工作输入。
- 保存和恢复 `.mgstate` 工作台快照。支持导出 STL、VTK、VTP、PLY、分面 STEP、MCSP 表面预览和受支持的解析 STEP 实体。

三维预览可使用自适应网格。遇到缺失、薄壁或重叠等情况，请结合解析与重建报告和原始 CSG 查询检查。粒子输运和核数据验证需要在各自的工作流中完成。

## 从源码运行或构建

在 Windows 上使用 64 位 Python 3.11。打开 PowerShell 并切换到仓库根目录，创建虚拟环境、安装依赖并启动中文版：

```powershell
cd src
py -3.11 -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -c constraints-windows-v0.56.txt -r requirements.txt
& $py -X utf8 launcher.py
```

如需以源码方式启动英文版，先生成英文工作目录：

```powershell
& $py -X utf8 localize_english.py --stage build/english-source
& $py -X utf8 build/english-source/launcher.py
```

运行测试并构建两个 Windows 便携版：

```powershell
& $py -m unittest discover -s tests -v
& $py -m pip install -c constraints-windows-v0.56.txt -r requirements-build.txt
& $py -X utf8 build_exe.py --onedir --name MCNPGeometryStudio_v56
& $py -X utf8 build_exe.py --english --onedir --name MCNPGeometryStudio_v56_EN
```

构建结果在 `src/dist/MCNPGeometryStudio_v56/` 和 `src/dist/MCNPGeometryStudio_v56_EN/`。分发时请保留对应目录的完整内容，并附上项目许可证及第三方声明。

## 反馈与许可证

反馈问题时请提供软件版本、Windows 版本、操作步骤和相关栅元编号。可附上允许分享的最小输入示例，发布日志前请检查其中的内容。可提交 [GitHub Issue](https://github.com/githubofWangLei/MCNP-Geometry-Studio/issues)，也可通过 **关于软件 → 联系作者** 反馈。

项目许可证见 [Apache-2.0](LICENSE)，随包分发的依赖及许可见 [THIRD_PARTY_NOTICES.md](src/THIRD_PARTY_NOTICES.md)。
