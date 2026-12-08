import { create } from "zustand";
import type { EventEnvelope } from "../types/api";

export const MAX_EVENT_BUFFER = 500;

export function mergeOrderedEvents(
  existing: EventEnvelope[],
  incoming: EventEnvelope[],
  maxSize: number = MAX_EVENT_BUFFER
): EventEnvelope[] {
  const bySeq = new Map<number, EventEnvelope>();
  for (const ev of existing) {
    bySeq.set(ev.seq, ev);
  }
  for (const ev of incoming) {
    bySeq.set(ev.seq, ev);
  }
  const merged = Array.from(bySeq.values()).sort((a, b) => a.seq - b.seq);
  return merged.length > maxSize ? merged.slice(merged.length - maxSize) : merged;
}

export interface EventStoreState {
  events: EventEnvelope[];
  lastSeq: number;
  duplicateDrops: number;
  ingestEvent: (event: EventEnvelope) => boolean;
  ingestEvents: (incoming: EventEnvelope[], cursor?: number) => void;
  reset: () => void;
}

export const useEventStore = create<EventStoreState>((set) => ({
  events: [],
  lastSeq: 0,
  duplicateDrops: 0,

  ingestEvent: (event) => {
    let inserted = false;
    set((state) => {
      const exists = state.events.some((e) => e.seq === event.seq);
      if (exists) {
        return {
          duplicateDrops: state.duplicateDrops + 1,
          lastSeq: Math.max(state.lastSeq, event.seq),
        };
      }
      inserted = true;
      return {
        events: mergeOrderedEvents(state.events, [event]),
        lastSeq: Math.max(state.lastSeq, event.seq),
      };
    });
    return inserted;
  },

  ingestEvents: (incoming, cursor = 0) => {
    set((state) => {
      const merged = mergeOrderedEvents(state.events, incoming);
      const maxEventSeq = merged.length > 0 ? merged[merged.length - 1].seq : 0;
      return {
        events: merged,
        lastSeq: Math.max(state.lastSeq, cursor, maxEventSeq),
      };
    });
  },

  reset: () => set({ events: [], lastSeq: 0, duplicateDrops: 0 }),
}));
