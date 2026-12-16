/**
 * Phase 18 Master 14-Stage Viva Showcase definitions, speaking scripts,
 * under-the-hood Linux/Tor protocol notes, and tailored Professor Q&A.
 */

export interface MasterVivaStageSpec {
  id: number;
  title: string;
  shortLabel: string;
  category: "topology" | "physics" | "crypto" | "infrastructure" | "censorship" | "attack" | "defence" | "agency" | "routing" | "onion";
  description: string;
  sayOutLoud: string[];
  underTheHood: string[];
  professorQuestion: string;
  professorAnswer: string;
}

export const MASTER_14_VIVA_STAGES: MasterVivaStageSpec[] = [
  {
    id: 1,
    title: "Multi-Country Kernel Namespace Topology",
    shortLabel: "1. 8-Nation Lab",
    category: "topology",
    description:
      "Spawn 1..N multi-instance Tor nodes across Russia, China, Australia, Brazil, Argentina, Germany, Singapore, and the United States.",
    sayOutLoud: [
      "Here we are seeing ONYX dynamically construct a multi-country Tor laboratory spanning eight nations across every major continent: Russia, China, Australia, Brazil, Argentina, Germany, Singapore, and the United States.",
      "Every client, bridge, guard, middle, exit, and onion service node is assigned a realistic Autonomous System number, geographic landing coordinates, and intelligence jurisdiction tag.",
      "Under the hood, ONYX isolates each node inside its own Linux network namespace on our private RFC 1918 laboratory subnet so no experimental traffic ever leaks onto the public Internet.",
    ],
    underTheHood: [
      "POST /api/v1/geo/topologies/build provisions 1..N scaled Tor roles across RU, CN, AU, BR, AR, DE, SG, US.",
      "Each Tor daemon runs inside a dedicated onyx-* Linux network namespace with veth pairs anchored by onyx-labd.",
      "All lab IPv4 addresses are strictly confined to private RFC 1918 10.66.0.0/16 with nftables egress containment.",
    ],
    professorQuestion:
      "Does ONYX ever connect to the real public Tor network or affect external users when scaling multi-country nodes?",
    professorAnswer:
      "Never. Every deployed Tor daemon uses TestingTorNetwork 1 with private DirAuthority keys generated inside the isolated runtime directory, and labd enforces strict RFC 1918 containment so zero packets leave the local laboratory host.",
  },
  {
    id: 2,
    title: "Great-Circle Fiber Distance Physics & Kernel tc netem Shaping",
    shortLabel: "2. Fiber RTT",
    category: "physics",
    description:
      "Enforce realistic intercontinental propagation latency (~200 km/ms optical fiber speed) and jitter via labd and Linux tc netem.",
    sayOutLoud: [
      "Here we are seeing ONYX calculate real great-circle and submarine-cable optical distances between every pair of countries on the globe.",
      "Because light travels through silica glass fiber at roughly 200 kilometers per millisecond, a hop from Sao Paulo to Frankfurt or Sydney to Ashburn naturally incurs distinct propagation delay and jitter.",
      "Instead of faking numbers in the UI, ONYX pushes those exact millisecond delays straight into the Linux kernel using tc netem on each namespace's virtual Ethernet interface.",
    ],
    underTheHood: [
      "POST /api/v1/geo/topologies/{id}/apply-physics computes haversine + subsea corridor optical path length.",
      "Applies refractive-index speed of light in fiber (~200 km/ms) plus corridor jitter into Linux tc qdisc netem.",
      "Every link arc on both the main 3D Globe and PiP Mini-Globe updates live with real RTT and transport medium.",
    ],
    professorQuestion:
      "Why is optical fiber latency approximately 200 km/ms instead of the 300 km/ms vacuum speed of light?",
    professorAnswer:
      "Standard single-mode silica fiber has a refractive index of roughly 1.47, slowing propagation to ~204,000 km/s (~200 km/ms), and submarine cables also detour along ocean-floor trenches rather than perfect straight lines.",
  },
  {
    id: 3,
    title: "3-Layer Onion Cryptography & Live Circuit Peel X-Ray",
    shortLabel: "3. Onion X-Ray",
    category: "crypto",
    description:
      "Inspect the live 3-Layer Cryptographic Onion-Peel X-Ray from Client through Guard (Layer 3), Middle (Layer 2), and Exit (Layer 1).",
    sayOutLoud: [
      "Here we are seeing the cryptographic heart of Tor visualized through ONYX's interactive 3-Layer Onion-Peel X-Ray.",
      "Every fixed 512-byte Tor cell leaves the client wrapped in three nested symmetric encryption layers negotiated via the ntor and ntorv3 Curve25519 handshakes.",
      "As the packet crosses the Guard, Middle, and Exit relays, each hop peels exactly one layer using its ephemeral 32-bit Circuit ID—so the Guard knows who the client is, the Exit sees the destination, and no single relay ever knows both.",
    ],
    underTheHood: [
      "GET /api/v1/geo/circuits/xray exposes per-hop ephemeral 32-bit CircID, TLS 1.3 + AES-128-CTR/ntorv3 envelopes.",
      "Reports fixed 512-byte cell size (514-byte Link v4 framing), cumulative propagation RTT, and AS jurisdiction risk.",
      "Click any circuit arc on the globe or inspect the active Onion-Peel popover to step through Layers 3, 2, and 1.",
    ],
    professorQuestion:
      "Why does Tor pad all relay traffic into fixed 512-byte cells instead of variable-length TCP packets?",
    professorAnswer:
      "Fixed-size 512-byte cells prevent trivial payload-length correlation across hops, forcing adversaries to rely on subtler inter-packet timing bursts or volume fingerprinting rather than simple packet-size matching.",
  },
  {
    id: 4,
    title: "Conflux Multipath Traffic Splitting (Proposal 329)",
    shortLabel: "4. Conflux 2x",
    category: "infrastructure",
    description:
      "Activate Proposal 329 Conflux dual-leg disjoint circuit multiplexing across separate Guards and Middles to boost end-to-end throughput.",
    sayOutLoud: [
      "Here we are seeing Tor's Proposal 329 Conflux multipath engine splitting a single logical stream across two geographically disjoint 3-hop circuits simultaneously.",
      "Notice how Leg A and Leg B traverse completely separate Guard and Middle relays before recombining at the Exit, eliminating single-path bandwidth bottlenecks.",
      "Not only does Conflux deliver a measurable aggregate throughput gain, it also fragments packet-timing bursts across distinct subsea corridors, complicating passive single-link observation.",
    ],
    underTheHood: [
      "POST /api/v1/geo/conflux/enable binds two hop-disjoint circuits (Leg A & Leg B) sharing Client and Exit endpoints.",
      "Computes per-leg propagation RTT, individual goodput, and combined multipath throughput gain percentage.",
      "Renders dual color-coded multiplexed particle arcs on the 3D Obsidian Monochrome globe.",
    ],
    professorQuestion:
      "How does Conflux prevent out-of-order TCP stalls when Leg A and Leg B have different fiber latencies?",
    professorAnswer:
      "Proposal 329 uses sequence-numbered CONFLUX_LINK/CONFLUX_SWITCH cells with an RTT-aware low-RTT scheduler and bounded reassembly queue at the Exit/Client endpoints so faster legs carry proportionally more cells without head-of-line stalling.",
  },
  {
    id: 5,
    title: "Subsea Cable Physical Severing & Automatic Circuit Failover",
    shortLabel: "5. Cable Cut",
    category: "infrastructure",
    description:
      "Physically sever the MAREA transatlantic submarine cable mid-simulation to inject 100% kernel loss and trigger automatic circuit failover.",
    sayOutLoud: [
      "Here we are seeing what happens when a ship anchor or sabotage physically severs the MAREA transatlantic submarine cable mid-transmission.",
      "ONYX immediately injects 100% packet loss via Linux tc netem on every circuit traversing that cable corridor and pans the camera straight to the ocean-floor break.",
      "Within moments, the lab detects the severed path and automatically fails circuits over to alternate intact subsea cables or orbiting satellite links, trading extra milliseconds of RTT for continuous availability.",
    ],
    underTheHood: [
      "POST /api/v1/geo/cables/marea/toggle sets status=severed and pushes 100% loss to affected namespace links via labd.",
      "Automatically recomputes surviving cable/orbital paths and logs a geo.circuit_failover event with before/after RTT.",
      "Renders pulsing red break shockwaves at the subsea midpoint and amber failover arcs across the globe.",
    ],
    professorQuestion:
      "Does Tor natively understand submarine cables, or why do circuits fail over after a cable cut?",
    professorAnswer:
      "Tor itself operates at Layer 4/7 over TCP/TLS and does not see Layer-1 cables directly; when a subsea cut triggers BGP reconvergence or TCP timeouts, Tor's circuit-build timeout and ORConn keepalives close stalled circuits and build fresh ones over surviving paths.",
  },
  {
    id: 6,
    title: "Subsea Cable Passive Tapping (Upstream) vs. Disjoint/Satellite Mitigation",
    shortLabel: "6. Cable Tap",
    category: "agency",
    description:
      "Place Five Eyes optical fiber splitters on submarine landing stations for dual-end correlation, then defeat them with disjoint/LEO routing.",
    sayOutLoud: [
      "Here we are seeing an intelligence agency 'Upstream' passive collection scenario where optical fiber splitters tap submarine cable landing stations.",
      "Even when every single Tor relay in our circuit is completely honest, observing both the client ingress leg and the exit egress leg on tapped cables yields over 94% timing correlation confidence.",
      "When we engage ONYX's Disjoint and LEO Satellite Mitigation, the ingress leg lifts off the tapped submarine corridor onto an orbital hop—breaking dual-end visibility and collapsing correlation confidence down to roughly 11%.",
    ],
    underTheHood: [
      "POST /api/v1/geo/agency/profile selects Five Eyes; POST /api/v1/geo/agency/operation (subsea_tap) places fiber splitters.",
      "Detects dual-end ingress+egress exposure on landing stations even with zero compromised Tor relays.",
      "Mitigate action shifts ingress node transport to LEO satellite / disjoint corridor, breaking upstream correlation.",
    ],
    professorQuestion:
      "Why can passive subsea cable tapping deanonymize Tor traffic without breaking Tor's AES or Curve25519 encryption?",
    professorAnswer:
      "Tor is a low-latency anonymity network that does not reorder or heavily delay traffic; an adversary observing both ends of a circuit can match inter-packet timing bursts and byte counts purely from encrypted metadata without ever decrypting a single payload.",
  },
  {
    id: 7,
    title: "LEO/MEO/GEO Satellite Switching & Jamming/Spoofing vs. Multi-Path Failover",
    shortLabel: "7. Sat Jam",
    category: "agency",
    description:
      "Switch orbital relay shells, inject RF jamming/signal spoofing on a LEO link, then recover via authenticated subsea/alternate-shell failover.",
    sayOutLoud: [
      "Here we are seeing ONYX's orbital constellation simulator contrasting Low, Medium, and Geostationary Earth Orbit relay physics—from 30 milliseconds in LEO up to nearly 600 milliseconds in GEO.",
      "Next, an adversary launches RF uplink jamming and orbital signal spoofing against our active LEO satellite, driving packet loss past 74% and injecting massive handover latency.",
      "Activating Authenticated Multi-Constellation and Subsea Failover immediately evacuates the jammed orbital link back to verified terrestrial subsea fiber, restoring near-zero packet loss.",
    ],
    underTheHood: [
      "POST /api/v1/geo/agency/operation (satellite_jam_spoof) injects 74.5% loss + 168 ms jitter via tc netem on client uplink.",
      "Renders red RF jamming cones and orbital disruption rings around ONYX-LEO Atlantic-1 on the 3D globe.",
      "Mitigate action executes authenticated failover to subsea fiber / alternate orbital shell, restoring <0.5% loss.",
    ],
    professorQuestion:
      "How do LEO satellites compare to subsea cables for Tor anonymity and latency?",
    professorAnswer:
      "LEO satellites (~550 km altitude) offer competitive 25–45 ms RTT and can bypass local terrestrial ISPs or tapped coastal landing stations, though they introduce periodic handover jitter (~5–7 ms) and remain vulnerable to RF jamming or rogue ground gateways.",
  },
  {
    id: 8,
    title: "National DPI Censorship (China/Russia) & WebTunnel HTTPS-Bridge Bypass",
    shortLabel: "8. DPI Bypass",
    category: "censorship",
    description:
      "Engage state-level Active Probing DPI firewall rules via kernel nftables in China/Russia, then pierce them using WebTunnel HTTPS TLS 1.3.",
    sayOutLoud: [
      "Here we are seeing a Sovereign National Deep Packet Inspection firewall engage on our client nation, actively blocking standard Tor TLS handshakes, directory authorities, and even obfs4 bridges.",
      "In the live kernel, onyx-labd installs real nftables firewall rules that drop all standard Tor ORPort traffic leaving the censored client namespace.",
      "When we switch the client onto a WebTunnel HTTPS bridge, Tor wraps its stream inside an indistinguishable HTTP/2 Upgrade over TLS 1.3 on port 443—piercing the national censor cleanly as shown by the emerald bypass arc.",
    ],
    underTheHood: [
      "POST /api/v1/geo/censorship/{CC} applies active_probing_obfs4_block via real labd nftables rules.",
      "POST /api/v1/geo/censorship/{CC}/bypass activates WebTunnel HTTPS (TLS 1.3 + HTTP Upgrade on TCP/443).",
      "Clears effective_blocked status and swaps blocked crimson arcs to emerald WebTunnel-pierced links.",
    ],
    professorQuestion:
      "Why is WebTunnel harder for a state DPI censor to block than traditional obfs4 bridges?",
    professorAnswer:
      "obfs4 produces high-entropy random-looking byte streams that modern entropy-based censors can flag and drop, whereas WebTunnel mimics genuine HTTPS web traffic hosted behind standard reverse proxies with valid TLS 1.3 handshakes and secret URL paths.",
  },
  {
    id: 9,
    title: "Attack — End-to-End Timing Correlation & Website Fingerprinting Probe",
    shortLabel: "9. WF & Corr",
    category: "attack",
    description:
      "Trigger live End-to-End Timing Correlation (S16/S17) and Website Fingerprinting (S20) burst classifier probes on the globe.",
    sayOutLoud: [
      "Here we are seeing two classic traffic-analysis attacks run against our live multi-country circuits: End-to-End Timing Correlation and Client-Uplink Website Fingerprinting.",
      "The crimson correlation beam highlights how a global observer aligns burst patterns between Guard and Exit, while the concentric waves at the client uplink show a Website Fingerprinting classifier achieving over 91% recall on undefended traffic.",
      "Importantly, ONYX enforces strict session-disjoint train/test splits and chance baselines in our Research Engine so every reported attack accuracy score is statistically honest.",
    ],
    underTheHood: [
      "POST /api/v1/geo/command triggers timing_correlation (S16/S17) and website_fingerprinting (S20).",
      "Captures packet inter-arrival time bursts and directional cell counts at client uplink and Guard/Exit boundaries.",
      "Displays live crimson correlation beam and uplink burst-classifier waves on both main Globe and PiP Mini-Globe.",
    ],
    professorQuestion:
      "What is the key threat-model difference between Website Fingerprinting and End-to-End Timing Correlation?",
    professorAnswer:
      "Website Fingerprinting requires only a single local passive observer between the client and the Entry Guard (such as an ISP), whereas End-to-End Timing Correlation requires observing both the ingress side (near Client/Guard) and the egress side (near Exit/destination).",
  },
  {
    id: 10,
    title: "Defence — Adaptive Circuit Padding (WTF-PAD / CIRCPAD) & S25 Cover Traffic",
    shortLabel: "10. CIRCPAD",
    category: "defence",
    description:
      "Activate the probabilistic 3-state Tor Circuit Padding State Machine (IDLE → BURST_OBSERVED → GAP_INJECTION) plus S25 constant-rate cover traffic.",
    sayOutLoud: [
      "Here we are seeing ONYX's primary traffic-analysis defense engage: Tor's Adaptive Circuit Padding State Machine (CIRCPAD / Interspace) combined with S25 Cover Traffic.",
      "Watch the state machine transition from IDLE to BURST_OBSERVED to GAP_INJECTION, negotiating PADDING_NEGOTIATE frames and injecting RELAY_DROP decoy cells into suspicious inter-packet silence gaps.",
      "For roughly 30 to 36 percent bandwidth overhead, Website Fingerprinting classifier recall drops sharply from over 91% down toward 31%, backed by Mann-Whitney U significance and large Cliff's delta effect size.",
    ],
    underTheHood: [
      "POST /api/v1/geo/circuit-padding/toggle activates CIRCPAD (IDLE → BURST_OBSERVED → GAP_INJECTION) + Tor SETCONF CircuitPadding 1.",
      "POST /api/v1/geo/command (s25_cover_traffic) adds constant-rate decoy pulse flattening.",
      "Computes before-vs-after WF/HS Recall, FPR, Mann-Whitney U (p < 1e-4), Cliff's delta, and bootstrap 95% CIs.",
    ],
    professorQuestion:
      "Why does adaptive circuit padding like WTF-PAD / Interspace outperform naive constant-rate padding in practice?",
    professorAnswer:
      "Pure constant-rate padding requires 200%–400% bandwidth overhead that Tor relays cannot sustain, whereas adaptive state machines inject RELAY_DROP cells only into statistically revealing inter-packet gaps, slashing WF accuracy at ~30–40% overhead.",
  },
  {
    id: 11,
    title: "Agency Tradecraft — Active Flow Watermarking vs. S26 Kernel Shaping",
    shortLabel: "11. Watermark",
    category: "agency",
    description:
      "Inject an active ingress timing cadence watermark at a compromised Guard, then obliterate its SNR at the Middle hop via S26 Kernel Shaping + CIRCPAD.",
    sayOutLoud: [
      "Here we are seeing an active intelligence-agency tradecraft technique called Flow Watermarking, where a tapped or compromised Entry Guard subtly modulates packet release intervals to stamp a binary timing signature onto the stream.",
      "At +14.6 dB signal-to-noise ratio, the watermark survives ordinary network jitter and locks onto the matching exit stream with over 96% confidence in seconds.",
      "When we engage S26 Kernel Traffic Shaping together with Adaptive Circuit Padding at the Middle hop, token-bucket pacing and injected decoy cells obliterate the timing cadence—crushing watermark SNR down to -7.2 dB.",
    ],
    underTheHood: [
      "POST /api/v1/geo/agency/operation (flow_watermark: attack) modulates Guard cell cadence (+14.6 dB SNR, 96.4% lock).",
      "Mitigate engages S26 Kernel tbf/netem Traffic Shaping + CIRCPAD state machine at the Middle hop.",
      "Destroys ingress-to-egress cadence correlation (SNR +14.6 → -7.2 dB; confidence 96.4% → 10.8%).",
    ],
    professorQuestion:
      "Why is active flow watermarking more dangerous than passive correlation, and what makes it detectable?",
    professorAnswer:
      "Active watermarking dramatically reduces the observation time and false-positive rate needed to link flows, but because it intentionally introduces unnatural periodic burst delays, traffic-shaping defenses and anomaly detectors at intermediate relays can detect or erase the cadence.",
  },
  {
    id: 12,
    title: "Guard/Sybil Eclipse + Rogue Exit Tampering vs. S24 Isolation & .onion Isolation",
    shortLabel: "12. Sybil/Exit",
    category: "defence",
    description:
      "Combine Guard/Sybil Eclipse and Rogue Exit SSL-stripping/DNS tampering, then neutralize both with S24 Node Isolation and End-to-End .onion Isolation.",
    sayOutLoud: [
      "Here we are seeing two relay-level threats simultaneously: a Guard/Sybil Eclipse trying to dominate circuit entry selection, and a Rogue Agency Exit relay performing SSL-stripping and forged DNS responses at the network edge.",
      "Notice the cleartext metadata leak alerts flashing on the Exit relay—because standard web exits decrypt the final Tor layer before forwarding traffic to the destination server.",
      "Deploying S24 Node Isolation immediately quarantines the malicious Guard inside an emerald containment shield, while shifting the service onto an End-to-End .onion Hidden Service eliminates the Exit relay entirely—reducing cleartext leaks to zero.",
    ],
    underTheHood: [
      "Triggers guard_sybil_eclipse (S13/S21) + rogue_exit_tamper (7 cleartext SSL/DNS leak alerts).",
      "Mitigates via s24_node_isolation (immediate quarantine & circuit evacuation) + end-to-end .onion rendezvous isolation.",
      "Zero Exit relay exposure ensures Curve25519 + AES-256-CTR end-to-end encryption all the way to the origin service.",
    ],
    professorQuestion:
      "Why can a malicious Exit relay never impersonate or strip encryption from a Tor v3 .onion service?",
    professorAnswer:
      "Connections to a v3 .onion address never leave the Tor network and never touch an Exit relay; the 56-character .onion address is itself the service's Ed25519 public identity key, authenticating and encrypting the circuit end-to-end through a Rendezvous Point.",
  },
  {
    id: 13,
    title: "BGP Prefix Hijack (RAPTOR) vs. RPKI/ROV + Counter-RAPTOR Deflection",
    shortLabel: "13. BGP→RPKI",
    category: "routing",
    description:
      "Launch an asymmetric RAPTOR BGP sub-prefix hijack via labd Linux policy routing (table 166), then deflect and evacuate circuits using RPKI/ROV + Counter-RAPTOR.",
    sayOutLoud: [
      "Here we are seeing a routing-layer RAPTOR attack where a rogue Autonomous System announces a more-specific /25 BGP sub-prefix to silently pull our Guard relay traffic off its legitimate fiber path.",
      "In ONYX, this isn't merely an animation—onyx-labd installs real Linux policy routing in routing table 166 with nftables TCP ACK return-path marking so traffic physically bends through the rogue AS on the globe.",
      "When we flip ON RPKI Route Origin Validation and Counter-RAPTOR Guard Resilience, the unauthorized /25 announcement is cryptographically rejected against RFC 6811 ROAs and ONYX automatically evacuates circuits onto hijack-resilient Guards.",
    ],
    underTheHood: [
      "POST /api/v1/geo/bgp/hijack injects real labd policy routing (table 166) + asymmetric RAPTOR TCP ACK diversion.",
      "POST /api/v1/geo/rpki/toggle validates prefixes against RFC 6811 ROAs (status=INVALID → DEFLECTED).",
      "Counter-RAPTOR re-weights Guard selection by BGP hijack resilience and triggers live geo.circuit_evacuated rerouting.",
    ],
    professorQuestion:
      "Why are asymmetric BGP paths (RAPTOR) especially dangerous for Tor anonymity?",
    professorAnswer:
      "Internet routing is naturally asymmetric, so even if a rogue AS only intercepts the forward path OR only the TCP ACK return path, observing one direction of traffic at both circuit ends is sufficient to run end-to-end timing correlation.",
  },
  {
    id: 14,
    title: "Onion Intro-Point DoS & Guard Hunt vs. Equi-X PoW, Vanguards & Research Export",
    shortLabel: "14. PoW+ZIP",
    category: "onion",
    description:
      "Flood .onion Introduction Points + run Guard Intersection probing, defeat both with Equi-X PoW (Proposal 327) + Vanguards, and export the Wireshark/Jupyter Research Bundle.",
    sayOutLoud: [
      "Here we are seeing our grand finale targeting a Tor v3 Onion Service with both a high-rate Introduction-Point DoS flood and an agency Guard Discovery intersection hunt.",
      "Enabling Tor's real Proposal 327 Equi-X Proof-of-Work defense dynamically scales puzzle effort so botnet floods are throttled past 95% while legitimate clients survive, and pinning Layer-2 and Layer-3 Vanguards drops Guard discovery risk below 4%.",
      "Finally, with one click ONYX exports a SHA-256 verified Research Bundle containing all six per-namespace .pcapng captures, pre-tuned Wireshark filters, raw telemetry JSON, and a runnable Jupyter notebook that independently reproduces every statistical test.",
    ],
    underTheHood: [
      "Engages HiddenServicePoWDefensesEnabled 1 (Equi-X) + Layer-2/Layer-3 Vanguards (HSLayer2Nodes/HSLayer3Nodes).",
      "POST /api/v1/geo/research-bundle/export packages 6 namespace .pcapng files, Wireshark dfilters/colorfilters & .ipynb.",
      "All statistical claims (Mann-Whitney U, Cliff's delta, bootstrap 95% CIs) are independently reproducible offline.",
    ],
    professorQuestion:
      "Why did Tor choose Equi-X Proof-of-Work instead of simple SHA-256 hashing for Onion Service DoS protection?",
    professorAnswer:
      "Equi-X is asymmetric and memory-hard based on Equihash + Blake2b + HashX dynamic programs, making it expensive for botnets or GPUs/ASICs to parallelize flood proofs while remaining fast to verify on the overwhelmed onion service and solvable in milliseconds by legitimate CPUs.",
  },
];
