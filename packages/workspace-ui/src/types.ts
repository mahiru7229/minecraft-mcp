export interface OperationEvent {
  event_id: string;
  operation_id: string;
  tool: string;
  status: 'queued' | 'running' | 'paused' | 'ok' | 'error' | 'cancelled';
  verification_state?: 'accepted' | 'executed' | 'world_updated' | 'validated' | 'approved';
  timestamp: string;
  duration_ms?: number | null;
  revision_id?: string | null;
  summary: string;
  diff?: Record<string, number> | null;
  artifacts: Array<{
    artifact_id?: string;
    kind: string;
    label: string;
    path: string;
    url?: string;
  }>;
  camera?: Record<string, unknown> | null;
}

export interface DiagnosticItem {
  test_id: string;
  severity: 'ERROR' | 'WARNING' | 'INFO';
  message: string;
  coordinates?: [number, number, number] | null;
}

export interface WorkspaceState {
  server: {
    mc_version?: string;
    pack_format?: string;
    seed?: number;
    dimension?: string;
    ok?: boolean;
  };
  paused: boolean;
  follow_ai: boolean;
  active_blueprint: {
    id: string;
    name: string;
    bounds: { width: number; height: number; depth: number };
    floors: Array<{ id: string; y_floor: number; y_ceiling: number; purpose: string }>;
    rooms: Array<{ id: string; name: string; floor_id: string }>;
    jigsaw_count: number;
    provenance: string;
  } | null;
  blueprints: string[];
  snapshots: Array<{ snapshot_id: string; revision_id: string; label: string }>;
  recent_events: OperationEvent[];
  diagnostics?: DiagnosticItem[];
}

export interface MeshPayload {
  dimensions: { width: number; height: number; depth: number };
  origin: { x: number; y: number; z: number };
  positions: number[];
  normals: number[];
  colors: number[];
  alphas: number[];
  labels: number[];
  vertex_count: number;
}
