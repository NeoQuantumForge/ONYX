import { useEffect, useMemo, useRef, useState } from "react";
import { useFrame, useThree, type ThreeEvent } from "@react-three/fiber";
import { Html, OrbitControls } from "@react-three/drei";
import * as THREE from "three";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";
import { hasActiveLinkConditions } from "../features/topology-editor/palette";
import {
  isLinkSeveredByPartitions,
  type NodeRuntimeRecord,
  type RuntimeCircuitRecord,
  type RuntimePartitionRecord,
} from "../stores/runtimeStore";
import type {
  ActiveGlobeCommandModel,
  AgencyTradecraftStateModel,
  BgpHijackStateModel,
  CircuitOnionXRayModel,
  CircuitPaddingStateModel,
  ConfluxStateModel,
  CountryCensorshipModel,
  GeoCountryItem,
  GeoLinkPhysicsModel,
  GlobeThemeId,
  LinkModel,
  LiveWorldStateModel,
  NodeModel,
  OnionPowStateModel,
  RpkiCounterRaptorStateModel,
  SatelliteModel,
  SubmarineCableModel,
} from "../types/api";
import {
  AgencyTradecraftVfxLayer,
  AttackDefenceVfxLayer,
  BgpRaptorRpkiLayer,
  CircuitPaddingVfxLayer,
  ColoredParticleStream,
  ConfluxDualLegLayer,
  LiveWorldOverlayLayer,
  OnionPowVfxLayer,
  OrbitalSatellitesLayer,
  SubmarineCablesLayer,
  type ColoredParticleArc,
} from "./GlobeGeoLayers";
import {
  GLOBE_THEMES,
  buildCountryBorderGeometry,
  buildThemedEarthCanvasTexture,
  type GeoJsonFeatureCollection,
} from "./globeThemes";
import {
  ensureCountryPolygonsLoaded,
  pickCountryAtLatLon,
  type PickedCountry,
} from "./countryPicker";
import { normalizeCountryCode } from "../features/geo-lab/countryMatch";
import {
  GLOBE_RADIUS,
  cartesianToLatLon,
  latLonToCartesian,
  resolveNodeGlobeGeo,
  sampleGreatCircleArcPoints,
} from "./projection";
import {
  GLOBE_KIND_VISUALS,
  NODE_STATUS_VISUALS,
  resolveEffectiveNodeHex,
  type GlobeGlyphShape,
} from "./visualEncoding";

export interface GlobePerfTelemetry {
  fps: number;
  frameTimeMs: number;
  drawCalls: number;
  lodTier: "high" | "medium" | "instanced-lod";
}

export interface GlobeSceneProps {
  nodes: NodeModel[];
  links: LinkModel[];
  nodeRuntime: Record<string, NodeRuntimeRecord>;
  circuits: Record<string, RuntimeCircuitRecord>;
  partitions: Record<string, RuntimePartitionRecord>;
  linkThroughputBps: Record<string, number>;
  selectedNodeId: string | null;
  selectedLinkId: string | null;
  lightweightMode: boolean;
  showArcs: boolean;
  showLogicalArcs: boolean;
  showLabels: boolean;
  autoRotate: boolean;
  repositionMode: boolean;
  // Phase 14 geo-infrastructure props
  themeId?: GlobeThemeId;
  showSubseaCables?: boolean;
  showSatellites?: boolean;
  showJurisdictionOverlay?: boolean;
  showConfluxOverlay?: boolean;
  cables?: SubmarineCableModel[];
  satellites?: SatelliteModel[];
  countries?: GeoCountryItem[];
  censorship?: Record<string, CountryCensorshipModel>;
  linkPhysics?: Record<string, GeoLinkPhysicsModel>;
  conflux?: ConfluxStateModel;
  activeCommands?: ActiveGlobeCommandModel[];
  bgpHijack?: BgpHijackStateModel;
  rpkiDefense?: RpkiCounterRaptorStateModel;
  onionPow?: OnionPowStateModel;
  circuitPadding?: CircuitPaddingStateModel;
  circuitXrays?: CircuitOnionXRayModel[];
  liveWorld?: LiveWorldStateModel;
  agencyTradecraft?: AgencyTradecraftStateModel;
  cameraCommand: { type: "reset" | "focus"; target?: [number, number, number]; nonce: number } | null;
  onSelectNode: (nodeId: string | null) => void;
  onRepositionNode: (nodeId: string, lat: number, lon: number) => void;
  onClickCable?: (cable: SubmarineCableModel) => void;
  onClickSatellite?: (sat: SatelliteModel) => void;
  onClickLink?: (linkId: string) => void;
  onClickCircuit?: (xray: CircuitOnionXRayModel) => void;
  onDoubleClickCountry?: (picked: PickedCountry) => void;
  onContextMenuCountry?: (picked: PickedCountry, clientX: number, clientY: number) => void;
  onPerfUpdate: (perf: GlobePerfTelemetry) => void;
}

interface PlacedNode {
  node: NodeModel;
  lat: number;
  lon: number;
  basis: "illustrative" | "declared";
  position: [number, number, number];
  normal: THREE.Vector3;
  colorHex: string;
  statusHex: string | null;
  glyph: GlobeGlyphShape;
  scale: number;
  isSimulated: boolean;
  hasBridgeRing: boolean;
  hasRedHalo: boolean;
  isPulseMarker: boolean;
  isCompromised: boolean;
  runtimeStatus: string;
}

const NODE_SURFACE_OFFSET = 1.018;
const GLYPH_SHAPES: GlobeGlyphShape[] = ["sphere", "octahedron", "cube", "torus", "box"];
const EMPTY_CABLES: SubmarineCableModel[] = [];
const EMPTY_SATS: SatelliteModel[] = [];
const EMPTY_COUNTRIES: GeoCountryItem[] = [];
const EMPTY_CENSORSHIP: Record<string, CountryCensorshipModel> = {};
const EMPTY_LINK_PHYSICS: Record<string, GeoLinkPhysicsModel> = {};
const EMPTY_CONFLUX: ConfluxStateModel = { enabled: false };
const EMPTY_COMMANDS: ActiveGlobeCommandModel[] = [];

// Module-level cache so Natural Earth GeoJSON is fetched once offline from /geo/
let cachedCountriesGeoJson: GeoJsonFeatureCollection | null = null;

function createGlyphGeometry(shape: GlobeGlyphShape, lightweight: boolean): THREE.BufferGeometry {
  switch (shape) {
    case "sphere":
      return new THREE.SphereGeometry(0.036, lightweight ? 10 : 16, lightweight ? 8 : 12);
    case "octahedron":
      return new THREE.OctahedronGeometry(0.044, 0);
    case "cube":
      return new THREE.BoxGeometry(0.064, 0.064, 0.064);
    case "torus":
      return new THREE.TorusGeometry(0.036, 0.013, lightweight ? 8 : 12, lightweight ? 14 : 20);
    case "box":
      return new THREE.BoxGeometry(0.052, 0.036, 0.052);
  }
}

interface InstancedGlyphBucketProps {
  items: PlacedNode[];
  geometry: THREE.BufferGeometry;
  translucent: boolean;
  selectedNodeId: string | null;
  onSelectNode: (nodeId: string) => void;
  onDoubleClickNode?: (item: PlacedNode) => void;
  onHoverNode: (nodeId: string | null) => void;
}

function InstancedGlyphBucket({
  items,
  geometry,
  translucent,
  selectedNodeId,
  onSelectNode,
  onDoubleClickNode,
  onHoverNode,
}: InstancedGlyphBucketProps) {
  const meshRef = useRef<THREE.InstancedMesh | null>(null);
  const count = items.length;

  useEffect(() => {
    const mesh = meshRef.current;
    if (!mesh || count === 0) return;

    const dummy = new THREE.Object3D();
    const up = new THREE.Vector3(0, 1, 0);
    const quat = new THREE.Quaternion();
    const color = new THREE.Color();

    for (let i = 0; i < count; i += 1) {
      const item = items[i];
      dummy.position.set(item.position[0], item.position[1], item.position[2]);
      quat.setFromUnitVectors(up, item.normal);
      dummy.quaternion.copy(quat);
      const selectedBoost = item.node.id === selectedNodeId ? 1.38 : 1.0;
      const s = item.scale * selectedBoost;
      dummy.scale.set(s, s, s);
      dummy.updateMatrix();
      mesh.setMatrixAt(i, dummy.matrix);
      color.set(item.colorHex);
      mesh.setColorAt(i, color);
    }

    mesh.instanceMatrix.needsUpdate = true;
    if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
    mesh.computeBoundingSphere();
  }, [items, count, selectedNodeId]);

  if (count === 0) return null;

  return (
    <instancedMesh
      ref={meshRef}
      args={[geometry, undefined, count]}
      frustumCulled={false}
      onClick={(e: ThreeEvent<MouseEvent>) => {
        e.stopPropagation();
        if (e.instanceId !== undefined && items[e.instanceId]) {
          onSelectNode(items[e.instanceId].node.id);
        }
      }}
      onDoubleClick={(e: ThreeEvent<MouseEvent>) => {
        e.stopPropagation();
        if (e.instanceId !== undefined && items[e.instanceId] && onDoubleClickNode) {
          onDoubleClickNode(items[e.instanceId]);
        }
      }}
      onPointerOver={(e: ThreeEvent<PointerEvent>) => {
        e.stopPropagation();
        if (e.instanceId !== undefined && items[e.instanceId]) {
          onHoverNode(items[e.instanceId].node.id);
          document.body.style.cursor = "pointer";
        }
      }}
      onPointerOut={() => {
        onHoverNode(null);
        document.body.style.cursor = "auto";
      }}
    >
      <meshStandardMaterial
        color="#ffffff"
        roughness={0.35}
        metalness={0.2}
        emissive="#111827"
        emissiveIntensity={0.45}
        transparent={translucent}
        opacity={translucent ? 0.5 : 1.0}
      />
    </instancedMesh>
  );
}

interface InstancedRingOverlayProps {
  items: PlacedNode[];
  innerRadius: number;
  outerRadius: number;
  fixedColor?: string;
  useStatusColor?: boolean;
  opacity?: number;
  pulse?: boolean;
}

function InstancedRingOverlay({
  items,
  innerRadius,
  outerRadius,
  fixedColor,
  useStatusColor = false,
  opacity = 0.9,
  pulse = false,
}: InstancedRingOverlayProps) {
  const meshRef = useRef<THREE.InstancedMesh | null>(null);
  const count = items.length;
  const geometry = useMemo(
    () => new THREE.RingGeometry(innerRadius, outerRadius, 20),
    [innerRadius, outerRadius]
  );

  useEffect(() => () => geometry.dispose(), [geometry]);

  const baseMatrices = useMemo(() => {
    const zAxis = new THREE.Vector3(0, 0, 1);
    const quat = new THREE.Quaternion();
    return items.map((item) => {
      quat.setFromUnitVectors(zAxis, item.normal);
      const pos = new THREE.Vector3(item.position[0], item.position[1], item.position[2]);
      pos.addScaledVector(item.normal, 0.008);
      return { pos, quat: quat.clone(), scale: item.scale };
    });
  }, [items]);

  useEffect(() => {
    const mesh = meshRef.current;
    if (!mesh || count === 0) return;
    const dummy = new THREE.Object3D();
    const color = new THREE.Color();
    for (let i = 0; i < count; i += 1) {
      const m = baseMatrices[i];
      dummy.position.copy(m.pos);
      dummy.quaternion.copy(m.quat);
      dummy.scale.setScalar(m.scale);
      dummy.updateMatrix();
      mesh.setMatrixAt(i, dummy.matrix);
      const hex = useStatusColor
        ? items[i].statusHex ?? "#94a3b8"
        : fixedColor ?? items[i].colorHex;
      color.set(hex);
      mesh.setColorAt(i, color);
    }
    mesh.instanceMatrix.needsUpdate = true;
    if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
    mesh.computeBoundingSphere();
  }, [baseMatrices, count, fixedColor, items, useStatusColor]);

  const pulseDummy = useMemo(() => new THREE.Object3D(), []);
  useFrame(({ clock }) => {
    if (!pulse || !meshRef.current || count === 0) return;
    const wave = 1.0 + 0.28 * Math.sin(clock.getElapsedTime() * 3.2);
    for (let i = 0; i < count; i += 1) {
      const m = baseMatrices[i];
      pulseDummy.position.copy(m.pos);
      pulseDummy.quaternion.copy(m.quat);
      pulseDummy.scale.setScalar(m.scale * wave);
      pulseDummy.updateMatrix();
      meshRef.current.setMatrixAt(i, pulseDummy.matrix);
    }
    meshRef.current.instanceMatrix.needsUpdate = true;
  });

  if (count === 0) return null;

  return (
    <instancedMesh ref={meshRef} args={[geometry, undefined, count]} frustumCulled={false}>
      <meshBasicMaterial
        color="#ffffff"
        side={THREE.DoubleSide}
        transparent
        opacity={opacity}
        depthWrite={false}
      />
    </instancedMesh>
  );
}

interface ArcBatchGeometry {
  positions: Float32Array;
  colors: Float32Array;
}

function buildLineSegmentsBatch(
  polylines: { points: [number, number, number][]; colorHex: string; dashed?: boolean }[]
): ArcBatchGeometry | null {
  let segmentCount = 0;
  for (const poly of polylines) {
    const n = poly.points.length - 1;
    if (n <= 0) continue;
    segmentCount += poly.dashed ? Math.ceil(n / 2) : n;
  }
  if (segmentCount === 0) return null;

  const positions = new Float32Array(segmentCount * 2 * 3);
  const colors = new Float32Array(segmentCount * 2 * 3);
  const color = new THREE.Color();
  let offset = 0;

  for (const poly of polylines) {
    color.set(poly.colorHex);
    const pts = poly.points;
    for (let i = 0; i < pts.length - 1; i += 1) {
      if (poly.dashed && i % 2 === 1) continue;
      const a = pts[i];
      const b = pts[i + 1];
      positions[offset] = a[0];
      positions[offset + 1] = a[1];
      positions[offset + 2] = a[2];
      positions[offset + 3] = b[0];
      positions[offset + 4] = b[1];
      positions[offset + 5] = b[2];

      colors[offset] = color.r;
      colors[offset + 1] = color.g;
      colors[offset + 2] = color.b;
      colors[offset + 3] = color.r;
      colors[offset + 4] = color.g;
      colors[offset + 5] = color.b;
      offset += 6;
    }
  }

  return { positions, colors };
}

export function GlobeScene({
  nodes,
  links,
  nodeRuntime,
  circuits,
  partitions,
  linkThroughputBps,
  selectedNodeId,
  selectedLinkId,
  lightweightMode,
  showArcs,
  showLogicalArcs,
  showLabels,
  autoRotate,
  repositionMode,
  themeId = "obsidian-monochrome",
  showSubseaCables = true,
  showSatellites = true,
  showJurisdictionOverlay = false,
  showConfluxOverlay = true,
  cables = EMPTY_CABLES,
  satellites = EMPTY_SATS,
  countries = EMPTY_COUNTRIES,
  censorship = EMPTY_CENSORSHIP,
  linkPhysics = EMPTY_LINK_PHYSICS,
  conflux = EMPTY_CONFLUX,
  activeCommands = EMPTY_COMMANDS,
  bgpHijack,
  rpkiDefense,
  onionPow,
  circuitPadding,
  circuitXrays = [],
  liveWorld,
  agencyTradecraft,
  cameraCommand,
  onSelectNode,
  onRepositionNode,
  onClickCable,
  onClickSatellite,
  onClickLink,
  onClickCircuit,
  onDoubleClickCountry,
  onContextMenuCountry,
  onPerfUpdate,
}: GlobeSceneProps) {
  const { camera, gl } = useThree();
  const controlsRef = useRef<OrbitControlsImpl | null>(null);
  const [hoveredNodeId, setHoveredNodeId] = useState<string | null>(null);
  const [countriesGeoJson, setCountriesGeoJson] = useState<GeoJsonFeatureCollection | null>(
    cachedCountriesGeoJson
  );
  const [cameraDistance, setCameraDistance] = useState<number>(5.4);

  const theme = GLOBE_THEMES[themeId];

  // Load bundled offline Natural Earth ne_110m_admin_0_countries.geojson (zero external calls)
  useEffect(() => {
    void ensureCountryPolygonsLoaded();
    if (cachedCountriesGeoJson) {
      return;
    }
    let active = true;
    fetch("/geo/ne_110m_admin_0_countries.geojson")
      .then((res) => (res.ok ? (res.json() as Promise<GeoJsonFeatureCollection>) : null))
      .then((data) => {
        if (!active || !data) return;
        cachedCountriesGeoJson = data;
        setCountriesGeoJson(data);
      })
      .catch(() => {
        // Offline fallback gracefully retains procedural ocean sphere
      });
    return () => {
      active = false;
    };
  }, []);

  // Rasterize themed Canvas2D Earth texture (Obsidian Monochrome default + censorship + jurisdiction heatmap)
  const themedTexture = useMemo(() => {
    const tex = buildThemedEarthCanvasTexture(
      countriesGeoJson,
      themeId,
      censorship,
      showJurisdictionOverlay,
      lightweightMode
    );
    if (tex) {
      tex.anisotropy = lightweightMode ? 1 : Math.min(8, gl.capabilities.getMaxAnisotropy());
    }
    return tex;
  }, [countriesGeoJson, themeId, censorship, showJurisdictionOverlay, lightweightMode, gl]);

  useEffect(() => () => themedTexture?.dispose(), [themedTexture]);

  // Build crisp 3D hairline vector country borders right above the globe surface
  const countryBordersGeometry = useMemo(() => {
    if (!countriesGeoJson) return null;
    return buildCountryBorderGeometry(countriesGeoJson, GLOBE_RADIUS * 1.0025);
  }, [countriesGeoJson]);

  useEffect(() => () => countryBordersGeometry?.dispose(), [countryBordersGeometry]);

  // Camera transition target for Reset / Focus / Cable Cut / Attack pan controls
  const targetCameraPos = useRef<THREE.Vector3 | null>(null);
  useEffect(() => {
    if (!cameraCommand) return;
    if (cameraCommand.type === "reset") {
      targetCameraPos.current = new THREE.Vector3(0, 1.35, 5.2);
    } else if (cameraCommand.type === "focus" && cameraCommand.target) {
      const dir = new THREE.Vector3(...cameraCommand.target).normalize();
      targetCameraPos.current = dir.multiplyScalar(4.15);
    }
  }, [cameraCommand]);

  // Real FPS + draw-call + LOD telemetry sampler (runs in useFrame, emits every 500ms)
  const perfAccRef = useRef({ frames: 0, elapsed: 0, lastDistanceBucket: 5.4 });
  useFrame((_state, delta) => {
    if (targetCameraPos.current) {
      camera.position.lerp(targetCameraPos.current, Math.min(1, delta * 5.5));
      if (camera.position.distanceTo(targetCameraPos.current) < 0.03) {
        camera.position.copy(targetCameraPos.current);
        targetCameraPos.current = null;
      }
      controlsRef.current?.update();
    }

    const acc = perfAccRef.current;
    acc.frames += 1;
    acc.elapsed += delta;
    if (acc.elapsed >= 0.5) {
      const fps = Math.round(acc.frames / acc.elapsed);
      const frameTimeMs = Math.round((acc.elapsed / acc.frames) * 1000 * 10) / 10;
      const dist = camera.position.length();
      if (Math.abs(dist - acc.lastDistanceBucket) > 0.35) {
        acc.lastDistanceBucket = dist;
        setCameraDistance(dist);
      }
      const lodTier: GlobePerfTelemetry["lodTier"] =
        nodes.length >= 60 || lightweightMode
          ? "instanced-lod"
          : dist > 6.2
            ? "medium"
            : "high";
      onPerfUpdate({
        fps,
        frameTimeMs,
        drawCalls: gl.info.render.calls,
        lodTier,
      });
      acc.frames = 0;
      acc.elapsed = 0;
    }
  });

  // Compute placed nodes with shared runtime encoding
  const placedNodes = useMemo<PlacedNode[]>(() => {
    return nodes.map((node) => {
      const { geo } = resolveNodeGlobeGeo(node);
      const pos = latLonToCartesian(geo.lat, geo.lon, GLOBE_RADIUS * NODE_SURFACE_OFFSET);
      const normal = new THREE.Vector3(pos[0], pos[1], pos[2]).normalize();
      const rt = nodeRuntime[node.id];
      const runtimeStatus = rt?.status ?? "defined";
      const kindVis = GLOBE_KIND_VISUALS[node.kind];
      const colorHex = resolveEffectiveNodeHex(node.kind, runtimeStatus);
      const statusHex =
        runtimeStatus !== "defined" ? NODE_STATUS_VISUALS[runtimeStatus].hex : null;

      return {
        node,
        lat: geo.lat,
        lon: geo.lon,
        basis: geo.basis,
        position: pos,
        normal,
        colorHex,
        statusHex,
        glyph: kindVis.glyph,
        scale: nodes.length > 80 ? kindVis.scale * 0.78 : kindVis.scale,
        isSimulated: node.execution === "simulated",
        hasBridgeRing: kindVis.hasBridgeRing,
        hasRedHalo: kindVis.hasAdversaryHalo || Boolean(rt?.simulatedCompromise),
        isPulseMarker: kindVis.isPulseMarker || Boolean(rt?.introRole) || Boolean(rt?.rendRole),
        isCompromised: Boolean(rt?.simulatedCompromise),
        runtimeStatus,
      };
    });
  }, [nodes, nodeRuntime]);

  const placedById = useMemo(() => {
    const map: Record<string, PlacedNode> = {};
    for (const p of placedNodes) map[p.node.id] = p;
    return map;
  }, [placedNodes]);

  const nodePositionsById = useMemo(() => {
    const map: Record<string, { lat: number; lon: number; pos: [number, number, number] }> = {};
    for (const p of placedNodes) {
      map[p.node.id] = { lat: p.lat, lon: p.lon, pos: p.position };
    }
    return map;
  }, [placedNodes]);

  // Pre-build shared glyph geometries
  const geometries = useMemo(() => {
    const record: Record<GlobeGlyphShape, THREE.BufferGeometry> = {
      sphere: createGlyphGeometry("sphere", lightweightMode),
      octahedron: createGlyphGeometry("octahedron", lightweightMode),
      cube: createGlyphGeometry("cube", lightweightMode),
      torus: createGlyphGeometry("torus", lightweightMode),
      box: createGlyphGeometry("box", lightweightMode),
    };
    return record;
  }, [lightweightMode]);

  useEffect(() => {
    return () => {
      for (const geom of Object.values(geometries)) geom.dispose();
    };
  }, [geometries]);

  const buckets = useMemo(() => {
    const real: Record<GlobeGlyphShape, PlacedNode[]> = {
      sphere: [],
      octahedron: [],
      cube: [],
      torus: [],
      box: [],
    };
    const sim: Record<GlobeGlyphShape, PlacedNode[]> = {
      sphere: [],
      octahedron: [],
      cube: [],
      torus: [],
      box: [],
    };
    for (const item of placedNodes) {
      if (item.isSimulated) sim[item.glyph].push(item);
      else real[item.glyph].push(item);
    }
    return { real, sim };
  }, [placedNodes]);

  const bridgeRingItems = useMemo(() => placedNodes.filter((p) => p.hasBridgeRing), [placedNodes]);
  const redHaloItems = useMemo(() => placedNodes.filter((p) => p.hasRedHalo), [placedNodes]);
  const statusRingItems = useMemo(() => placedNodes.filter((p) => p.statusHex !== null), [placedNodes]);
  const pulseMarkerItems = useMemo(() => placedNodes.filter((p) => p.isPulseMarker), [placedNodes]);
  const selectedOverlayItems = useMemo(
    () => (selectedNodeId && placedById[selectedNodeId] ? [placedById[selectedNodeId]] : []),
    [selectedNodeId, placedById]
  );

  // Identify submarine cables actively carrying topology links
  const activeCableIds = useMemo(() => {
    const set = new Set<string>();
    for (const lp of Object.values(linkPhysics)) {
      if (lp.cable_id && lp.transport_medium === "subsea_fiber") {
        set.add(lp.cable_id);
      }
    }
    return set;
  }, [linkPhysics]);

  const torPaddingActive = useMemo(
    () => activeCommands.some((c) => c.command_id === "tor_padding"),
    [activeCommands]
  );

  // Batched geodesic link arcs (color-coded by DPI block / WebTunnel bypass / Failover / Conditions)
  const arcSegments = lightweightMode || nodes.length >= 60 ? 14 : 26;
  const { linkArcBatch, activeTrafficArcs, clickableLinkMidpoints } = useMemo(() => {
    if (!showArcs) {
      return {
        linkArcBatch: null,
        activeTrafficArcs: [] as ColoredParticleArc[],
        clickableLinkMidpoints: [] as { linkId: string; pos: [number, number, number]; colorHex: string }[],
      };
    }
    const polylines: { points: [number, number, number][]; colorHex: string; dashed?: boolean }[] = [];
    const trafficArcs: ColoredParticleArc[] = [];
    const midpoints: { linkId: string; pos: [number, number, number]; colorHex: string }[] = [];

    for (const link of links) {
      if (link.kind === "logical" && !showLogicalArcs) continue;
      const a = placedById[link.a];
      const b = placedById[link.b];
      if (!a || !b) continue;

      const severed = isLinkSeveredByPartitions(link.id, link.a, link.b, partitions);
      const bgpAffected = Boolean(
        bgpHijack?.active && bgpHijack.affected_link_ids.includes(link.id)
      );
      const lp = linkPhysics[link.id];
      const cableSevered = lp?.transport_medium === "severed";
      const dpiBlocked = Boolean(lp?.censorship_blocked);
      const webtunnelPierced = Boolean(lp?.webtunnel_pierced);
      const activeConds = hasActiveLinkConditions(link.conditions);

      const pts = sampleGreatCircleArcPoints(
        a.lat,
        a.lon,
        b.lat,
        b.lon,
        GLOBE_RADIUS * NODE_SURFACE_OFFSET,
        arcSegments
      );

      let colorHex: string;
      let dashed = false;
      if (severed || cableSevered || dpiBlocked) {
        colorHex = "#EF4444";
        dashed = true;
      } else if (bgpAffected) {
        // Original straight link dimmed & dashed while traffic visibly bends through Rogue AS
        colorHex = "#9F1239";
        dashed = true;
      } else if (webtunnelPierced) {
        colorHex = "#34D399";
      } else if (link.id === selectedLinkId) {
        colorHex = "#22D3EE";
      } else if (lp?.failover_active) {
        colorHex = "#F59E0B";
      } else if (link.kind === "logical") {
        colorHex = "#A78BFA";
        dashed = true;
      } else if (activeConds) {
        colorHex = theme.circuitPrimaryHex;
      } else if (link.kind === "lan") {
        colorHex = "#34D399";
      } else {
        colorHex = "#64748B";
      }

      polylines.push({ points: pts, colorHex, dashed });

      if (link.kind !== "logical" && pts.length > 2) {
        midpoints.push({
          linkId: link.id,
          pos: pts[Math.floor(pts.length / 2)],
          colorHex,
        });
      }

      // Live throughput particles driven by real backend throughput telemetry OR WebTunnel/Failover stream
      const bps = linkThroughputBps[link.id] ?? 0;
      if (!severed && !cableSevered && !dpiBlocked && link.kind !== "logical" && bps > 0) {
        const speed = Math.min(0.85, Math.max(0.18, Math.log10(bps + 10) * 0.12));
        trafficArcs.push({
          points: pts,
          speed,
          particlesPerArc: lightweightMode ? 1 : 2,
          colorHex: webtunnelPierced ? "#34D399" : theme.circuitPrimaryHex,
        });
      } else if (webtunnelPierced && !dpiBlocked) {
        trafficArcs.push({
          points: pts,
          speed: 0.36,
          particlesPerArc: lightweightMode ? 1 : 2,
          colorHex: "#34D399",
          size: 0.95,
        });
      }
    }

    return {
      linkArcBatch: buildLineSegmentsBatch(polylines),
      activeTrafficArcs: trafficArcs,
      clickableLinkMidpoints: midpoints.slice(0, 48),
    };
  }, [
    showArcs,
    showLogicalArcs,
    links,
    placedById,
    partitions,
    linkPhysics,
    selectedLinkId,
    arcSegments,
    linkThroughputBps,
    lightweightMode,
    theme.circuitPrimaryHex,
    bgpHijack,
  ]);

  // Highlighted Tor circuits drawn strictly from hops reported by Tor in runtimeStore + live circuit particles
  const { circuitArcBatch, circuitParticles } = useMemo(() => {
    const polylines: { points: [number, number, number][]; colorHex: string }[] = [];
    const cParticles: ColoredParticleArc[] = [];
    for (const circuit of Object.values(circuits)) {
      if (circuit.status === "closed" || circuit.status === "failed") continue;
      const hops = circuit.hopNodeIds;
      for (let i = 0; i < hops.length - 1; i += 1) {
        const from = placedById[hops[i]];
        const to = placedById[hops[i + 1]];
        if (!from || !to) continue;
        const pts = sampleGreatCircleArcPoints(
          from.lat,
          from.lon,
          to.lat,
          to.lon,
          GLOBE_RADIUS * NODE_SURFACE_OFFSET,
          arcSegments,
          0.08
        );
        const colorHex = torPaddingActive
          ? "#34D399"
          : circuit.purpose?.startsWith("HS_")
            ? theme.circuitHsHex
            : theme.circuitPrimaryHex;
        polylines.push({ points: pts, colorHex });
        cParticles.push({
          points: pts,
          speed: 0.42,
          particlesPerArc: lightweightMode ? 1 : 2,
          colorHex,
          size: 1.0,
        });
      }
    }
    return {
      circuitArcBatch: buildLineSegmentsBatch(polylines),
      circuitParticles: cParticles,
    };
  }, [circuits, placedById, arcSegments, torPaddingActive, theme, lightweightMode]);

  const linkLineGeometry = useMemo(() => {
    if (!linkArcBatch) return null;
    const geom = new THREE.BufferGeometry();
    geom.setAttribute("position", new THREE.BufferAttribute(linkArcBatch.positions, 3));
    geom.setAttribute("color", new THREE.BufferAttribute(linkArcBatch.colors, 3));
    return geom;
  }, [linkArcBatch]);

  useEffect(() => () => linkLineGeometry?.dispose(), [linkLineGeometry]);

  const circuitLineGeometry = useMemo(() => {
    if (!circuitArcBatch) return null;
    const geom = new THREE.BufferGeometry();
    geom.setAttribute("position", new THREE.BufferAttribute(circuitArcBatch.positions, 3));
    geom.setAttribute("color", new THREE.BufferAttribute(circuitArcBatch.colors, 3));
    return geom;
  }, [circuitArcBatch]);

  useEffect(() => () => circuitLineGeometry?.dispose(), [circuitLineGeometry]);

  // LOD label selection
  const visibleLabels = useMemo(() => {
    if (showLabels && placedNodes.length <= 24 && !lightweightMode && cameraDistance < 6.4) {
      return placedNodes;
    }
    const focused: PlacedNode[] = [];
    if (selectedNodeId && placedById[selectedNodeId]) {
      focused.push(placedById[selectedNodeId]);
    }
    if (hoveredNodeId && hoveredNodeId !== selectedNodeId && placedById[hoveredNodeId]) {
      focused.push(placedById[hoveredNodeId]);
    }
    return focused;
  }, [showLabels, placedNodes, lightweightMode, cameraDistance, selectedNodeId, hoveredNodeId, placedById]);

  const handleGlobeSurfaceClick = (e: ThreeEvent<MouseEvent>) => {
    e.stopPropagation();
    if (repositionMode && selectedNodeId) {
      const { lat, lon } = cartesianToLatLon(e.point.x, e.point.y, e.point.z);
      onRepositionNode(
        selectedNodeId,
        Math.round(lat * 100) / 100,
        Math.round(lon * 100) / 100
      );
      return;
    }
    onSelectNode(null);
  };

  const handleGlobeSurfaceDoubleClick = (e: ThreeEvent<MouseEvent>) => {
    e.stopPropagation();
    if (!onDoubleClickCountry) return;
    const { lat, lon } = cartesianToLatLon(e.point.x, e.point.y, e.point.z);
    const picked = pickCountryAtLatLon(lat, lon, countries);
    if (picked) {
      onDoubleClickCountry(picked);
    }
  };

  const handleNodeDoubleClick = (item: PlacedNode) => {
    if (!onDoubleClickCountry) return;
    const cfg = (item.node.config ?? {}) as Record<string, unknown>;
    const rawCode = cfg.country_code ?? cfg.country ?? cfg.iso2 ?? cfg.cc;
    const iso = normalizeCountryCode(rawCode, countries);
    if (iso) {
      const cat = countries.find((c) => c.code.toUpperCase() === iso);
      onDoubleClickCountry({
        code: iso,
        name: cat?.name ?? iso,
        lat: item.lat,
        lon: item.lon,
        matchedByPolygon: true,
      });
      return;
    }
    const picked = pickCountryAtLatLon(item.lat, item.lon, countries);
    if (picked) {
      onDoubleClickCountry(picked);
    }
  };

  const handleGlobeSurfaceContextMenu = (e: ThreeEvent<MouseEvent>) => {
    e.stopPropagation();
    e.nativeEvent.preventDefault();
    if (!onContextMenuCountry) return;
    const { lat, lon } = cartesianToLatLon(e.point.x, e.point.y, e.point.z);
    const picked = pickCountryAtLatLon(lat, lon, countries);
    if (picked) {
      onContextMenuCountry(picked, e.nativeEvent.clientX, e.nativeEvent.clientY);
    }
  };

  const sphereW = lightweightMode ? 32 : 64;
  const sphereH = lightweightMode ? 24 : 48;

  return (
    <>
      <color attach="background" args={[theme.voidBg]} />
      <ambientLight intensity={lightweightMode ? theme.ambientIntensity + 0.15 : theme.ambientIntensity} />
      <directionalLight position={[6, 4, 6]} intensity={lightweightMode ? 0.95 : theme.sunIntensity} color="#e0f2fe" />
      {!lightweightMode && (
        <directionalLight position={[-6, -3, -5]} intensity={0.42} color={theme.atmosphereHex} />
      )}

      {/* Earth Sphere rendered offline from Natural Earth ne_110m_admin_0_countries.geojson */}
      <mesh
        onClick={handleGlobeSurfaceClick}
        onDoubleClick={handleGlobeSurfaceDoubleClick}
        onContextMenu={handleGlobeSurfaceContextMenu}
      >
        <sphereGeometry args={[GLOBE_RADIUS, sphereW, sphereH]} />
        <meshStandardMaterial
          map={themedTexture ?? undefined}
          color={themedTexture ? "#ffffff" : theme.oceanHex}
          roughness={0.88}
          metalness={0.06}
        />
      </mesh>

      {/* Crisp 3D Vector Hairline Country Borders */}
      {countryBordersGeometry && (
        <lineSegments geometry={countryBordersGeometry}>
          <lineBasicMaterial color={theme.borderHex} transparent opacity={0.78} />
        </lineSegments>
      )}

      {/* Subtle atmospheric rim */}
      {!lightweightMode && (
        <mesh scale={[1.032, 1.032, 1.032]}>
          <sphereGeometry args={[GLOBE_RADIUS, 36, 24]} />
          <meshBasicMaterial
            color={theme.atmosphereHex}
            transparent
            opacity={theme.atmosphereOpacity}
            side={THREE.BackSide}
            depthWrite={false}
          />
        </mesh>
      )}

      {/* Phase 14: Interactive Submarine Cables & Coastal Landing Stations */}
      {showSubseaCables && cables.length > 0 && (
        <SubmarineCablesLayer
          cables={cables}
          activeCableIds={activeCableIds}
          operationalColor={theme.cableOperationalHex}
          severedColor={theme.cableSeveredHex}
          lightweight={lightweightMode}
          onClickCable={(c) => onClickCable?.(c)}
        />
      )}

      {/* Phase 14: Interactive Orbiting Satellites (LEO / MEO / GEO) & Orbital Relay Beams */}
      {showSatellites && satellites.length > 0 && (
        <OrbitalSatellitesLayer
          satellites={satellites}
          linkPhysics={linkPhysics}
          nodePositionsById={nodePositionsById}
          lightweight={lightweightMode}
          onClickSatellite={(s) => onClickSatellite?.(s)}
        />
      )}

      {/* Instanced Node Glyphs (Real + Translucent Simulated) */}
      {GLYPH_SHAPES.map((shape) => (
        <InstancedGlyphBucket
          key={`real-${shape}`}
          items={buckets.real[shape]}
          geometry={geometries[shape]}
          translucent={false}
          selectedNodeId={selectedNodeId}
          onSelectNode={(id) => onSelectNode(id)}
          onDoubleClickNode={handleNodeDoubleClick}
          onHoverNode={setHoveredNodeId}
        />
      ))}
      {GLYPH_SHAPES.map((shape) => (
        <InstancedGlyphBucket
          key={`sim-${shape}`}
          items={buckets.sim[shape]}
          geometry={geometries[shape]}
          translucent
          selectedNodeId={selectedNodeId}
          onSelectNode={(id) => onSelectNode(id)}
          onDoubleClickNode={handleNodeDoubleClick}
          onHoverNode={setHoveredNodeId}
        />
      ))}

      {/* Kind & Runtime Overlays */}
      <InstancedRingOverlay
        items={bridgeRingItems}
        innerRadius={0.052}
        outerRadius={0.068}
        fixedColor="#818cf8"
        opacity={0.95}
      />
      <InstancedRingOverlay
        items={redHaloItems}
        innerRadius={0.056}
        outerRadius={0.08}
        fixedColor="#fb7185"
        opacity={0.9}
        pulse={!lightweightMode}
      />
      <InstancedRingOverlay
        items={statusRingItems}
        innerRadius={0.048}
        outerRadius={0.062}
        useStatusColor
        opacity={0.95}
      />
      <InstancedRingOverlay
        items={pulseMarkerItems}
        innerRadius={0.054}
        outerRadius={0.074}
        fixedColor="#e879f9"
        opacity={0.85}
        pulse
      />
      <InstancedRingOverlay
        items={selectedOverlayItems}
        innerRadius={0.068}
        outerRadius={0.092}
        fixedColor="#22d3ee"
        opacity={1.0}
      />

      {/* Batched Link Arcs */}
      {linkLineGeometry && (
        <lineSegments geometry={linkLineGeometry}>
          <lineBasicMaterial vertexColors transparent opacity={0.8} />
        </lineSegments>
      )}

      {/* Clickable Arc Inspector Nodes at Link Midpoints */}
      {onClickLink &&
        clickableLinkMidpoints.map((mp) => (
          <mesh
            key={`arc-hit-${mp.linkId}`}
            position={mp.pos}
            onClick={(e: ThreeEvent<MouseEvent>) => {
              e.stopPropagation();
              onClickLink(mp.linkId);
            }}
            onPointerOver={(e: ThreeEvent<PointerEvent>) => {
              e.stopPropagation();
              document.body.style.cursor = "pointer";
            }}
            onPointerOut={() => {
              document.body.style.cursor = "auto";
            }}
          >
            <sphereGeometry args={[0.024, 6, 6]} />
            <meshBasicMaterial color={mp.colorHex} transparent opacity={0.55} />
          </mesh>
        ))}

      {/* Highlighted Tor Circuits (ordered by Tor-reported hops) */}
      {circuitLineGeometry && (
        <lineSegments geometry={circuitLineGeometry}>
          <lineBasicMaterial vertexColors transparent opacity={0.98} />
        </lineSegments>
      )}

      {/* Phase 17: Clickable Active Circuit Onion-Peel X-Ray Nodes at Circuit Midpoints */}
      {onClickCircuit &&
        circuitXrays.map((xray) => {
          const hopIds = xray.hop_node_ids;
          if (hopIds.length < 2) return null;
          const a = nodePositionsById[hopIds[0]];
          const b = nodePositionsById[hopIds[1]];
          if (!a || !b) return null;
          const pts = sampleGreatCircleArcPoints(
            a.lat,
            a.lon,
            b.lat,
            b.lon,
            GLOBE_RADIUS * 1.022,
            8,
            0.18
          );
          const mid = pts[Math.floor(pts.length / 2)];
          return (
            <mesh
              key={`xray-hit-${xray.circuit_id}`}
              position={mid}
              onClick={(e: ThreeEvent<MouseEvent>) => {
                e.stopPropagation();
                onClickCircuit(xray);
              }}
              onPointerOver={(e: ThreeEvent<PointerEvent>) => {
                e.stopPropagation();
                document.body.style.cursor = "pointer";
              }}
              onPointerOut={() => {
                document.body.style.cursor = "auto";
              }}
            >
              <octahedronGeometry args={[0.032, 0]} />
              <meshBasicMaterial color="#22D3EE" transparent opacity={0.85} />
            </mesh>
          );
        })}

      {/* Phase 17: Adaptive Circuit Padding State Machine VFX Layer */}
      {circuitPadding?.enabled && (
        <CircuitPaddingVfxLayer
          circuitPadding={circuitPadding}
          nodePositionsById={nodePositionsById}
          lightweight={lightweightMode}
        />
      )}

      {/* Phase 14: Conflux Dual-Leg Multipath Visualization (Proposal 329) */}
      {showConfluxOverlay && (
        <ConfluxDualLegLayer
          conflux={conflux}
          nodePositionsById={nodePositionsById}
          lightweight={lightweightMode}
        />
      )}

      {/* Phase 14: All-Phase Attack & Defence 3D VFX */}
      {activeCommands.length > 0 && (
        <AttackDefenceVfxLayer
          activeCommands={activeCommands}
          nodePositionsById={nodePositionsById}
          lightweight={lightweightMode}
        />
      )}

      {/* Phase 15: BGP Prefix Hijacking, Asymmetric RAPTOR & RPKI/Counter-RAPTOR Layer */}
      {(bgpHijack?.status !== "idle" || rpkiDefense?.enabled) && (
        <BgpRaptorRpkiLayer
          bgpHijack={bgpHijack}
          rpkiDefense={rpkiDefense}
          nodePositionsById={nodePositionsById}
          lightweight={lightweightMode}
        />
      )}

      {/* Phase 16: Tor v3 Onion Service Intro-Point Flood & Equi-X PoW Defense Layer */}
      {onionPow && (onionPow.flood_active || onionPow.pow_enabled || onionPow.intro_dos_enabled) && (
        <OnionPowVfxLayer
          onionPow={onionPow}
          nodePositionsById={nodePositionsById}
          lightweight={lightweightMode}
        />
      )}

      {/* Phase 18: Live World (Tor Onionoo) Country Weight Beacons & Agency Tradecraft VFX */}
      <LiveWorldOverlayLayer liveWorld={liveWorld} lightweight={lightweightMode} />
      <AgencyTradecraftVfxLayer
        agencyTradecraft={agencyTradecraft}
        cables={cables}
        satellites={satellites}
        nodePositionsById={nodePositionsById}
        lightweight={lightweightMode}
      />

      {/* Real-Time Data Flow Packet Particles (Link throughput + Live Tor Circuits) */}
      <ColoredParticleStream
        arcs={[...activeTrafficArcs, ...circuitParticles]}
        lightweight={lightweightMode}
      />

      {/* LOD-bounded HTML Node Labels */}
      {visibleLabels.map((item) => {
        const isSelected = item.node.id === selectedNodeId;
        const cc =
          typeof item.node.config?.country_code === "string"
            ? item.node.config.country_code
            : null;
        return (
          <Html
            key={item.node.id}
            position={[
              item.position[0] * 1.04,
              item.position[1] * 1.04,
              item.position[2] * 1.04,
            ]}
            center
            style={{ pointerEvents: "none" }}
          >
            <div
              className={`whitespace-nowrap rounded border px-1.5 py-0.5 font-mono text-[10px] shadow-md ${
                isSelected
                  ? "border-cyan-400 bg-slate-950/95 text-cyan-200"
                  : "border-slate-700/90 bg-slate-950/85 text-slate-200"
              }`}
            >
              <span>{item.node.name}</span>
              {cc && <span className="ml-1 text-[9px] text-cyan-300">[{cc}]</span>}
              {item.isSimulated && (
                <span className="ml-1 rounded bg-amber-950 px-1 text-[9px] text-amber-300">
                  SIM
                </span>
              )}
              {item.node.kind === "adversary" && (
                <span className="ml-1 rounded bg-rose-950 px-1 text-[9px] text-rose-200">
                  SIMULATED INTENT
                </span>
              )}
              {item.isCompromised && (
                <span className="ml-1 rounded bg-rose-950 px-1 text-[9px] text-rose-200">
                  SIMULATED COMPROMISE
                </span>
              )}
              {item.runtimeStatus !== "defined" && (
                <span
                  className="ml-1 font-semibold uppercase"
                  style={{ color: item.statusHex ?? "#94a3b8" }}
                >
                  {item.runtimeStatus}
                </span>
              )}
            </div>
          </Html>
        );
      })}

      <OrbitControls
        ref={controlsRef}
        enablePan={false}
        enableDamping
        dampingFactor={0.08}
        minDistance={2.55}
        maxDistance={10.0}
        rotateSpeed={0.65}
        zoomSpeed={0.85}
        autoRotate={autoRotate && !repositionMode}
        autoRotateSpeed={0.45}
      />
    </>
  );
}
