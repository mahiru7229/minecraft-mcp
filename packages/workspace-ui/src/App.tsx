import React, { useEffect, useRef, useState } from 'react';
import {
  Activity,
  Box,
  Compass,
  Eye,
  GitBranch,
  Layers,
  Map,
  Pause,
  Play,
  Square,
  Terminal,
  AlertTriangle,
  CheckCircle2,
  XCircle,
} from 'lucide-react';
import { Viewport3D } from './components/Viewport3D';
import { DiagnosticItem, MeshPayload, OperationEvent, WorkspaceState } from './types';

type TabKey = '3d' | 'floor' | 'terrain' | 'sections' | 'jigsaw' | 'placement';

const TABS: Array<{ key: TabKey; label: string; icon: React.ReactNode }> = [
  { key: '3d', label: '3D Voxel', icon: <Box className="w-3.5 h-3.5" /> },
  { key: 'floor', label: 'Floor SVG', icon: <Layers className="w-3.5 h-3.5" /> },
  { key: 'terrain', label: 'Terrain', icon: <Map className="w-3.5 h-3.5" /> },
  { key: 'sections', label: 'Sections', icon: <Compass className="w-3.5 h-3.5" /> },
  { key: 'jigsaw', label: 'Jigsaw 2x2', icon: <GitBranch className="w-3.5 h-3.5" /> },
  { key: 'placement', label: 'Placement', icon: <Eye className="w-3.5 h-3.5" /> },
];

const MESH_REFRESH_TOOLS = new Set([
  'blueprint_create',
  'blueprint_decompile_nbt',
  'build_apply_ops',
  'build_undo',
  'build_redo',
  'snapshot_manage',
  'repair_auto_bounded',
  'reference_draft_from_brief',
  'test_run',
]);

type ArtifactEntry = { url: string; label: string; tool: string };

function artifactMatchesTab(tab: Exclude<TabKey, '3d'>, entry: ArtifactEntry): boolean {
  const lbl = entry.label.toLowerCase();
  const url = entry.url.toLowerCase();
  if (tab === 'jigsaw') {
    return lbl.includes('jigsaw') || url.includes('jigsaw');
  }
  if (tab === 'placement') {
    return entry.tool === 'placement_test_in_sandbox' || url.includes('placement_');
  }
  if (tab === 'sections') {
    return entry.tool === 'inspect_cross_section' || lbl.includes('section') || lbl.includes('slice') || url.includes('_sec_');
  }
  if (tab === 'terrain') {
    return (
      entry.tool === 'terrain_analyze' ||
      entry.tool === 'biome_inspect_and_test' ||
      entry.tool === 'lighting_inspect' ||
      url.includes('terrain_') ||
      url.includes('biome_map') ||
      url.includes('light_heatmap')
    );
  }
  // floor tab: drawings/elevations/exploded views excluding jigsaw & section cuts
  return (
    (url.includes('drawings_') || lbl.includes('floor') || lbl.includes('elevation') || lbl.includes('exploded')) &&
    !lbl.includes('jigsaw') &&
    !lbl.includes('section')
  );
}

export default function App() {
  const [state, setState] = useState<WorkspaceState | null>(null);
  const [events, setEvents] = useState<OperationEvent[]>([]);
  const [activeTab, setActiveTab] = useState<TabKey>('3d');
  const [layerY, setLayerY] = useState<number>(32);
  const [ghostPct, setGhostPct] = useState<number>(20);
  const [foliageStrip, setFoliageStrip] = useState<boolean>(true);
  const [followAi, setFollowAi] = useState<boolean>(true);
  const [selectedByTab, setSelectedByTab] = useState<Partial<Record<TabKey, string>>>({});
  const [selectedCoord, setSelectedCoord] = useState<[number, number, number] | null>(null);
  const [mesh, setMesh] = useState<MeshPayload | null>(null);
  const [zoom2d, setZoom2d] = useState<number>(1);
  const streamEndRef = useRef<HTMLDivElement | null>(null);
  const followAiRef = useRef<boolean>(true);
  const activeBpIdRef = useRef<string | null>(null);
  const seenEventIdsRef = useRef<Set<string>>(new Set());
  const stateReqIdRef = useRef<number>(0);
  const followReqIdRef = useRef<number>(0);
  const userToggledFollowRef = useRef<boolean>(false);
  const refreshTimerRef = useRef<number | null>(null);

  const diagnostics: DiagnosticItem[] = state?.diagnostics ?? [];

  const rememberEventId = (id: string) => {
    const seen = seenEventIdsRef.current;
    seen.add(id);
    if (seen.size > 500) {
      const oldest = seen.values().next().value;
      if (oldest) seen.delete(oldest);
    }
  };

  const refreshStateAndMesh = async (opts: { syncFollowAi: boolean; syncEvents: boolean }) => {
    const reqId = ++stateReqIdRef.current;
    try {
      const res = await fetch('/api/state');
      if (!res.ok || reqId !== stateReqIdRef.current) return;
      const data: WorkspaceState = await res.json();
      if (reqId !== stateReqIdRef.current) return;
      setState(data);
      if (opts.syncEvents) {
        const recent = data.recent_events || [];
        for (const evt of recent) {
          rememberEventId(evt.event_id);
        }
        setEvents((prev) => {
          const merged = [...recent];
          const known = new Set(recent.map((e) => e.event_id));
          for (const e of prev) {
            if (!known.has(e.event_id)) {
              merged.push(e);
              known.add(e.event_id);
            }
          }
          return merged.slice(-200);
        });
      }
      if (opts.syncFollowAi && !userToggledFollowRef.current) {
        followAiRef.current = data.follow_ai;
        setFollowAi(data.follow_ai);
      }
      if (data.active_blueprint) {
        const bpId = data.active_blueprint.id;
        if (activeBpIdRef.current !== bpId) {
          activeBpIdRef.current = bpId;
          setLayerY(data.active_blueprint.bounds.height);
        }
        const mr = await fetch(`/api/mesh/${encodeURIComponent(bpId)}`);
        if (mr.ok && reqId === stateReqIdRef.current) {
          setMesh(await mr.json());
        }
      }
    } catch {
      // Offline UI preview mode remains usable without daemon
    }
  };

  const toggleFollowAi = async () => {
    userToggledFollowRef.current = true;
    const reqId = ++followReqIdRef.current;
    const next = !followAiRef.current;
    followAiRef.current = next;
    setFollowAi(next);
    try {
      const res = await fetch(`/api/control/follow/${next}`, { method: 'POST' });
      if (res.ok && reqId === followReqIdRef.current) {
        const data = await res.json();
        if (typeof data.follow_ai === 'boolean') {
          followAiRef.current = data.follow_ai;
          setFollowAi(data.follow_ai);
        }
      }
    } catch {
      // Ignore if daemon disconnected
    }
  };

  useEffect(() => {
    followAiRef.current = followAi;
  }, [followAi]);

  useEffect(() => {
    void refreshStateAndMesh({ syncFollowAi: true, syncEvents: true });

    const proto = window.location.protocol === 'https:' ? 'wss' : 'ws';
    const ws = new WebSocket(`${proto}://${window.location.host}/ws/events`);
    ws.onmessage = (msg) => {
      try {
        const evt: OperationEvent = JSON.parse(msg.data);
        if (seenEventIdsRef.current.has(evt.event_id)) return;
        rememberEventId(evt.event_id);
        setEvents((prev) => [...prev.slice(-199), evt]);
        if (followAiRef.current && evt.artifacts?.length) {
          const nextByTab: Partial<Record<TabKey, string>> = {};
          for (const a of evt.artifacts) {
            if (!a.url) continue;
            const entry: ArtifactEntry = { url: a.url, label: a.label, tool: evt.tool };
            for (const tk of ['floor', 'terrain', 'sections', 'jigsaw', 'placement'] as const) {
              if (!nextByTab[tk] && artifactMatchesTab(tk, entry)) {
                nextByTab[tk] = a.url;
              }
            }
          }
          if (Object.keys(nextByTab).length > 0) {
            setSelectedByTab((prev) => ({ ...prev, ...nextByTab }));
          }
        }
        if (evt.status === 'ok' && MESH_REFRESH_TOOLS.has(evt.tool)) {
          if (refreshTimerRef.current !== null) {
            window.clearTimeout(refreshTimerRef.current);
          }
          refreshTimerRef.current = window.setTimeout(() => {
            refreshTimerRef.current = null;
            void refreshStateAndMesh({ syncFollowAi: false, syncEvents: false });
          }, 150);
        }
      } catch {
        // Ignore malformed frame
      }
    };
    return () => {
      if (refreshTimerRef.current !== null) {
        window.clearTimeout(refreshTimerRef.current);
        refreshTimerRef.current = null;
      }
      ws.close();
    };
  }, []);

  useEffect(() => {
    if (followAi) {
      streamEndRef.current?.scrollIntoView({ behavior: 'smooth' });
    }
  }, [events, followAi]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement) return;
      if (['1', '2', '3', '4', '5', '6'].includes(e.key)) {
        setActiveTab(TABS[parseInt(e.key, 10) - 1].key);
      } else if (e.key === '[') {
        setLayerY((y) => Math.max(0, y - 1));
      } else if (e.key === ']') {
        setLayerY((y) => Math.min(128, y + 1));
      } else if (e.key === ' ') {
        e.preventDefault();
        void toggleFollowAi();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  const sendControl = async (action: 'pause' | 'resume' | 'cancel') => {
    try {
      await fetch(`/api/control/${action}`, { method: 'POST' });
      if (action === 'pause') setState((s) => (s ? { ...s, paused: true } : s));
      if (action === 'resume') setState((s) => (s ? { ...s, paused: false } : s));
    } catch {
      // Ignore if daemon disconnected
    }
  };

  const statusBadge = (status: OperationEvent['status']) => {
    if (status === 'ok') return <span className="text-ok flex items-center gap-1"><CheckCircle2 className="w-3 h-3" />OK</span>;
    if (status === 'error') return <span className="text-err flex items-center gap-1"><XCircle className="w-3 h-3" />ERR</span>;
    if (status === 'paused') return <span className="text-warn flex items-center gap-1"><AlertTriangle className="w-3 h-3" />PAUSE</span>;
    return <span className="text-accent flex items-center gap-1"><Activity className="w-3 h-3" />{status.toUpperCase()}</span>;
  };

  const allArtifacts: ArtifactEntry[] = [];
  const seenUrls = new Set<string>();
  for (let i = events.length - 1; i >= 0; i--) {
    const evt = events[i];
    for (const a of evt.artifacts || []) {
      if (!a.url || seenUrls.has(a.url)) continue;
      seenUrls.add(a.url);
      allArtifacts.push({ url: a.url, label: a.label, tool: evt.tool });
    }
  }
  const tabArtifacts = activeTab === '3d' ? [] : allArtifacts.filter((entry) => artifactMatchesTab(activeTab, entry));
  const activeArtifactUrl =
    activeTab === '3d'
      ? undefined
      : (selectedByTab[activeTab] && tabArtifacts.some((a) => a.url === selectedByTab[activeTab])
          ? selectedByTab[activeTab]
          : tabArtifacts[0]?.url);

  return (
    <div className="h-screen w-screen flex flex-col bg-canvas text-fg text-xs select-none">
      {/* Top Status Bar */}
      <header className="h-11 px-3 bg-surface border-b border-border flex items-center justify-between shrink-0">
        <div className="flex items-center gap-3">
          <Box className="w-4 h-4 text-accent" />
          <span className="font-semibold tracking-tight text-sm">MC 26.2-26.4.1 Datapack Builder Workspace</span>
          <span className="px-2 py-0.5 rounded bg-card border border-border font-mono text-[11px] text-muted">
            MC {state?.server.mc_version ?? '26.4.1'} | format {state?.server.pack_format ?? '129.0'} | seed={state?.server.seed ?? '—'}
          </span>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={() => sendControl(state?.paused ? 'resume' : 'pause')}
            className="focus-ring cursor-pointer px-2.5 py-1 rounded border border-border bg-card hover:bg-surface flex items-center gap-1.5 transition-colors"
            title="Pause or Resume AI at step boundary"
          >
            {state?.paused ? <Play className="w-3.5 h-3.5 text-ok" /> : <Pause className="w-3.5 h-3.5 text-warn" />}
            {state?.paused ? 'Resume AI' : 'Pause AI'}
          </button>
          <button
            onClick={() => sendControl('cancel')}
            className="focus-ring cursor-pointer px-2.5 py-1 rounded border border-err/60 bg-card hover:bg-err/20 text-err flex items-center gap-1.5 transition-colors"
            title="Cancel running job"
          >
            <Square className="w-3 h-3" />
            Cancel
          </button>
        </div>
      </header>

      {/* Main 3-Column CAD Workspace */}
      <div className="flex-1 flex min-h-0">
        {/* Left Structure & Snapshot Tree */}
        <aside className="w-56 bg-surface border-r border-border p-2.5 flex flex-col gap-3 overflow-y-auto shrink-0">
          <div>
            <h2 className="text-[11px] font-semibold uppercase tracking-wider text-muted mb-1.5">Active Blueprint</h2>
            {state?.active_blueprint ? (
              <div className="p-2 rounded bg-card border border-border font-mono text-[11px]">
                <div className="text-fg font-semibold">{state.active_blueprint.id}</div>
                <div className="text-muted">
                  {state.active_blueprint.bounds.width}×{state.active_blueprint.bounds.height}×{state.active_blueprint.bounds.depth} | {state.active_blueprint.provenance}
                </div>
                <div className="text-accent mt-1">Jigsaw sockets: {state.active_blueprint.jigsaw_count}</div>
              </div>
            ) : (
              <div className="p-2 rounded bg-card border border-border text-muted">No active blueprint</div>
            )}
          </div>

          <div>
            <h2 className="text-[11px] font-semibold uppercase tracking-wider text-muted mb-1.5">Floors</h2>
            <ul className="space-y-1">
              {(state?.active_blueprint?.floors ?? []).map((fl) => (
                <li key={fl.id}>
                  <button
                    onClick={() => setLayerY(fl.y_ceiling)}
                    className="focus-ring cursor-pointer w-full text-left px-2 py-1 rounded bg-card hover:border-accent border border-transparent font-mono text-[11px] flex justify-between"
                  >
                    <span>{fl.id}</span>
                    <span className="text-muted">Y={fl.y_floor}..{fl.y_ceiling}</span>
                  </button>
                </li>
              ))}
            </ul>
          </div>

          <div>
            <h2 className="text-[11px] font-semibold uppercase tracking-wider text-muted mb-1.5">Snapshots ({state?.snapshots.length ?? 0})</h2>
            <ul className="space-y-1">
              {(state?.snapshots ?? []).map((sn) => (
                <li key={sn.snapshot_id} className="px-2 py-1 rounded bg-card border border-border font-mono text-[10px]">
                  <div className="truncate">{sn.snapshot_id}</div>
                  <div className="text-muted truncate">{sn.revision_id}</div>
                </li>
              ))}
            </ul>
          </div>
        </aside>

        {/* Center Interactive Viewport */}
        <main className="flex-1 flex flex-col min-w-0 bg-canvas">
          <div className="min-h-9 px-2 py-1 bg-surface border-b border-border flex flex-wrap items-center justify-between gap-x-2 gap-y-1 shrink-0">
            <div className="flex flex-wrap items-center gap-1" role="tablist" aria-label="Viewport modes">
              {TABS.map((t, idx) => (
                <button
                  key={t.key}
                  role="tab"
                  aria-selected={activeTab === t.key}
                  onClick={() => setActiveTab(t.key)}
                  className={`focus-ring cursor-pointer px-2 py-0.5 whitespace-nowrap rounded flex items-center gap-1.5 transition-colors ${
                    activeTab === t.key ? 'bg-accent/20 text-accent border border-accent/60' : 'text-muted hover:text-fg border border-transparent'
                  }`}
                >
                  {t.icon}
                  <span>{t.label}</span>
                  <span className="font-mono text-[10px] opacity-60">{idx + 1}</span>
                </button>
              ))}
            </div>
            <div className="flex flex-wrap items-center gap-2.5 font-mono text-[11px]">
              <label className="flex items-center gap-1.5">
                <span className="text-muted">Y:</span>
                <input
                  type="range"
                  min={0}
                  max={mesh?.dimensions.height ?? 64}
                  value={layerY}
                  onChange={(e) => setLayerY(Number(e.target.value))}
                  className="w-20 accent-accent"
                />
                <span className="w-6 text-right">{layerY}</span>
              </label>
              <label className="flex items-center gap-1.5">
                <span className="text-muted">Ghost:</span>
                <input
                  type="range"
                  min={0}
                  max={100}
                  value={ghostPct}
                  onChange={(e) => setGhostPct(Number(e.target.value))}
                  className="w-16 accent-accent"
                />
                <span className="w-7 text-right">{ghostPct}%</span>
              </label>
              <button
                onClick={() => setFoliageStrip((f) => !f)}
                className={`focus-ring cursor-pointer px-2 py-0.5 rounded border ${
                  foliageStrip ? 'border-ok/70 text-ok bg-ok/10' : 'border-border text-muted bg-card'
                }`}
              >
                Foliage Strip: {foliageStrip ? 'ON' : 'OFF'}
              </button>
            </div>
          </div>

          <div className="flex-1 p-2 min-h-0 overflow-hidden">
            {activeTab === '3d' ? (
              <Viewport3D
                mesh={mesh}
                layerY={layerY}
                ghostOpacity={ghostPct / 100}
                foliageStrip={foliageStrip}
                showAiFrustum={true}
              />
            ) : (
              <div className="w-full h-full rounded border border-border bg-card flex flex-col overflow-hidden">
                <div className="px-2 py-1 border-b border-border flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] text-muted">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span>2D Artifact Viewer ({activeTab.toUpperCase()})</span>
                    {tabArtifacts.slice(0, 8).map((a) => (
                      <button
                        key={a.url}
                        onClick={() => setSelectedByTab((prev) => ({ ...prev, [activeTab]: a.url }))}
                        className={`focus-ring cursor-pointer px-1.5 py-0.5 rounded border text-[10px] ${
                          activeArtifactUrl === a.url
                            ? 'border-accent text-accent bg-accent/15'
                            : 'border-border text-muted bg-surface hover:text-fg'
                        }`}
                      >
                        {a.label}
                      </button>
                    ))}
                  </div>
                  <div className="flex items-center gap-2">
                    <button onClick={() => setZoom2d((z) => Math.max(0.5, z - 0.25))} className="focus-ring cursor-pointer px-1.5 rounded bg-surface border border-border">-</button>
                    <span>{Math.round(zoom2d * 100)}%</span>
                    <button onClick={() => setZoom2d((z) => Math.min(3, z + 0.25))} className="focus-ring cursor-pointer px-1.5 rounded bg-surface border border-border">+</button>
                  </div>
                </div>
                <div className="flex-1 overflow-auto flex items-center justify-center p-2">
                  {activeArtifactUrl ? (
                    <img
                      src={activeArtifactUrl}
                      alt={`Generated ${activeTab} artifact`}
                      style={zoom2d === 1 ? undefined : { transform: `scale(${zoom2d})`, transformOrigin: 'center' }}
                      className={
                        zoom2d === 1
                          ? 'max-w-full max-h-full object-contain rounded border border-border'
                          : 'max-w-full rounded border border-border'
                      }
                    />
                  ) : (
                    <div className="text-muted font-mono">No {activeTab.toUpperCase()} artifacts yet. Run the corresponding MCP tool...</div>
                  )}
                </div>
              </div>
            )}
          </div>
        </main>

        {/* Right Inspector & Validation Panel */}
        <aside className="w-64 bg-surface border-l border-border p-2.5 flex flex-col gap-3 overflow-y-auto shrink-0">
          <div>
            <h2 className="text-[11px] font-semibold uppercase tracking-wider text-muted mb-1.5">Inspector</h2>
            <div className="p-2 rounded bg-card border border-border font-mono text-[11px] space-y-1">
              <div>Coord: {selectedCoord ? selectedCoord.join(', ') : 'None'}</div>
              <div>Slice Y: {layerY}</div>
              <div>Foliage Strip: {foliageStrip ? 'Active' : 'Off'}</div>
            </div>
          </div>

          <div>
            <h2 className="text-[11px] font-semibold uppercase tracking-wider text-muted mb-1.5">Validation Diagnostics ({diagnostics.length})</h2>
            {diagnostics.length === 0 ? (
              <div className="p-2 rounded bg-card border border-border text-muted font-mono text-[11px]">
                No diagnostics loaded. Run <span className="text-accent">test_run</span> to populate.
              </div>
            ) : (
              diagnostics.map((d, i) => (
                <button
                  key={i}
                  onClick={() => d.coordinates && setSelectedCoord(d.coordinates)}
                  className="focus-ring cursor-pointer w-full text-left p-2 rounded bg-card border border-border hover:border-err mb-1.5 font-mono text-[11px]"
                >
                  <div className={d.severity === 'ERROR' ? 'text-err' : 'text-warn'}>[{d.severity}] {d.test_id}</div>
                  <div className="text-fg mt-0.5">{d.message}</div>
                </button>
              ))
            )}
          </div>

          <div>
            <h2 className="text-[11px] font-semibold uppercase tracking-wider text-muted mb-1.5">Keyboard</h2>
            <div className="p-2 rounded bg-card border border-border font-mono text-[10px] text-muted space-y-0.5">
              <div>[1-6] Switch viewport tab</div>
              <div>[ / ] Step Layer Y slice</div>
              <div>[Space] Toggle Follow AI</div>
            </div>
          </div>
        </aside>
      </div>

      {/* Bottom Live CLI / MCP Stream */}
      <footer className="h-44 bg-surface border-t border-border flex flex-col shrink-0">
        <div className="h-7 px-3 border-b border-border flex items-center justify-between">
          <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-muted">
            <Terminal className="w-3.5 h-3.5 text-accent" />
            Live CLI / MCP Stream ({events.length})
          </div>
          <button
            onClick={() => void toggleFollowAi()}
            className={`focus-ring cursor-pointer px-2 py-0.5 rounded font-mono text-[10px] border ${
              followAi ? 'border-ok/70 text-ok bg-ok/10' : 'border-border text-muted bg-card'
            }`}
          >
            Follow AI: {followAi ? 'ON' : 'OFF'}
          </button>
        </div>
        <div className="flex-1 overflow-y-auto px-3 py-1 font-mono text-[11px] space-y-0.5 bg-canvas">
          {events.length === 0 ? (
            <div className="text-muted py-2">Listening on /ws/events — run mcbuilder daemon or invoke MCP tools...</div>
          ) : (
            events.map((evt) => (
              <div key={evt.event_id} className="flex items-center gap-3 hover:bg-card/60 px-1 rounded">
                <span className="text-muted w-16 shrink-0">{evt.timestamp.slice(11, 19)}</span>
                <span className="w-16 shrink-0">{statusBadge(evt.status)}</span>
                <span className="text-accent w-48 truncate shrink-0">{evt.tool}</span>
                <span className="text-muted w-16 text-right shrink-0">
                  {evt.duration_ms != null ? `${evt.duration_ms.toFixed(0)}ms` : '—'}
                </span>
                <span className="text-fg truncate">{evt.summary}</span>
              </div>
            ))
          )}
          <div ref={streamEndRef} />
        </div>
      </footer>
    </div>
  );
}
