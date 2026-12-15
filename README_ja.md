<div align="center">

# CoverStudio

**ローカル GPU 向け AI ピアノカバー生成・多楽器採譜・SoundFont 試聴・楽譜化ワークステーション**

[![Python Tests](https://github.com/likalikali/CoverStudio/actions/workflows/python.yml/badge.svg)](https://github.com/likalikali/CoverStudio/actions/workflows/python.yml)
[![Web Build](https://github.com/likalikali/CoverStudio/actions/workflows/web.yml/badge.svg)](https://github.com/likalikali/CoverStudio/actions/workflows/web.yml)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![CUDA 12.6](https://img.shields.io/badge/PyTorch-CUDA%2012.6-EE4C2C?logo=pytorch&logoColor=white)](https://pytorch.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](tsumugi-piano-cover/LICENSE)

[English](README.md) | [简体中文](README_zh.md) | **日本語**

</div>

---

## 概要

**CoverStudio** は、ローカルの Windows GPU 環境（RTX 3060 Laptop などの 6 GB VRAM GPU を含む）向けに設計された **AI ピアノカバー制作ワークステーション** です。[anime-song/tsumugi-piano-cover](https://github.com/anime-song/tsumugi-piano-cover) および [anime-song/tsumugi](https://github.com/anime-song/tsumugi) を基盤とし、原曲の音源（`mp3` / `wav` / `flac` / `m4a` / `ogg` など）または MIDI から、**ステム分離・多楽器採譜・拍/コード/メロディ解析・ピアノソロ編曲生成・ローカル SoundFont 試聴・`MIDI` / `WAV` / `MP3` 書き出し・MusicXML 楽譜化** までを一貫してローカルで完結できます。

### 主な特長

- **単一ランチャー統合（`start.bat`）**：環境構築、CUDA 12.6 構成、検証済み FFmpeg Shared の導入、環境診断、最適な採譜プロファイルの自動選択をルートの `start.bat` 1 本に統合しています。
- **6 GB VRAM 向け省メモリ制御**：SheetSage / MERT の原曲解析中はカバーモデルを自動的に CPU へ退避し、限られた VRAM でも安定して動作します。
- **ローカル SoundFont レンダリング ＆ `MIDI` / `WAV` / `MP3` 直接書き出し**：`ctypes` 経由でローカルの `libfluidsynth` をメモリ常駐させ、大容量の `.sf2` / `.sf3` ピアノ音源を再読込なしで高速試聴できます。SoundFont モード・ブラウザ内蔵ピアノモードのどちらでも、`MIDI`・ロスレス `WAV`（PCM 16-bit）・`MP3`（320 kbps、`libmp3lame`）をワンクリックで書き出せます。
- **分離型の拡張採譜ランタイム（`vocals` / `vocals+defrag`）**：安定環境を変更せずに、SheetSage2 ボーカルメロディ融合と FluidSynth によるオフライン持続音マージ（Render & Compare）を追加可能。持続音マージ用の汎用 GM SoundFont は自動検出され、試聴用のピアノ SoundFont には一切干渉しません。
- **演奏品質と信頼性のガードレール**：
  - **サステインペダル欠落対策**：CUDA Graph 対応の生成時 `pedal_guard` に加え、UI からワンクリックで使える **「欠落ペダルを補完」** 後処理を搭載（既存の音符やペダル区間を変更せず、乾いた欠落区間だけに小節・コード・ベース変化に沿った CC64 ペダルを補完。1 段階の取り消しに対応）。
  - **保守的な末尾ノイズ自動トリム**：全曲生成の完了時に、原曲終了後に飛び出した孤立した余剰音のみを自動除去します（本来の最終和音の自然な余韻は保持し、1 クリックで元に戻せます）。
  - **編集・カスタマイズ機能**：任意の位置からの続き作り直し、末尾切り捨て、原曲 MIDI からの頭補完、お気に入りテイクからの「好み」ベクトル学習、Verovio による楽譜表示・PDF 印刷に対応。
- **日・中・英 3 言語 UI**：Web 画面上で **日本語 / 简体中文 / English** を即座に切り替えられます。

---

## アーキテクチャ

```mermaid
flowchart LR
    A["原曲オーディオ / MIDI"] --> B["Tsumugi 多楽器採譜\nBS-RoFormer 6 ステム分離 + Neural Semi-CRF\n（任意：ボーカル融合 + 持続音マージ）"]
    A --> G["Dettato · マルチトラック採譜"]
    G --> C
    B --> C["SheetSage2-Refined\nMERT による拍・小節線・メロディ解析"]
    C --> D["ピアノカバー生成モデル\nNotaGen 型 2 段階自己回帰 Transformer\n+ Arrangement Planner + pedal_guard"]
    D --> E["信頼性・演奏性後処理\nタイムライン検証 / 末尾余剰音自動トリム /\n切り捨て / 頭補完 / 欠落ペダル補完"]
    E --> F["試聴・書き出し\nローカル FluidSynth (.sf2/.sf3) / 内蔵ピアノ\nMIDI / WAV / MP3 / MusicXML (Verovio)"]
```

---

## クイックスタート（Windows）

### 動作要件

| 項目 | 要件 |
| --- | --- |
| **OS** | Windows 10 / 11（64-bit） |
| **GPU** | VRAM 6 GB 以上の NVIDIA GPU（CUDA 12.6 wheel 向けにドライバ 560.76 以上を推奨。別途 CUDA Toolkit の導入は不要） |
| **Python** | Python 3.12（64-bit、`py -3.12` ランチャー付き） |
| **Git** | [Git for Windows](https://git-scm.com/downloads/win) |
| **FluidSynth** *（任意）* | ローカル `.sf2` / `.sf3` レンダリングおよび `vocals+defrag` 採譜に必要（`fluidsynth/bin` を `PATH` または親ディレクトリの `../fluidsynth/bin` に配置） |

### インストールと起動

セットアップ・診断・起動はすべてルートの **[start.bat](start.bat)** から実行できます。

```powershell
# 1. 初回セットアップ（.venv 作成、PyTorch CUDA 12.6・検証済み FFmpeg Shared を自動導入）
.\start.bat install

# 2. （任意）分離型の拡張採譜ランタイムを導入（ボーカル融合 + 持続音マージ）
.\start.bat install-enhanced

# 3. CoverStudio を起動（普段は start.bat をダブルクリックするだけで OK）
.\start.bat
```

起動メッセージが表示されたら、ブラウザで **`http://127.0.0.1:8100`** を開いてください。

### コマンド一覧

| コマンド | 説明 |
| --- | --- |
| `start.bat` | GPU モードで起動。導入状況に応じて採譜プロファイルを `auto` 自動選択（`vocals+defrag` → `vocals` → `stable`） |
| `start.bat install` | 仮想環境、PyTorch CUDA 12.6、FFmpeg Shared DLL を一括セットアップ |
| `start.bat install-dettato` | Dettato 2.0.1 と 4 モデルを導入。既存の外部環境は検証のみ |
| `start.bat install-enhanced` | バージョン固定の分離型拡張 Tsumugi 環境をインストール（既存チェックポイントをオフライン再利用） |
| `start.bat check` | 環境診断（GPU、CUDA 12.6 演算テスト、FFmpeg Shared、FluidSynth、GM SoundFont、自動選択プロファイル） |
| `start.bat --profile stable` | 標準の安定版採譜パイプラインを明示指定 |
| `start.bat --profile vocals` | 第 1 段階の拡張採譜（SheetSage2 ボーカルメロディ融合）を明示指定 |
| `start.bat --profile vocals+defrag` | 第 2 段階の拡張採譜（ボーカル融合 + オフライン Render & Compare 持続音マージ）を明示指定 |
| `start.bat --mode transcribe-cpu` | 採譜を CPU で実行し、カバー生成のみ GPU を使用 |
| `start.bat --batch 2` | 採譜ウィンドウのバッチサイズを設定・保存（`1`–`4`、6 GB VRAM の既定値は安全な `1`） |

---

## Dettato による採譜

基本環境の導入後に `start.bat install-dettato` を実行し、CoverStudio を再起動します。バージョンを固定した [Dettato](https://github.com/kobimusic/dettato) と 4 モデルを Git 管理外の `.dettato` に導入し、ダウンロードした重みを検証します。既存の環境を使う場合は `.venv` と `weights` があるフォルダーを `DETTATO_DIR` に指定するか、CoverStudio と同じ階層に `Dettato` として置きます。外部環境は変更しません。

曲の追加・再採譜時に **Dettato** を選べます。選択はブラウザーに保存され、MIDI を同時に渡すと採譜を省略します。SheetSage の拍と歌唱旋律を使って声部を推定し、Tsumugi 環境の共通 MIDI モデルでコードと調を補います。環境がない場合は画面に表示し、復旧後の生成時に補完します。旧 Dettato プロジェクトは更新前に `source.before_dettato_upgrade.mid` を保存し、既存のテイクを維持します。

## 採譜プロファイルの自動選択

`start.bat` の既定値 `auto` では、ローカル環境の準備状況に応じて最適なプロファイルが自動選択されます。

| プロファイル | 内容 | 必要条件 |
| --- | --- | --- |
| **`vocals+defrag`** | ボーカルメロディ融合 ＋ FluidSynth Render & Compare 持続音マージ | 拡張採譜環境 ＋ `fluidsynth` ＋ ローカル汎用 GM `.sf2`（*MuseScore General* や *Timbres of Heaven* など。ピアノ単体 `.sf2` は自動除外） |
| **`vocals`** | SheetSage2 ボーカルメロディ融合（`low_vram_mode=True`） | 拡張採譜環境（`start.bat install-enhanced`） |
| **`stable`** | 上流標準のステム分離採譜パイプライン | 基本環境（`start.bat install`） |

> 補足：Web UI で選択するピアノ試聴用 SoundFont（例：グランドピアノ専用 `.sf2`）と、`vocals+defrag` で使用する汎用 GM SoundFont は完全に独立して管理されます。

---

## ディレクトリ構成

```text
CoverStudio/
├── start.bat                       # Windows 統合ランチャー（起動 / 導入 / 診断）
├── windows_cover_studio.py         # 環境管理・診断・起動スクリプト
├── enhanced_transcription.py       # 分離型拡張 Tsumugi 導入・ローカル資産探索
├── README.md                       # 英語ドキュメント（既定）
├── README_zh.md                    # 簡体字中国語ドキュメント
├── README_ja.md                    # 日本語ドキュメント
├── .github/workflows/              # GitHub Actions CI（Python テスト / Web ビルド）
└── tsumugi-piano-cover/            # アプリケーション本体
    ├── cover_studio/               # FastAPI API、推論エンジン、FluidSynth/MP3 レンダラ、MIDI 後処理
    ├── piano_ar/                   # 2 段階 Global-Patch + Local-Decoder AR モデル & BeatTokenizer
    ├── piano_cover/                # カバー生成、Arrangement Planner、好みベクトル学習
    ├── piano_perf2score/           # 演奏 MIDI → MusicXML 楽譜化モデル
    ├── piano_score/                # 記号楽譜処理・浄書ユーティリティ
    ├── web/                        # React + TypeScript + Vite フロントエンド（日 / 中 / 英）
    └── tests/                      # Pytest 回帰テストスイート
```

---

## 基盤技術・参考文献・クレジット

CoverStudio は以下のオープンソースプロジェクトおよび学術研究を基盤としています。

| コンポーネント | 上流リポジトリ / 重み | 基盤論文・手法 |
| --- | --- | --- |
| **ピアノカバー生成・楽譜化** | [anime-song/tsumugi-piano-cover](https://github.com/anime-song/tsumugi-piano-cover)（[V2](https://huggingface.co/anime-song/tsumugi-piano-cover-v2) / [V1](https://huggingface.co/anime-song/tsumugi-piano-cover-v1)） | **NotaGen**（*Wang et al., 2025*）に着想を得た Global-Patch + Local-Decoder の 2 段階自己回帰 Transformer に、Arrangement Planner・拍グリッド `OnsetHead`・`piano_perf2score`（Verovio による MusicXML レンダリング）を組み合わせた構成。学習・評価データセットとして PERiScoPe・PiJAMA・Pop2Piano・PIAST・MAESTRO を活用。 |
| **多楽器自動採譜** | [anime-song/tsumugi](https://github.com/anime-song/tsumugi) | **Transkun** の Neural Semi-CRF に基づくイベント単位ピアノ採譜（*Yan, Cwitkowitz & Duan, NeurIPS 2021*）を全有音高楽器へ拡張し、**BS-RoFormer** 6 ステム分離（*Lu et al., ICASSP 2024*）、楽器分類の精緻化、ベロシティ推定、FluidSynth Render & Compare 後処理を統合。 |
| **拍・拍子・主旋律解析** | [anime-song/SheetSage2-Refined](https://github.com/anime-song/SheetSage2-Refined)（[HF](https://huggingface.co/anime-song/SheetSage2-Refined)） | 自己教師あり音楽表現モデル **MERT**（*Li et al., ICLR 2024*）上でデコーダレスの `HeadBeats` / `HeadMelody` を構築し、**Sheet Sage**（*Donahue, Thickstun & Liang, ISMIR 2022*）を発展。 |

---

## 開発とテスト

```powershell
# Python 回帰テスト一式を実行
Push-Location tsumugi-piano-cover
.\.venv\Scripts\python.exe -m compileall -q cover_studio piano_ar piano_cover piano_perf2score piano_score
.\.venv\Scripts\python.exe -m pytest -q tests
Pop-Location

# React / TypeScript フロントエンドを再ビルド（tsumugi-piano-cover/cover_studio/static へ出力）
Push-Location tsumugi-piano-cover\web
npm ci
npm run build
Pop-Location
```

---

## ライセンス

- **ソースコード**：**MIT License** の下で公開されています（詳細は [tsumugi-piano-cover/LICENSE](tsumugi-piano-cover/LICENSE) を参照）。
- **学習済みモデルの重み**：上流チェックポイント（`tsumugi-piano-cover-v1/v2`、`SheetSage2-Refined` など）は各著者により **CC BY-NC 4.0**（非商用）で公開されています。利用・再配布の際は上流ライセンスに従ってください。
