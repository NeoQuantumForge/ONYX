import { create } from "zustand";
import type { MetricWireSeries, ProvenanceMode, ResourceSnapshot } from "../types/api";

export const MAX_METRIC_POINTS = 90;

export function appendMetricPoints(
  existing: [string, number][],
  incoming: [string, number][],
  maxPoints: number = MAX_METRIC_POINTS
): [string, number][] {
  if (incoming.length === 0) return existing;
  const result = existing.slice();
  for (const pt of incoming) {
    const prev = result[result.length - 1];
    if (prev && prev[0] === pt[0]) {
      result[result.length - 1] = pt;
    } else {
      result.push(pt);
    }
  }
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
  seriesMeta: Record<string, SeriesMetadata>;
  seedFromResourceSnapshot: (snapshot: ResourceSnapshot) => void;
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

  ingestMetrics: (series) => {
    let latestCpuPercent: number | null = null;
    let latestRamAvailableBytes: number | null = null;

    set((state) => {
      let cpuSeries = state.cpuSeries;
      let ramSeries = state.ramAvailableMibSeries;
      const seriesByMetric = { ...state.seriesByMetric };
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
        const latestVal = item.points[item.points.length - 1][1];
        if (item.metric === "host_cpu_percent") {
          cpuSeries = appendMetricPoints(cpuSeries, item.points);
          latestCpuPercent = latestVal;
        } else if (item.metric === "host_ram_available_mib") {
          ramSeries = appendMetricPoints(ramSeries, item.points);
          latestRamAvailableBytes = Math.round(latestVal * 1024 * 1024);
        }
      }

      return { cpuSeries, ramAvailableMibSeries: ramSeries, seriesByMetric, seriesMeta };
    });

    return { latestCpuPercent, latestRamAvailableBytes };
  },

  reset: () => set({ cpuSeries: [], ramAvailableMibSeries: [], seriesByMetric: {}, seriesMeta: {} }),
}));
