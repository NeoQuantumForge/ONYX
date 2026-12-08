import { useEffect } from "react";
import { AppShell } from "./components/AppShell";
import { NAV_SECTIONS } from "./components/navigation";
import { EventTimelinePage } from "./pages/EventTimelinePage";
import { OverviewPage } from "./pages/OverviewPage";
import { PhaseGatePage } from "./pages/PhaseGatePage";
import { SettingsPage } from "./pages/SettingsPage";
import { OnyxWebSocketClient } from "./services/ws";
import { useOnyxStore } from "./stores/onyxStore";

export function App() {
  const activeSection = useOnyxStore((s) => s.activeSection);
  const capabilities = useOnyxStore((s) => s.capabilities);
  const loadFullSnapshot = useOnyxStore((s) => s.loadFullSnapshot);

  useEffect(() => {
    const wsClient = new OnyxWebSocketClient();
    void loadFullSnapshot().then(() => {
      wsClient.start();
    });
    return () => {
      wsClient.stop();
    };
  }, [loadFullSnapshot]);

  const currentMeta = NAV_SECTIONS.find((s) => s.id === activeSection) ?? NAV_SECTIONS[0];

  return (
    <AppShell>
      {activeSection === "overview" && <OverviewPage />}
      {activeSection === "event-timeline" && <EventTimelinePage />}
      {activeSection === "settings" && <SettingsPage />}
      {!currentMeta.activeInPhase1 && (
        <PhaseGatePage section={currentMeta} capabilities={capabilities} />
      )}
    </AppShell>
  );
}
