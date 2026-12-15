// API (cover_studio/app.py) の型と呼び出し

export type Params = {
  channel: number;
  temperature: number;
  top_p: number;
  source_cfg: number;
  channel_cfg: number;
  onset_bias: number;
  onset_bias_width: number;
  dynamics: number;
  density: number;
  fill: number;
  above: number;
  span: number;
  arrangement: boolean;
  seconds: number | null;
  // 好みのベクトル (Style) の id。あれば演奏者の番号 (channel) の代わりに使う
  style: string | null;
};

export type ModelEntry = {
  id: string;
  label: string;
  kind: "export" | "checkpoint" | "hub";
  spec: string;
  planner: string | null;
  num_channels: number | null;
  tokenizer_type?: "time" | "beat" | null;
};

// cover_studio/app.py の API_VERSION と同じにする (違えばサーバが古い)
export const API_VERSION = 12;

export type SoundFontPreset = { bank: number; preset: number; name: string };
export type SoundFontFile = { path: string; name: string; size: number; folder: string };
export type SoundFontState = {
  available: boolean;
  error: string | null;
  mode: "builtin" | "soundfont";
  path: string | null;
  name: string | null;
  bank: number;
  preset: number;
  preset_name: string | null;
  gain: number;
  reverb: boolean;
  loaded: boolean;
  presets: SoundFontPreset[];
  folders: string[];
  soundfonts: SoundFontFile[];
  version: string;
};

export type Config = {
  models: ModelEntry[];
  // 楽譜化のモデル (先頭が既定)
  score_models: ModelEntry[];
  loaded: string | null;
  device: string;
  tsumugi: boolean;
  dettato: boolean;
  defaults: Params;
  busy: boolean;
  api_version?: number;
};

export type TakeState = "queued" | "running" | "done" | "error" | "cancelled";

export type ContinueFrom = { take: string; seconds: number };

// 後処理で選んだ秒までテイクを切り捨てた記録 (cover_studio/midi_trim.py)
export type TakeTrim = { cut: number; removed: number; created: string };

// 後処理で原曲から頭を補った記録 (cover_studio/midi_splice.py)
export type TakeSplice = { cut: number; added: number; removed: number; created: string };

// 後処理で欠落した延音ペダル (CC64) を補完した記録 (cover_studio/midi_pedal.py)
export type TakePedal = {
  gaps_fixed: number;
  added_events: number;
  coverage_before: number;
  coverage_after: number;
  created: string;
};

export type TakeScore = {
  state: "queued" | "running" | "done" | "error" | "cancelled";
  error: string | null;
  model: { id: string; label: string };
  measures?: number | null;
  created?: string | null;
  job?: string;
  progress?: number | null;
  message?: string;
};

export type Take = {
  id: string;
  number: number;
  name: string;
  created: string;
  state: TakeState;
  error: string | null;
  batch: number;
  batch_index: number;
  favorite: boolean;
  memo: string;
  duration: number | null;
  notes: number | null;
  params: Params;
  model: { id: string; label: string; tokenizer_type?: "time" | "beat" | null };
  seed: number;
  count: number;
  continue_from: ContinueFrom | null;
  trim?: TakeTrim | null;
  splice?: TakeSplice | null;
  pedal?: TakePedal | null;
  score?: TakeScore | null;
  job?: string;
  progress?: number | null;
  message?: string;
};

export type Transcriber = "tsumugi" | "dettato";
export type Transcribe = {
  backend?: Transcriber;
  state: "queued" | "running" | "done" | "error" | "cancelled";
  error: string | null;
  job?: string;
  message?: string;
  log?: string[];
};

export type ProjectDetail = {
  id: string;
  title: string;
  created: string;
  audio: string | null;
  source: { origin: string; created: string; chords?: number; keys?: number; harmony_pending?: boolean } | null;
  transcribe: Transcribe | null;
  takes: Take[];
  busy: boolean;
};

export type ProjectSummary = {
  id: string;
  title: string;
  created: string;
  audio: string | null;
  has_source: boolean;
  transcribe: Transcribe | null;
  takes: number;
  favorites: number;
  busy: boolean;
};

// [onset 秒, 長さ 秒, pitch, velocity, 種類 (groups の番号)]
export type SourceNote = [number, number, number, number, number];
export type SourceView = {
  duration: number;
  groups: string[];
  notes: SourceNote[];
  beats: number[];
  downbeats: number[];
  chords: [number, string][];
};

// [onset 秒, 長さ 秒, pitch, velocity, 鳴り終わり 秒 (ペダルで延びた所まで)]
export type CoverNote = [number, number, number, number, number];
export type CoverView = { duration: number; notes: CoverNote[]; pedals: [number, number][] };

// お気に入りから学習した好みのベクトル (cover_studio/styles.py)。学習したモデルでだけ使える
export type Style = {
  id: string;
  name: string;
  created: string;
  state: "queued" | "running" | "done" | "error" | "cancelled";
  error: string | null;
  model: { id: string; label: string };
  takes: { project: string; take: string }[];
  init: number[];
  used?: number;
  loss_before?: number;
  loss_after?: number;
  distance?: number;
  trained?: string;
  job?: string;
  progress?: number | null;
  message?: string;
  log?: string[];
};

// 全曲のお気に入り (学習に使う候補)
export type FavoriteTake = {
  project: string;
  title: string;
  take: string;
  number: number;
  name: string;
  model: string;
  channel: number;
  style: string | null;
  audio: boolean;
};

export type StylesData = { styles: Style[]; favorites: FavoriteTake[] };

export type LiveStem = { stem: string; duration: number; pos: number; done: boolean };
// 今の段階の進み具合 (ステム分離の "分離し終えた塊 / 全体の塊")
export type LiveProgress = { done: number; total: number };
export type LiveTranscriptionData = {
  seq: number;
  // [id, stem, start 秒, end 秒, pitch, final (0/1)]
  events: [string, string, number, number, number, number][];
  stems: LiveStem[];
  stage: string | null;
  progress: LiveProgress | null;
  active: boolean;
};

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, init);
  if (!res.ok) {
    let message = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") message = body.detail;
    } catch {
      // 本文が JSON でなければ状態の文字列のまま
    }
    throw new ApiError(res.status, message);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

const json = (method: string, body: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

const p = (pid: string) => `/api/projects/${encodeURIComponent(pid)}`;

export const api = {
  config: () => request<Config>("/api/config"),
  unload: () => request<Config>("/api/engine/unload", { method: "POST" }),
  projects: () => request<ProjectSummary[]>("/api/projects"),
  project: (pid: string) => request<ProjectDetail>(p(pid)),
  createProject: (form: FormData) => request<ProjectDetail>("/api/projects", { method: "POST", body: form }),
  renameProject: (pid: string, title: string) => request<ProjectDetail>(p(pid), json("PATCH", { title })),
  deleteProject: (pid: string) => request<void>(p(pid), { method: "DELETE" }),
  transcribe: (pid: string, backend: Transcriber) => request<ProjectDetail>(`${p(pid)}/transcribe?backend=${backend}`, { method: "POST" }),
  transcribeLive: (pid: string, since: number) =>
    request<LiveTranscriptionData>(`${p(pid)}/transcribe/live?since=${since}`),
  uploadSource: (pid: string, file: File) => {
    const form = new FormData();
    form.append("midi", file);
    return request<ProjectDetail>(`${p(pid)}/source`, { method: "PUT", body: form });
  },
  sourceView: (pid: string) => request<SourceView>(`${p(pid)}/source/view`),
  generate: (
    pid: string,
    body: { params: Params; model: string | null; count: number; seed: number | null; continue_from: ContinueFrom | null },
  ) => request<ProjectDetail>(`${p(pid)}/takes`, json("POST", body)),
  updateTake: (pid: string, tid: string, body: Partial<Pick<Take, "name" | "favorite" | "memo">>) =>
    request<Take>(`${p(pid)}/takes/${tid}`, json("PATCH", body)),
  deleteTake: (pid: string, tid: string) => request<void>(`${p(pid)}/takes/${tid}`, { method: "DELETE" }),
  takeView: (pid: string, tid: string) => request<CoverView>(`${p(pid)}/takes/${tid}/view`),
  // 選んだ秒でテイクの MIDI を切り捨てる (終わりの外れた音を捨てる後処理)
  trimTake: (pid: string, tid: string, seconds: number) =>
    request<ProjectDetail>(`${p(pid)}/takes/${tid}/trim`, json("POST", { seconds })),
  undoTrim: (pid: string, tid: string) => request<ProjectDetail>(`${p(pid)}/takes/${tid}/trim/undo`, { method: "POST" }),
  // 選んだ秒より前を原曲 MIDI の音で埋める (モデルが前奏を飛ばしたときの後処理)
  spliceTake: (pid: string, tid: string, seconds: number) =>
    request<ProjectDetail>(`${p(pid)}/takes/${tid}/splice`, json("POST", { seconds })),
  undoSplice: (pid: string, tid: string) =>
    request<ProjectDetail>(`${p(pid)}/takes/${tid}/splice/undo`, { method: "POST" }),
  // 漏れた延音ペダル区間を小節・コード変化に合わせて補完する後処理
  repairPedal: (pid: string, tid: string) =>
    request<ProjectDetail>(`${p(pid)}/takes/${tid}/pedal`, { method: "POST" }),
  undoPedal: (pid: string, tid: string) =>
    request<ProjectDetail>(`${p(pid)}/takes/${tid}/pedal/undo`, { method: "POST" }),
  score: (pid: string, tid: string, model: string | null) =>
    request<ProjectDetail>(`${p(pid)}/takes/${tid}/score`, json("POST", { model })),
  scoreXml: async (pid: string, tid: string) => {
    const res = await fetch(urls.takeScore(pid, tid), { cache: "no-store" });
    if (!res.ok) throw new ApiError(res.status, `${res.status} ${res.statusText}`);
    return res.text();
  },
  styles: () => request<StylesData>("/api/styles"),
  createStyle: (body: { name: string; model: string | null }) => request<Style>("/api/styles", json("POST", body)),
  renameStyle: (sid: string, name: string) => request<Style>(`/api/styles/${sid}`, json("PATCH", { name })),
  deleteStyle: (sid: string) => request<void>(`/api/styles/${sid}`, { method: "DELETE" }),
  cancelJob: (jobId: string) => request<unknown>(`/api/jobs/${jobId}`, { method: "DELETE" }),
  soundfonts: () => request<SoundFontState>("/api/soundfonts"),
  selectSoundFont: (body: {
    mode: "builtin" | "soundfont";
    path?: string | null;
    bank?: number | null;
    preset?: number | null;
    gain?: number | null;
    reverb?: boolean | null;
  }) => request<SoundFontState>("/api/soundfonts/select", json("POST", body)),
  addSoundFontFolder: (path: string) => request<SoundFontState>("/api/soundfonts/folders", json("POST", { path })),
  removeSoundFontFolder: (path: string) =>
    request<SoundFontState>(`/api/soundfonts/folders?path=${encodeURIComponent(path)}`, { method: "DELETE" }),
  browseSoundFont: (kind: "file" | "folder") =>
    request<{ path: string | null }>("/api/soundfonts/browse", json("POST", { kind })),
  wavToMp3: async (wav: Blob): Promise<Blob> => {
    const res = await fetch("/api/audio/mp3", {
      method: "POST",
      headers: { "Content-Type": "audio/wav" },
      body: wav,
    });
    if (!res.ok) {
      let message = `${res.status} ${res.statusText}`;
      try {
        const body = await res.json();
        if (typeof body.detail === "string") message = body.detail;
      } catch {
        // ignore
      }
      throw new ApiError(res.status, message);
    }
    return await res.blob();
  },
};

export const urls = {
  audio: (pid: string) => `${p(pid)}/audio`,
  sourceMidi: (pid: string) => `${p(pid)}/source.mid`,
  sourceRenderWav: (pid: string, sfVersion: string, sourceVersion?: string) =>
    `${p(pid)}/source/render.wav?sf=${encodeURIComponent(sfVersion)}${sourceVersion ? `&v=${encodeURIComponent(sourceVersion)}` : ""}`,
  takeMidi: (pid: string, tid: string) => `${p(pid)}/takes/${tid}/cover.mid`,
  takeRenderWav: (pid: string, tid: string, sfVersion: string, takeVersion?: string, download = false) =>
    `${p(pid)}/takes/${tid}/render.wav?sf=${encodeURIComponent(sfVersion)}${takeVersion ? `&v=${encodeURIComponent(takeVersion)}` : ""}${download ? "&download=1" : ""}`,
  takeRenderMp3: (pid: string, tid: string, sfVersion: string, takeVersion?: string, download = false) =>
    `${p(pid)}/takes/${tid}/render.mp3?sf=${encodeURIComponent(sfVersion)}${takeVersion ? `&v=${encodeURIComponent(takeVersion)}` : ""}${download ? "&download=1" : ""}`,
  takeScore: (pid: string, tid: string) => `${p(pid)}/takes/${tid}/score.musicxml`,
};
