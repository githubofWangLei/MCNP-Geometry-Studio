<p align="center">
  <img src="src/assets/studio.svg" width="72" alt="MCNP Geometry Studio">
</p>

<h2 align="center">MCNP Geometry Studio</h2>

<p align="center">MCNP 三维几何查看与 CAD 导出工具</p>

<p align="center">
  <strong><a href="https://github.com/githubofWangLei/MCNP-Geometry-Studio/releases/download/v1.0/MCNPGeometryStudio_v1.0.exe">↓ 下载 v1.0 双语版 EXE</a></strong><br>
  Windows x64 · 193.9 MiB · 简体中文 / English
</p>

<p align="center">
  <a href="README.md">English</a> &nbsp;·&nbsp;
  <a href="manuals/Manual_zh-CN.md">使用说明</a> &nbsp;·&nbsp;
  <a href="https://github.com/githubofWangLei/MCNP-Geometry-Studio/releases/tag/v1.0">版本说明</a> &nbsp;·&nbsp;
  <a href="https://github.com/githubofWangLei/MCNP-Geometry-Studio/releases/download/v1.0/SHA256SUMS.txt">SHA-256</a>
</p>

<p align="center">
  <img src="executables/images/workspace-zh.png" width="760" alt="v1.0 中文界面，按材料着色的三维模型、栅元列表和原始输入">
</p>

### 快速上手

1. **启动软件**　下载后双击 EXE 即可运行，无需安装 Python 或 MCNP。首次启动默认显示中文，可在 **语言** 菜单中切换，软件会记住你的选择。
2. **打开模型**　将输入文件拖入主窗口，或点击 **文件 → 载入示例** 试用[示例模型](src/examples/demo.i)。
3. **选择栅元**　双击列表中的栅元可放大定位。点击 **框选** 后，向右拖动选中完全包裹的栅元，向左拖动选中选框碰到的栅元。
4. **查看内部**　使用 **三维剖切** 移动剖切面，或使用 **二维切面** 查看指定坐标处的截面。
5. **保存结果**　保存 .mgstate 工作台快照，方便下次恢复场景。需要 CAD 或网格文件时，点击 **文件 → 导出**。

### 主要功能

| 功能 | 支持的操作 |
| :--- | :--- |
| 重建 | 加载整个装配或指定栅元，查看源栅元号、universe 路径、包围盒、重建耗时和估算体积。 |
| 视图 | 隐藏或隔离栅元，使用网格标尺、方向立方体和全屏视图，保存视口图片。 |
| 材料 | 将材料卡拖入材料库，批量调整材料与密度，保存本地配方，定位原始输入卡片。 |
| 检查 | 查询原始 CSG 的点归属和射线穿越情况，抽查重叠与空隙，预览自动补真空结果。 |
| 导出 | 导出 STL、VTK、VTP、PLY、MCSP 表面预览、分面 STEP 或受支持的解析 STEP 实体。 |

三维视图使用网格预览。检查薄壁或缺失结构时，请结合解析与重建报告及原始 CSG 查询结果。使用导出的实体前，请查看 STEP 验证报告。

### 源码与手册

[公开源码](src/)、GitHub 自动生成的源码包和图文手册（[中文](manuals/Manual_zh-CN.md) · [English](manuals/Manual_en-US.md)）均对应 v0.56。运行新版请[下载 v1.0 双语版 EXE](https://github.com/githubofWangLei/MCNP-Geometry-Studio/releases/download/v1.0/MCNPGeometryStudio_v1.0.exe)。

<details>
<summary>从源码构建 v0.56 · Windows x64 · Python 3.11</summary>

从仓库根目录执行以下命令，启动 v0.56 中文版。

```powershell
cd src
py -3.11 -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -c constraints-windows-v0.56.txt -r requirements.txt
& $py -X utf8 launcher.py
```

如需以源码方式启动英文版，先生成英文工作目录。

```powershell
& $py -X utf8 localize_english.py --stage build/english-source
& $py -X utf8 build/english-source/launcher.py
```

运行测试并构建两个 Windows 便携版。

```powershell
& $py -m unittest discover -s tests -v
& $py -m pip install -c constraints-windows-v0.56.txt -r requirements-build.txt
& $py -X utf8 build_exe.py --onedir --name MCNPGeometryStudio_v56
& $py -X utf8 build_exe.py --english --onedir --name MCNPGeometryStudio_v56_EN
```

构建结果在 `src/dist/MCNPGeometryStudio_v56/` 和 `src/dist/MCNPGeometryStudio_v56_EN/`。分发时请保留对应目录的完整内容，并附上项目许可证及第三方声明。

</details>

### 反馈与许可

通过 [GitHub Issues](https://github.com/githubofWangLei/MCNP-Geometry-Studio/issues) 或 **关于软件 → 联系作者** 反馈问题。请提供软件版本、Windows 版本、复现步骤和相关栅元编号。分享日志和示例前请先移除敏感信息。

[Apache-2.0 源码许可](LICENSE) · [v0.56 第三方声明](src/THIRD_PARTY_NOTICES.md)
