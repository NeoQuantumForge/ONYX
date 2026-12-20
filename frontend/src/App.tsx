import { useEffect } from "react";
import { AppShell } from "./components/AppShell";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { NAV_SECTIONS } from "./components/navigation";
import { AdversaryConsolePage } from "./pages/AdversaryConsolePage";
import { AttackLaboratoryPage } from "./pages/AttackLaboratoryPage";
import { CircuitExplorerPage } from "./pages/CircuitExplorerPage";
import { DefenceLaboratoryPage } from "./pages/DefenceLaboratoryPage";
import { EventTimelinePage } from "./pages/EventTimelinePage";
import { ExperimentBuilderPage } from "./pages/ExperimentBuilderPage";
import { GlobeModePage } from "./pages/GlobeModePage";
import { NetworkArchitectPage } from "./pages/NetworkArchitectPage";
import { OverviewPage } from "./pages/OverviewPage";
import { PacketIntelligencePage } from "./pages/PacketIntelligencePage";
import { PerformanceLaboratoryPage } from "./pages/PerformanceLaboratoryPage";
import { ProtocolLaboratoryPage } from "./pages/ProtocolLaboratoryPage";
import { ReportsPage } from "./pages/ReportsPage";
import { SettingsPage } from "./pages/SettingsPage";
import { TelemetryWallPage } from "./pages/TelemetryWallPage";
import { TorInfrastructurePage } from "./pages/TorInfrastructurePage";
import { TrafficResearchPage } from "./pages/TrafficResearchPage";
import { TunnelObservatoryPage } from "./pages/TunnelObservatoryPage";
import { getSharedWsClient } from "./services/ws";
import { useGeoStore } from "./stores/geoStore";
import { useSystemStore } from "./stores/systemStore";
import { useTopologyStore } from "./stores/topologyStore";
import { useTorStore } from "./stores/torStore";
import { useUiStore } from "./stores/uiStore";

export function App() {
  const activeSection = useUiStore((s) => s.activeSection);
  const setActiveSection = useUiStore((s) => s.setActiveSection);
  const loadFullSnapshot = useSystemStore((s) => s.loadFullSnapshot);
  const loadTopologyList = useTopologyStore((s) => s.loadTopologyList);
  const activeTopologyId = useTopologyStore((s) => s.activeTopologyId);
  const loadDeployments = useTorStore((s) => s.loadDeployments);
  const loadCircuitsAndStreams = useTorStore((s) => s.loadCircuitsAndStreams);
  const loadTunnels = useTorStore((s) => s.loadTunnels);
  const loadProtocolCatalogue = useTorStore((s) => s.loadProtocolCatalogue);
  const loadGeoState = useGeoStore((s) => s.loadGeoState);

  useEffect(() => {
    const wsClient = getSharedWsClient();
    void loadFullSnapshot().then(() => {
      wsClient.start();
    });
    void loadTopologyList(true);
    void loadProtocolCatalogue();
    void loadDeployments().then(() => {
      void loadCircuitsAndStreams();
      void loadTunnels();
    });
    return () => {
      wsClient.stop();
    };
  }, [
    loadFullSnapshot,
    loadTopologyList,
    loadDeployments,
    loadCircuitsAndStreams,
    loadTunnels,
    loadProtocolCatalogue,
  ]);

  useEffect(() => {
    void loadGeoState(activeTopologyId);
  }, [activeTopologyId, loadGeoState]);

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

  return (
    <AppShell onReconnectNow={() => getSharedWsClient().reconnectNow()}>
      <ErrorBoundary resetKey={activeSection}>
        {activeSection === "overview" && <OverviewPage />}
        {activeSection === "network-architect" && <NetworkArchitectPage />}
        {activeSection === "globe-mode" && <GlobeModePage />}
        {activeSection === "telemetry-wall" && <TelemetryWallPage />}
        {activeSection === "tor-infrastructure" && <TorInfrastructurePage />}
        {activeSection === "circuit-explorer" && <CircuitExplorerPage />}
        {activeSection === "protocol-laboratory" && <ProtocolLaboratoryPage />}
        {activeSection === "tunnel-observatory" && <TunnelObservatoryPage />}
        {activeSection === "attack-laboratory" && <AttackLaboratoryPage />}
        {activeSection === "defence-laboratory" && <DefenceLaboratoryPage />}
        {activeSection === "adversary-console" && <AdversaryConsolePage />}
        {activeSection === "packet-intelligence" && <PacketIntelligencePage />}
        {activeSection === "traffic-research" && <TrafficResearchPage />}
        {activeSection === "performance-laboratory" && <PerformanceLaboratoryPage />}
        {activeSection === "experiment-builder" && <ExperimentBuilderPage />}
        {activeSection === "event-timeline" && <EventTimelinePage />}
        {activeSection === "reports" && <ReportsPage />}
        {activeSection === "settings" && <SettingsPage />}
      </ErrorBoundary>
    </AppShell>
  );
}
