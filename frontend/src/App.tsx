import { useEffect } from "react";
import { AppShell } from "./components/AppShell";
import { NAV_SECTIONS } from "./components/navigation";
import { EventTimelinePage } from "./pages/EventTimelinePage";
import { GlobeModePage } from "./pages/GlobeModePage";
import { NetworkArchitectPage } from "./pages/NetworkArchitectPage";
import { OverviewPage } from "./pages/OverviewPage";
import { PhaseGatePage } from "./pages/PhaseGatePage";
import { SettingsPage } from "./pages/SettingsPage";
import { getSharedWsClient } from "./services/ws";
import { useSystemStore } from "./stores/systemStore";
import { useTopologyStore } from "./stores/topologyStore";
import { useUiStore } from "./stores/uiStore";

export function App() {
  const activeSection = useUiStore((s) => s.activeSection);
  const setActiveSection = useUiStore((s) => s.setActiveSection);
  const capabilities = useSystemStore((s) => s.capabilities);
  const loadFullSnapshot = useSystemStore((s) => s.loadFullSnapshot);
  const loadTopologyList = useTopologyStore((s) => s.loadTopologyList);

  useEffect(() => {
    const wsClient = getSharedWsClient();
    void loadFullSnapshot().then(() => {
      wsClient.start();
    });
    void loadTopologyList(true);
    return () => {
      wsClient.stop();
    };
  }, [loadFullSnapshot, loadTopologyList]);

  useEffect(() => {
    const onHashChange = () => {
      const raw = window.location.hash.replace(/^#/, "").trim();
      const match = NAV_SECTIONS.find((s) => s.id === raw);
      if (match) {
        setActiveSection(match.id);
      }
    };
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, [setActiveSection]);

  const currentMeta = NAV_SECTIONS.find((s) => s.id === activeSection) ?? NAV_SECTIONS[0];

  return (
    <AppShell onReconnectNow={() => getSharedWsClient().reconnectNow()}>
      {activeSection === "overview" && <OverviewPage />}
      {activeSection === "network-architect" && <NetworkArchitectPage />}
      {activeSection === "globe-mode" && <GlobeModePage />}
      {activeSection === "event-timeline" && <EventTimelinePage />}
      {activeSection === "settings" && <SettingsPage />}
      {!currentMeta.implemented && (
        <PhaseGatePage section={currentMeta} capabilities={capabilities} />
      )}
    </AppShell>
  );
}
