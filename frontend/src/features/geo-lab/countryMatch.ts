import { pickCountryAtLatLon } from "../../network-visualization/countryPicker";
import type {
  GeoCountryItem,
  GeoLinkPhysicsModel,
  GeoNodeMetaModel,
  LinkMedium,
  LinkModel,
  NodeKind,
  NodeModel,
  TopologyModel,
} from "../../types/api";

/**
 * Canonical ISO-3 / common-name / alias -> ISO-2 lookup so country matching
 * succeeds regardless of whether a node or selection stores ISO-2, ISO-3,
 * or full English country name.
 */
const COUNTRY_ALIAS_TO_ISO2: Record<string, string> = {
  US: "US",
  USA: "US",
  "UNITED STATES": "US",
  "UNITED STATES OF AMERICA": "US",
  GB: "GB",
  UK: "GB",
  GBR: "GB",
  "UNITED KINGDOM": "GB",
  BRITAIN: "GB",
  "GREAT BRITAIN": "GB",
  DE: "DE",
  DEU: "DE",
  GER: "DE",
  GERMANY: "DE",
  CH: "CH",
  CHE: "CH",
  SWITZERLAND: "CH",
  NL: "NL",
  NLD: "NL",
  NETHERLANDS: "NL",
  "THE NETHERLANDS": "NL",
  IS: "IS",
  ISL: "IS",
  ICELAND: "IS",
  FR: "FR",
  FRA: "FR",
  FRANCE: "FR",
  CA: "CA",
  CAN: "CA",
  CANADA: "CA",
  AU: "AU",
  AUS: "AU",
  AUSTRALIA: "AU",
  NZ: "NZ",
  NZL: "NZ",
  "NEW ZEALAND": "NZ",
  RU: "RU",
  RUS: "RU",
  RUSSIA: "RU",
  "RUSSIAN FEDERATION": "RU",
  CN: "CN",
  CHN: "CN",
  CHINA: "CN",
  JP: "JP",
  JPN: "JP",
  JAPAN: "JP",
  SG: "SG",
  SGP: "SG",
  SINGAPORE: "SG",
  BR: "BR",
  BRA: "BR",
  BRAZIL: "BR",
  AR: "AR",
  ARG: "AR",
  ARGENTINA: "AR",
  MX: "MX",
  MEX: "MX",
  MEXICO: "MX",
  SE: "SE",
  SWE: "SE",
  SWEDEN: "SE",
  NO: "NO",
  NOR: "NO",
  NORWAY: "NO",
  DK: "DK",
  DNK: "DK",
  DENMARK: "DK",
  FI: "FI",
  FIN: "FI",
  FINLAND: "FI",
  IT: "IT",
  ITA: "IT",
  ITALY: "IT",
  ES: "ES",
  ESP: "ES",
  SPAIN: "ES",
  PT: "PT",
  PRT: "PT",
  PORTUGAL: "PT",
  PL: "PL",
  POL: "PL",
  POLAND: "PL",
  CZ: "CZ",
  CZE: "CZ",
  CZECHIA: "CZ",
  "CZECH REPUBLIC": "CZ",
  AT: "AT",
  AUT: "AT",
  AUSTRIA: "AT",
  IE: "IE",
  IRL: "IE",
  IRELAND: "IE",
  BE: "BE",
  BEL: "BE",
  BELGIUM: "BE",
  UA: "UA",
  UKR: "UA",
  UKRAINE: "UA",
  TR: "TR",
  TUR: "TR",
  TURKEY: "TR",
  IN: "IN",
  IND: "IN",
  INDIA: "IN",
  PK: "PK",
  PAK: "PK",
  PAKISTAN: "PK",
  IR: "IR",
  IRN: "IR",
  IRAN: "IR",
  SA: "SA",
  SAU: "SA",
  "SAUDI ARABIA": "SA",
  AE: "AE",
  ARE: "AE",
  UAE: "AE",
  "UNITED ARAB EMIRATES": "AE",
  ZA: "ZA",
  ZAF: "ZA",
  "SOUTH AFRICA": "ZA",
  EG: "EG",
  EGY: "EG",
  EGYPT: "EG",
  MA: "MA",
  MAR: "MA",
  MOROCCO: "MA",
  ID: "ID",
  IDN: "ID",
  INDONESIA: "ID",
  KR: "KR",
  KOR: "KR",
  "SOUTH KOREA": "KR",
  TW: "TW",
  TWN: "TW",
  TAIWAN: "TW",
  HK: "HK",
  HKG: "HK",
  "HONG KONG": "HK",
  IL: "IL",
  ISR: "IL",
  ISRAEL: "IL",
  RO: "RO",
  ROU: "RO",
  ROMANIA: "RO",
};

function haversineKm(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const rad = Math.PI / 180;
  const dLat = (lat2 - lat1) * rad;
  const dLon = (lon2 - lon1) * rad;
  const a =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(lat1 * rad) * Math.cos(lat2 * rad) * Math.sin(dLon / 2) ** 2;
  return 6371 * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
}

/**
 * Normalize any country string (ISO-2, ISO-3, or English name) to canonical uppercase ISO-2.
 */
export function normalizeCountryCode(
  raw: unknown,
  countries: GeoCountryItem[] = []
): string {
  if (typeof raw !== "string") return "";
  const cleaned = raw.trim().toUpperCase();
  if (!cleaned) return "";

  if (COUNTRY_ALIAS_TO_ISO2[cleaned]) {
    return COUNTRY_ALIAS_TO_ISO2[cleaned];
  }

  for (const c of countries) {
    if (
      c.code.toUpperCase() === cleaned ||
      (c.iso3 && c.iso3.toUpperCase() === cleaned) ||
      c.name.trim().toUpperCase() === cleaned
    ) {
      return c.code.toUpperCase();
    }
  }

  if (cleaned.length === 2 && /^[A-Z]{2}$/.test(cleaned)) {
    return cleaned;
  }
  return cleaned;
}

/**
 * Extract canonical ISO-2 country code for a node by inspecting geo metadata,
 * every known config field (country_code, country, iso2, iso3, cc, nested geo.*),
 * node tags (`cc:XX` / `country:XX`), and finally geographic coordinates.
 */
export function resolveNodeCountryCode(
  node: NodeModel,
  geoNodes: Record<string, GeoNodeMetaModel>,
  countries: GeoCountryItem[] = []
): string {
  const gm = geoNodes[node.id];
  const cfg = (node.config ?? {}) as Record<string, unknown>;
  const nestedGeo =
    cfg.geo && typeof cfg.geo === "object" ? (cfg.geo as Record<string, unknown>) : null;

  const candidates: unknown[] = [
    gm?.country_code,
    gm?.country_name,
    cfg.country_code,
    cfg.country,
    cfg.iso2,
    cfg.iso3,
    cfg.cc,
    nestedGeo?.country_code,
    nestedGeo?.country,
    nestedGeo?.iso2,
    nestedGeo?.iso3,
    nestedGeo?.cc,
    (node as unknown as Record<string, unknown>).country_code,
    (node as unknown as Record<string, unknown>).country,
    (node as unknown as Record<string, unknown>).iso2,
    (node as unknown as Record<string, unknown>).cc,
  ];

  for (const candidate of candidates) {
    const code = normalizeCountryCode(candidate, countries);
    if (code) return code;
  }

  for (const tag of node.tags ?? []) {
    const m = /^(?:cc|country|iso2?):(.+)$/i.exec(tag.trim());
    if (m) {
      const code = normalizeCountryCode(m[1], countries);
      if (code) return code;
    }
  }

  const lat = gm?.lat ?? node.layout?.globe?.lat;
  const lon = gm?.lon ?? node.layout?.globe?.lon;
  if (typeof lat === "number" && typeof lon === "number" && Number.isFinite(lat) && Number.isFinite(lon)) {
    const picked = pickCountryAtLatLon(lat, lon, countries);
    if (picked?.code) {
      return normalizeCountryCode(picked.code, countries);
    }
    let best: GeoCountryItem | null = null;
    let bestDist = Infinity;
    for (const c of countries) {
      const d = haversineKm(lat, lon, c.lat, c.lon);
      if (d < bestDist) {
        bestDist = d;
        best = c;
      }
    }
    if (best && bestDist <= 850) {
      return best.code.toUpperCase();
    }
  }

  return "";
}

export function nodeMatchesCountry(
  node: NodeModel,
  targetCountry: string,
  geoNodes: Record<string, GeoNodeMetaModel>,
  countries: GeoCountryItem[] = []
): boolean {
  const targetIso = normalizeCountryCode(targetCountry, countries);
  if (!targetIso) return false;
  const nodeIso = resolveNodeCountryCode(node, geoNodes, countries);
  if (nodeIso && nodeIso === targetIso) return true;

  const gm = geoNodes[node.id];
  if (gm?.country_name) {
    if (normalizeCountryCode(gm.country_name, countries) === targetIso) return true;
  }
  return false;
}

/**
 * Resolve the unified active node and link collections using the exact same
 * topology + geo sources rendered by Globe Mode, falling back cleanly when
 * `No Deploy` is active or when `nodesMap`/`linksMap` lags `activeTopology` / `geoNodes`.
 */
export function resolveActiveTopologyGraph(
  activeTopology: TopologyModel | null,
  nodesMap: Record<string, NodeModel>,
  linksMap: Record<string, LinkModel>,
  geoNodes: Record<string, GeoNodeMetaModel>,
  linkPhysics: Record<string, GeoLinkPhysicsModel>
): {
  nodes: NodeModel[];
  nodesById: Record<string, NodeModel>;
  links: LinkModel[];
} {
  const nodesById: Record<string, NodeModel> = {};

  for (const n of activeTopology?.nodes ?? []) {
    nodesById[n.id] = n;
  }
  for (const n of Object.values(nodesMap)) {
    nodesById[n.id] = n;
  }
  // Merge any geo-indexed nodes not yet hydrated in topologyStore
  for (const gm of Object.values(geoNodes)) {
    if (!nodesById[gm.node_id]) {
      nodesById[gm.node_id] = {
        id: gm.node_id,
        name: gm.name,
        kind: (gm.kind as NodeKind) || "middle_relay",
        execution: "tor_process",
        config: {
          country_code: gm.country_code,
          as_number: gm.as_number,
          as_org: gm.as_org,
          jurisdiction_bloc: gm.jurisdiction_bloc,
          transport_preference: gm.transport_preference,
        },
        layout: {
          architect: [0, 0],
          globe: { lat: gm.lat, lon: gm.lon, basis: gm.basis },
        },
        tags: gm.country_code ? [`cc:${gm.country_code}`] : [],
      };
    }
  }

  const linksById: Record<string, LinkModel> = {};
  for (const l of activeTopology?.links ?? []) {
    linksById[l.id] = l;
  }
  for (const l of Object.values(linksMap)) {
    linksById[l.id] = l;
  }
  for (const lp of Object.values(linkPhysics)) {
    if (!linksById[lp.link_id]) {
      linksById[lp.link_id] = {
        id: lp.link_id,
        a: lp.a,
        b: lp.b,
        kind: "wan",
        conditions: {
          delay_ms: lp.rtt_ms,
          jitter_ms: 0,
          jitter_distribution: "normal",
          loss_pct: lp.loss_pct,
          loss_correlation_pct: 0,
          duplicate_pct: 0,
          reorder_pct: 0,
          corrupt_pct: 0,
          rate_kbit: null,
          direction: "both",
          medium: (lp.transport_medium === "severed" ? "auto" : lp.transport_medium) as LinkMedium,
        },
      };
    }
  }

  return {
    nodes: Object.values(nodesById),
    nodesById,
    links: Object.values(linksById),
  };
}
