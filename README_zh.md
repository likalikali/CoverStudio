<div align="center">

# CoverStudio

**面向本地 GPU 的 AI 钢琴翻弹生成、多乐器采谱、本地音色试听与自动制谱工作站**

[![Python Tests](https://github.com/likalikali/CoverStudio/actions/workflows/python.yml/badge.svg)](https://github.com/likalikali/CoverStudio/actions/workflows/python.yml)
[![Web Build](https://github.com/likalikali/CoverStudio/actions/workflows/web.yml/badge.svg)](https://github.com/likalikali/CoverStudio/actions/workflows/web.yml)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![CUDA 12.6](https://img.shields.io/badge/PyTorch-CUDA%2012.6-EE4C2C?logo=pytorch&logoColor=white)](https://pytorch.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](tsumugi-piano-cover/LICENSE)

[English](README.md) | **简体中文** | [日本語](README_ja.md)

</div>

---

## 项目简介

**CoverStudio** 是一套面向 Windows 本地 GPU（兼容 6 GB 显存笔记本显卡，如 RTX 3060 Laptop）的 **AI 钢琴翻弹（Piano Cover）工作站**。项目基于 [anime-song/tsumugi-piano-cover](https://github.com/anime-song/tsumugi-piano-cover) 与 [anime-song/tsumugi](https://github.com/anime-song/tsumugi) 构建，提供从原曲音频（`mp3` / `wav` / `flac` / `m4a` / `ogg` 等）或多轨 MIDI 出发的完整端到端工作流：自动分轨采谱、节拍/和弦/主旋律对齐、钢琴独奏编配生成、本地音色库实时试听、`MIDI` / `WAV` / `MP3` 一键导出，以及可打印的 MusicXML 乐谱绘制。

### 核心特性

- **单一入口启动（`start.bat`）**：将环境安装、CUDA 12.6 适配、FFmpeg Shared 自动部署、硬件体检与服务启动全部收敛到一个根目录脚本，双击即自动以当前最优模式启动。
- **6 GB 低显存友好调度**：在执行 SheetSage / MERT 原曲特征分析前自动将封面模型暂存至 CPU，显著降低低显存设备的 OOM 风险。
- **本地 SoundFont 渲染与 `MIDI` / `WAV` / `MP3` 直接导出**：通过 `ctypes` 调用本地 `libfluidsynth` 将选定的 `.sf2` / `.sf3` 钢琴音色库常驻内存，切换 Take 无需重复加载大型采样库；同时支持 SoundFont 与内置 WebAudio 双模式下的一键 `MIDI`、无损 `WAV`（PCM 16-bit）和 `MP3`（320 kbps，`libmp3lame`）下载。
- **独立隔离的增强转录（`vocals` / `vocals+defrag`）**：在不污染基础稳定环境的前提下，可选启用新版 Tsumugi 的人声主旋律融合与基于 FluidSynth 的离线持续音合并（Render & Compare），且自动检索通用 GM 音色库，完全不影响前端试听所选的专属钢琴音色库。
- **音乐性与工程可靠性保护**：
  - **防踏板丢失双保险**：生成阶段启用 CUDA Graph 安全的 `pedal_guard`，界面同时提供一键 **「补齐缺失踏板」** 后处理（仅对漏踩踏板的干碎段落按小节、和弦与低音变化补齐 CC64 延音，不改动任何音符和已有踏板段，支持单步撤销）。
  - **保守结尾多余尾音自动清理**：全曲生成完成后自动清除原曲结束后的孤立多余尾音，同时完整保留正常尾和弦的自然延音，并写入备份支持界面一键撤销。
  - **完整后期微调工具箱**：支持从任意播放位置续写重生成、从此处截断、从原曲补齐开头、从收藏 Take 学习个人偏好向量，以及基于 Verovio 的乐谱预览与 PDF/打印导出。
- **中日英三语 Web 界面**：内置 **简体中文 / 日本語 / English** 实时切换。

---

## 系统架构

```mermaid
flowchart LR
    A["原曲音频 / MIDI"] --> B["Tsumugi 多乐器采谱\nBS-RoFormer 六音轨分离 + Neural Semi-CRF\n（可选：人声融合 + 持续音合并）"]
    A --> G["Dettato · 多轨转录"]
    G --> C
    B --> C["SheetSage2-Refined\nMERT 节拍、小节线与主旋律分析"]
    C --> D["钢琴翻弹生成模型\nNotaGen 式两阶段自回归 Transformer\n+ Arrangement Planner + pedal_guard"]
    D --> E["可靠性与音乐性后处理\n时间轴校验 / 自动清尾音 /\n手动截断 / 开头补齐 / 缺失踏板修复"]
    E --> F["试听与多格式导出\n本地 FluidSynth (.sf2/.sf3) / 内置钢琴\nMIDI / WAV / MP3 / MusicXML (Verovio)"]
```

---

## 快速开始（Windows）

### 运行要求

| 项目 | 要求 |
| --- | --- |
| **操作系统** | Windows 10 / 11（64 位） |
| **显卡** | NVIDIA GPU，推荐显存 ≥ 6 GB（驱动建议 ≥ 560.76 以兼容 CUDA 12.6 轮子，无需单独安装 CUDA Toolkit） |
| **Python** | Python 3.12（64 位，安装时保留 Windows `py` 启动器） |
| **Git** | [Git for Windows](https://git-scm.com/downloads/win) |
| **FluidSynth** *(可选)* | 用于本地 `.sf2` / `.sf3` 音色渲染与 `vocals+defrag` 持续音合并（将 `fluidsynth/bin` 加入 `PATH` 或放置于上级目录 `../fluidsynth/bin`） |

### 安装与启动

所有安装、体检与启动操作均统一通过根目录的 **[start.bat](start.bat)** 完成：

```powershell
# 1. 首次安装基础环境（自动配置 .venv、CUDA 12.6 PyTorch 与校验版 FFmpeg Shared）
.\start.bat install

# 2. （可选）安装隔离式增强转录环境（人声旋律融合 + 持续音合并）
.\start.bat install-enhanced

# 3. 启动 CoverStudio（日常使用直接双击 start.bat 即可）
.\start.bat
```

待控制台显示启动地址后，在浏览器打开 **`http://127.0.0.1:8100`** 即可开始使用。

### 命令行参数一览

| 命令 | 说明 |
| --- | --- |
| `start.bat` | 默认 GPU 启动，按 `auto` 自动选择当前可用最优转录模式（`vocals+defrag` → `vocals` → `stable`） |
| `start.bat install` | 初始化虚拟环境、CUDA 12.6 PyTorch 与 FFmpeg Shared 动态库 |
| `start.bat install-dettato` | 安装 Dettato 2.0.1 和四组模型，已配置外部环境时仅验证 |
| `start.bat install-enhanced` | 安装版本锁定的独立增强转录环境（自动离线复用本地已有模型权重） |
| `start.bat check` | 环境自检（显卡、CUDA 12.6 张量计算、FFmpeg Shared、FluidSynth、GM 音色库与默认转录模式） |
| `start.bat --profile stable` | 强制使用基础稳定转录流程 |
| `start.bat --profile vocals` | 强制使用第一阶段增强转录（SheetSage2 人声主旋律融合） |
| `start.bat --profile vocals+defrag` | 强制使用第二阶段增强转录（人声融合 + 离线 Render & Compare 持续音合并） |
| `start.bat --mode transcribe-cpu` | 使用 CPU 执行转录，钢琴翻弹生成仍保留在 GPU 上运行 |
| `start.bat --batch 2` | 调整并保存转录窗口批大小（`1`–`4`，6 GB 显存默认安全值为 `1`） |

---

## 选择原曲 MIDI 转录方式

**安装可选的 [Dettato](https://github.com/kobimusic/dettato)**。基础安装完成后运行 `start.bat install-dettato`，然后重启 CoverStudio。安装器固定上游代码和模型版本，校验下载的配置与权重。无需手动复制另一个仓库。

新建歌曲时，单独添加音频后可在「转录方式」里选择 **Tsumugi**（首次默认）或 **Dettato**。浏览器会记住上次提交的转录方式。同时上传 MIDI 会跳过转录。已有音频的歌曲可在标题旁选择「重新转录」，确认后会替换原曲 MIDI，保留已有生成版本。两种方式都使用原来的 SheetSage 节拍处理和第二阶段钢琴生成流程。

依次查找 `DETTATO_DIR` 指定的目录、与 CoverStudio 同级且已就绪的 `Dettato`、项目内的 `.dettato`。外部目录应包含 `.venv` 和 `weights`。安装器只验证外部目录，不会修改它。Dettato 使用本地权重，自动选择设备，`--mode transcribe-cpu` 可指定 CPU。Dettato 转录期间可看日志，完成后显示音符。

### Dettato 与钢琴生成的衔接

- Dettato 负责从音频识别多轨音符和鼓点。CoverStudio 根据 GM 乐器编号转换轨道名称，保留原乐器编号、音高和力度。人声轨中与 SheetSage 确认的主唱同时出现、音高不同且有足够重叠的音符会标为和声。这是声部估计，未进行人声分离。
- 和弦与调性使用现有 Tsumugi 环境里的独立 MIDI 分析模型，只读取多轨 MIDI 和 SheetSage 拍点。界面显示和弦、调性标记数量。若共享环境缺失，Dettato 仍可转录，界面会提示缺少和弦与调性，恢复环境后下次生成时自动补齐。若模型运行报错或转录被取消，保留之前的原曲 MIDI。
- 旧版 Dettato 项目在首次重新生成时自动升级，原文件备份在项目目录的 `source.before_dettato_upgrade.mid`。旧翻弹不会被重写。Tsumugi 项目和手动上传的 MIDI 不参与升级。

## Tsumugi 转录模式自动选择规则

`start.bat` 在默认 `auto` 模式下会按本地已就绪能力自动择优：

| 模式 | 能力说明 | 所需条件 |
| --- | --- | --- |
| **`vocals+defrag`** | 人声旋律融合 + FluidSynth Render & Compare 持续音防碎音合并 | 增强转录环境 + `fluidsynth` + 本地通用 GM `.sf2`（如 *MuseScore General* 或 *Timbres of Heaven*，自动跳过纯钢琴音色库） |
| **`vocals`** | SheetSage2 人声主旋律融合（开启 `low_vram_mode=True`） | 增强转录环境（`start.bat install-enhanced`） |
| **`stable`** | 上游原版分轨转录流程 | 基础环境（`start.bat install`） |

> 提示：Web 界面右下角选择的钢琴试听音色库（例如专属大钢琴 `.sf2`）与 `vocals+defrag` 使用的全乐器 GM 音色库完全隔离，互不干扰。

---

## 目录结构

```text
CoverStudio/
├── start.bat                       # Windows 统一安装 / 体检 / 启动入口
├── windows_cover_studio.py         # 环境引导、硬件自检与统一启动器
├── enhanced_transcription.py       # 隔离式增强转录安装与本地资产发现
├── README.md                       # 英文文档（默认）
├── README_zh.md                    # 简体中文文档
├── README_ja.md                    # 日文文档
├── .github/workflows/              # GitHub Actions CI（Python 测试与前端构建）
└── tsumugi-piano-cover/            # 核心应用源码
    ├── cover_studio/               # FastAPI 后端、推理调度、FluidSynth/MP3 渲染、MIDI 后处理
    ├── piano_ar/                   # 两阶段 Global-Patch + Local-Decoder 模型与 BeatTokenizer
    ├── piano_cover/                # 翻弹生成、Arrangement Planner 条件控制与风格微调
    ├── piano_perf2score/           # 演奏 MIDI → MusicXML 制谱模型
    ├── piano_score/                # 符号乐谱处理与排版工具
    ├── web/                        # React + TypeScript + Vite 前端界面（中 / 日 / 英）
    └── tests/                      # Pytest 回归测试集
```

---

## 技术基础与致谢（论文与开源项目）

本项目核心算法与预训练权重源自以下优秀的开源工作与学术论文：

| 模块 | 上游开源仓库 / 权重 | 所基于的论文与核心方法 |
| --- | --- | --- |
| **钢琴翻弹生成与自动制谱** | [anime-song/tsumugi-piano-cover](https://github.com/anime-song/tsumugi-piano-cover)（[V2](https://huggingface.co/anime-song/tsumugi-piano-cover-v2) / [V1](https://huggingface.co/anime-song/tsumugi-piano-cover-v1)） | 受 **NotaGen**（*Wang et al., 2025*）启发的 Global-Patch + Local-Decoder 两阶段自回归 Transformer，结合 Arrangement Planner 表现力曲线预测、基于拍子网格的 `OnsetHead` 节奏对齐及 `piano_perf2score`（配合 Verovio 渲染 MusicXML）；训练与评测涵盖 PERiScoPe、PiJAMA、Pop2Piano、PIAST 与 MAESTRO 数据集。 |
| **多乐器自动采谱** | [anime-song/tsumugi](https://github.com/anime-song/tsumugi) | 将 **Transkun** 的事件级神经半马尔可夫条件随机场（Neural Semi-CRF，*Yan, Cwitkowitz & Duan, NeurIPS 2021*）扩展至全音高乐器，结合 **BS-RoFormer** 六音轨分离（*Lu et al., ICASSP 2024*）、乐器类别细化、力度估计以及 FluidSynth Render & Compare 声学比对后处理。 |
| **节拍、小节线与主旋律分析** | [anime-song/SheetSage2-Refined](https://github.com/anime-song/SheetSage2-Refined)（[HF](https://huggingface.co/anime-song/SheetSage2-Refined)） | 基于自监督音乐表征模型 **MERT**（*Li et al., ICLR 2024*）构建无解码器 `HeadBeats` 与 `HeadMelody`，延续并改进 **Sheet Sage**（*Donahue, Thickstun & Liang, ISMIR 2022*）。 |

---

## 本地开发与测试

```powershell
# 运行全量后端回归测试
Push-Location tsumugi-piano-cover
.\.venv\Scripts\python.exe -m compileall -q cover_studio piano_ar piano_cover piano_perf2score piano_score
.\.venv\Scripts\python.exe -m pytest -q tests
Pop-Location

# 构建前端静态资源（输出至 tsumugi-piano-cover/cover_studio/static）
Push-Location tsumugi-piano-cover\web
npm ci
npm run build
Pop-Location
```

---

## 开源许可

- **源代码**：遵循 **MIT License**（详见 [tsumugi-piano-cover/LICENSE](tsumugi-piano-cover/LICENSE)）。
- **预训练模型权重**：上游模型权重（`tsumugi-piano-cover-v1/v2`、`SheetSage2-Refined` 等）由原作者依据 **CC BY-NC 4.0**（非商业用途）协议发布，使用与分发时请遵守对应权重许可条款。
