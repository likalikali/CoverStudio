# 可选增强转录

普通 `02_start_gpu.bat` 保持原有转录环境和算法。新增入口：

1. `09_install_enhanced.bat`：安装独立环境（首次需要联网和额外磁盘空间）。
2. `10_start_enhanced.bat`：使用增强人声融合启动。先关闭已有服务，两个入口使用同一端口。
3. 恢复普通模式：关闭服务，再运行 `02_start_gpu.bat`。

增强模式只对新发起的音频转录生效；已有源 MIDI、生成结果和 SheetSage 缓存不会被批量重做。对照试听时，请将同一音频分别导入两个新项目，并保持模型、生成参数一致。

## 本次接入

- 固定 Tsumugi `f97690a37ee22d6bad0074bd0723cf6587758002` 和 SheetSage2-Refined `edb9e7562be134aac92d1eadf5bfe868453d9386`（0.5.2）。
- 新环境位于 `tsumugi-piano-cover/.tsumugi/enhanced-f97690a`；保留稳定环境及其 CUDA 12.6 适配。
- 安装和增强启动时，将稳定环境中已有的 checkpoints / beat_chord_checkpoints 模型复制到增强环境，避免重复联网下载；不会覆盖增强环境的已有非空模型。
- 增强模式使用 `vocal_melody_source=sheetsage2` 和 `low_vram_mode=True`。节奏量化、持续音合并、音色反馈和力度/混音反馈均显式关闭，便于先评估人声融合的净收益。
- 稳定模式显式使用旧人声算法，也兼容不提供新参数的旧 Tsumugi。
- 增强融合失败时拒绝安装输出 MIDI，日志会提示原因；可改用普通启动重试。
- 兼容新版 GM 乐器名，保留 melody/vocal_harmony 角色和原有类别；混合轨和未知自定义名称仍为 other。`piano_cover/gm_classes.json` 来自 Tsumugi 的 MIT 授权 instrument_merge.json。
- 项目的 source 元数据记录 `transcription_profile`，便于区分对照样本。

命令行也可使用：

```powershell
py -3.12 windows_cover_studio.py install-enhanced
py -3.12 windows_cover_studio.py start --mode gpu --profile vocals
```

直接运行服务时需同时指定增强目录、其 Python 和 `--tsumugi-profile vocals`。仅传 profile 不会自动安装或升级运行时。

依赖与 CUDA 自检通过不等于真实歌曲音质提升。首次转录还可能需要下载模型；建议先用一个短片段检查完整流程，再对比完整歌曲。纯器乐或没有可用 vocals stem 的素材可使用稳定模式。
