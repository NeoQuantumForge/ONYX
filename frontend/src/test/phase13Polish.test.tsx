import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AppShell } from "../components/AppShell";
import { ErrorBoundary } from "../components/ErrorBoundary";
import { ProtocolLaboratoryPage } from "../pages/ProtocolLaboratoryPage";
import { SettingsPage } from "../pages/SettingsPage";
import { onyxApi } from "../services/api";
import { useSystemStore } from "../stores/systemStore";
import { useTorStore } from "../stores/torStore";
import { useUiStore } from "../stores/uiStore";

function CrashingChild({ shouldCrash }: { shouldCrash: boolean }) {
  if (shouldCrash) {
    throw new Error("Simulated view failure");
  }
  return <div data-testid="healthy-child">View restored</div>;
}

describe("Phase 13 UI Polish, Provenance Modal, Token Rotation & WebTunnel Planner", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    useSystemStore.getState().reset();
    useUiStore.getState().setActiveSection("overview");
  });

  it("catches view rendering errors in ErrorBoundary and recovers on section change", () => {
    const spy = vi.spyOn(console, "error").mockImplementation(() => {});
    const { rerender } = render(
      <ErrorBoundary resetKey="overview">
        <CrashingChild shouldCrash />
      </ErrorBoundary>
    );
    expect(screen.getByTestId("view-error-boundary")).toBeInTheDocument();
    expect(screen.getByText(/Simulated view failure/)).toBeInTheDocument();

    rerender(
      <ErrorBoundary resetKey="settings">
        <CrashingChild shouldCrash={false} />
      </ErrorBoundary>
    );
    expect(screen.getByTestId("healthy-child")).toBeInTheDocument();
    spy.mockRestore();
  });

  it("opens the About This Data / Provenance modal from the top header", () => {
    render(
      <AppShell>
        <div>Body</div>
      </AppShell>
    );
    fireEvent.click(screen.getByLabelText("About ONYX data provenance"));
    expect(screen.getByRole("dialog", { name: "About ONYX Data Provenance" })).toBeInTheDocument();
    expect(screen.getByText(/Real Infrastructure & Kernel Telemetry/)).toBeInTheDocument();
    expect(screen.getByText(/Simulated Models & Adversary Intent/)).toBeInTheDocument();
    expect(screen.getByText(/Inferred Analysis Outputs/)).toBeInTheDocument();
    fireEvent.click(screen.getByText("Close"));
    expect(screen.queryByRole("dialog", { name: "About ONYX Data Provenance" })).not.toBeInTheDocument();
  });

  it("rotates bootstrap token from SettingsPage when operator is authenticated", async () => {
    useSystemStore.setState({
      auth: {
        authenticated: true,
        actor: "cookie-session",
        csrf_token: "old-csrf",
        token_file_hint: "/run/onyx/api-token",
      },
    });
    const rotateSpy = vi.spyOn(onyxApi, "rotateBootstrapToken").mockResolvedValue({
      rotated: true,
      authenticated: true,
      actor: "cookie-session",
      csrf_token: "new-csrf",
      token_file_hint: "/run/onyx/api-token",
    });
    vi.spyOn(onyxApi, "getAuthStatus").mockResolvedValue({
      authenticated: true,
      actor: "cookie-session",
      csrf_token: "new-csrf",
      token_file_hint: "/run/onyx/api-token",
    });

    render(<SettingsPage />);
    fireEvent.click(screen.getByText("Rotate Bootstrap Token"));
    await waitFor(() => {
      expect(rotateSpy).toHaveBeenCalledTimes(1);
    });
    expect(await screen.findByText(/Bootstrap token rotated/)).toBeInTheDocument();
  });

  it("provisions offline WebTunnel Lab-CA plan from ProtocolLaboratoryPage", async () => {
    useSystemStore.setState({
      auth: {
        authenticated: true,
        actor: "cookie-session",
        csrf_token: "csrf-ok",
        token_file_hint: "/run/onyx/api-token",
      },
    });
    useTorStore.setState({
      loadProtocolCatalogue: vi.fn().mockResolvedValue(undefined),
      transports: [],
      torOptions: [],
    });
    const planSpy = vi.spyOn(onyxApi, "planWebTunnelOffline").mockResolvedValue({
      mode: "real",
      lab_cidr: "10.66.0.0/16",
      bridge_ip: "127.0.0.1",
      https_port: 8443,
      backend_port: 15000,
      fingerprint: "A".repeat(40),
      secret_path: "onyx_secret_path_1",
      bridge_url: "https://127.0.0.1:8443/onyx_secret_path_1",
      bridge_line:
        "Bridge webtunnel 127.0.0.1:8443 AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA url=https://127.0.0.1:8443/onyx_secret_path_1 ver=0.0.1",
      lab_ca: {
        cert_path: "/run/onyx/pki/onyx-lab-ca.crt",
        sha256_fingerprint: "abcdef0123456789".repeat(4),
        subject: "/CN=ONYX Offline Laboratory Root CA",
        key_permissions_octal: "0o600",
        openssl_verified: true,
      },
      leaf_cert_path: "/run/onyx/pki/webtunnel-127-0-0-1.crt",
      leaf_cert_verified: true,
      client_env: { SSL_CERT_FILE: "/run/onyx/pki/onyx-lab-ca.crt" },
      server_torrc_lines: [],
      client_torrc_lines: [],
      nginx_location_snippet: "server {}",
      fronting_proxy_ready: true,
      webtunnel_binaries_present: false,
      live_deployable: false,
      missing_prerequisites: ["webtunnel binaries"],
      remedy: "Install webtunnel (`sudo apt install webtunnel`)",
      limitations: [],
      as_of_seq: 1,
    });

    render(<ProtocolLaboratoryPage />);
    fireEvent.click(screen.getByText("Provision Lab-CA & Build WebTunnel Plan"));
    await waitFor(() => {
      expect(planSpy).toHaveBeenCalledTimes(1);
    });
    expect(await screen.findByText("LAB-CA VERIFIED")).toBeInTheDocument();
    expect(screen.getByText("TLS PROXY READY")).toBeInTheDocument();
  });
});
