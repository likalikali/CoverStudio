// テイクの一覧 (新しい順) と、選んだテイクの詳細
import { useEffect, useState } from "react";
import type { Config, Params, Take } from "../api";
import { progressText, useT } from "../i18n";
import { ALL_SLIDERS, diffChips, formatTime, formatValue, performerText } from "../params";
import { takeLabel } from "./CreatePanel";
import { Icon } from "./Icon";
import { useStyleName } from "./StyleSection";

type CardProps = {
  take: Take;
  defaults: Params;
  selected: boolean;
  playing: boolean;
  continueLabel: string | null;
  onSelect: () => void;
  onPlay: () => void;
  onFavorite: () => void;
  onReuse: () => void;
  onCancel: () => void;
  onDelete: () => void;
};

/** seed から決まる色の組 (テイクの見分け用) */
export function artStyle(take: Take): React.CSSProperties {
  const h = (take.seed * 137 + take.number * 53) % 360;
  return {
    background: `linear-gradient(135deg, hsl(${h} 85% 62%), hsl(${(h + 55) % 360} 80% 45%))`,
  };
}

export function TakeCard(props: CardProps) {
  const { take } = props;
  const t = useT();
  const active = take.state === "queued" || take.state === "running";
  const styleName = useStyleName();
  const chips = diffChips(take.params, props.defaults, t, styleName, take.model.tokenizer_type);
  return (
    <div
      className={`take ${props.selected ? "selected" : ""} ${take.state}`}
      onClick={props.onSelect}
      role="button"
      tabIndex={0}
      onKeyDown={(e) => e.key === "Enter" && props.onSelect()}
    >
      <button
        className="take-art"
        style={artStyle(take)}
        disabled={take.state !== "done"}
        onClick={(e) => {
          e.stopPropagation();
          props.onPlay();
        }}
        title={take.state === "done" ? t.play : undefined}
      >
        {take.state === "done" ? (
          <Icon name={props.playing ? "pause" : "play"} size={20} />
        ) : active ? (
          <span className="spinner" />
        ) : (
          <Icon name="close" size={18} />
        )}
      </button>
      <div className="take-body">
        <div className="take-head">
          <span className="take-name">{takeLabel(take, t)}</span>
          {take.name && <span className="muted small">#{take.number}</span>}
          {take.count > 1 && (
            <span className="muted small" title={t.batchHelp}>
              {take.batch_index + 1}/{take.count}
            </span>
          )}
        </div>
        <div className="chips">
          {props.continueLabel && <span className="chip continue">✂ {props.continueLabel}</span>}
          {chips.length ? (
            chips.map((c) => (
              <span className="chip" key={c}>
                {c}
              </span>
            ))
          ) : (
            <span className="chip plain">{t.defaultSettings}</span>
          )}
        </div>
        {active ? (
          <div className="take-progress">
            <div className="bar">
              <div style={{ width: `${Math.round((take.progress ?? 0) * 100)}%` }} />
            </div>
            <span className="muted small">
              {take.state === "queued" ? t.queued : (progressText(t, take.message) ?? t.generating)}
            </span>
          </div>
        ) : take.state === "done" ? (
          <div className="take-meta muted small">
            {formatTime(take.duration ?? 0)} · {t.notes(take.notes)} · seed {take.seed} · {shortModel(take.model.label)}
          </div>
        ) : (
          <div className="take-meta error small">{take.state === "cancelled" ? t.stopped : take.error}</div>
        )}
      </div>
      <div className="take-actions" onClick={(e) => e.stopPropagation()}>
        {active ? (
          <button className="icon-btn" onClick={props.onCancel} title={t.stop}>
            <Icon name="stop" size={16} />
          </button>
        ) : (
          <>
            <button
              className={`icon-btn star ${take.favorite ? "on" : ""}`}
              onClick={props.onFavorite}
              title={t.favorite}
            >
              <Icon name="star" size={17} filled={take.favorite} />
            </button>
            <button className="icon-btn" onClick={props.onReuse} title={t.reuseHelp}>
              <Icon name="reuse" size={17} />
            </button>
            <button className="icon-btn danger" onClick={props.onDelete} title={t.delete}>
              <Icon name="trash" size={17} />
            </button>
          </>
        )}
      </div>
    </div>
  );
}

export function shortModel(label: string): string {
  return label.replace(/\/best\.pt/, "").replace(/ \(Hugging Face\)$/, "");
}

type DetailProps = {
  take: Take;
  config: Config;
  position: () => number;
  midiUrl: string;
  onRename: (name: string) => void;
  onMemo: (memo: string) => void;
  onFavorite: () => void;
  onReuse: () => void;
  onContinue: (seconds: number) => void;
  // 選んだ秒で後ろを切り捨てる (midi_trim.py)。失敗は呼び出し側の error に出る
  onTrim: (seconds: number) => Promise<void>;
  onUndoTrim: () => void;
  // 選んだ秒より前を原曲で埋める (midi_splice.py)
  onSplice: (seconds: number) => Promise<void>;
  onUndoSplice: () => void;
  // 欠落した延音ペダル区間を補完する (midi_pedal.py)
  onRepairPedal: () => Promise<void>;
  onUndoPedal: () => void;
  onAudioDownload: (format: "wav" | "mp3") => Promise<void>;
  onDelete: () => void;
  // 楽譜化 (原曲の音源のないプロジェクトでは scoreBlocked に理由を入れる)
  scoreModel: string | null;
  scoreBlocked: string | null;
  scoreUrl: string;
  onScoreModel: (id: string) => void;
  onScore: () => void;
  onCancelScore: () => void;
  onOpenScore: () => void;
};

function ScoreSection(props: DetailProps) {
  const { take, config } = props;
  const t = useT();
  const score = take.score;
  const active = score?.state === "queued" || score?.state === "running";
  const done = score?.state === "done";
  const models = config.score_models ?? [];
  const blocked = props.scoreBlocked ?? (models.length ? null : t.noScoreModels);
  return (
    <div className="score-section">
      <div className="score-section-head">
        <Icon name="score" size={16} />
        <b>{t.score}</b>
        {done && <span className="muted small">{t.scoreDone(score.measures ?? null)} · {shortModel(score.model.label)}</span>}
      </div>
      {models.length > 1 && (
        <div className="field">
          <label>{t.scoreModel}</label>
          <select
            value={props.scoreModel ?? models[0].id}
            onChange={(e) => props.onScoreModel(e.target.value)}
            disabled={active}
          >
            {models.map((m) => (
              <option key={m.id} value={m.id}>
                {shortModel(m.label)}
              </option>
            ))}
          </select>
        </div>
      )}
      {active ? (
        <div className="take-progress">
          <div className="bar">
            <div style={{ width: `${Math.round((score.progress ?? 0) * 100)}%` }} />
          </div>
          <span className="muted small">
            {score.state === "queued" ? t.scoreQueued : (progressText(t, score.message) ?? t.scoring)}
          </span>
          {score.job && (
            <button className="icon-btn" onClick={props.onCancelScore} title={t.stop}>
              <Icon name="stop" size={14} />
            </button>
          )}
        </div>
      ) : (
        <div className="detail-actions">
          {done && (
            <>
              <button className="btn primary" onClick={props.onOpenScore}>
                <Icon name="score" size={16} /> {t.openScore}
              </button>
              <a className="btn" href={props.scoreUrl} download>
                <Icon name="download" size={16} /> MusicXML
              </a>
            </>
          )}
          <button
            className={`btn ${done ? "" : "primary"}`}
            disabled={take.state !== "done" || !!blocked}
            onClick={props.onScore}
            title={blocked ?? t.scoreHelp}
          >
            {done ? t.remakeScore : t.makeScore}
          </button>
        </div>
      )}
      {blocked && !done && <div className="muted small">{blocked}</div>}
      {(score?.state === "error" || score?.state === "cancelled") && (
        <div className="error small">{score.state === "cancelled" ? t.stopped : score.error}</div>
      )}
    </div>
  );
}

export function TakeDetail(props: DetailProps) {
  const { take, config } = props;
  const t = useT();
  const [name, setName] = useState(take.name);
  const [memo, setMemo] = useState(take.memo);
  const [renderingFormat, setRenderingFormat] = useState<"wav" | "mp3" | null>(null);
  useEffect(() => {
    setName(take.name);
    setMemo(take.memo);
  }, [take.id, take.name, take.memo]);
  const defaults = config.defaults;
  const styleName = useStyleName();
  const done = take.state === "done";

  return (
    <div className="detail">
      <div className="detail-head">
        <div className="detail-art" style={artStyle(take)} />
        <div className="detail-title">
          <input
            className="name-input"
            value={name}
            placeholder={t.take(take.number)}
            onChange={(e) => setName(e.target.value)}
            onBlur={() => name !== take.name && props.onRename(name)}
            onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()}
          />
          <div className="muted small">
            {new Date(take.created).toLocaleString(t.lang)} · {shortModel(take.model.label)}
          </div>
        </div>
        <button className={`icon-btn star ${take.favorite ? "on" : ""}`} onClick={props.onFavorite} title={t.favorite}>
          <Icon name="star" size={20} filled={take.favorite} />
        </button>
      </div>

      <div className="detail-actions">
        <button className="btn" onClick={props.onReuse}>
          <Icon name="reuse" size={16} /> {t.reuse}
        </button>
        <button
          className="btn"
          disabled={!done}
          onClick={() => props.onContinue(props.position())}
          title={t.continueHereHelp}
        >
          <Icon name="scissors" size={16} /> {t.continueHere}
        </button>
        <button
          className="btn"
          disabled={!done}
          onClick={() => {
            const seconds = Math.max(0, Math.round(props.position() * 100) / 100);
            if (confirm(t.confirmTrim(formatTime(seconds)))) void props.onTrim(seconds);
          }}
          title={t.trimHereHelp}
        >
          <Icon name="close" size={16} /> {t.trimHere}
        </button>
        <button
          className="btn"
          disabled={!done}
          onClick={() => {
            const seconds = Math.max(0, Math.round(props.position() * 100) / 100);
            if (confirm(t.confirmSplice(formatTime(seconds)))) void props.onSplice(seconds);
          }}
          title={t.spliceHereHelp}
        >
          <Icon name="layers" size={16} /> {t.spliceHere}
        </button>
        <button
          className="btn"
          disabled={!done}
          onClick={() => {
            if (confirm(t.confirmRepairPedal)) void props.onRepairPedal();
          }}
          title={t.repairPedalHelp}
        >
          <Icon name="pedal" size={16} /> {t.repairPedal}
        </button>
        <a className={`btn ${done ? "" : "disabled"}`} href={done ? props.midiUrl : undefined} download>
          <Icon name="download" size={16} /> MIDI
        </a>
        <button
          className="btn"
          disabled={!done || renderingFormat !== null}
          onClick={async () => {
            setRenderingFormat("wav");
            try {
              await props.onAudioDownload("wav");
            } finally {
              setRenderingFormat(null);
            }
          }}
          title={t.wavHelp}
        >
          <Icon name="download" size={16} /> {renderingFormat === "wav" ? t.wavRendering : t.wav}
        </button>
        <button
          className="btn"
          disabled={!done || renderingFormat !== null}
          onClick={async () => {
            setRenderingFormat("mp3");
            try {
              await props.onAudioDownload("mp3");
            } finally {
              setRenderingFormat(null);
            }
          }}
          title={t.mp3Help}
        >
          <Icon name="download" size={16} /> {renderingFormat === "mp3" ? t.mp3Rendering : t.mp3}
        </button>
        <button className="btn danger" onClick={props.onDelete} title={t.delete}>
          <Icon name="trash" size={16} />
        </button>
      </div>

      {(take.trim || take.splice || take.pedal) && (
        <div className="trim-note small">
          {take.pedal && (
            <>
              <span className="muted">
                {t.pedalInfo(take.pedal.gaps_fixed, take.pedal.coverage_before, take.pedal.coverage_after)}
              </span>
              <button className="link" onClick={props.onUndoPedal} title={t.undoPedalHelp}>
                {t.undoPedal}
              </button>
            </>
          )}
          {take.splice && (
            <>
              <span className="muted">{t.spliceInfo(formatTime(take.splice.cut), take.splice.added)}</span>
              <button className="link" onClick={props.onUndoSplice} title={t.undoSpliceHelp}>
                {t.undoSplice}
              </button>
            </>
          )}
          {take.trim && (
            <>
              <span className="muted">{t.trimInfo(formatTime(take.trim.cut), take.trim.removed)}</span>
              <button className="link" onClick={props.onUndoTrim} title={t.undoTrimHelp}>
                {t.undoTrim}
              </button>
            </>
          )}
        </div>
      )}

      <ScoreSection {...props} />

      <table className="params">
        <tbody>
          <tr>
            <th>{t.seed}</th>
            <td className="mono">{take.seed}</td>
          </tr>
          <tr>
            <th>{t.length}</th>
            <td>{take.params.seconds == null ? t.fullLength : t.chipSeconds(take.params.seconds)}</td>
          </tr>
          <tr className={take.params.channel || take.params.style ? "changed" : ""}>
            <th>{t.performer}</th>
            <td>{performerText(take.params, t, styleName)}</td>
          </tr>
          {ALL_SLIDERS.map((def) => {
            const value = take.params[def.key];
            const changed = Math.abs(value - defaults[def.key]) > 1e-9;
            const off =
              (def.key === "channel_cfg" && !take.params.channel && !take.params.style) ||
              (!take.params.arrangement && ["fill", "above", "span"].includes(def.key));
            return (
              <tr key={def.key} className={`${changed ? "changed" : ""} ${off ? "off" : ""}`}>
                <th>{t.params[def.key].label}</th>
                <td className="mono">
                  {formatValue(value, def.step)}
                  {changed && <span className="muted"> {t.defaultValue(formatValue(defaults[def.key], def.step))}</span>}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>

      <label className="memo">
        <span className="muted small">{t.memo}</span>
        <textarea
          value={memo}
          placeholder={t.memoPlaceholder}
          onChange={(e) => setMemo(e.target.value)}
          onBlur={() => memo !== take.memo && props.onMemo(memo)}
          rows={3}
        />
      </label>
    </div>
  );
}
