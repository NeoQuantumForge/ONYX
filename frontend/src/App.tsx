import { useEffect } from "react";
import { AppShell } from "./components/AppShell";
import { NAV_SECTIONS } from "./components/navigation";
import { EventTimelinePage } from "./pages/EventTimelinePage";
import { OverviewPage } from "./pages/OverviewPage";
import { PhaseGatePage } from "./pages/PhaseGatePage";
import { SettingsPage } from "./pages/SettingsPage";
import { getSharedWsClient } from "./services/ws";
import { useSystemStore } from "./stores/systemStore";
import { useUiStore } from "./stores/uiStore";

export function App() {
  const activeSection = useUiStore((s) => s.activeSection);
  const capabilities = useSystemStore((s) => s.capabilities);
  const loadFullSnapshot = useSystemStore((s) => s.loadFullSnapshot);

  useEffect(() => {
    const wsClient = getSharedWsClient();
    void loadFullSnapshot().then(() => {
      wsClient.start();
    });
    return () => {
      wsClient.stop();
    };
  }, [loadFullSnapshot]);

  const currentMeta = NAV_SECTIONS.find((s) => s.id === activeSection) ?? NAV_SECTIONS[0];

  return (
    <AppShell onReconnectNow={() => getSharedWsClient().reconnectNow()}>
      {activeSection === "overview" && <OverviewPage />}
      {activeSection === "event-timeline" && <EventTimelinePage />}
      {activeSection === "settings" && <SettingsPage />}
      {!currentMeta.implemented && (
        <PhaseGatePage section={currentMeta} capabilities={capabilities} />
      )}
    </AppShell>
  );
}
