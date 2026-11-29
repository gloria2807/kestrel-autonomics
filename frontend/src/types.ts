export type Geom = {
  name: string;
  type: number; // 1 hfield, 2 sphere, 3 capsule, 5 cylinder, 6 box
  size: number[];
  body: number; // -1 world
  pos: number[];
  quat: number[]; // w x y z
  rgba: number[];
};

export type SceneDesc = {
  bodies: string[];
  geoms: Geom[];
  hfield: { center: number[]; rx: number; ry: number; nrow: number; ncol: number; max: number; data: number[] };
};

export type Telemetry = {
  t: number;
  tilt: number;
  height: number;
  x: number;
  vx: number;
  push: number[];
  feet: number[];
  residual: number;
};

export type Metrics = {
  passed: boolean;
  failure_reason: string | null;
  fell: boolean;
  fall_time_s: number | null;
  fall_cause: string | null;
  distance_m: number;
  task_complete: boolean;
  recovered: boolean;
  recoveries: { push_end_s: number; recovered: boolean; recovery_time_s: number | null; peak_tilt_deg: number }[];
  max_tilt_deg: number;
  mean_tilt_deg: number;
  energy_j: number;
  avg_speed_mps: number;
  [k: string]: unknown;
};

export type Trace = {
  meta: Record<string, unknown>;
  scenario: Record<string, unknown>;
  policy_version: string;
  metrics: Metrics;
  scene: SceneDesc;
  frames: number[][];
  telemetry: Telemetry[];
};

export type KEvent = {
  id: number;
  run_id: string | null;
  ts: number;
  level: string;
  stage: string | null;
  type: string;
  message: string;
  data: any;
};

export type Experiment = {
  id: string;
  run_id: string;
  idx: number;
  kind: string;
  status: string;
  policy_version: string;
  scenario: any;
  description?: string;
  family: string;
  severity: number | null;
  line: string | null;
  decision: any;
  metrics: Metrics | null;
  failure_reason: string | null;
  trace_path: string | null;
  error: string | null;
  wall_s: number | null;
};

export type Run = {
  id: string;
  mode: string;
  status: string;
  stage: string;
  created_at: number;
  finished_at: number | null;
  config: any;
  summary: any;
  error: string | null;
  report_path: string | null;
  counts?: { kind: string; status: string; n: number }[];
  boundaries?: Record<string, any> | null;
  training?: any[];
  verification?: any[];
  live_budget?: any;
};
