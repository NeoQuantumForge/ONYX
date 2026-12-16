import { useCallback } from "react";
import { useSystemStore } from "../stores/systemStore";
import { useUiStore } from "../stores/uiStore";

/**
 * Unified operator authentication hook.
 * Recognizes both authenticated sessions and seamless local-loopback mode (`auth_mode === "local"`),
 * preventing spurious "Unlock Operator Session" modals across laboratory pages.
 */
export function useOperatorAuth() {
  const auth = useSystemStore((s) => s.auth);
  const setAuthModalOpen = useUiStore((s) => s.setAuthModalOpen);

  const authMode = auth?.auth_mode ?? "local";
  const isLocalMode = authMode === "local";
  const isAuthenticated = Boolean(auth?.authenticated || isLocalMode);
  const actor = auth?.actor ?? (isLocalMode ? "local-operator" : null);

  const ensureAuthorized = useCallback((): boolean => {
    if (isAuthenticated) {
      return true;
    }
    setAuthModalOpen(true);
    return false;
  }, [isAuthenticated, setAuthModalOpen]);

  return {
    auth,
    authMode,
    isLocalMode,
    isAuthenticated,
    actor,
    ensureAuthorized,
  };
}
