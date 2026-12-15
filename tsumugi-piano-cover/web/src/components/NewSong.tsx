// 新しい曲の追加 (音源だけなら 採譜、MIDI も一緒なら採譜を飛ばす)。曲の一覧と、上の帯から開くダイアログで使う
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { api, type Config, type ProjectSummary, type Transcriber } from "../api";
import { useT } from "../i18n";
import { Icon } from "./Icon";

const AUDIO = /\.(mp3|wav|flac|m4a|ogg|opus|aac)$/i;
const MIDI = /\.(mid|midi)$/i;

const TRANSCRIBER_KEY = "cover-studio:transcriber";

function preferredTranscriber(config: Config): Transcriber {
  try {
    if (config.dettato && localStorage.getItem(TRANSCRIBER_KEY) === "dettato") return "dettato";
  } catch {
    // Private browsing may disable storage.
  }
  return config.tsumugi ? "tsumugi" : "dettato";
}

export function rememberTranscriber(backend: Transcriber) {
  try {
    localStorage.setItem(TRANSCRIBER_KEY, backend);
  } catch {
    // Selection still works for this job.
  }
}

export function TranscriberOptions({ config }: { config: Config }) {
  const t = useT();
  return (
    <>
      <option value="tsumugi" disabled={!config.tsumugi}>Tsumugi</option>
      <option value="dettato" disabled={!config.dettato} title={!config.dettato ? t.dettatoInstall : undefined}>Dettato</option>
    </>
  );
}

export function NewSongForm({ config, onCreated }: { config: Config; onCreated: (pid: string) => void }) {
  const qc = useQueryClient();
  const t = useT();
  const [backend, setBackend] = useState<Transcriber>(() => preferredTranscriber(config));
  const [audio, setAudio] = useState<File | null>(null);
  const [midi, setMidi] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);

  const take = (files: FileList | File[]) => {
    for (const f of Array.from(files)) {
      if (AUDIO.test(f.name)) {
        setAudio(f);
        if (!title) setTitle(f.name.replace(/\.[^.]+$/, ""));
      } else if (MIDI.test(f.name)) {
        setMidi(f);
        if (!title && !audio) setTitle(f.name.replace(/\.[^.]+$/, ""));
      } else setError(t.unsupportedFile(f.name));
    }
  };

  const create = async () => {
    if (!audio && !midi) return;
    setBusy(true);
    setError(null);
    try {
      const form = new FormData();
      if (audio) form.append("audio", audio);
      if (midi) form.append("midi", midi);
      if (!midi) form.append("backend", backend);
      form.append("title", title);
      const detail = await api.createProject(form);
      if (!midi) rememberTranscriber(backend);
      await qc.invalidateQueries({ queryKey: ["projects"] });
      onCreated(detail.id);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <section
        className={`drop ${over ? "over" : ""}`}
        onDragOver={(e) => {
          e.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setOver(false);
          take(e.dataTransfer.files);
        }}
      >
        <div className="drop-main" onClick={() => input.current?.click()}>
          <div className="drop-icon">
            <Icon name="plus" size={26} />
          </div>
          <div>
            <b>{t.newSong}</b>
            <div className="muted small">
              {t.dropHelp}
              {!config.tsumugi && !config.dettato && t.noTsumugi}
            </div>
          </div>
          <input
            ref={input}
            type="file"
            multiple
            hidden
            accept=".mp3,.wav,.flac,.m4a,.ogg,.opus,.aac,.mid,.midi"
            onChange={(e) => {
              if (e.target.files) take(e.target.files);
              e.target.value = "";
            }}
          />
        </div>
        {(audio || midi) && (
          <div className="drop-form">
            <div className="files">
              {audio && (
                <span className="chip">
                  <Icon name="music" size={13} />
                  <span className="chip-name">{audio.name}</span>
                  <button onClick={() => setAudio(null)} aria-label={t.remove}>
                    <Icon name="close" size={12} />
                  </button>
                </span>
              )}
              {midi && (
                <span className="chip">
                  <Icon name="layers" size={13} />
                  <span className="chip-name">{midi.name}</span>
                  <button onClick={() => setMidi(null)} aria-label={t.remove}>
                    <Icon name="close" size={12} />
                  </button>
                </span>
              )}
            </div>
            <input
              className="title-input"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder={t.songTitle}
            />
            {!midi && (
              <label className="small">
                {t.transcriber}{" "}
                <select value={backend} disabled={busy} onChange={(e) => setBackend(e.target.value as Transcriber)}>
                  <TranscriberOptions config={config} />
                </select>
              </label>
            )}
            <button className="btn primary" disabled={busy || (!midi && !config[backend])} onClick={create}>
              {busy ? t.uploading : midi ? t.create : t.createAndTranscribe}
            </button>
          </div>
        )}
      </section>
      {error && (
        <div className="alert" onClick={() => setError(null)}>
          {error}
        </div>
      )}
    </>
  );
}

/** 上の帯の「新しい曲」から開くダイアログ */
export function NewSongDialog({
  config,
  onClose,
  onCreated,
}: {
  config: Config;
  onClose: () => void;
  onCreated: (pid: string) => void;
}) {
  const t = useT();
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal" role="dialog" aria-modal="true" aria-label={t.newSong}>
        <div className="modal-head">
          <b>{t.newSong}</b>
          <button className="icon-btn" onClick={onClose} title={t.close} aria-label={t.close}>
            <Icon name="close" size={16} />
          </button>
        </div>
        <NewSongForm config={config} onCreated={onCreated} />
      </div>
    </div>
  );
}

export function songStatus(p: ProjectSummary, t: ReturnType<typeof useT>): string {
  const state = p.transcribe?.state;
  if (!p.has_source) {
    if (state === "queued") return t.statusQueued;
    if (state === "running") return t.statusRunning;
    if (state === "error") return t.statusFailed;
    return t.statusNoSource;
  }
  const parts = [t.takesCount(p.takes)];
  if (p.favorites) parts.push(`★ ${p.favorites}`);
  if (p.busy) parts.push(t.generatingNow);
  return parts.join(" · ");
}

export function songArt(title: string): React.CSSProperties {
  let h = 0;
  for (const c of title) h = (h * 31 + c.charCodeAt(0)) % 360;
  return { background: `linear-gradient(135deg, hsl(${h} 70% 55%), hsl(${(h + 40) % 360} 75% 35%))` };
}
