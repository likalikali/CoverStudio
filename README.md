# CoverStudio

**CoverStudio** 是一个面向 Windows 本地 GPU（含 6GB 显存显卡，如 RTX 3060 Laptop）的 **AI 钢琴翻弹（Piano Cover）工作站**，基于 [anime-song/tsumugi-piano-cover](https://github.com/anime-song/tsumugi-piano-cover) 进行工程化本地部署、中文界面适配、转录增强与可靠性加固。

放入任意原曲音频（MP3 / WAV / FLAC 等）或 MIDI，CoverStudio 会自动完成 **音轨分离 → 多乐器自动采谱 → 节拍/和弦/旋律分析 → 钢琴翻弹生成 → 本地音色库试听与 MIDI / WAV / MP3 / MusicXML 乐谱导出** 的全流程。

---

## 核心特性

### 1. 完整本地化工作流（Windows + CUDA 12.6 + 低显存友好）
- **一键安装与启动**：通过根目录编号脚本管理 Python 3.12 虚拟环境、CUDA 12.6 PyTorch、FFmpeg Shared 与模型缓存，无需手动配置复杂环境变量。
- **6GB 显存防爆显存调度**：在 SheetSage / MERT 特征分析与生成阶段自动释放或暂存模型显存，稳定运行于 6GB 笔记本显卡。
- **中文 / 日文 / 英文三语界面**：支持钢琴卷帘（叠加原曲分轨与和弦标注）、实时转录进度流、局部重生成（从当前播放位置续写）、偏好风格学习与 Verovio 交互式制谱（MusicXML + 打印/PDF）。

### 2. 本地 SoundFont 音色库与多格式直接导出
- **本地 `.sf2` / `.sf3` 音色库渲染**：通过 `ctypes` 直接调用本地 FluidSynth（`libfluidsynth`）常驻内存渲染，避免切换 Take 时重复加载数 GB 大型钢琴音色库；同时也支持浏览器内置钢琴音源。
- **一键导出 MIDI / WAV / MP3**：Take 详情栏直接提供 `MIDI`、`WAV`（无损 PCM 16-bit）与 `MP3`（320 kbps，基于 FFmpeg `libmp3lame`，SoundFont 与内置音色模式均支持）下载按钮。

### 3. 隔离式 Tsumugi 增强转录（可选）
为在不影响主环境稳定性的前提下进一步提升原曲主旋律完整度与连贯性，提供独立隔离环境（详情见 [ENHANCED_TRANSCRIPTION.md](ENHANCED_TRANSCRIPTION.md)）：
- **人声旋律融合（`vocals`）**：引入新版 Tsumugi 的人声专项转录与融合策略，改善原曲人声主旋律漏音问题。
- **离线防碎音后处理（`vocals+defrag`）**：自动检索系统通用 GM SoundFont 与 FluidSynth 执行 Render & Compare 声学比对修复，减少短促碎音，且不影响前端试听所选的专属钢琴音色库。

### 4. 生成质量与可靠性保护
- **防踏板丢失保护（生成期 + 后处理双保险）**：
  - 生成期支持 CUDA Graph 安全的 `pedal_guard`，降低模型长句中突然漏踩延音踏板（CC64）导致的“干碎短促”现象。
  - 界面提供一键 **「补齐缺失踏板」** 后处理按钮，仅针对漏踩踏板的干碎段落按小节、和弦与低音变化自动补齐 CC64 延音（所有原有音符与已有踏板段保持不变，支持一键撤销）。
- **保守结尾尾音自动清理**：全曲生成完成后，自动检测并清理原曲结束后的孤立多余尾音（完整保留正常尾和弦的自然延音，且自动写入备份，可在界面一键撤销）。
- **常用后处理工具箱**：支持 **「从此处截断」**、**「从原曲补齐开头」**、**「补齐缺失踏板」**，均带单步撤销保护。
- **缓存与导出一致性保护**：基于内容哈希的 Source / SheetSage 缓存校验与 MIDI 时间轴导出防越界校验。

---

## 快速开始（Windows）

### 前置依赖
- **Windows 10 / 11 (64 位)** + NVIDIA GPU（支持 CUDA 12.6，推荐 ≥ 6GB 显存）
- **Python 3.12 (64 位)**（安装时勾选 `Add python.exe to PATH`）
- **FluidSynth**（可选，用于本地 `.sf2/.sf3` 音色渲染与增强转录 `defrag`；建议将 `fluidsynth/bin` 加入 `PATH` 或放置于上级目录 `../fluidsynth/bin`）
- **FFmpeg**（用于音视频解码与 MP3 导出；可通过 `05_install_ffmpeg_shared.bat` 自动配置）

### 常用启动脚本一览

| 脚本 | 用途 |
| --- | --- |
| `01_install.bat` | 初始化主环境（创建 `.venv`、安装 CUDA 12.6 PyTorch 与 CoverStudio 依赖） |
| `02_start_gpu.bat` | **标准 GPU 启动**（打开本地 Web 界面） |
| `03_start_transcribe_cpu.bat` | CPU 转录 + GPU 生成模式（适合显存极紧张环境） |
| `04_check.bat` | 环境体检（检查 Python、CUDA、PyTorch、FFmpeg 与模型缓存状态） |
| `05_install_ffmpeg_shared.bat` | 下载并配置本地 FFmpeg Shared 动态库 |
| `06_fix_ffmpeg_torchcodec.bat` | 修复 FFmpeg 与 `torchcodec` 兼容问题 |
| `07_select_performance.bat` | 选择不同显存/速度档位的并发批大小配置 |
| `09_install_enhanced.bat` | 安装独立的增强版 Tsumugi 转录虚拟环境（不污染主环境） |
| `10_start_enhanced.bat` | 启动 CoverStudio 并启用增强转录（`vocals` 模式） |
| `11_start_enhanced_defrag.bat` | 启动 CoverStudio 并启用增强转录 + 离线防碎音修复（`vocals+defrag` 模式） |

> 若希望在 Google Colab 上体验基于三阶段架构的另一条钢琴翻弹路线，仓库根目录亦附带 [Etude_Piano_Cover_Colab.ipynb](Etude_Piano_Cover_Colab.ipynb)。

---

## 目录结构

```text
CoverStudio/
├── 01_install.bat ~ 11_start_enhanced_defrag.bat   # Windows 一键安装/诊断/启动入口
├── windows_cover_studio.py                         # Windows 统一环境引导与启动器
├── enhanced_transcription.py                       # 独立增强转录管理脚本
├── ENHANCED_TRANSCRIPTION.md                       # 增强转录（vocals / vocals+defrag）说明文档
├── Etude_Piano_Cover_Colab.ipynb                   # Etude 三阶段钢琴翻弹 Colab 笔记本
├── tsumugi-piano-cover/                            # 核心后端、模型推理与 React 前端源码
│   ├── cover_studio/                               # FastAPI 服务、引擎调度、SoundFont/MP3 渲染、MIDI 后处理
│   ├── piano_ar/                                   # 两阶段自回归钢琴模型（含 BeatTokenizer / pedal_guard）
│   ├── piano_cover/                                # 翻弹生成、Planner 条件控制、风格微调
│   ├── piano_perf2score/                           # 演奏 MIDI → MusicXML 制谱模块
│   ├── web/                                        # Vite + React + TypeScript 前端界面
│   └── tests/                                      # Pytest 回归测试集
├── data/                                           # 本地项目与用户音色配置（已 gitignore）
├── cache/                                          # Hugging Face / 模型缓存（已 gitignore）
└── logs/                                           # 运行日志（已 gitignore）
```

---

## 技术架构与基于的论文 / 开源项目

本项目的核心算法与预训练模型构建于以下开源项目与学术研究之上：

1. **钢琴翻弹生成与制谱核心 — `tsumugi-piano-cover`**
   - 开源仓库：[anime-song/tsumugi-piano-cover](https://github.com/anime-song/tsumugi-piano-cover)（Hugging Face 权重：[V2](https://huggingface.co/anime-song/tsumugi-piano-cover-v2) / [V1](https://huggingface.co/anime-song/tsumugi-piano-cover-v1)）
   - 核心方法：采用类似 **NotaGen** 的两阶段 **Global-Patch Transformer + Local-Decoder** 自回归架构，配合 **Arrangement Planner**（预测强弱、音符密度、填充度、高音叠置与音域曲线）及基于节拍网格（Beat-Grid）的 `OnsetHead` 节奏对齐；制谱模块 `piano_perf2score` 结合 Verovio 将演奏 MIDI 转换为带小节线与和弦标记的 MusicXML。
   - 架构与数据集参考：
     - **NotaGen**：*NotaGen: Advancing Musicality in Symbolic Music Generation with Large Language Model Training Paradigms*（Wang et al., 2025）
     - 训练与评测相关数据集：PERiScoPe、PiJAMA、Pop2Piano、PIAST、MAESTRO。

2. **多乐器自动采谱 — `Tsumugi`（基于 Transkun & BS-RoFormer）**
   - 开源仓库：[anime-song/tsumugi](https://github.com/anime-song/tsumugi)
   - 核心方法：将 **Transkun** 的神经半马尔可夫条件随机场（Neural Semi-CRF）自动钢琴转录方法扩展至全音高乐器，结合 **BS-RoFormer** 六音轨分离（Vocals / Bass / Piano / Guitar / Other / Drums）、乐器细化识别、力度估计以及基于 FluidSynth 的 Render & Compare 声学比对后处理。
   - 相关论文：
     - **Transkun**：Yujia Yan, Frank Cwitkowitz, Zhiyao Duan, *Skipping the Frame-Level: Event-Based Piano Transcription with Neural Semi-CRFs*, NeurIPS 2021.
     - **BS-RoFormer**：Wei-Tsung Lu et al., *Music Source Separation with Band-Split RoPE Transformer*, ICASSP 2024.

3. **节拍、小节线与主旋律追踪 — `SheetSage2-Refined`（基于 Sheet Sage & MERT）**
   - 开源仓库与权重：[anime-song/SheetSage2-Refined](https://github.com/anime-song/SheetSage2-Refined) / [Hugging Face](https://huggingface.co/anime-song/SheetSage2-Refined)
   - 核心方法：基于自监督音乐表征模型 **MERT**，使用无解码器（decoder-free）的 `HeadBeats` 与 `HeadMelody` 对齐原曲拍子、小节线、拍号及人声/主旋律线。
   - 相关论文：
     - **Sheet Sage**：Chris Donahue, John Thickstun, Percy Liang, *Melody Transcription via Generative Pre-Training*, ISMIR 2022.
     - **MERT**：Yizhi Li et al., *MERT: Acoustic Music Understanding Model with Large-Scale Self-supervised Training*, ICLR 2024.

4. **附带 Colab 方案 — `Etude`**
   - 论文与仓库：*Etude: Piano Cover Generation with a Three-Stage Approach*（[arXiv:2509.16522](https://arxiv.org/abs/2509.16522)，[Xiugapurin/Etude](https://github.com/Xiugapurin/Etude)）。

---

## 本地开发与测试

```powershell
# 1. 运行后端回归测试
Push-Location tsumugi-piano-cover
.\.venv\Scripts\python.exe -m pytest -q tests
Pop-Location

# 2. 重新构建前端静态资源（输出至 tsumugi-piano-cover/cover_studio/static）
Push-Location tsumugi-piano-cover\web
npm run build
Pop-Location
```

---

## 许可说明

- 本仓库脚本与 `tsumugi-piano-cover` 源码遵循 **MIT License**（详见 [tsumugi-piano-cover/LICENSE](tsumugi-piano-cover/LICENSE)）。
- 预训练模型权重（`tsumugi-piano-cover-v1/v2`、`SheetSage2-Refined` 等）由上游作者按 **CC BY-NC 4.0**（非商业用途）协议发布，请在使用与分发时遵守对应权重许可协议。
