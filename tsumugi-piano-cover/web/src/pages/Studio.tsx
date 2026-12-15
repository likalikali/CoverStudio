// 1 曲の作業画面: 左で設定して生成し、真ん中でテイクを聴き比べ、右で選んだテイクを見る
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { api, urls, type Config, type ContinueFrom, type CoverNote, type ProjectDetail, type Transcriber, type Take } from "../api";
import { CreatePanel, takeLabel, type Draft } from "../components/CreatePanel";
import { Icon } from "../components/Icon";
import { LiveTranscription } from "../components/LiveTranscription";
import { rememberTranscriber, TranscriberOptions } from "../components/NewSong";
import { PianoRoll } from "../components/PianoRoll";
import { PlayerBar, usePlayerState } from "../components/PlayerBar";
import { ScoreViewer } from "../components/ScoreViewer";
import { TakeCard, TakeDetail } from "../components/Takes";
import { progressText, useT } from "../i18n";
import { formatTime } from "../params";
import { downloadCoverWav, getPlayer, renderCoverWavBlob, type Player } from "../player";

// 「作る」欄の設定は曲をまたいで同じものを使う (別の曲へ移っても、変えた設定のまま続けられる)
const DRAFT_KEY = "cover-studio:draft";
// 楽譜化のモデルの選択も曲をまたいで覚えておく
const SCORE_MODEL_KEY = "cover-studio:score-model";

function loadScoreModel(config: Config): string | null {
  try {
    const id = localStorage.getItem(SCORE_MODEL_KEY);
    return id && (config.score_models ?? []).some((m) => m.id === id) ? id : null;
  } catch {
    return null;
  }
}

// 携帯では 3 つの欄をタブで切り替える。
// 幅のしきい値は styles.css の @media (max-width: 820px) と揃えること
type Tab = "create" | "play" | "detail";
const PHONE_MAX_WIDTH = 820;
const isPhone = () => window.matchMedia(`(max-width: ${PHONE_MAX_WIDTH}px)`).matches;

function loadDraft(pid: string, config: Config): Draft {
  const fallback: Draft = { params: { ...config.defaults }, model: null, count: 2, seedLocked: false, seed: null };
  try {
    // 以前は曲ごとに覚えていたので、共通のものがまだなければその曲のものを使う
    const raw = localStorage.getItem(DRAFT_KEY) ?? localStorage.getItem(`cover-studio:draft:${pid}`);
    const saved = JSON.parse(raw ?? "null");
    if (saved) {
      const draft: Draft = { ...fallback, ...saved, params: { ...config.defaults, ...saved.params } };
      // 覚えていたモデルがもうなければ (消した・別の環境) 既定のモデルにする
      if (draft.model && !config.models.some((m) => m.id === draft.model)) draft.model = null;
      return draft;
    }
  } catch {
    // 保存できない環境 (プライベートモードなど) では毎回既定値から
  }
  return fallback;
}

function saveDraft(draft: Draft) {
  try {
    localStorage.setItem(DRAFT_KEY, JSON.stringify(draft));
  } catch {
    // 覚えておけなくても使える
  }
}

export function Studio({ pid, config, navigate }: { pid: string; config: Config; navigate: (to: string) => void }) {
  const qc = useQueryClient();
  const t = useT();
  const player = usePlayerState(getPlayer());
  const project = useQuery({
    queryKey: ["project", pid],
    queryFn: () => api.project(pid),
    refetchInterval: (q) => (q.state.data?.busy ? 1000 : false),
  });
  const soundfontQuery = useQuery({
    queryKey: ["soundfonts"],
    queryFn: api.soundfonts,
    staleTime: 30_000,
  });
  const soundfont = soundfontQuery.data ?? null;
  const data = project.data;
  const sourceView = useQuery({
    queryKey: ["source-view", pid, data?.source?.created],
    queryFn: () => api.sourceView(pid),
    enabled: !!data?.source,
    staleTime: Infinity,
  });

  const [selected, setSelected] = useState<string | null>(null);
  const [filter, setFilter] = useState<"all" | "favorite">("all");
  const [showSource, setShowSource] = useState(true);
  const [tab, setTab] = useState<Tab>("play");
  // 携帯で巻物をたたむかどうか (広い画面では styles.css がボタンごと隠す)
  const [rollOpen, setRollOpen] = useState(true);
  const [continueFrom, setContinueFrom] = useState<ContinueFrom | null>(null);
  const [draft, setDraftState] = useState<Draft>(() => loadDraft(pid, config));
  const setDraft = (d: Draft) => {
    setDraftState(d);
    saveDraft(d);
  };
  const [error, setError] = useState<string | null>(null);
  const [scoreModel, setScoreModelState] = useState<string | null>(() => loadScoreModel(config));
  const setScoreModel = (id: string) => {
    setScoreModelState(id);
    try {
      localStorage.setItem(SCORE_MODEL_KEY, id);
    } catch {
      // 覚えておけなくても使える
    }
  };
  // 楽譜を開いているテイク
  const [scoreOpen, setScoreOpen] = useState<string | null>(null);

  const takes = data?.takes ?? [];
  const doneTakes = takes.filter((t) => t.state === "done");
  const shown = filter === "favorite" ? takes.filter((t) => t.favorite) : takes;
  const selectedTake = takes.find((t) => t.id === selected) ?? null;

  // まだ何も選んでいなければ、いちばん新しい完成したテイク
  useEffect(() => {
    if ((!selected || !takes.some((t) => t.id === selected)) && doneTakes.length) setSelected(doneTakes[0].id);
  }, [selected, takes, doneTakes]);

  const takeView = useQuery({
    queryKey: ["take-view", pid, selected],
    queryFn: () => api.takeView(pid, selected!),
    enabled: selectedTake?.state === "done",
    staleTime: Infinity,
  });

  // When no finished take is selected, let the same piano player audition the
  // source transcription MIDI instead of leaving the piano channel silent.
  const sourcePlaybackNotes = useMemo<CoverNote[]>(
    () =>
      (sourceView.data?.notes ?? []).map(([onset, duration, pitch, velocity]) => [
        onset,
        duration,
        pitch,
        velocity,
        onset + duration,
      ] as CoverNote),
    [sourceView.data],
  );

  useEffect(() => {
    if (selectedTake?.state === "done" && takeView.data && !takeView.isFetching) {
      player.setNotes(takeView.data.notes);
    } else {
      player.setNotes(sourcePlaybackNotes);
    }
  }, [takeView.data, takeView.isFetching, selectedTake?.id, selectedTake?.state, sourcePlaybackNotes, player]);

  const takeMidiVersion = selectedTake
    ? [
        selectedTake.trim?.created ?? "",
        selectedTake.splice?.created ?? "",
        selectedTake.pedal?.created ?? "",
        selectedTake.notes ?? "",
        selectedTake.duration ?? "",
      ].join("-")
    : "";

  useEffect(() => {
    if (soundfont?.mode === "soundfont" && soundfont.path) {
      const label = soundfont.name ?? t.soundfont;
      if (selectedTake?.state === "done") {
        void player.setCoverAudio(urls.takeRenderWav(pid, selectedTake.id, soundfont.version, takeMidiVersion), label);
      } else if (data?.source) {
        void player.setCoverAudio(urls.sourceRenderWav(pid, soundfont.version, data.source.created), label);
      } else {
        void player.setCoverAudio(null, null);
      }
    } else {
      void player.setCoverAudio(null, null);
    }
  }, [
    pid,
    soundfont?.mode,
    soundfont?.path,
    soundfont?.name,
    soundfont?.version,
    selectedTake?.id,
    selectedTake?.state,
    takeMidiVersion,
    data?.source?.created,
    player,
    t.soundfont,
  ]);

  useEffect(() => {
    void player.setOriginal(data?.audio ? urls.audio(pid) : null);
  }, [pid, data?.audio, player]);

  useEffect(() => {
    player.setExtraDuration(sourceView.data?.duration ?? 0);
  }, [sourceView.data, player]);

  // 曲を離れたら止めて片付ける
  useEffect(
    () => () => {
      player.pause();
      player.setNotes([]);
      void player.setCoverAudio(null, null);
      player.setLoop(null);
      player.seek(0);
      void player.setOriginal(null);
    },
    [pid, player],
  );

  const refresh = (detail?: ProjectDetail) => {
    if (detail) qc.setQueryData(["project", pid], detail);
    else void qc.invalidateQueries({ queryKey: ["project", pid] });
  };
  const run = async (fn: () => Promise<unknown>) => {
    setError(null);
    try {
      await fn();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const generate = useMutation({
    mutationFn: () =>
      api.generate(pid, {
        params: draft.params,
        model: draft.model,
        count: draft.count,
        seed: draft.seedLocked ? draft.seed : null,
        continue_from: continueFrom,
      }),
    onSuccess: (detail) => {
      refresh(detail);
      setContinueFrom(null);
      setError(null);
      // 携帯では、作り始めたら演奏の面へ移して進み具合を見せる
      if (isPhone()) setTab("play");
      void qc.invalidateQueries({ queryKey: ["config"] });
    },
    onError: (e) => setError(e instanceof Error ? e.message : String(e)),
  });

  const updateTake = (take: Take, body: Partial<Pick<Take, "name" | "favorite" | "memo">>) =>
    run(async () => {
      await api.updateTake(pid, take.id, body);
      refresh();
      // お気に入りの数は好みの学習の欄に出る
      if (body.favorite !== undefined) void qc.invalidateQueries({ queryKey: ["styles"] });
    });
  const deleteTake = (take: Take) =>
    run(async () => {
      if (!confirm(t.confirmDeleteTake(takeLabel(take, t)))) return;
      await api.deleteTake(pid, take.id);
      if (selected === take.id) setSelected(null);
      refresh();
      if (take.favorite) void qc.invalidateQueries({ queryKey: ["styles"] });
    });
  const reuse = (take: Take) => {
    setDraft({ ...draft, params: { ...config.defaults, ...take.params }, model: take.model.id, seed: take.seed });
    // 携帯では「作る」が別のタブなので、設定を読み込んだことが見えるように移る
    // (続きを作り直す onContinue も reuse を通るので、ここで一緒に面倒を見る)
    if (isPhone()) setTab("create");
  };
  const playTake = (take: Take) => {
    if (selected === take.id) player.toggle();
    else {
      setSelected(take.id);
      if (!player.playing) player.play();
    }
  };

  // キー操作: Space 再生、← → 5 秒、↑ ↓ テイクを切り替え (位置はそのまま)、L ループ、F お気に入り
  const keys = useRef({ doneTakes, selectedTake });
  keys.current = { doneTakes, selectedTake };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (document.querySelector(".modal-backdrop")) return;
      const target = e.target as HTMLElement;
      if (["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName) && (target as HTMLInputElement).type !== "range")
        return;
      const { doneTakes, selectedTake } = keys.current;
      if (e.code === "Space") {
        e.preventDefault();
        player.toggle();
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        player.seek(player.position() - 5);
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        player.seek(player.position() + 5);
      } else if (e.key === "ArrowUp" || e.key === "ArrowDown") {
        e.preventDefault();
        const i = doneTakes.findIndex((t) => t.id === selectedTake?.id);
        const next = doneTakes[Math.max(0, Math.min(doneTakes.length - 1, i + (e.key === "ArrowUp" ? -1 : 1)))];
        if (next) setSelected(next.id);
      } else if (e.key === "l" || e.key === "L") {
        player.toggleLoop();
      } else if ((e.key === "f" || e.key === "F") && selectedTake) {
        void updateTake(selectedTake, { favorite: !selectedTake.favorite });
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [player, pid]);

  const continueTake = continueFrom ? (takes.find((t) => t.id === continueFrom.take) ?? null) : null;
  const transcribing = data?.transcribe?.state === "running" || data?.transcribe?.state === "queued";
  const disabledReason = !data?.source || transcribing
    ? t.waitForSource
    : !config.models.length
      ? t.noModels
      : null;
  const takeById = useMemo(() => new Map(takes.map((t) => [t.id, t])), [takes]);

  if (project.isError) {
    return (
      <div className="empty-state">
        <p>{(project.error as Error).message}</p>
        <button className="btn" onClick={() => navigate("/")}>
          {t.songs}
        </button>
      </div>
    );
  }
  if (!data) return <div className="empty-state">{t.loading}</div>;

  return (
    <>
      {/* 携帯だけに出る切り替え (広い画面では styles.css が .tabs を隠す) */}
      <nav className="tabs" role="tablist" aria-label={t.viewSwitch}>
        {(
          [
            ["create", t.tabCreate],
            ["play", t.tabPlay],
            ["detail", t.tabDetail],
          ] as [Tab, string][]
        ).map(([id, label]) => (
          <button
            key={id}
            role="tab"
            aria-selected={tab === id}
            className={tab === id ? "on" : ""}
            onClick={() => setTab(id)}
          >
            {label}
            {id === "play" && takes.length > 0 && <span className="count">{takes.length}</span>}
          </button>
        ))}
      </nav>
      <div className="studio" data-tab={tab}>
        <CreatePanel
          config={config}
          draft={draft}
          onChange={setDraft}
          continueFrom={continueFrom}
          continueTake={continueTake}
          onClearContinue={() => setContinueFrom(null)}
          onGenerate={() => generate.mutate()}
          generating={generate.isPending}
          disabled={disabledReason}
        />

        {/* has-roll: 巻物があるときだけ、巻物を固定して一覧だけをスクロールさせる */}
        <section className={`center ${data.source ? "has-roll" : ""}`}>
          <div className="song-head">
            <div className="song-title-block">
              <h1>{data.title}</h1>
              <div className="muted small">
                {data.audio ?? t.noAudio} · {t.sourceMidi}:{" "}
                {data.source ? (data.source.origin === "dettato" ? t.sourceByDettato : data.source.origin === "tsumugi" ? t.sourceByTsumugi : t.sourceUploaded) : t.sourceNotYet}
                {data.source?.origin === "dettato" && !transcribing && (
                  <span> · {data.source.harmony_pending
                    ? t.dettatoPending
                    : data.source.chords === undefined
                      ? t.dettatoUpgrade
                      : t.dettatoStats(data.source.chords, data.source.keys ?? 0)}</span>
                )}
              </div>
            </div>
            <div className="song-actions">
              {data.source && (
                <a className="btn small" href={urls.sourceMidi(pid)} download>
                  <Icon name="download" size={15} /> {t.sourceMidi}
                </a>
              )}
              {data.audio && !transcribing && (config.tsumugi || config.dettato) && (
                <select
                  className="small"
                  aria-label={t.transcriber}
                  value=""
                  disabled={data.busy}
                  onChange={async (e) => {
                    const backend = e.target.value as Transcriber;
                    if (data.source && !window.confirm(t.replaceSource)) return;
                    try {
                      refresh(await api.transcribe(pid, backend));
                      rememberTranscriber(backend);
                    } catch (e) {
                      setError(e instanceof Error ? e.message : String(e));
                    }
                  }}
                >
                  <option value="" disabled>{data.source ? t.retranscribe : t.transcribe}</option>
                  <TranscriberOptions config={config} />
                </select>
              )}
              <SourceUpload pid={pid} onDone={refresh} onError={setError} />
            </div>
          </div>

          {error && (
            <div className="alert" onClick={() => setError(null)}>
              {error}
            </div>
          )}

          {data.source && data.transcribe?.state === "error" && (
            <div className="alert">{t.transcribeFailed} · {data.transcribe.error}</div>
          )}
          {!data.source || transcribing ? (
            <TranscribePanel project={data} pid={pid} player={player} onChange={refresh} />
          ) : (
            <div className={`roll-card ${rollOpen ? "" : "collapsed"}`}>
              <div className="roll-head">
                <span className="roll-title">
                  <span className="roll-title-text">
                    {selectedTake ? takeLabel(selectedTake, t) : t.sourceMidiTitle}
                  </span>
                  <span className="spinner small" style={{ visibility: takeView.isFetching ? "visible" : "hidden" }} />
                </span>
                {/* 携帯だけに出る巻物の開閉 (広い画面では styles.css が隠す) */}
                <button
                  className={`roll-toggle ${rollOpen ? "open" : ""}`}
                  onClick={() => setRollOpen(!rollOpen)}
                  aria-expanded={rollOpen}
                  title={rollOpen ? t.rollCollapse : t.rollExpand}
                >
                  <Icon name="chevron" size={14} />
                  {rollOpen ? t.rollCollapse : t.rollExpand}
                </button>
                <div className="legend">
                  <label className="check">
                    <input type="checkbox" checked={showSource} onChange={(e) => setShowSource(e.target.checked)} />
                    {t.overlaySource}
                  </label>
                  {showSource && (
                    <span className="legend-items">
                      {["--src-melody", "--src-bass", "--src-keys", "--src-guitar", "--src-other"].map((c, i) => (
                        <span key={c}>
                          <i style={{ background: `var(${c})` }} />
                          {t.legend[i]}
                        </span>
                      ))}
                    </span>
                  )}
                </div>
              </div>
              <PianoRoll
                player={player}
                cover={selectedTake?.state === "done" ? (takeView.data ?? null) : null}
                source={sourceView.data ?? null}
                showSource={showSource}
                continueAt={continueFrom?.seconds ?? null}
              />
              <div className="roll-hint muted small">
                <span className="roll-hint-text">{t.rollHint}</span>
                {player.loop && (
                  <>
                    {" · "}
                    <button className="link" onClick={() => player.setLoop(null)}>
                      {t.clearLoop(formatTime(player.loop[0]), formatTime(player.loop[1]))}
                    </button>
                  </>
                )}
              </div>
            </div>
          )}

          {/* 巻物 (ピアノロール) は固定したまま、この下のテイク一覧だけを独立スクロールさせる */}
          <div className="takes-scroll">
            <div className="takes-head">
              <h2>{t.takes}</h2>
              <div className="segmented small">
                <button className={filter === "all" ? "on" : ""} onClick={() => setFilter("all")}>
                  {t.all} {takes.length}
                </button>
                <button className={filter === "favorite" ? "on" : ""} onClick={() => setFilter("favorite")}>
                  ★ {takes.filter((x) => x.favorite).length}
                </button>
              </div>
            </div>
            <div className="takes">
              {shown.length === 0 && (
                <div className="empty-takes muted">
                  {data.source
                    ? filter === "favorite"
                      ? t.noFavorites
                      : t.emptyTakes
                    : t.waitTranscribe}
                </div>
              )}
              {shown.map((take) => {
                const cf = take.continue_from;
                const base = cf ? takeById.get(cf.take) : undefined;
                return (
                  <TakeCard
                    key={take.id}
                    take={take}
                    defaults={config.defaults}
                    selected={take.id === selected}
                    playing={take.id === selected && player.playing}
                    continueLabel={cf ? t.continueChip(base ? takeLabel(base, t) : cf.take, formatTime(cf.seconds)) : null}
                    onSelect={() => {
                      setSelected(take.id);
                      // 携帯では選んだら詳細へ (広い画面ではタブ自体が出ないので何も変わらない)
                      if (isPhone()) setTab("detail");
                    }}
                    onPlay={() => playTake(take)}
                    onFavorite={() => updateTake(take, { favorite: !take.favorite })}
                    onReuse={() => reuse(take)}
                    onCancel={() => take.job && run(async () => (await api.cancelJob(take.job!), refresh()))}
                    onDelete={() => deleteTake(take)}
                  />
                );
              })}
            </div>
          </div>
        </section>

        <aside className="right">
          {selectedTake ? (
            <TakeDetail
              take={selectedTake}
              config={config}
              position={() => (player.loopOn && player.loop ? player.loop[0] : player.position())}
              midiUrl={urls.takeMidi(pid, selectedTake.id)}
              onRename={(name) => updateTake(selectedTake, { name })}
              onMemo={(memo) => updateTake(selectedTake, { memo })}
              onFavorite={() => updateTake(selectedTake, { favorite: !selectedTake.favorite })}
              onReuse={() => reuse(selectedTake)}
              onContinue={(seconds) => {
                setContinueFrom({ take: selectedTake.id, seconds: Math.round(seconds * 100) / 100 });
                reuse(selectedTake);
              }}
              onTrim={(seconds) =>
                run(async () => {
                  // 切り捨てたら巻物とプレーヤーも新しい音にする (takeView は無限に cache されるので明示的に無効化)
                  refresh(await api.trimTake(pid, selectedTake.id, seconds));
                  await qc.invalidateQueries({ queryKey: ["take-view", pid, selectedTake.id] });
                })
              }
              onUndoTrim={() =>
                run(async () => {
                  refresh(await api.undoTrim(pid, selectedTake.id));
                  await qc.invalidateQueries({ queryKey: ["take-view", pid, selectedTake.id] });
                })
              }
              onSplice={(seconds) =>
                run(async () => {
                  // 補ったら巻物とプレーヤーも新しい音にする
                  refresh(await api.spliceTake(pid, selectedTake.id, seconds));
                  await qc.invalidateQueries({ queryKey: ["take-view", pid, selectedTake.id] });
                })
              }
              onUndoSplice={() =>
                run(async () => {
                  refresh(await api.undoSplice(pid, selectedTake.id));
                  await qc.invalidateQueries({ queryKey: ["take-view", pid, selectedTake.id] });
                })
              }
              onRepairPedal={() =>
                run(async () => {
                  refresh(await api.repairPedal(pid, selectedTake.id));
                  await qc.invalidateQueries({ queryKey: ["take-view", pid, selectedTake.id] });
                })
              }
              onUndoPedal={() =>
                run(async () => {
                  refresh(await api.undoPedal(pid, selectedTake.id));
                  await qc.invalidateQueries({ queryKey: ["take-view", pid, selectedTake.id] });
                })
              }
              onAudioDownload={(format) =>
                run(async () => {
                  const filename = `${data.title}_${takeLabel(selectedTake, t)}.${format}`;
                  const triggerDownload = (blob: Blob) => {
                    const blobUrl = URL.createObjectURL(blob);
                    const a = document.createElement("a");
                    a.href = blobUrl;
                    a.download = filename;
                    document.body.appendChild(a);
                    a.click();
                    a.remove();
                    window.setTimeout(() => URL.revokeObjectURL(blobUrl), 1000);
                  };
                  if (soundfont?.mode === "soundfont" && soundfont.path) {
                    const url =
                      format === "mp3"
                        ? urls.takeRenderMp3(pid, selectedTake.id, soundfont.version, takeMidiVersion, true)
                        : urls.takeRenderWav(pid, selectedTake.id, soundfont.version, takeMidiVersion, true);
                    const res = await fetch(url);
                    if (!res.ok) {
                      let msg = `${res.status} ${res.statusText}`;
                      try {
                        const body = await res.json();
                        if (typeof body.detail === "string") msg = body.detail;
                      } catch {
                        // ignore
                      }
                      throw new Error(msg);
                    }
                    triggerDownload(await res.blob());
                    return;
                  }
                  const view = takeView.data ?? (await api.takeView(pid, selectedTake.id));
                  if (format === "mp3") {
                    const wavBlob = await renderCoverWavBlob(view.notes);
                    const mp3Blob = await api.wavToMp3(wavBlob);
                    triggerDownload(mp3Blob);
                  } else {
                    await downloadCoverWav(view.notes, filename);
                  }
                })
              }
              onDelete={() => deleteTake(selectedTake)}
              scoreModel={scoreModel}
              scoreBlocked={data.audio ? null : t.scoreNeedsAudio}
              scoreUrl={urls.takeScore(pid, selectedTake.id)}
              onScoreModel={setScoreModel}
              onScore={() => run(async () => refresh(await api.score(pid, selectedTake.id, scoreModel)))}
              onCancelScore={() =>
                selectedTake.score?.job && run(async () => (await api.cancelJob(selectedTake.score!.job!), refresh()))
              }
              onOpenScore={() => setScoreOpen(selectedTake.id)}
            />
          ) : (
            <div className="detail empty muted">{t.selectTakeHint}</div>
          )}
        </aside>
      </div>
      {scoreOpen && takeById.get(scoreOpen)?.score?.state === "done" && (
        <ScoreViewer
          pid={pid}
          tid={scoreOpen}
          version={takeById.get(scoreOpen)!.score!.created}
          title={`${data.title} — ${takeLabel(takeById.get(scoreOpen)!, t)}`}
          onClose={() => setScoreOpen(null)}
        />
      )}
      <PlayerBar
        player={player}
        title={selectedTake ? `${takeLabel(selectedTake, t)} — ${data.title}` : data.title}
        subtitle={
          player.originalLoading
            ? t.loadingAudio
            : selectedTake
              ? `seed ${selectedTake.seed}`
              : data.source
                ? t.sourceMidi
                : data.audio
                  ? t.original
                  : t.chooseTake
        }
        soundfont={soundfont}
        onSoundFontChange={(next) => qc.setQueryData(["soundfonts"], next)}
      />
    </>
  );
}

function SourceUpload({
  pid,
  onDone,
  onError,
}: {
  pid: string;
  onDone: (d: ProjectDetail) => void;
  onError: (m: string) => void;
}) {
  const t = useT();
  const input = useRef<HTMLInputElement>(null);
  return (
    <>
      <button className="btn small" onClick={() => input.current?.click()} title={t.replaceMidiHelp}>
        <Icon name="layers" size={15} /> {t.replaceMidi}
      </button>
      <input
        ref={input}
        type="file"
        accept=".mid,.midi"
        hidden
        onChange={async (e) => {
          const file = e.target.files?.[0];
          e.target.value = "";
          if (!file) return;
          try {
            onDone(await api.uploadSource(pid, file));
          } catch (err) {
            onError(err instanceof Error ? err.message : String(err));
          }
        }}
      />
    </>
  );
}

function TranscribePanel({
  project,
  pid,
  player,
  onChange,
}: {
  project: ProjectDetail;
  pid: string;
  player: Player;
  onChange: (d?: ProjectDetail) => void;
}) {
  const t = useT();
  const tr = project.transcribe;
  const dettato = tr?.backend === "dettato";
  const active = tr?.state === "queued" || tr?.state === "running";
  const logRef = useRef<HTMLPreElement>(null);
  useEffect(() => {
    logRef.current?.scrollTo(0, logRef.current.scrollHeight);
  }, [tr?.log?.length]);
  return (
    <div className="transcribe">
      <div className="transcribe-head">
        {active ? <span className="spinner" /> : <Icon name="music" size={22} />}
        <div>
          <b>
            {active
              ? tr?.state === "queued"
                ? t.transcribeQueued
                : dettato ? t.dettatoRunning : t.transcribeRunning
              : tr?.state === "error"
                ? t.transcribeFailed
                : tr?.state === "cancelled"
                  ? t.transcribeCancelled
                  : t.transcribeNone}
          </b>
          <div className="muted small">
            {active
              ? dettato ? t.dettatoSteps : t.transcribeSteps
              : (tr?.error ?? t.transcribeHint)}
          </div>
        </div>
        <div className="grow" />
        {active && tr?.job ? (
          <button className="btn" onClick={async () => (await api.cancelJob(tr.job!), onChange())}>
            <Icon name="stop" size={14} /> {t.stop}
          </button>
        ) : null}
      </div>
      {tr?.message && active && !tr.message.startsWith("@@") && <div className="transcribe-msg mono small">{progressText(t, tr.message)}</div>}
      {!dettato && tr?.job && <LiveTranscription pid={pid} player={player} active={active} />}
      {tr?.log && tr.log.length > 0 && (
        <details className="log-box" open={tr.state === "error"}>
          <summary className="muted small">{t.showLog}</summary>
          <pre className="log" ref={logRef}>
            {tr.log.filter((line) => !line.startsWith("@@")).join("\n")}
          </pre>
        </details>
      )}
    </div>
  );
}
