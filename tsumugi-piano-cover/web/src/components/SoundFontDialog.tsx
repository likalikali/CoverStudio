// MIDI 播放音色库设置弹窗（内置 Web 钢琴 / 本地 .sf2・.sf3 SoundFont）
import { useEffect, useMemo, useState } from "react";
import { api, type SoundFontState } from "../api";
import { useT } from "../i18n";
import { Icon } from "./Icon";

type Props = {
  state: SoundFontState;
  onChange: (next: SoundFontState) => void;
  onClose: () => void;
};

function formatBytes(bytes: number): string {
  if (bytes >= 1024 ** 3) return `${(bytes / 1024 ** 3).toFixed(2)} GB`;
  if (bytes >= 1024 ** 2) return `${(bytes / 1024 ** 2).toFixed(1)} MB`;
  if (bytes >= 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${bytes} B`;
}

function samePath(a: string | null | undefined, b: string | null | undefined): boolean {
  if (!a || !b) return false;
  return a.replace(/\\/g, "/").toLowerCase() === b.replace(/\\/g, "/").toLowerCase();
}

export function SoundFontDialog({ state, onChange, onClose }: Props) {
  const t = useT();
  const [pathInput, setPathInput] = useState(state.path ?? "");
  const [folderInput, setFolderInput] = useState("");
  const [addingFolder, setAddingFolder] = useState(false);
  const [presetFilter, setPresetFilter] = useState("");
  const [gainDraft, setGainDraft] = useState(state.gain);
  const [busy, setBusy] = useState(false);
  const [browsing, setBrowsing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setPathInput(state.path ?? "");
  }, [state.path]);

  useEffect(() => {
    setGainDraft(state.gain);
  }, [state.gain]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !busy) onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, busy]);

  const runAction = async (fn: () => Promise<SoundFontState>) => {
    setBusy(true);
    setError(null);
    try {
      const next = await fn();
      onChange(next);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const selectBuiltin = () => runAction(() => api.selectSoundFont({ mode: "builtin" }));

  const selectFile = (filePath: string) =>
    runAction(() => api.selectSoundFont({ mode: "soundfont", path: filePath }));

  const browseFile = async () => {
    setBrowsing(true);
    setError(null);
    try {
      const res = await api.browseSoundFont("file");
      if (res.path) {
        setPathInput(res.path);
        await selectFile(res.path);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBrowsing(false);
    }
  };

  const browseFolder = async () => {
    setBrowsing(true);
    setError(null);
    try {
      const res = await api.browseSoundFont("folder");
      if (res.path) {
        await runAction(() => api.addSoundFontFolder(res.path!));
        setAddingFolder(false);
        setFolderInput("");
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBrowsing(false);
    }
  };

  const filteredPresets = useMemo(() => {
    const q = presetFilter.trim().toLowerCase();
    if (!q) return state.presets;
    return state.presets.filter(
      (p) =>
        p.name.toLowerCase().includes(q) ||
        `${p.bank}:${p.preset}`.includes(q) ||
        String(p.preset).includes(q),
    );
  }, [state.presets, presetFilter]);

  const activePresetValue = `${state.bank}:${state.preset}`;
  const presetOptions = useMemo(() => {
    if (filteredPresets.some((p) => `${p.bank}:${p.preset}` === activePresetValue)) return filteredPresets;
    const current = state.presets.find((p) => `${p.bank}:${p.preset}` === activePresetValue);
    return current ? [current, ...filteredPresets] : filteredPresets;
  }, [filteredPresets, state.presets, activePresetValue]);

  const disabled = busy || browsing;

  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && !busy && onClose()}>
      <div className="modal sf-modal" role="dialog" aria-modal="true" aria-label={t.soundfont}>
        <div className="modal-head">
          <div className="sf-head-title">
            <Icon name="soundfont" size={18} />
            <b>{t.soundfont}</b>
            {busy && (
              <span className="sf-loading-badge">
                <span className="spinner small" /> {t.soundfontLoading}
              </span>
            )}
          </div>
          <button className="icon-btn" onClick={onClose} disabled={busy} title={t.close} aria-label={t.close}>
            <Icon name="close" size={16} />
          </button>
        </div>

        {error && (
          <div className="alert" onClick={() => setError(null)}>
            {error}
          </div>
        )}

        {/* 内置钢琴选项 */}
        <button
          type="button"
          className={`sf-option ${state.mode === "builtin" ? "on" : ""}`}
          disabled={disabled}
          onClick={selectBuiltin}
        >
          <div className="sf-option-main">
            <span className="sf-option-name">{t.soundfontBuiltin}</span>
            <span className="muted small">{t.soundfontBuiltinDesc}</span>
          </div>
          {state.mode === "builtin" && (
            <span className="sf-badge">
              <Icon name="check" size={13} /> {t.soundfontActive}
            </span>
          )}
        </button>

        {/* 本地 SoundFont 区域 */}
        <div className="sf-section">
          <div className="sf-section-head">
            <span className="sf-section-title">{t.soundfontLocal}</span>
            {state.mode === "soundfont" && state.loaded && (
              <span className="sf-loaded-dot">{t.soundfontLoaded}</span>
            )}
          </div>

          {!state.available ? (
            <div className="alert">{state.error ?? "FluidSynth unavailable"}</div>
          ) : (
            <>
              {/* 路径输入 + 浏览 */}
              <form
                className="sf-path-row"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (pathInput.trim()) void selectFile(pathInput);
                }}
              >
                <input
                  className="sf-input mono"
                  value={pathInput}
                  onChange={(e) => setPathInput(e.target.value)}
                  placeholder={t.soundfontPathPlaceholder}
                  disabled={disabled}
                />
                <button type="button" className="btn small" disabled={disabled} onClick={browseFile}>
                  <Icon name="folder" size={14} /> {t.soundfontBrowse}
                </button>
                <button type="submit" className="btn small primary" disabled={disabled || !pathInput.trim()}>
                  {t.soundfontApply}
                </button>
              </form>

              {/* 已发现的 SoundFont 列表 */}
              <div className="sf-list">
                {state.soundfonts.length === 0 ? (
                  <div className="muted small sf-empty">{t.soundfontEmpty}</div>
                ) : (
                  state.soundfonts.map((item) => {
                    const active = state.mode === "soundfont" && samePath(state.path, item.path);
                    return (
                      <button
                        type="button"
                        key={item.path}
                        className={`sf-item ${active ? "on" : ""}`}
                        disabled={disabled}
                        title={item.path}
                        onClick={() => void selectFile(item.path)}
                      >
                        <span className="sf-item-name">{item.name}</span>
                        <span className="sf-item-meta mono">{formatBytes(item.size)}</span>
                        {active && (
                          <span className="sf-item-check" aria-label={t.soundfontActive}>
                            <Icon name="check" size={14} />
                          </span>
                        )}
                      </button>
                    );
                  })
                )}
              </div>

              {/* 当前音色库的 Preset / 增益 / 混响设置 */}
              {state.mode === "soundfont" && state.path && (
                <div className="sf-controls">
                  {state.presets.length > 0 && (
                    <div className="sf-control-row">
                      <label className="sf-control-label">{t.soundfontPreset}</label>
                      <div className="sf-preset-box">
                        {state.presets.length > 20 && (
                          <input
                            className="sf-input small"
                            value={presetFilter}
                            onChange={(e) => setPresetFilter(e.target.value)}
                            placeholder={t.soundfontPresetFilter}
                            disabled={disabled}
                          />
                        )}
                        <select
                          className="sf-select"
                          value={activePresetValue}
                          disabled={disabled}
                          onChange={(e) => {
                            const [b, p] = e.target.value.split(":").map(Number);
                            void runAction(() =>
                              api.selectSoundFont({ mode: "soundfont", path: state.path, bank: b, preset: p }),
                            );
                          }}
                        >
                          {presetOptions.map((p) => (
                            <option key={`${p.bank}:${p.preset}`} value={`${p.bank}:${p.preset}`}>
                              {String(p.bank).padStart(3, "0")}:{String(p.preset).padStart(3, "0")} {p.name}
                            </option>
                          ))}
                        </select>
                      </div>
                    </div>
                  )}

                  <div className="sf-control-row sf-tuning-row">
                    <label className="sf-control-label">
                      {t.soundfontGain} <span className="mono">{gainDraft.toFixed(2)}</span>
                    </label>
                    <input
                      type="range"
                      min={0.2}
                      max={1.5}
                      step={0.05}
                      value={gainDraft}
                      disabled={disabled}
                      onChange={(e) => setGainDraft(Number(e.target.value))}
                      onPointerUp={() => {
                        if (Math.abs(gainDraft - state.gain) > 0.001) {
                          void runAction(() =>
                            api.selectSoundFont({ mode: "soundfont", path: state.path, gain: gainDraft }),
                          );
                        }
                      }}
                      onKeyUp={() => {
                        if (Math.abs(gainDraft - state.gain) > 0.001) {
                          void runAction(() =>
                            api.selectSoundFont({ mode: "soundfont", path: state.path, gain: gainDraft }),
                          );
                        }
                      }}
                    />
                    <label className="check sf-reverb-check">
                      <input
                        type="checkbox"
                        checked={state.reverb}
                        disabled={disabled}
                        onChange={(e) =>
                          void runAction(() =>
                            api.selectSoundFont({ mode: "soundfont", path: state.path, reverb: e.target.checked }),
                          )
                        }
                      />
                      {t.soundfontReverb}
                    </label>
                  </div>
                </div>
              )}

              {/* 扫描文件夹管理 */}
              <div className="sf-folders">
                <div className="sf-folders-head">
                  <span className="muted small">{t.soundfontFolders}</span>
                  <div className="sf-folder-actions">
                    <button
                      type="button"
                      className="link small"
                      disabled={disabled}
                      onClick={() => setAddingFolder((v) => !v)}
                    >
                      + {t.soundfontAddFolder}
                    </button>
                    <button type="button" className="link small" disabled={disabled} onClick={browseFolder}>
                      {t.soundfontBrowse}
                    </button>
                  </div>
                </div>
                {state.folders.length > 0 && (
                  <div className="files">
                    {state.folders.map((folder) => (
                      <span key={folder} className="chip sf-folder-chip" title={folder}>
                        <Icon name="folder" size={12} />
                        <span className="chip-name mono">{folder}</span>
                        <button
                          type="button"
                          disabled={disabled}
                          onClick={() => void runAction(() => api.removeSoundFontFolder(folder))}
                          aria-label={t.remove}
                        >
                          <Icon name="close" size={12} />
                        </button>
                      </span>
                    ))}
                  </div>
                )}
                {addingFolder && (
                  <form
                    className="sf-path-row"
                    onSubmit={(e) => {
                      e.preventDefault();
                      if (folderInput.trim()) {
                        void runAction(() => api.addSoundFontFolder(folderInput)).then(() => {
                          setFolderInput("");
                          setAddingFolder(false);
                        });
                      }
                    }}
                  >
                    <input
                      className="sf-input mono small"
                      value={folderInput}
                      onChange={(e) => setFolderInput(e.target.value)}
                      placeholder={t.soundfontFolderPlaceholder}
                      disabled={disabled}
                      autoFocus
                    />
                    <button type="submit" className="btn small" disabled={disabled || !folderInput.trim()}>
                      {t.soundfontApply}
                    </button>
                  </form>
                )}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
