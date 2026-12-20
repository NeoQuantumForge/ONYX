import { create } from "zustand";
import type { MetricWireSeries, ProvenanceMode, ResourceSnapshot } from "../types/api";

export const MAX_METRIC_POINTS = 300;

export function appendMetricPoints(
  existing: [string, number][],
  incoming: [string, number][],
  maxPoints: number = MAX_METRIC_POINTS
): [string, number][] {
  if (incoming.length === 0) return existing;
  const byTs = new Map<string, number>();
  for (const [ts, val] of existing) {
    byTs.set(ts, val);
  }
  for (const [ts, val] of incoming) {
    byTs.set(ts, val);
  }
  const result = Array.from(byTs.entries()).sort((a, b) => a[0].localeCompare(b[0]));
  return result.length > maxPoints ? result.slice(result.length - maxPoints) : result;
}

export interface SeriesMetadata {
  unit: string;
  mode: ProvenanceMode;
  source: string;
}

export interface MetricsStoreState {
  cpuSeries: [string, number][];
  ramAvailableMibSeries: [string, number][];
  seriesByMetric: Record<string, [string, number][]>;
  seriesBySubject: Record<string, [string, number][]>;
  seriesMeta: Record<string, SeriesMetadata>;
  seedFromResourceSnapshot: (snapshot: ResourceSnapshot) => void;
  seedMetricSeries: (
    metric: string,
    points: [string, number][],
    meta?: Partial<SeriesMetadata>
  ) => void;
  ingestMetrics: (series: MetricWireSeries[]) => {
    latestCpuPercent: number | null;
    latestRamAvailableBytes: number | null;
  };
  reset: () => void;
}

export const useMetricsStore = create<MetricsStoreState>((set) => ({
  cpuSeries: [],
  ramAvailableMibSeries: [],
  seriesByMetric: {},
  seriesBySubject: {},
  seriesMeta: {},

  seedFromResourceSnapshot: (snapshot) => {
    const ramMib = Math.round((snapshot.ram_available_bytes / (1024 * 1024)) * 10) / 10;
    set((state) => ({
      cpuSeries: appendMetricPoints(state.cpuSeries, [[snapshot.timestamp, snapshot.cpu_percent]]),
      ramAvailableMibSeries: appendMetricPoints(state.ramAvailableMibSeries, [
        [snapshot.timestamp, ramMib],
      ]),
      seriesMeta: {
        ...state.seriesMeta,
        host_cpu_percent: {
          unit: "%",
          mode: snapshot.mode,
          source: snapshot.source,
        },
        host_ram_available_mib: {
          unit: "MiB",
          mode: snapshot.mode,
          source: snapshot.source,
        },
      },
    }));
  },

  seedMetricSeries: (metric, points, meta) => {
    if (points.length === 0) return;
    set((state) => ({
      seriesByMetric: {
        ...state.seriesByMetric,
        [metric]: appendMetricPoints(state.seriesByMetric[metric] ?? [], points),
      },
      seriesMeta: {
        ...state.seriesMeta,
        [metric]: {
          unit: meta?.unit ?? state.seriesMeta[metric]?.unit ?? "",
          mode: meta?.mode ?? state.seriesMeta[metric]?.mode ?? "real",
          source: meta?.source ?? state.seriesMeta[metric]?.source ?? `metric:${metric}`,
        },
      },
    }));
  },

  ingestMetrics: (series) => {
    let latestCpuPercent: number | null = null;
    let latestRamAvailableBytes: number | null = null;

    set((state) => {
      let cpuSeries = state.cpuSeries;
      let ramSeries = state.ramAvailableMibSeries;
      const seriesByMetric = { ...state.seriesByMetric };
      const seriesBySubject = { ...state.seriesBySubject };
      const seriesMeta = { ...state.seriesMeta };

      for (const item of series) {
        if (item.points.length === 0) continue;
        seriesMeta[item.metric] = {
          unit: item.unit,
          mode: item.mode,
          source: item.metric.startsWith("host_") ? "monitor:psutil" : `metric:${item.metric}`,
        };
        seriesByMetric[item.metric] = appendMetricPoints(
          seriesByMetric[item.metric] ?? [],
          item.points
        );
        const subjId = item.subject?.node_id ?? item.subject?.link_id ?? "global";
        const subjKey = `${item.metric}::${subjId}`;
        seriesBySubject[subjKey] = appendMetricPoints(
          seriesBySubject[subjKey] ?? [],
          item.points
        );
        const latestVal = item.points[item.points.length - 1][1];
        if (item.metric === "host_cpu_percent") {
          cpuSeries = appendMetricPoints(cpuSeries, item.points);
          latestCpuPercent = latestVal;
        } else if (item.metric === "host_ram_available_mib") {
          ramSeries = appendMetricPoints(ramSeries, item.points);
          latestRamAvailableBytes = Math.round(latestVal * 1024 * 1024);
        }
      }

      return {
        cpuSeries,
        ramAvailableMibSeries: ramSeries,
        seriesByMetric,
        seriesBySubject,
        seriesMeta,
      };
    });

    return { latestCpuPercent, latestRamAvailableBytes };
  },

  reset: () =>
    set({
      cpuSeries: [],
      ramAvailableMibSeries: [],
      seriesByMetric: {},
      seriesBySubject: {},
      seriesMeta: {},
    }),
}));
