<div align="center">
  <img src="resources/app_icon.png" alt="CATK Logo" width="84" />
  <h1>CATK</h1>
  <p><strong>面向汽车标定与车云排查的离线 CAN/LIN 总线日志分析工具</strong></p>
  <p><sub>Offline CAN/LIN Automotive Telemetry &amp; Bus Log Analyzer · Portable Windows App</sub></p>

  <p>
    <img src="https://img.shields.io/badge/Platform-Windows-0078D6?style=flat-square&logo=windows" alt="Windows" />
    <img src="https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.12" />
    <img src="https://img.shields.io/badge/UI-PySide6-41CD52?style=flat-square" alt="PySide6" />
    <img src="https://img.shields.io/badge/License-MPL--2.0-orange?style=flat-square" alt="MPL-2.0" />
  </p>

  <p>
    <a href="#核心亮点">核心亮点</a> ·
    <a href="#三步上手">三步上手</a> ·
    <a href="#支持格式">支持格式</a> ·
    <a href="#安装与运行">安装与运行</a> ·
    <a href="#安全开源协议与致谢">安全与协议</a>
  </p>
</div>

---

基于 [Osvanta Bus Log Analyzer](https://github.com/osvanta/bus-log-analyzer)（`MPL-2.0`）持续演进的便携式桌面分析工具。无需安装，纯本地离线解析 `BLF / ASC / TRC / MF4 / CSV` 与车云导出数据，针对实车标定对比、多通道总线解码与车云故障复现场景深度定制。

## 核心亮点

<table>
  <tr>
    <td width="50%" valign="top">
      <strong>CANape 风格多窗口离线观察</strong><br/>
      <sub>参见 <a href="docs/offline-observation.md">离线观察设计说明</a></sub>
      <ul>
        <li>每窗独立轻量化图例（仅首窗显示 <code>信号 / C1 / C2</code> 表头），支持单窗<code>共轴 / 独立轴</code>切换与单位纵轴</li>
        <li>联动双光标、底部时间轴无级拖拽缩放（精细至 10 ms 级）、整像素线宽（<code>1–8 px</code> / <code>Auto</code>）与自适应采样点查看</li>
        <li>支持跨窗拖拽信号、分析模板复用（含「新建空白分析」）、切换日志自动继承同名信号，以及暗色 / 亮色双主题</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <strong>零配置通道推断 &amp; 多 DBC 叠加</strong><br/>
      <sub>开箱即解，兼容复杂总线映射</sub>
      <ul>
        <li>按工程自动推断通道与 DBC/ARXML/LDF 映射关系，切换同项目日志无需重复配库</li>
        <li>支持单通道按优先级挂载多份 DBC：同名同 ID 自动合并补充信号，差异定义分开保留展示</li>
        <li>内置 Motorola 快速解码路径、批量 BLF 预扫描与数据库解析缓存，大文件加载更顺畅</li>
      </ul>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <strong>车云 CSV → 自包含回放 BLF</strong><br/>
      <sub>还原真实采集时序，不失真</sub>
      <ul>
        <li>自动识别中英文车云导出 CSV（含首行带分类标识的整车导出格式），配合 <code>{measurement_stem}.csv</code> 补齐物理量通道</li>
        <li>一键生成携带 DBC 契约（SHA-256 锁定）与 <code>GLOBAL_MARKER</code> 缺失标记的单文件回放 BLF，再次打开无需外挂 DBC 或 CSV</li>
        <li>显式区分 <code>BLF UTC → 本地时间</code> 与 <code>车云本地时间</code>，支持 per-signal <code>Stale after</code> 过期区间高亮与 <code>Stale / No data</code> 提示</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <strong>工程化分析与导出工具链</strong><br/>
      <sub>从原始报文到证据输出一站闭环</sub>
      <ul>
        <li><strong>日志浏览器</strong>：按工程根目录浏览，支持可排序修改时间列、安全 ZIP 解压与回收站删除</li>
        <li><strong>原始 Trace &amp; 计算信号</strong>：CAN/LIN 帧过滤、Δt 统计、变化字节高亮、光标联动，以及带状态计数的公式计算信号</li>
        <li><strong>统计与批量转换</strong>：游标区间统计（Min/Max/Mean/RMS/Δ）、Named Markers、<code>Table</code> 视图、CSV/Excel/MF4 导出与格式互转</li>
      </ul>
    </td>
  </tr>
</table>

## 三步上手

```mermaid
flowchart LR
    A["1. 打开日志<br/>Log Explorer 双击或 Ctrl+O"] --> B["2. 匹配数据库并解码<br/>自动推断 / Databases · F9"]
    B --> C["3. 看波形与输出证据<br/>多窗口 · 模板 · 导出 Ctrl+E"]
```

1. **打开测量文件**：点击 **Open Measurement**（`Ctrl+O`），或直接在左侧 **Log Explorer** 双击日志 / 压缩包中的测量文件。
2. **确认数据库映射**：包含原始 CAN/LIN 帧的文件可在 **Databases**（或 **File ▸ Project settings** 工程配置）中指定 DBC / ARXML / LDF，也可直接依赖工程自动匹配，按 `F9` 解码。
3. **观察、对比与保存**：双击、拖拽或按 `Space` 将信号加入当前窗口；拖动底部时间标尺缩放，左键 / `Shift+左键` 放置双光标读取差值；通过 **分析模板**、**File ▸ Save project** 或 **File ▸ Export plotted signals**（`Ctrl+E`）沉淀分析视图与结果。

### 高频场景操作指南

<details>
<summary><strong>场景一：首次建立项目工程与多 DBC 绑定（以后切换同项目日志免重复配库）</strong></summary>

1. 点击左侧 **Log Explorer** 中的 **Open folder…**（或在 **File ▸ Project settings** 中配置项目目录），即可在左侧树直接浏览并双击打开目录或 ZIP 里的日志。
2. 点击顶部 **Databases** 为各通道绑定 DBC / ARXML / LDF（同一通道支持按优先级挂载多份 DBC：同名同 ID 自动合并补充信号，差异定义分开保留展示）；配好后按 `F9`（**Decode**）解码。
3. 点击 **File ▸ Save project** 保存为项目配置文件（`.json`）；后续点击 **File ▸ Open project** 加载该工程后，切换同项目不同日志可自动复用通道-DBC 映射与默认设置。

</details>

<details>
<summary><strong>场景二：车云 CSV 导入与打包为单文件回放 BLF</strong></summary>

1. 直接打开车云导出 CSV（或同目录下的 `{measurement_stem}.csv` 配合 **File ▸ Project settings** 的补充 CSV 源配置），支持中英文车云表头及首行带分类标识的整车 CSV。
2. 在顶部回放栏确认时间基准：车云导出的本地时间记录选 **`Cloud local wall time`**，常规总线 UTC 记录选 **`BLF UTC → local`**，避免时区二次偏移；按需在 **File ▸ Project settings** 设置 **`Stale after`** 标注信号过期区间。
3. 点击 **File ▸ Save playback BLF…** 导出单文件回放 BLF（内嵌 DBC 契约与 `GLOBAL_MARKER` 缺失标记）；发给同事复现问题时，对方直接打开该 BLF 即可看数，无需再附带 CSV 或 DBC。

</details>

<details>
<summary><strong>场景三：多窗口看波形、分析模板与常用交互</strong></summary>

1. 点击工具栏 **`+ 窗口`** 新增观察窗口；右键窗口图例或曲线可切换 **`共轴` / `独立轴`**、设置目标添加窗口或移除曲线；支持直接拖拽图例中的信号调整顺序或跨窗移动。
2. 底部时间标尺滚轮缩放（可细至 10 ms 级）、左键拖动平移；图区左键 / `Shift+左键` 放置双光标 `C1 / C2`，上方自动显示差值与读数；工具栏支持一键切换 **`Table`**（表格视图）、**`采样点`** 与 **`线宽 自动`**（`1–8 px`）。
3. 配好一套常用信号组合后，点击 **`分析模板` ▸ `保存当前分析为模板…`** 存入当前工程；切换其他日志时直接点模板即可一键套用，需要从零排查时点 **`分析模板` ▸ `新建空白分析`** 快速清空画布。模板攒多了，在 **`分析模板` ▸ `分组`** 里把它们归入几个分组（可输入新分组名，留空即不分组），每个分组在菜单里是一个二级菜单，未分组的模板仍直接列出；也可整组重命名或解除分组。

</details>

## 支持格式

| 日志格式 | 数据内容 | 数据库要求 |
|---|---|---|
| **BLF** (`.blf`) | 原始 CAN / CAN-FD / LIN 帧，或 CATK 车云回放 BLF | DBC / ARXML / LDF（回放 BLF 已内嵌） |
| **ASC** (`.asc`) | 原始 CAN 帧 | 需要 DBC 或 ARXML |
| **TRC** (`.trc`) | 原始 CAN 帧（PEAK Trace v1.0 – v3.0） | 需要 DBC 或 ARXML |
| **MDF4 / MDF3** (`.mf4`, `.mdf`) | 原始总线记录或已解码物理信号 | 仅原始总线记录需要 |
| **CSV** (`.csv`) | 原始 CAN 导出、窄表/宽表信号或车云 CSV | 原始 CAN 与车云转换需要 |

> MDF 与 CSV 结构由程序自动识别；Database Manager 支持按通道分别配置 DBC / ARXML / LDF、混合格式映射、解码覆盖率提示与 Channel-0 回退。

## 安装与运行

### 方式一：绿色便携版（推荐给标定与测试同事）

1. 解压同事分享的 Windows 便携压缩包，或从 [Releases](https://github.com/captainTYY/CATK/releases) 获取。
2. 双击运行 `BusLogAnalyzer.exe` 即可使用，**无需安装 Python 或其他运行库**。
3. 命令行恢复指定会话：`BusLogAnalyzer.exe --config session.json`。

> [!NOTE]
> **自带数据库与日志**：为保障项目数据合规，本仓库与任何发行包均**不包含** DBC / ARXML / LDF、实车日志或个人工程配置，请在本地加载各自项目资料。

### 方式二：从源码运行（Python 3.12 · Windows）

```powershell
git clone https://github.com/captainTYY/CATK.git
cd CATK
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python app.py
```

---

## 参考与开发文档

<details>
<summary><strong>常用快捷键速查</strong></summary>

| 快捷键 | 功能 |
|---|---|
| `F1` | 打开用户指南 |
| `Ctrl+O` | 打开测量文件 |
| `F9` | 解码（Decode） |
| `Ctrl+S` | 保存当前视图配置 |
| `Ctrl+E` | 导出已绘制信号 |
| `Ctrl+I` | 查看测量文件信息 |
| `Ctrl+Shift+R` | 打开原始帧 Trace |
| `Shift+F3` | 在计算信号窗口插入函数 |
| `F` / `V` | 全局适应 XY / 按当前 X 范围适应 Y |
| `Z` / `Esc` | 开启 / 退出框选缩放 |
| `S` | 切换阶梯模式（Step）与线性插值模式 |
| `Space` | 将信号树选中项绘制到活动窗口 |
| `C` | 修改选中信号颜色 |
| `R` | 显示 / 隐藏双光标 |
| `M` | 在光标 1 位置添加命名 Marker |
| `Delete` | 移除选中已绘制信号 |
| `Ctrl+Z` | 撤销上一次绘图或窗口操作 |
| `Ctrl+Shift+-` / `Ctrl+Shift++` | 全部折叠 / 展开信号树报文 |

</details>

<details>
<summary><strong>开发测试与构建便携 EXE</strong></summary>

运行完整回归测试：

```powershell
python -m pip install -r requirements.txt -r requirements-dev.txt
python -m pytest
```

使用 PyInstaller 打包绿色便携版（输出位于 `dist\BusLogAnalyzer\`）：

```powershell
.\build_portable.bat
```

运行依赖声明见 [requirements.txt](requirements.txt)，构建锁定清单见 [requirements-release.txt](requirements-release.txt)。

</details>

<details>
<summary><strong>仓库目录结构</strong></summary>

```text
app.py                         应用入口与版本信息
core/                          解码引擎、信号存储、车云回放 BLF、工程配置与模板
core/readers/                  BLF、ASC、TRC、MDF/MF4、CSV 读取器
gui/                           主窗口、多窗口观察图、Log Explorer、Database Manager、Trace、工程设置
docs/                          离线观察规范与仓库结构说明
guide/                         用户手册源码与安全说明
resources/                     应用图标与启动页资源
tests/                         Pytest 回归测试集
```

</details>

---

## 安全、开源协议与致谢

- **纯离线零联网**：CATK 不主动发起任何网络连接，无遥测、无后台更新检查，也不会向外部发送任何日志或数据库信息；详细数据落盘说明见 [SECURITY.md](SECURITY.md) 与 [guide/security-and-data.md](guide/security-and-data.md)。
- **本地配置目录**：用户配置与运行日志默认存放在 `%LOCALAPPDATA%\CATK\`（首次启动会自动非破坏性迁移旧版 `%LOCALAPPDATA%\Osvanta\BusLogAnalyzer\` 数据）。
- **未签名提示**：当前发布的可执行文件未做商业代码签名，Windows 首次运行弹出 SmartScreen 提示属正常现象。
- **开源协议与上游致谢**：本项目基于 [Mozilla Public License 2.0](LICENSE) 发布；衍生自 Dinakaran Ganesan 创建的 [Osvanta Bus Log Analyzer](https://github.com/osvanta/bus-log-analyzer)（`v00.00.59` 及更早版本使用 [LICENSE-MIT](LICENSE-MIT)）。随包分发的第三方组件（含 PySide6、python-can、asammdf、chardet 等 LGPL-3.0 组件）许可详情见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) 与 `licenses/` 目录。"Osvanta" 及 "Osvanta Bus Log Analyzer" 归原项目所有，CATK 保持独立名称与标识。
