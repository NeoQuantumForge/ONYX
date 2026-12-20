export type LabMutationSource =
  | "command_dock"
  | "protocol_manager"
  | "performance_lab"
  | "network_architect"
  | "geo_control"
  | "showcase"
  | "manual";

export interface LabMutationMeta {
  source: LabMutationSource;
  action: string;
  target?: string | null;
  topologyId?: string | null;
}

type LabMutationHandler = (meta: LabMutationMeta) => void;

let registeredHandler: LabMutationHandler | null = null;

export function registerLabMutationHandler(handler: LabMutationHandler): void {
  registeredHandler = handler;
}

/**
 * Emit a post-mutation notification into the debounced Telemetry Wall sync & diff pipeline.
 * Decoupled from store imports to avoid circular module dependencies.
 */
export function emitLabMutation(meta: LabMutationMeta): void {
  registeredHandler?.(meta);
}
