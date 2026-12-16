/**
 * Persistent localStorage storage for the ONYX local bootstrap/operator token.
 * Enables zero-terminal live demos: paste once in Settings or the Unlock modal,
 * and ONYX automatically exchanges the operator session on page load or refresh.
 */

const SAVED_TOKEN_KEY = "onyx.operator.saved_token";
const AUTO_UNLOCK_KEY = "onyx.operator.auto_unlock";

function safeStorage(): Storage | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

export function getSavedOperatorToken(): string | null {
  const store = safeStorage();
  if (!store) return null;
  try {
    const raw = store.getItem(SAVED_TOKEN_KEY);
    const trimmed = raw?.trim() ?? "";
    return trimmed.length > 0 ? trimmed : null;
  } catch {
    return null;
  }
}

export function setSavedOperatorToken(token: string): void {
  const store = safeStorage();
  if (!store) return;
  const trimmed = token.trim();
  try {
    if (trimmed) {
      store.setItem(SAVED_TOKEN_KEY, trimmed);
    } else {
      store.removeItem(SAVED_TOKEN_KEY);
    }
  } catch {
    // ignore storage quota / privacy mode errors
  }
}

export function clearSavedOperatorToken(): void {
  const store = safeStorage();
  if (!store) return;
  try {
    store.removeItem(SAVED_TOKEN_KEY);
  } catch {
    // ignore
  }
}

/**
 * "Remember & Auto-Unlock on Load" is enabled by default unless explicitly unchecked.
 */
export function getAutoUnlockEnabled(): boolean {
  const store = safeStorage();
  if (!store) return true;
  try {
    const raw = store.getItem(AUTO_UNLOCK_KEY);
    if (raw === null) return true;
    return raw !== "false";
  } catch {
    return true;
  }
}

export function setAutoUnlockEnabled(enabled: boolean): void {
  const store = safeStorage();
  if (!store) return;
  try {
    store.setItem(AUTO_UNLOCK_KEY, enabled ? "true" : "false");
  } catch {
    // ignore
  }
}

export function maskTokenPreview(token: string | null): string | null {
  if (!token) return null;
  const trimmed = token.trim();
  if (trimmed.length <= 6) return "••••••";
  return `••••••••${trimmed.slice(-4)}`;
}
