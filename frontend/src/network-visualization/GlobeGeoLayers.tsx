import { useEffect, useMemo, useRef } from "react";
import { useFrame, type ThreeEvent } from "@react-three/fiber";
import * as THREE from "three";
import type {
  ActiveGlobeCommandModel,
  AgencyTradecraftStateModel,
  BgpHijackStateModel,
  CircuitPaddingStateModel,
  ConfluxStateModel,
  GeoLinkPhysicsModel,
  LiveWorldStateModel,
  OnionPowStateModel,
  OrbitalShell,
  RpkiCounterRaptorStateModel,
  SatelliteModel,
  SubmarineCableModel,
} from "../types/api";
import {
  GLOBE_RADIUS,
  latLonToCartesian,
  sampleGreatCircleArcPoints,
} from "./projection";

const CABLE_SURFACE_RADIUS = GLOBE_RADIUS * 1.0055;
const NODE_SURFACE_RADIUS = GLOBE_RADIUS * 1.018;

const SHELL_ORBIT_RADIUS: Record<OrbitalShell, number> = {
  LEO: GLOBE_RADIUS * 1.16,
  MEO: GLOBE_RADIUS * 1.36,
  GEO: GLOBE_RADIUS * 1.62,
};

const SHELL_COLORS: Record<OrbitalShell, string> = {
  LEO: "#38BDF8",
  MEO: "#A78BFA",
  GEO: "#FBBF24",
};

export interface ColoredParticleArc {
  points: [number, number, number][];
  speed: number;
  particlesPerArc: number;
  colorHex: string;
  size?: number;
}

export function ColoredParticleStream({
  arcs,
  lightweight,
}: {
  arcs: ColoredParticleArc[];
  lightweight: boolean;
}) {
  const meshRef = useRef<THREE.InstancedMesh | null>(null);
  const geometry = useMemo(() => new THREE.SphereGeometry(0.022, 8, 6), []);
  useEffect(() => () => geometry.dispose(), [geometry]);

  const totalParticles = useMemo(
    () => arcs.reduce((acc, a) => acc + a.particlesPerArc, 0),
    [arcs]
  );

  useEffect(() => {
    const mesh = meshRef.current;
    if (!mesh || totalParticles === 0) return;
    const color = new THREE.Color();
    let idx = 0;
    for (const arc of arcs) {
      color.set(arc.colorHex);
      for (let p = 0; p < arc.particlesPerArc; p += 1) {
        mesh.setColorAt(idx, color);
        idx += 1;
      }
    }
    if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
  }, [arcs, totalParticles]);

  const dummy = useMemo(() => new THREE.Object3D(), []);
  useFrame(({ clock }) => {
    const mesh = meshRef.current;
    if (!mesh || totalParticles === 0) return;
    const elapsed = clock.getElapsedTime();
    let idx = 0;
    for (const arc of arcs) {
      const pts = arc.points;
      const maxSeg = pts.length - 1;
      if (maxSeg <= 0) continue;
      for (let p = 0; p < arc.particlesPerArc; p += 1) {
        const phase = (elapsed * arc.speed + p / arc.particlesPerArc) % 1;
        const f = phase * maxSeg;
        const i0 = Math.min(maxSeg - 1, Math.floor(f));
        const frac = f - i0;
        const a = pts[i0];
        const b = pts[i0 + 1];
        dummy.position.set(
          a[0] + (b[0] - a[0]) * frac,
          a[1] + (b[1] - a[1]) * frac,
          a[2] + (b[2] - a[2]) * frac
        );
        const s = (arc.size ?? 1.0) * (lightweight ? 0.78 : 1.0);
        dummy.scale.setScalar(s);
        dummy.updateMatrix();
        mesh.setMatrixAt(idx, dummy.matrix);
        idx += 1;
      }
    }
    mesh.instanceMatrix.needsUpdate = true;
  });

  if (totalParticles === 0) return null;

  return (
    <instancedMesh ref={meshRef} args={[geometry, undefined, totalParticles]} frustumCulled={false}>
      <meshBasicMaterial color="#ffffff" />
    </instancedMesh>
  );
}

/**
 * Sample points along a submarine cable's waypoints hugging the ocean floor.
 */
function sampleSubmarineCablePoints(
  cable: SubmarineCableModel,
  radius: number = CABLE_SURFACE_RADIUS
): [number, number, number][] {
  const pts: [number, number, number][] = [];
  const wps = cable.waypoints;
  if (wps.length < 2) return pts;
  for (let i = 0; i < wps.length - 1; i += 1) {
    const [lonA, latA] = wps[i];
    const [lonB, latB] = wps[i + 1];
    const segPts = sampleGreatCircleArcPoints(latA, lonA, latB, lonB, radius, 6, -radius * 0.036);
    for (let j = i === 0 ? 0 : 1; j < segPts.length; j += 1) {
      pts.push(segPts[j]);
    }
  }
  return pts;
}

interface SubmarineCableMeshProps {
  cable: SubmarineCableModel;
  operationalColor: string;
  severedColor: string;
  active: boolean;
  onClickCable: (cable: SubmarineCableModel) => void;
}

function SubmarineCableTube({
  cable,
  operationalColor,
  severedColor,
  active,
  onClickCable,
}: SubmarineCableMeshProps) {
  const tubeGeometry = useMemo(() => {
    const rawPts = sampleSubmarineCablePoints(cable, CABLE_SURFACE_RADIUS);
    if (rawPts.length < 2) return null;
    const vectors = rawPts.map((p) => new THREE.Vector3(p[0], p[1], p[2]));
    const curve = new THREE.CatmullRomCurve3(vectors);
    const tubeRadius = cable.status === "severed" ? 0.011 : active ? 0.0095 : 0.0065;
    return new THREE.TubeGeometry(curve, Math.max(24, rawPts.length * 2), tubeRadius, 5, false);
  }, [cable, active]);

  useEffect(() => () => tubeGeometry?.dispose(), [tubeGeometry]);

  const breakPos = useMemo(() => {
    const pos = latLonToCartesian(
      cable.midpoint.lat,
      cable.midpoint.lon,
      CABLE_SURFACE_RADIUS + 0.02
    );
    return new THREE.Vector3(pos[0], pos[1], pos[2]);
  }, [cable.midpoint.lat, cable.midpoint.lon]);

  const breakRingRef = useRef<THREE.Mesh | null>(null);
  useFrame(({ clock }) => {
    if (!breakRingRef.current || cable.status !== "severed") return;
    const s = 1.0 + 0.45 * Math.sin(clock.getElapsedTime() * 5.0);
    breakRingRef.current.scale.setScalar(s);
    breakRingRef.current.lookAt(0, 0, 0);
  });

  if (!tubeGeometry) return null;

  const color = cable.status === "severed" ? severedColor : active ? "#22D3EE" : operationalColor;

  return (
    <group>
      <mesh
        geometry={tubeGeometry}
        onClick={(e: ThreeEvent<MouseEvent>) => {
          e.stopPropagation();
          onClickCable(cable);
        }}
        onPointerOver={(e: ThreeEvent<PointerEvent>) => {
          e.stopPropagation();
          document.body.style.cursor = "pointer";
        }}
        onPointerOut={() => {
          document.body.style.cursor = "auto";
        }}
      >
        <meshBasicMaterial
          color={color}
          transparent
          opacity={cable.status === "severed" ? 0.96 : active ? 0.92 : 0.48}
        />
      </mesh>
      {cable.status === "severed" && (
        <mesh ref={breakRingRef} position={breakPos}>
          <ringGeometry args={[0.04, 0.072, 20]} />
          <meshBasicMaterial
            color="#EF4444"
            side={THREE.DoubleSide}
            transparent
            opacity={0.95}
          />
        </mesh>
      )}
    </group>
  );
}

export interface SubmarineCablesLayerProps {
  cables: SubmarineCableModel[];
  activeCableIds: Set<string>;
  operationalColor: string;
  severedColor: string;
  lightweight: boolean;
  onClickCable: (cable: SubmarineCableModel) => void;
}

export function SubmarineCablesLayer({
  cables,
  activeCableIds,
  operationalColor,
  severedColor,
  lightweight,
  onClickCable,
}: SubmarineCablesLayerProps) {
  // Instanced coastal landing stations across all cables
  const landingStations = useMemo(() => {
    const seen = new Map<string, [number, number, number]>();
    for (const c of cables) {
      for (const ls of c.landing_stations) {
        const key = `${ls.name}:${ls.country_code}`;
        if (!seen.has(key)) {
          seen.set(key, latLonToCartesian(ls.lat, ls.lon, CABLE_SURFACE_RADIUS + 0.008));
        }
      }
    }
    return Array.from(seen.values());
  }, [cables]);

  const lsMeshRef = useRef<THREE.InstancedMesh | null>(null);
  const lsGeom = useMemo(() => new THREE.SphereGeometry(0.015, 8, 6), []);
  useEffect(() => () => lsGeom.dispose(), [lsGeom]);

  useEffect(() => {
    const mesh = lsMeshRef.current;
    if (!mesh || landingStations.length === 0) return;
    const dummy = new THREE.Object3D();
    for (let i = 0; i < landingStations.length; i += 1) {
      const p = landingStations[i];
      dummy.position.set(p[0], p[1], p[2]);
      dummy.scale.setScalar(1);
      dummy.updateMatrix();
      mesh.setMatrixAt(i, dummy.matrix);
    }
    mesh.instanceMatrix.needsUpdate = true;
  }, [landingStations]);

  const activeCableParticles = useMemo<ColoredParticleArc[]>(() => {
    const arcs: ColoredParticleArc[] = [];
    for (const cable of cables) {
      if (cable.status !== "operational" || !activeCableIds.has(cable.id)) continue;
      const pts = sampleSubmarineCablePoints(cable, CABLE_SURFACE_RADIUS + 0.008);
      if (pts.length >= 2) {
        arcs.push({
          points: pts,
          speed: 0.28,
          particlesPerArc: lightweight ? 1 : 3,
          colorHex: "#38BDF8",
          size: 0.85,
        });
      }
    }
    return arcs;
  }, [cables, activeCableIds, lightweight]);

  return (
    <group>
      {cables.map((cable) => (
        <SubmarineCableTube
          key={cable.id}
          cable={cable}
          operationalColor={operationalColor}
          severedColor={severedColor}
          active={activeCableIds.has(cable.id)}
          onClickCable={onClickCable}
        />
      ))}
      {landingStations.length > 0 && (
        <instancedMesh
          ref={lsMeshRef}
          args={[lsGeom, undefined, landingStations.length]}
          frustumCulled={false}
        >
          <meshBasicMaterial color="#7DD3FC" transparent opacity={0.85} />
        </instancedMesh>
      )}
      <ColoredParticleStream arcs={activeCableParticles} lightweight={lightweight} />
    </group>
  );
}

export interface OrbitalSatellitesLayerProps {
  satellites: SatelliteModel[];
  linkPhysics: Record<string, GeoLinkPhysicsModel>;
  nodePositionsById: Record<string, { lat: number; lon: number; pos: [number, number, number] }>;
  lightweight: boolean;
  onClickSatellite: (sat: SatelliteModel) => void;
}

export function OrbitalSatellitesLayer({
  satellites,
  linkPhysics,
  nodePositionsById,
  lightweight,
  onClickSatellite,
}: OrbitalSatellitesLayerProps) {
  const satGroupRefs = useRef<Record<string, THREE.Group | null>>({});

  // Compute current satellite base XYZ (and orbit smoothly in useFrame)
  const satBaseCoords = useMemo(() => {
    const map: Record<string, [number, number, number]> = {};
    for (const sat of satellites) {
      const r = SHELL_ORBIT_RADIUS[sat.shell];
      map[sat.id] = latLonToCartesian(sat.base_lat_deg, sat.base_lon_deg, r);
    }
    return map;
  }, [satellites]);

  // Animate orbital motion for LEO & MEO satellites while keeping GEO stationary
  useFrame(({ clock }) => {
    const t = clock.getElapsedTime();
    for (const sat of satellites) {
      const grp = satGroupRefs.current[sat.id];
      if (!grp) continue;
      const r = SHELL_ORBIT_RADIUS[sat.shell];
      const lonOffset = sat.status === "operational" ? t * sat.orbital_speed_deg_s : 0;
      let lon = ((sat.base_lon_deg + lonOffset + 180) % 360) - 180;
      if (lon < -180) lon += 360;
      const lat =
        sat.shell === "GEO"
          ? 0
          : Math.max(
              -sat.inclination_deg,
              Math.min(
                sat.inclination_deg,
                sat.base_lat_deg + Math.sin(t * 0.22 + sat.base_lon_deg * 0.05) * 6.0
              )
            );
      const pos = latLonToCartesian(lat, lon, r);
      grp.position.set(pos[0], pos[1], pos[2]);
      grp.lookAt(0, 0, 0);
    }
  });

  // Build orbital ring tracks (subtle dashed/translucent rings for LEO, MEO, GEO)
  const orbitRings = useMemo(() => {
    return (["LEO", "MEO", "GEO"] as OrbitalShell[]).map((shell) => {
      const r = SHELL_ORBIT_RADIUS[shell];
      const pts: number[] = [];
      const segs = lightweight ? 48 : 84;
      for (let i = 0; i < segs; i += 1) {
        const a0 = (i / segs) * Math.PI * 2;
        const a1 = ((i + 1) / segs) * Math.PI * 2;
        pts.push(Math.cos(a0) * r, 0, Math.sin(a0) * r, Math.cos(a1) * r, 0, Math.sin(a1) * r);
      }
      const geom = new THREE.BufferGeometry();
      geom.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
      return { shell, geom, color: SHELL_COLORS[shell] };
    });
  }, [lightweight]);

  useEffect(() => {
    return () => {
      for (const ring of orbitRings) ring.geom.dispose();
    };
  }, [orbitRings]);

  // Build uplink/downlink beams for links routed via satellite + LEO Inter-Satellite Optical Links (ISLs)
  const { beamGeometry, beamParticles } = useMemo(() => {
    const posArr: number[] = [];
    const colArr: number[] = [];
    const particles: ColoredParticleArc[] = [];
    const col = new THREE.Color();

    // 1. Inter-satellite optical links between adjacent operational LEO satellites
    const opLeo = satellites.filter((s) => s.shell === "LEO" && s.status === "operational");
    if (opLeo.length >= 2) {
      col.set("#38BDF8");
      for (let i = 0; i < opLeo.length; i += 1) {
        const a = satBaseCoords[opLeo[i].id];
        const b = satBaseCoords[opLeo[(i + 1) % opLeo.length].id];
        if (!a || !b) continue;
        posArr.push(a[0], a[1], a[2], b[0], b[1], b[2]);
        colArr.push(col.r, col.g, col.b, col.r, col.g, col.b);
      }
    }

    // 2. Ground <-> Satellite uplink/downlink beams for every link currently using orbital transport
    for (const lp of Object.values(linkPhysics)) {
      if (!lp.satellite_id) continue;
      const sat = satellites.find((s) => s.id === lp.satellite_id);
      if (!sat || sat.status !== "operational") continue;
      const satPos = satBaseCoords[sat.id];
      const na = nodePositionsById[lp.a];
      const nb = nodePositionsById[lp.b];
      if (!satPos || !na || !nb) continue;
      const beamHex = SHELL_COLORS[sat.shell];
      col.set(beamHex);

      // Uplink A -> Satellite -> Downlink B
      posArr.push(na.pos[0], na.pos[1], na.pos[2], satPos[0], satPos[1], satPos[2]);
      colArr.push(col.r, col.g, col.b, col.r, col.g, col.b);
      posArr.push(satPos[0], satPos[1], satPos[2], nb.pos[0], nb.pos[1], nb.pos[2]);
      colArr.push(col.r, col.g, col.b, col.r, col.g, col.b);

      particles.push({
        points: [na.pos, satPos, nb.pos],
        speed: sat.shell === "LEO" ? 0.55 : sat.shell === "MEO" ? 0.32 : 0.16,
        particlesPerArc: lightweight ? 1 : 2,
        colorHex: beamHex,
        size: 1.05,
      });
    }

    if (posArr.length === 0) return { beamGeometry: null, beamParticles: [] as ColoredParticleArc[] };
    const geom = new THREE.BufferGeometry();
    geom.setAttribute("position", new THREE.Float32BufferAttribute(posArr, 3));
    geom.setAttribute("color", new THREE.Float32BufferAttribute(colArr, 3));
    return { beamGeometry: geom, beamParticles: particles };
  }, [satellites, satBaseCoords, linkPhysics, nodePositionsById, lightweight]);

  useEffect(() => () => beamGeometry?.dispose(), [beamGeometry]);

  return (
    <group>
      {/* Subtle orbital shell rings */}
      {orbitRings.map((ring) => (
        <lineSegments key={ring.shell} geometry={ring.geom}>
          <lineBasicMaterial color={ring.color} transparent opacity={0.14} />
        </lineSegments>
      ))}

      {/* Uplink/Downlink & Inter-Satellite Optical Beams */}
      {beamGeometry && (
        <lineSegments geometry={beamGeometry}>
          <lineBasicMaterial vertexColors transparent opacity={0.78} />
        </lineSegments>
      )}

      {/* Animated Orbital Packet Particles */}
      <ColoredParticleStream arcs={beamParticles} lightweight={lightweight} />

      {/* Interactive Satellite Bus + Solar Panel Meshes */}
      {satellites.map((sat) => {
        const isOp = sat.status === "operational";
        const shellColor = isOp ? SHELL_COLORS[sat.shell] : "#475569";
        const initPos = satBaseCoords[sat.id];
        return (
          <group
            key={sat.id}
            ref={(el) => {
              satGroupRefs.current[sat.id] = el;
            }}
            position={initPos}
            onClick={(e: ThreeEvent<MouseEvent>) => {
              e.stopPropagation();
              onClickSatellite(sat);
            }}
            onPointerOver={(e: ThreeEvent<PointerEvent>) => {
              e.stopPropagation();
              document.body.style.cursor = "pointer";
            }}
            onPointerOut={() => {
              document.body.style.cursor = "auto";
            }}
          >
            {/* Satellite core bus */}
            <mesh>
              <octahedronGeometry args={[sat.shell === "GEO" ? 0.055 : 0.042, 0]} />
              <meshStandardMaterial
                color={shellColor}
                emissive={isOp ? shellColor : "#1E293B"}
                emissiveIntensity={isOp ? 0.7 : 0.15}
                roughness={0.3}
                metalness={0.4}
              />
            </mesh>
            {/* Solar panel wings */}
            <mesh>
              <boxGeometry args={[0.14, 0.012, 0.036]} />
              <meshBasicMaterial color={isOp ? "#E0F2FE" : "#334155"} transparent opacity={isOp ? 0.85 : 0.4} />
            </mesh>
            {!isOp && (
              <mesh>
                <ringGeometry args={[0.06, 0.078, 16]} />
                <meshBasicMaterial color="#EF4444" side={THREE.DoubleSide} />
              </mesh>
            )}
          </group>
        );
      })}
    </group>
  );
}

export interface ConfluxDualLegLayerProps {
  conflux: ConfluxStateModel;
  nodePositionsById: Record<string, { lat: number; lon: number; pos: [number, number, number] }>;
  lightweight: boolean;
}

export function ConfluxDualLegLayer({
  conflux,
  nodePositionsById,
  lightweight,
}: ConfluxDualLegLayerProps) {
  const { legAGeom, legBGeom, particles } = useMemo(() => {
    if (!conflux.enabled) {
      return { legAGeom: null, legBGeom: null, particles: [] as ColoredParticleArc[] };
    }
    const buildLeg = (
      hops: string[] | undefined,
      colorHex: string,
      extraAlt: number
    ): { geom: THREE.BufferGeometry | null; arcs: ColoredParticleArc[] } => {
      if (!hops || hops.length < 2) return { geom: null, arcs: [] };
      const posArr: number[] = [];
      const arcs: ColoredParticleArc[] = [];
      for (let i = 0; i < hops.length - 1; i += 1) {
        const a = nodePositionsById[hops[i]];
        const b = nodePositionsById[hops[i + 1]];
        if (!a || !b) continue;
        const pts = sampleGreatCircleArcPoints(
          a.lat,
          a.lon,
          b.lat,
          b.lon,
          NODE_SURFACE_RADIUS,
          lightweight ? 16 : 28,
          extraAlt
        );
        for (let k = 0; k < pts.length - 1; k += 1) {
          posArr.push(pts[k][0], pts[k][1], pts[k][2], pts[k + 1][0], pts[k + 1][1], pts[k + 1][2]);
        }
        arcs.push({
          points: pts,
          speed: 0.42,
          particlesPerArc: lightweight ? 2 : 3,
          colorHex,
          size: 1.15,
        });
      }
      if (posArr.length === 0) return { geom: null, arcs: [] };
      const g = new THREE.BufferGeometry();
      g.setAttribute("position", new THREE.Float32BufferAttribute(posArr, 3));
      return { geom: g, arcs };
    };

    const legA = buildLeg(conflux.leg_a_node_ids, "#22D3EE", 0.14);
    const legB = buildLeg(conflux.leg_b_node_ids, "#E879F9", 0.24);
    return {
      legAGeom: legA.geom,
      legBGeom: legB.geom,
      particles: [...legA.arcs, ...legB.arcs],
    };
  }, [conflux, nodePositionsById, lightweight]);

  useEffect(() => {
    return () => {
      legAGeom?.dispose();
      legBGeom?.dispose();
    };
  }, [legAGeom, legBGeom]);

  if (!conflux.enabled) return null;

  return (
    <group>
      {legAGeom && (
        <lineSegments geometry={legAGeom}>
          <lineBasicMaterial color="#22D3EE" transparent opacity={0.95} />
        </lineSegments>
      )}
      {legBGeom && (
        <lineSegments geometry={legBGeom}>
          <lineBasicMaterial color="#E879F9" transparent opacity={0.95} />
        </lineSegments>
      )}
      <ColoredParticleStream arcs={particles} lightweight={lightweight} />
    </group>
  );
}

function PulsingImpactRing({
  position,
  color,
  maxScale = 2.4,
  speed = 2.2,
}: {
  position: [number, number, number];
  color: string;
  maxScale?: number;
  speed?: number;
}) {
  const ref = useRef<THREE.Mesh | null>(null);
  useFrame(({ clock }) => {
    if (!ref.current) return;
    const t = (clock.getElapsedTime() * speed) % 1;
    const s = 0.6 + t * maxScale;
    ref.current.scale.setScalar(s);
    ref.current.lookAt(0, 0, 0);
    const mat = ref.current.material as THREE.MeshBasicMaterial;
    mat.opacity = Math.max(0.05, 1.0 - t);
  });
  return (
    <mesh ref={ref} position={position}>
      <ringGeometry args={[0.06, 0.088, 28]} />
      <meshBasicMaterial color={color} side={THREE.DoubleSide} transparent opacity={0.9} depthWrite={false} />
    </mesh>
  );
}

function IsolationContainmentShield({ position }: { position: [number, number, number] }) {
  const ref = useRef<THREE.Mesh | null>(null);
  useFrame(({ clock }) => {
    if (!ref.current) return;
    ref.current.rotation.y = clock.getElapsedTime() * 0.7;
    ref.current.rotation.x = clock.getElapsedTime() * 0.35;
  });
  return (
    <group position={position}>
      <mesh ref={ref}>
        <icosahedronGeometry args={[0.145, 1]} />
        <meshBasicMaterial color="#C084FC" wireframe transparent opacity={0.85} />
      </mesh>
      <mesh>
        <sphereGeometry args={[0.135, 16, 12]} />
        <meshBasicMaterial color="#A855F7" transparent opacity={0.22} depthWrite={false} />
      </mesh>
    </group>
  );
}

export interface AttackDefenceVfxLayerProps {
  activeCommands: ActiveGlobeCommandModel[];
  nodePositionsById: Record<string, { lat: number; lon: number; pos: [number, number, number] }>;
  lightweight: boolean;
}

export function AttackDefenceVfxLayer({
  activeCommands,
  nodePositionsById,
  lightweight,
}: AttackDefenceVfxLayerProps) {
  const { correlationGeom, commandParticles } = useMemo(() => {
    const corrPos: number[] = [];
    const particles: ColoredParticleArc[] = [];

    for (const cmd of activeCommands) {
      if (cmd.command_id === "timing_correlation" && cmd.target_node_ids.length >= 2) {
        const a = nodePositionsById[cmd.target_node_ids[0]];
        const b = nodePositionsById[cmd.target_node_ids[1]];
        if (a && b) {
          const pts = sampleGreatCircleArcPoints(
            a.lat,
            a.lon,
            b.lat,
            b.lon,
            NODE_SURFACE_RADIUS,
            28,
            0.3
          );
          for (let i = 0; i < pts.length - 1; i += 1) {
            corrPos.push(pts[i][0], pts[i][1], pts[i][2], pts[i + 1][0], pts[i + 1][1], pts[i + 1][2]);
          }
          particles.push({
            points: pts,
            speed: 0.65,
            particlesPerArc: lightweight ? 2 : 4,
            colorHex: "#FB7185",
            size: 1.25,
          });
        }
      } else if (
        (cmd.command_id === "s25_cover_traffic" ||
          cmd.command_id === "s26_traffic_shaping" ||
          cmd.command_id === "tor_padding") &&
        cmd.target_node_ids.length >= 2
      ) {
        const a = nodePositionsById[cmd.target_node_ids[0]];
        const b = nodePositionsById[cmd.target_node_ids[1]];
        if (a && b) {
          const pts = sampleGreatCircleArcPoints(
            a.lat,
            a.lon,
            b.lat,
            b.lon,
            NODE_SURFACE_RADIUS,
            24,
            0.16
          );
          const colorHex =
            cmd.command_id === "s25_cover_traffic"
              ? "#34D399"
              : cmd.command_id === "s26_traffic_shaping"
                ? "#818CF8"
                : "#2DD4BF";
          particles.push({
            points: pts,
            speed: cmd.command_id === "s25_cover_traffic" ? 0.5 : 0.35,
            particlesPerArc: lightweight ? 3 : 6,
            colorHex,
            size: 1.1,
          });
        }
      }
    }

    if (corrPos.length === 0) return { correlationGeom: null, commandParticles: particles };
    const geom = new THREE.BufferGeometry();
    geom.setAttribute("position", new THREE.Float32BufferAttribute(corrPos, 3));
    return { correlationGeom: geom, commandParticles: particles };
  }, [activeCommands, nodePositionsById, lightweight]);

  useEffect(() => () => correlationGeom?.dispose(), [correlationGeom]);

  return (
    <group>
      {/* Crimson Timing Correlation Beam (Guard <-> Exit) */}
      {correlationGeom && (
        <lineSegments geometry={correlationGeom}>
          <lineBasicMaterial color="#FB7185" transparent opacity={0.95} />
        </lineSegments>
      )}

      {/* Command-driven particle streams (S25 Cover Traffic / S26 Shaping / Tor Padding / Correlation) */}
      <ColoredParticleStream arcs={commandParticles} lightweight={lightweight} />

      {/* Per-Node Rings & Containment Shields */}
      {activeCommands.map((cmd) =>
        cmd.target_node_ids.map((nid) => {
          const target = nodePositionsById[nid];
          if (!target) return null;
          if (cmd.command_id === "s24_node_isolation") {
            return <IsolationContainmentShield key={`${cmd.command_id}-${nid}`} position={target.pos} />;
          }
          if (cmd.command_id === "relay_dos") {
            return (
              <PulsingImpactRing
                key={`${cmd.command_id}-${nid}`}
                position={target.pos}
                color="#F97316"
                maxScale={3.0}
                speed={2.8}
              />
            );
          }
          if (cmd.command_id === "guard_sybil_eclipse" || cmd.command_id === "timing_correlation") {
            return (
              <PulsingImpactRing
                key={`${cmd.command_id}-${nid}`}
                position={target.pos}
                color="#F43F5E"
                maxScale={2.6}
                speed={1.9}
              />
            );
          }
          if (cmd.command_id === "website_fingerprinting") {
            return (
              <PulsingImpactRing
                key={`${cmd.command_id}-${nid}`}
                position={target.pos}
                color="#FBBF24"
                maxScale={2.4}
                speed={2.4}
              />
            );
          }
          return null;
        })
      )}
    </group>
  );
}

function RpkiShieldDome({ position }: { position: [number, number, number] }) {
  const ref = useRef<THREE.Mesh | null>(null);
  useFrame(({ clock }) => {
    if (!ref.current) return;
    ref.current.rotation.y = -clock.getElapsedTime() * 0.65;
    ref.current.rotation.z = clock.getElapsedTime() * 0.3;
  });
  return (
    <group position={position}>
      <mesh ref={ref}>
        <icosahedronGeometry args={[0.13, 1]} />
        <meshBasicMaterial color="#34D399" wireframe transparent opacity={0.85} />
      </mesh>
      <mesh>
        <sphereGeometry args={[0.118, 14, 10]} />
        <meshBasicMaterial color="#10B981" transparent opacity={0.18} depthWrite={false} />
      </mesh>
    </group>
  );
}

export interface BgpRaptorRpkiLayerProps {
  bgpHijack?: BgpHijackStateModel;
  rpkiDefense?: RpkiCounterRaptorStateModel;
  nodePositionsById: Record<string, { lat: number; lon: number; pos: [number, number, number] }>;
  lightweight: boolean;
}

export function BgpRaptorRpkiLayer({
  bgpHijack,
  rpkiDefense,
  nodePositionsById,
  lightweight,
}: BgpRaptorRpkiLayerProps) {
  const roguePos = useMemo<[number, number, number] | null>(() => {
    if (!bgpHijack || bgpHijack.status === "idle") return null;
    return latLonToCartesian(bgpHijack.rogue_lat, bgpHijack.rogue_lon, NODE_SURFACE_RADIUS + 0.02);
  }, [bgpHijack]);

  const {
    bentArcGeom,
    raptorReturnGeom,
    deflectedGeom,
    evacuatedGeom,
    bgpParticles,
  } = useMemo(() => {
    const bentPos: number[] = [];
    const raptorPos: number[] = [];
    const deflectedPos: number[] = [];
    const evacPos: number[] = [];
    const particles: ColoredParticleArc[] = [];
    const segs = lightweight ? 14 : 24;

    if (bgpHijack?.active && bgpHijack.target_node_id) {
      const rLat = bgpHijack.rogue_lat;
      const rLon = bgpHijack.rogue_lon;
      const pathIds = bgpHijack.diverted_path_node_ids;
      const targetId = bgpHijack.target_node_id;

      // Visibly bend every hop incident to the hijacked Guard/Exit through the rogue AS coordinates
      for (let i = 0; i < pathIds.length - 1; i += 1) {
        const fromId = pathIds[i];
        const toId = pathIds[i + 1];
        const a = nodePositionsById[fromId];
        const b = nodePositionsById[toId];
        if (!a || !b) continue;

        if (fromId === targetId || toId === targetId) {
          const leg1 = sampleGreatCircleArcPoints(
            a.lat,
            a.lon,
            rLat,
            rLon,
            NODE_SURFACE_RADIUS,
            segs,
            0.16
          );
          const leg2 = sampleGreatCircleArcPoints(
            rLat,
            rLon,
            b.lat,
            b.lon,
            NODE_SURFACE_RADIUS,
            segs,
            0.16
          );
          const combined = [...leg1, ...leg2.slice(1)];
          for (let k = 0; k < combined.length - 1; k += 1) {
            bentPos.push(
              combined[k][0],
              combined[k][1],
              combined[k][2],
              combined[k + 1][0],
              combined[k + 1][1],
              combined[k + 1][2]
            );
          }
          particles.push({
            points: combined,
            speed: 0.48,
            particlesPerArc: lightweight ? 2 : 4,
            colorHex: "#F43F5E",
            size: 1.25,
          });
        }
      }

      // If Asymmetric AS Path (RAPTOR) is active, draw distinct reverse TCP ACK return path via Rogue AS
      if (bgpHijack.asymmetric_raptor && pathIds.length >= 2) {
        const firstNode = nodePositionsById[pathIds[0]];
        const lastNode = nodePositionsById[pathIds[pathIds.length - 1]];
        if (firstNode && lastNode) {
          const ret1 = sampleGreatCircleArcPoints(
            lastNode.lat,
            lastNode.lon,
            rLat,
            rLon,
            NODE_SURFACE_RADIUS,
            segs,
            0.28
          );
          const ret2 = sampleGreatCircleArcPoints(
            rLat,
            rLon,
            firstNode.lat,
            firstNode.lon,
            NODE_SURFACE_RADIUS,
            segs,
            0.28
          );
          const retCombined = [...ret1, ...ret2.slice(1)];
          for (let k = 0; k < retCombined.length - 1; k += 2) {
            raptorPos.push(
              retCombined[k][0],
              retCombined[k][1],
              retCombined[k][2],
              retCombined[k + 1][0],
              retCombined[k + 1][1],
              retCombined[k + 1][2]
            );
          }
          particles.push({
            points: retCombined,
            speed: 0.54,
            particlesPerArc: lightweight ? 2 : 4,
            colorHex: "#F59E0B",
            size: 1.2,
          });
        }
      }
    }

    // Live Hijack Deflection wave (Rogue AS -> ROA Shielded Target Relay)
    if (bgpHijack && bgpHijack.status === "deflected" && bgpHijack.target_node_id) {
      const target = nodePositionsById[bgpHijack.target_node_id];
      if (target) {
        const pts = sampleGreatCircleArcPoints(
          bgpHijack.rogue_lat,
          bgpHijack.rogue_lon,
          target.lat,
          target.lon,
          NODE_SURFACE_RADIUS,
          segs,
          0.2
        );
        // Stop the rejected BGP announcement at 75% (deflected by RPKI ROV shield)
        const cutoff = Math.max(2, Math.floor(pts.length * 0.78));
        for (let k = 0; k < cutoff - 1; k += 2) {
          deflectedPos.push(
            pts[k][0],
            pts[k][1],
            pts[k][2],
            pts[k + 1][0],
            pts[k + 1][1],
            pts[k + 1][2]
          );
        }
      }
    }

    // Automated Counter-RAPTOR ONYX Circuit Evacuation emerald path
    const evac = rpkiDefense?.evacuated_circuit;
    if (rpkiDefense?.enabled && evac && evac.evacuated_path_node_ids.length >= 2) {
      const hops = evac.evacuated_path_node_ids;
      for (let i = 0; i < hops.length - 1; i += 1) {
        const a = nodePositionsById[hops[i]];
        const b = nodePositionsById[hops[i + 1]];
        if (!a || !b) continue;
        const pts = sampleGreatCircleArcPoints(
          a.lat,
          a.lon,
          b.lat,
          b.lon,
          NODE_SURFACE_RADIUS,
          segs,
          0.19
        );
        for (let k = 0; k < pts.length - 1; k += 1) {
          evacPos.push(pts[k][0], pts[k][1], pts[k][2], pts[k + 1][0], pts[k + 1][1], pts[k + 1][2]);
        }
        particles.push({
          points: pts,
          speed: 0.46,
          particlesPerArc: lightweight ? 2 : 3,
          colorHex: "#34D399",
          size: 1.18,
        });
      }
    }

    const toGeom = (arr: number[]) => {
      if (arr.length === 0) return null;
      const g = new THREE.BufferGeometry();
      g.setAttribute("position", new THREE.Float32BufferAttribute(arr, 3));
      return g;
    };

    return {
      bentArcGeom: toGeom(bentPos),
      raptorReturnGeom: toGeom(raptorPos),
      deflectedGeom: toGeom(deflectedPos),
      evacuatedGeom: toGeom(evacPos),
      bgpParticles: particles,
    };
  }, [bgpHijack, rpkiDefense, nodePositionsById, lightweight]);

  useEffect(() => {
    return () => {
      bentArcGeom?.dispose();
      raptorReturnGeom?.dispose();
      deflectedGeom?.dispose();
      evacuatedGeom?.dispose();
    };
  }, [bentArcGeom, raptorReturnGeom, deflectedGeom, evacuatedGeom]);

  const roaShieldNodeIds = useMemo(() => {
    if (!rpkiDefense?.enabled) return [] as string[];
    const ids: string[] = [];
    if (bgpHijack?.status === "deflected" && bgpHijack.target_node_id) {
      ids.push(bgpHijack.target_node_id);
    }
    if (rpkiDefense.evacuated_circuit?.new_guard_id) {
      ids.push(rpkiDefense.evacuated_circuit.new_guard_id);
    }
    return Array.from(new Set(ids));
  }, [rpkiDefense, bgpHijack]);

  return (
    <group>
      {/* Bent Crimson BGP Hijacked Circuit Arcs */}
      {bentArcGeom && (
        <lineSegments geometry={bentArcGeom}>
          <lineBasicMaterial color="#F43F5E" transparent opacity={0.98} />
        </lineSegments>
      )}

      {/* Asymmetric RAPTOR Return TCP ACK Interception Path (Dashed Amber) */}
      {raptorReturnGeom && (
        <lineSegments geometry={raptorReturnGeom}>
          <lineBasicMaterial color="#F59E0B" transparent opacity={0.95} />
        </lineSegments>
      )}

      {/* Deflected BGP Prefix Announcement (Terminated at ROA Shield) */}
      {deflectedGeom && (
        <lineSegments geometry={deflectedGeom}>
          <lineBasicMaterial color="#FB7185" transparent opacity={0.75} />
        </lineSegments>
      )}

      {/* Evacuated Counter-RAPTOR Emerald ONYX Circuit */}
      {evacuatedGeom && (
        <lineSegments geometry={evacuatedGeom}>
          <lineBasicMaterial color="#34D399" transparent opacity={0.98} />
        </lineSegments>
      )}

      {/* Rogue Hijacking AS Beacon & Shockwave Rings */}
      {bgpHijack?.active && roguePos && (
        <group>
          <mesh position={roguePos}>
            <octahedronGeometry args={[0.075, 0]} />
            <meshStandardMaterial
              color="#F43F5E"
              emissive="#E11D48"
              emissiveIntensity={0.9}
              roughness={0.25}
              metalness={0.3}
            />
          </mesh>
          <PulsingImpactRing position={roguePos} color="#F43F5E" maxScale={3.4} speed={2.5} />
          {bgpHijack.asymmetric_raptor && (
            <PulsingImpactRing position={roguePos} color="#F59E0B" maxScale={2.6} speed={1.7} />
          )}
        </group>
      )}

      {/* RPKI / ROV Deflection & Counter-RAPTOR Evacuation Shields */}
      {roaShieldNodeIds.map((nid) => {
        const target = nodePositionsById[nid];
        if (!target) return null;
        return (
          <group key={`rpki-shield-${nid}`}>
            <RpkiShieldDome position={target.pos} />
            <PulsingImpactRing position={target.pos} color="#34D399" maxScale={2.4} speed={1.6} />
          </group>
        );
      })}

      {/* Animated BGP Hijack / RAPTOR ACK / Evacuated Circuit Packet Particles */}
      <ColoredParticleStream arcs={bgpParticles} lightweight={lightweight} />
    </group>
  );
}

function EquiXPowShieldDome({
  position,
  effort,
}: {
  position: [number, number, number];
  effort: number;
}) {
  const outerRef = useRef<THREE.Mesh | null>(null);
  const innerRef = useRef<THREE.Mesh | null>(null);
  const speedScale = 0.55 + Math.min(2.4, effort / 1800);

  useFrame(({ clock }) => {
    const t = clock.getElapsedTime();
    if (outerRef.current) {
      outerRef.current.rotation.y = t * speedScale;
      outerRef.current.rotation.x = t * speedScale * 0.45;
    }
    if (innerRef.current) {
      const pulse = 1 + Math.sin(t * (2.2 + speedScale * 0.8)) * 0.08;
      innerRef.current.scale.setScalar(pulse);
    }
  });

  return (
    <group position={position}>
      <mesh ref={outerRef}>
        <icosahedronGeometry args={[0.145, 1]} />
        <meshBasicMaterial color="#22D3EE" wireframe transparent opacity={0.9} />
      </mesh>
      <mesh ref={innerRef}>
        <sphereGeometry args={[0.125, 16, 12]} />
        <meshBasicMaterial color="#10B981" transparent opacity={0.22} depthWrite={false} />
      </mesh>
    </group>
  );
}

export interface OnionPowVfxLayerProps {
  onionPow?: OnionPowStateModel;
  nodePositionsById: Record<string, { lat: number; lon: number; pos: [number, number, number] }>;
  lightweight: boolean;
}

/**
 * Phase 16 3D VFX Layer for Tor v3 Onion Service Intro-Point Flood & Equi-X PoW Defense.
 * Renders on BOTH the main 3D Globe and the PiP Mini-Globe / Split-View:
 * - Crimson/red flood arcs & dense particle streams converging from global botnet origins
 *   onto the .onion node's Introduction Points and service (clipped/damped when PoW/IntroDoS throttles).
 * - Emerald/cyan legitimate client pulses punching through the Equi-X priority-queue shield
 *   (vs. stressed amber pulses when unprotected under flood).
 * - Rotating Equi-X cryptographic shield dome around the .onion node + amber Intro-DoS rings.
 */
export function OnionPowVfxLayer({
  onionPow,
  nodePositionsById,
  lightweight,
}: OnionPowVfxLayerProps) {
  const targetOnion = useMemo(() => {
    if (!onionPow) return null;
    if (onionPow.target_onion_node_id && nodePositionsById[onionPow.target_onion_node_id]) {
      return nodePositionsById[onionPow.target_onion_node_id];
    }
    if (onionPow.onion_lat !== null && onionPow.onion_lon !== null) {
      return {
        lat: onionPow.onion_lat,
        lon: onionPow.onion_lon,
        pos: latLonToCartesian(onionPow.onion_lat, onionPow.onion_lon, NODE_SURFACE_RADIUS),
      };
    }
    return null;
  }, [onionPow, nodePositionsById]);

  const { floodArcGeom, legitPulseGeom, onionParticles } = useMemo(() => {
    const floodPos: number[] = [];
    const legitPos: number[] = [];
    const particles: ColoredParticleArc[] = [];
    if (!onionPow || !targetOnion) {
      return { floodArcGeom: null, legitPulseGeom: null, onionParticles: particles };
    }

    const segs = lightweight ? 14 : 24;
    const introTargets = onionPow.intro_point_node_ids
      .map((id) => nodePositionsById[id])
      .filter((v): v is { lat: number; lon: number; pos: [number, number, number] } => Boolean(v));

    // 1. Live Red Flood Particles & Arcs converging on Intro Points & .onion Node
    if (onionPow.flood_active) {
      const throttledRatio = Math.min(1, Math.max(0, onionPow.flood_throttled_pct / 100));
      const defendCut = onionPow.pow_enabled || onionPow.intro_dos_enabled;
      const floodReach = defendCut ? Math.max(0.58, 0.92 - throttledRatio * 0.28) : 1.0;

      onionPow.flood_sources.forEach((src, idx) => {
        const intro = introTargets.length > 0 ? introTargets[idx % introTargets.length] : null;
        if (intro) {
          const leg1 = sampleGreatCircleArcPoints(
            src.lat,
            src.lon,
            intro.lat,
            intro.lon,
            NODE_SURFACE_RADIUS,
            segs,
            0.22
          );
          const leg2 = sampleGreatCircleArcPoints(
            intro.lat,
            intro.lon,
            targetOnion.lat,
            targetOnion.lon,
            NODE_SURFACE_RADIUS,
            segs,
            0.16
          );
          const fullPath = [...leg1, ...leg2.slice(1)];
          const endIdx = Math.max(3, Math.floor(fullPath.length * floodReach));
          const sliced = fullPath.slice(0, endIdx);
          for (let k = 0; k < sliced.length - 1; k += defendCut ? 2 : 1) {
            floodPos.push(
              sliced[k][0],
              sliced[k][1],
              sliced[k][2],
              sliced[k + 1][0],
              sliced[k + 1][1],
              sliced[k + 1][2]
            );
          }
          particles.push({
            points: sliced,
            speed: defendCut ? 0.55 : 0.92,
            particlesPerArc: lightweight ? (defendCut ? 2 : 3) : defendCut ? 3 : 6,
            colorHex: "#EF4444",
            size: defendCut ? 1.0 : 1.35,
          });
        } else {
          const fullPath = sampleGreatCircleArcPoints(
            src.lat,
            src.lon,
            targetOnion.lat,
            targetOnion.lon,
            NODE_SURFACE_RADIUS,
            segs,
            0.24
          );
          const endIdx = Math.max(3, Math.floor(fullPath.length * floodReach));
          const sliced = fullPath.slice(0, endIdx);
          for (let k = 0; k < sliced.length - 1; k += defendCut ? 2 : 1) {
            floodPos.push(
              sliced[k][0],
              sliced[k][1],
              sliced[k][2],
              sliced[k + 1][0],
              sliced[k + 1][1],
              sliced[k + 1][2]
            );
          }
          particles.push({
            points: sliced,
            speed: defendCut ? 0.55 : 0.92,
            particlesPerArc: lightweight ? 2 : defendCut ? 3 : 6,
            colorHex: "#EF4444",
            size: defendCut ? 1.0 : 1.35,
          });
        }
      });
    }

    // 2. Live Legitimate Client Pulses -> Intro Point -> .onion Node
    const clients = onionPow.legit_client_node_ids
      .map((id) => nodePositionsById[id])
      .filter((v): v is { lat: number; lon: number; pos: [number, number, number] } => Boolean(v));

    const legitHealthy = !onionPow.flood_active || onionPow.pow_enabled || onionPow.legit_survival_pct >= 65;
    const legitColor = onionPow.pow_enabled ? "#34D399" : legitHealthy ? "#22D3EE" : "#F59E0B";

    clients.forEach((client, idx) => {
      const intro = introTargets.length > 0 ? introTargets[idx % introTargets.length] : null;
      const pathPts = intro
        ? [
            ...sampleGreatCircleArcPoints(
              client.lat,
              client.lon,
              intro.lat,
              intro.lon,
              NODE_SURFACE_RADIUS,
              segs,
              0.26
            ),
            ...sampleGreatCircleArcPoints(
              intro.lat,
              intro.lon,
              targetOnion.lat,
              targetOnion.lon,
              NODE_SURFACE_RADIUS,
              segs,
              0.24
            ).slice(1),
          ]
        : sampleGreatCircleArcPoints(
            client.lat,
            client.lon,
            targetOnion.lat,
            targetOnion.lon,
            NODE_SURFACE_RADIUS,
            segs,
            0.26
          );

      for (let k = 0; k < pathPts.length - 1; k += 1) {
        legitPos.push(
          pathPts[k][0],
          pathPts[k][1],
          pathPts[k][2],
          pathPts[k + 1][0],
          pathPts[k + 1][1],
          pathPts[k + 1][2]
        );
      }

      particles.push({
        points: pathPts,
        speed: legitHealthy ? 0.58 : 0.16,
        particlesPerArc: legitHealthy ? (lightweight ? 3 : 5) : 1,
        colorHex: legitColor,
        size: legitHealthy ? 1.3 : 0.9,
      });
    });

    const fGeom = floodPos.length > 0 ? new THREE.BufferGeometry() : null;
    if (fGeom) fGeom.setAttribute("position", new THREE.Float32BufferAttribute(floodPos, 3));
    const lGeom = legitPos.length > 0 ? new THREE.BufferGeometry() : null;
    if (lGeom) lGeom.setAttribute("position", new THREE.Float32BufferAttribute(legitPos, 3));

    return { floodArcGeom: fGeom, legitPulseGeom: lGeom, onionParticles: particles };
  }, [onionPow, targetOnion, nodePositionsById, lightweight]);

  useEffect(() => {
    return () => {
      floodArcGeom?.dispose();
      legitPulseGeom?.dispose();
    };
  }, [floodArcGeom, legitPulseGeom]);

  if (!onionPow || !targetOnion) return null;

  const legitHealthy =
    !onionPow.flood_active || onionPow.pow_enabled || onionPow.legit_survival_pct >= 65;

  return (
    <group>
      {/* Red Intro-Point Flood Arcs */}
      {floodArcGeom && (
        <lineSegments geometry={floodArcGeom}>
          <lineBasicMaterial
            color="#EF4444"
            transparent
            opacity={onionPow.pow_enabled ? 0.52 : 0.92}
          />
        </lineSegments>
      )}

      {/* Legitimate Client Pulse Arcs */}
      {legitPulseGeom && (
        <lineSegments geometry={legitPulseGeom}>
          <lineBasicMaterial
            color={onionPow.pow_enabled ? "#34D399" : legitHealthy ? "#22D3EE" : "#F59E0B"}
            transparent
            opacity={legitHealthy ? 0.94 : 0.55}
          />
        </lineSegments>
      )}

      {/* Flood Shockwave around .onion Node when under flood */}
      {onionPow.flood_active && (
        <PulsingImpactRing
          position={targetOnion.pos}
          color={onionPow.pow_enabled ? "#FB7185" : "#EF4444"}
          maxScale={onionPow.pow_enabled ? 2.1 : 3.5}
          speed={onionPow.pow_enabled ? 1.7 : 3.2}
        />
      )}

      {/* Equi-X PoW Cryptographic Priority-Queue Shield around .onion Node */}
      {onionPow.pow_enabled && (
        <group>
          <EquiXPowShieldDome position={targetOnion.pos} effort={onionPow.suggested_effort} />
          <PulsingImpactRing position={targetOnion.pos} color="#34D399" maxScale={2.6} speed={1.9} />
        </group>
      )}

      {/* Proposal 305 Intro-Point DoS Token-Bucket Rings around Introduction Point Relays */}
      {onionPow.intro_dos_enabled &&
        onionPow.intro_point_node_ids.map((nid) => {
          const intro = nodePositionsById[nid];
          if (!intro) return null;
          return (
            <PulsingImpactRing
              key={`intro-dos-${nid}`}
              position={intro.pos}
              color="#F59E0B"
              maxScale={2.2}
              speed={1.8}
            />
          );
        })}

      {/* Live Red Flood Particles vs. Emerald/Cyan Legitimate Client Pulses */}
      <ColoredParticleStream arcs={onionParticles} lightweight={lightweight} />
    </group>
  );
}

export interface CircuitPaddingVfxLayerProps {
  circuitPadding?: CircuitPaddingStateModel;
  nodePositionsById: Record<string, { lat: number; lon: number; pos: [number, number, number] }>;
  lightweight: boolean;
}

/**
 * Phase 17 3D VFX Layer for the Adaptive Circuit Padding State Machine (padding-spec.txt / Interspace).
 * Renders state-colored pulsing rings (IDLE cyan, BURST_OBSERVED amber, GAP_INJECTION violet)
 * and targeted RELAY_DROP / CIRCPAD padding-cell pulse streams along the protected circuit hops.
 */
export function CircuitPaddingVfxLayer({
  circuitPadding,
  nodePositionsById,
  lightweight,
}: CircuitPaddingVfxLayerProps) {
  const { paddingArcGeom, paddingParticles, hopTargets, stateColor } = useMemo(() => {
    const linePos: number[] = [];
    const particles: ColoredParticleArc[] = [];
    const targets: Array<{ id: string; pos: [number, number, number] }> = [];

    if (!circuitPadding || !circuitPadding.enabled) {
      return {
        paddingArcGeom: null,
        paddingParticles: particles,
        hopTargets: targets,
        stateColor: "#A78BFA",
      };
    }

    const color =
      circuitPadding.current_state === "GAP_INJECTION"
        ? "#A78BFA"
        : circuitPadding.current_state === "BURST_OBSERVED"
          ? "#F59E0B"
          : "#22D3EE";

    const hops = circuitPadding.target_circuit_hops
      .map((id) => ({ id, rec: nodePositionsById[id] }))
      .filter(
        (h): h is { id: string; rec: { lat: number; lon: number; pos: [number, number, number] } } =>
          Boolean(h.rec)
      );

    for (const h of hops) {
      targets.push({ id: h.id, pos: h.rec.pos });
    }

    const segs = lightweight ? 14 : 24;
    for (let i = 0; i < hops.length - 1; i++) {
      const a = hops[i].rec;
      const b = hops[i + 1].rec;
      const pts = sampleGreatCircleArcPoints(
        a.lat,
        a.lon,
        b.lat,
        b.lon,
        NODE_SURFACE_RADIUS + 0.015,
        segs,
        0.22
      );
      for (let j = 0; j < pts.length - 1; j++) {
        linePos.push(...pts[j], ...pts[j + 1]);
      }
      particles.push({
        points: pts,
        colorHex: color,
        speed: 0.72 + Math.min(0.6, circuitPadding.padding_overhead_pct / 80),
        particlesPerArc: lightweight ? 3 : 6,
      });
    }

    let geom: THREE.BufferGeometry | null = null;
    if (linePos.length > 0) {
      geom = new THREE.BufferGeometry();
      geom.setAttribute("position", new THREE.Float32BufferAttribute(linePos, 3));
    }

    return {
      paddingArcGeom: geom,
      paddingParticles: particles,
      hopTargets: targets,
      stateColor: color,
    };
  }, [circuitPadding, nodePositionsById, lightweight]);

  useEffect(() => () => paddingArcGeom?.dispose(), [paddingArcGeom]);

  if (!circuitPadding || !circuitPadding.enabled) return null;

  return (
    <group name="circuit-padding-vfx-layer">
      {paddingArcGeom && (
        <lineSegments geometry={paddingArcGeom}>
          <lineBasicMaterial color={stateColor} transparent opacity={0.78} />
        </lineSegments>
      )}
      {hopTargets.map((h) => (
        <PulsingImpactRing
          key={`circpad-ring-${h.id}`}
          position={h.pos}
          color={stateColor}
          maxScale={2.3}
          speed={circuitPadding.current_state === "GAP_INJECTION" ? 2.4 : 1.5}
        />
      ))}
      <ColoredParticleStream arcs={paddingParticles} lightweight={lightweight} />
    </group>
  );
}

// ============================================================================
// Phase 18: Live World (Tor Onionoo) Country Weight Beacons Layer
// ============================================================================

export interface LiveWorldOverlayLayerProps {
  liveWorld?: LiveWorldStateModel;
  lightweight: boolean;
}

export function LiveWorldOverlayLayer({
  liveWorld,
  lightweight,
}: LiveWorldOverlayLayerProps) {
  const beacons = useMemo(() => {
    if (!liveWorld?.enabled) return [];
    return Object.values(liveWorld.country_weights ?? {})
      .filter((cw) => cw.consensus_weight_pct > 0.1 || cw.relay_count > 0)
      .slice(0, lightweight ? 16 : 36)
      .map((cw) => {
        const pos = latLonToCartesian(cw.lat, cw.lon, GLOBE_RADIUS * 1.022);
        const radius = Math.min(0.11, 0.025 + Math.sqrt(cw.consensus_weight_pct) * 0.018);
        return {
          code: cw.country_code,
          pos,
          radius,
          weight: cw.consensus_weight_pct,
        };
      });
  }, [liveWorld, lightweight]);

  if (!liveWorld?.enabled || beacons.length === 0) return null;

  return (
    <group name="live-world-onionoo-layer">
      {beacons.map((b) => (
        <PulsingImpactRing
          key={`lw-beacon-${b.code}`}
          position={b.pos}
          color={b.weight >= 10 ? "#10B981" : "#22D3EE"}
          maxScale={1.4 + b.radius * 12}
          speed={1.05}
        />
      ))}
    </group>
  );
}

// ============================================================================
// Phase 18: Intelligence Agency & Physical/Orbital Tradecraft 3D VFX Layer
// ============================================================================

export interface AgencyTradecraftVfxLayerProps {
  agencyTradecraft?: AgencyTradecraftStateModel;
  cables: SubmarineCableModel[];
  satellites: SatelliteModel[];
  nodePositionsById: Record<string, { lat: number; lon: number; pos: [number, number, number] }>;
  lightweight: boolean;
}

export function AgencyTradecraftVfxLayer({
  agencyTradecraft,
  cables,
  satellites,
  nodePositionsById,
  lightweight,
}: AgencyTradecraftVfxLayerProps) {
  const { rings, arcs, lineGeom } = useMemo(() => {
    if (!agencyTradecraft) {
      return {
        rings: [] as Array<{ key: string; pos: [number, number, number]; color: string; maxScale: number; speed: number }>,
        arcs: [] as ColoredParticleArc[],
        lineGeom: null as THREE.BufferGeometry | null,
      };
    }

    const rList: Array<{ key: string; pos: [number, number, number]; color: string; maxScale: number; speed: number }> = [];
    const pArcs: ColoredParticleArc[] = [];
    const segCoords: number[] = [];
    const segColors: number[] = [];
    const cTmp = new THREE.Color();

    const pushLineArc = (pts: [number, number, number][], hex: string) => {
      cTmp.set(hex);
      for (let i = 0; i < pts.length - 1; i++) {
        segCoords.push(
          pts[i][0],
          pts[i][1],
          pts[i][2],
          pts[i + 1][0],
          pts[i + 1][1],
          pts[i + 1][2]
        );
        segColors.push(cTmp.r, cTmp.g, cTmp.b, cTmp.r, cTmp.g, cTmp.b);
      }
    };

    const ops = agencyTradecraft.operations;

    // 1. Subsea Cable Passive Tapping vs Disjoint/LEO Routing
    const subTap = ops.subsea_tap;
    if (subTap && subTap.status !== "idle") {
      const cable = cables.find((c) => c.id === subTap.target_cable_id) ?? cables[0];
      if (cable) {
        const tapColor = subTap.mitigated ? "#10B981" : "#F59E0B";
        for (const ls of cable.landing_stations) {
          rList.push({
            key: `tap-ls-${ls.name}`,
            pos: latLonToCartesian(ls.lat, ls.lon, GLOBE_RADIUS * 1.022),
            color: tapColor,
            maxScale: 2.8,
            speed: subTap.mitigated ? 1.2 : 2.3,
          });
        }
        rList.push({
          key: `tap-mid-${cable.id}`,
          pos: latLonToCartesian(cable.midpoint.lat, cable.midpoint.lon, GLOBE_RADIUS * 1.022),
          color: subTap.mitigated ? "#10B981" : "#EF4444",
          maxScale: 3.1,
          speed: 2.0,
        });
      }
      const gPos = subTap.guard_node_id ? nodePositionsById[subTap.guard_node_id] : null;
      const ePos = subTap.exit_node_id ? nodePositionsById[subTap.exit_node_id] : null;
      if (gPos && ePos) {
        const pts = sampleGreatCircleArcPoints(
          gPos.lat,
          gPos.lon,
          ePos.lat,
          ePos.lon,
          GLOBE_RADIUS * (subTap.mitigated ? 1.16 : 1.05),
          22
        );
        const arcColor = subTap.mitigated ? "#10B981" : "#F43F5E";
        pushLineArc(pts, arcColor);
        pArcs.push({
          points: pts,
          colorHex: arcColor,
          particlesPerArc: 4,
          speed: subTap.mitigated ? 0.38 : 0.62,
        });
      }
    }

    // 2. Satellite Jamming / Spoofing / Orbital Hijack vs Multi-Constellation/Subsea Failover
    const satOp = ops.satellite_jam_spoof;
    if (satOp && satOp.status !== "idle") {
      const sat = satellites.find((s) => s.id === satOp.target_satellite_id) ?? satellites[0];
      if (sat) {
        const alt = sat.shell === "LEO" ? 1.17 : sat.shell === "MEO" ? 1.32 : 1.5;
        const satPos = latLonToCartesian(sat.base_lat_deg, sat.base_lon_deg, GLOBE_RADIUS * alt);
        const groundPos = latLonToCartesian(sat.base_lat_deg, sat.base_lon_deg, GLOBE_RADIUS * 1.02);
        const jamColor = satOp.mitigated ? "#10B981" : "#EF4444";
        rList.push({
          key: `sat-jam-${sat.id}`,
          pos: satPos,
          color: jamColor,
          maxScale: 3.2,
          speed: satOp.mitigated ? 1.1 : 2.8,
        });
        pushLineArc([groundPos, satPos], jamColor);
        pArcs.push({
          points: [groundPos, satPos],
          colorHex: jamColor,
          particlesPerArc: 3,
          speed: satOp.mitigated ? 0.35 : 0.78,
        });
      }
    }

    // 3. Active Flow Watermarking vs S26 + CIRCPAD
    const wmOp = ops.flow_watermark;
    if (wmOp && wmOp.status !== "idle") {
      const hopIds = [wmOp.guard_node_id, wmOp.middle_node_id, wmOp.exit_node_id].filter(
        (x): x is string => Boolean(x)
      );
      const wmColor = wmOp.mitigated ? "#10B981" : "#F43F5E";
      for (const hid of hopIds) {
        const hp = nodePositionsById[hid];
        if (hp) {
          rList.push({
            key: `wm-hop-${hid}`,
            pos: hp.pos,
            color: hid === wmOp.middle_node_id && wmOp.mitigated ? "#34D399" : wmColor,
            maxScale: hid === wmOp.middle_node_id && wmOp.mitigated ? 3.2 : 2.5,
            speed: wmOp.mitigated ? 1.3 : 3.0,
          });
        }
      }
      for (let i = 0; i < hopIds.length - 1; i++) {
        const a = nodePositionsById[hopIds[i]];
        const b = nodePositionsById[hopIds[i + 1]];
        if (a && b) {
          const pts = sampleGreatCircleArcPoints(
            a.lat,
            a.lon,
            b.lat,
            b.lon,
            GLOBE_RADIUS * 1.07,
            20
          );
          pushLineArc(pts, wmColor);
          pArcs.push({ points: pts, colorHex: wmColor, particlesPerArc: 4, speed: 0.65 });
        }
      }
    }

    // 4. Onion Guard Discovery Intersection Hunt vs Layer-2/Layer-3 Vanguards
    const ogOp = ops.onion_guard_discovery;
    if (ogOp && ogOp.status !== "idle") {
      const onionPos = ogOp.onion_node_id ? nodePositionsById[ogOp.onion_node_id] : null;
      const guardPos = ogOp.guard_node_id ? nodePositionsById[ogOp.guard_node_id] : null;
      const color = ogOp.mitigated ? "#A855F7" : "#F43F5E";
      if (onionPos) {
        rList.push({
          key: "og-onion",
          pos: onionPos.pos,
          color,
          maxScale: 2.9,
          speed: 2.2,
        });
      }
      if (guardPos) {
        rList.push({
          key: "og-guard",
          pos: guardPos.pos,
          color: ogOp.mitigated ? "#10B981" : "#EF4444",
          maxScale: 2.9,
          speed: 2.4,
        });
      }
      if (onionPos && guardPos) {
        const pts = sampleGreatCircleArcPoints(
          onionPos.lat,
          onionPos.lon,
          guardPos.lat,
          guardPos.lon,
          GLOBE_RADIUS * 1.09,
          20
        );
        pushLineArc(pts, color);
        pArcs.push({ points: pts, colorHex: color, particlesPerArc: 3, speed: 0.55 });
      }
      for (const vid of [...ogOp.vanguard_layer2_node_ids, ...ogOp.vanguard_layer3_node_ids]) {
        const vp = nodePositionsById[vid];
        if (vp) {
          rList.push({
            key: `vanguard-${vid}`,
            pos: vp.pos,
            color: "#10B981",
            maxScale: 2.6,
            speed: 1.4,
          });
        }
      }
    }

    // 5. Rogue Agency Exit SSL-Stripping/DNS Tampering vs End-to-End .onion Isolation
    const exitOp = ops.rogue_exit_tamper;
    if (exitOp && exitOp.status !== "idle") {
      const exitPos = exitOp.exit_node_id ? nodePositionsById[exitOp.exit_node_id] : null;
      const onionPos = exitOp.onion_node_id ? nodePositionsById[exitOp.onion_node_id] : null;
      if (exitPos && !exitOp.mitigated) {
        rList.push({
          key: "rogue-exit-alert",
          pos: exitPos.pos,
          color: "#F97316",
          maxScale: 3.3,
          speed: 2.7,
        });
      }
      if (onionPos && exitOp.mitigated) {
        rList.push({
          key: "e2e-onion-shield",
          pos: onionPos.pos,
          color: "#10B981",
          maxScale: 3.1,
          speed: 1.5,
        });
      }
    }

    let geom: THREE.BufferGeometry | null = null;
    if (segCoords.length > 0) {
      geom = new THREE.BufferGeometry();
      geom.setAttribute("position", new THREE.Float32BufferAttribute(segCoords, 3));
      geom.setAttribute("color", new THREE.Float32BufferAttribute(segColors, 3));
    }

    return { rings: rList, arcs: pArcs, lineGeom: geom };
  }, [agencyTradecraft, cables, satellites, nodePositionsById]);

  useEffect(() => () => lineGeom?.dispose(), [lineGeom]);

  if (!agencyTradecraft || (rings.length === 0 && arcs.length === 0)) return null;

  return (
    <group name="agency-tradecraft-vfx-layer">
      {lineGeom && (
        <lineSegments geometry={lineGeom}>
          <lineBasicMaterial vertexColors transparent opacity={0.85} />
        </lineSegments>
      )}
      {rings.map((r) => (
        <PulsingImpactRing
          key={r.key}
          position={r.pos}
          color={r.color}
          maxScale={r.maxScale}
          speed={r.speed}
        />
      ))}
      <ColoredParticleStream arcs={arcs} lightweight={lightweight} />
    </group>
  );
}
