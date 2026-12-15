# MCNP Geometry Studio

**简体中文** · [English](README.md)

在 Windows 本地打开 MCNP 输入文件，查看三维栅元和材料分布，检查几何并导出 CAD 实体。

## [⬇ 下载 v1.0 双语版 · Windows x64 可执行文件](https://github.com/githubofWangLei/MCNP-Geometry-Studio/releases/download/v1.0/MCNPGeometryStudio_v1.0.exe)

**单文件 EXE · 193.9 MiB · 简体中文 / English** &nbsp; [版本说明](https://github.com/githubofWangLei/MCNP-Geometry-Studio/releases/tag/v1.0) · [SHA-256 校验值](https://github.com/githubofWangLei/MCNP-Geometry-Studio/releases/download/v1.0/SHA256SUMS.txt)

下载后双击 [`MCNPGeometryStudio_v1.0.exe`](https://github.com/githubofWangLei/MCNP-Geometry-Studio/releases/download/v1.0/MCNPGeometryStudio_v1.0.exe) 即可运行，无需解压，也无需另装 Python 或 MCNP。首次启动默认使用简体中文，通过 **语言 → English** 切换界面，下次启动会沿用上次选择。

> **版本提示**　[公开源码](src/)与图文手册（[中文](manuals/Manual_zh-CN.md) · [English](manuals/Manual_en-US.md)）仍对应 v0.56。GitHub 自动生成的源码压缩包也包含该版代码。运行 v1.0 请直接下载上方 EXE。

![v0.56 手册中的示例模型、材料树和栅元信息](manuals/images/zh-CN/workspace.png)

## 一分钟上手

1. **打开模型**　点击 **文件 → 载入示例**，也可以将自己的 MCNP 输入文件拖到主窗口。[查看示例输入](src/examples/demo.i)
2. **定位栅元**　展开左侧材料组，双击栅元即可放大定位。点击 **框选** 后，从左往右拖动选中完全包裹的栅元，从右往左拖动选中选框碰到的栅元。
3. **观察内部**　使用 **三维剖切** 移动剖切面，或使用 **二维切面** 查看指定坐标处的截面。
4. **保存结果**　保存 `.mgstate` 工作台快照，方便下次恢复场景。需要 CAD 或网格文件时，点击 **文件 → 导出**。

## 主要功能

| 操作 | 支持的功能 |
| --- | --- |
| 几何重建 | 加载整个装配或指定栅元，查看源栅元号、universe 路径、包围盒、重建耗时和估算体积。 |
| 三维查看 | 隐藏或隔离栅元，使用网格标尺、方向立方体和全屏视图，保存视口图片。 |
| 材料编辑 | 将材料卡拖入材料库，批量修改材料与密度，保存本地配方，定位原始输入卡片。 |
| 几何检查 | 查询原始 CSG 的点归属和射线穿越情况，抽查重叠与空隙，预览自动补真空的结果。 |
| 几何导出 | 导出 STL、VTK、VTP、PLY、MCSP 表面预览、分面 STEP，以及受支持的解析 STEP 实体。 |

三维视图使用网格预览。检查薄壁或缺失结构时，请结合解析与重建报告及原始 CSG 查询结果。使用导出的实体前，请查看 STEP 验证报告。

## 构建公开的 v0.56 源码

<details>
<summary>Windows · 64 位 Python 3.11 · PowerShell</summary>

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

## 反馈与许可证

通过 [GitHub Issues](https://github.com/githubofWangLei/MCNP-Geometry-Studio/issues) 或 **关于软件 → 联系作者** 反馈问题。请提供软件版本、Windows 版本、复现步骤和相关栅元编号。分享日志和示例前请先移除敏感信息。

[公开源码许可 · Apache-2.0](LICENSE) · [v0.56 第三方声明](src/THIRD_PARTY_NOTICES.md)
