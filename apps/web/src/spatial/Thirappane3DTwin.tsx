import React, { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { Compass, Mountain, Pause, Play, RefreshCw, RotateCcw, TriangleAlert } from "lucide-react";
import { ellangaApi } from "../lib/api";
import type {
  AlertLang,
  CascadeSnapshot,
  DemGridData,
  RiskLevel,
  TankDynamicState,
  TankId,
  TankStaticSpec,
} from "../lib/types";

export interface Thirappane3DTwinProps {
  snapshot: CascadeSnapshot;
  lang: AlertLang;
  selectedTankId: TankId;
  onSelectTank: (tankId: TankId) => void;
  onSwitchTo2D?: () => void;
}

const WORLD_SIZE = 60;
const VERTICAL_EXAGGERATION = 0.25;
const TANK_ORDER: readonly TankId[] = [
  "badugama",
  "vendarankulama",
  "bulankulama",
  "meegassegama",
  "alisthana",
  "thirappane",
];

// Deterministic module-level cache so toggling 2D <-> 3D reuses fetched Copernicus DEM immediately
let cachedDemPromise: Promise<DemGridData> | null = null;

function loadDemCached(): Promise<DemGridData> {
  if (!cachedDemPromise) {
    cachedDemPromise = ellangaApi.getDemGrid().catch((err) => {
      cachedDemPromise = null;
      throw err;
    });
  }
  return cachedDemPromise;
}

function isWebGlAvailable(): boolean {
  try {
    const canvas = document.createElement("canvas");
    const gl =
      canvas.getContext("webgl2", { failIfMajorPerformanceCaveat: false }) ??
      canvas.getContext("webgl", { failIfMajorPerformanceCaveat: false });
    return Boolean(gl);
  } catch {
    return false;
  }
}

function gridToWorldXZ(row: number, col: number, rows: number, cols: number): [number, number] {
  const x = -WORLD_SIZE / 2 + (col / Math.max(1, cols - 1)) * WORLD_SIZE;
  const z = -WORLD_SIZE / 2 + (row / Math.max(1, rows - 1)) * WORLD_SIZE;
  return [x, z];
}

function elevToWorldY(elevM: number, minElevM: number): number {
  return (elevM - minElevM) * VERTICAL_EXAGGERATION;
}

/** Deterministic Sri Lankan dry-zone hypsometric ramp: kattakaduwa green -> scrubland -> laterite ochre. */
function hypsometricDryZoneColor(
  elevNorm: number,
  isBasinBed: boolean,
  slopeHint: number
): [number, number, number] {
  if (isBasinBed) {
    // Wet silt tank bed visible when reservoir level drops during Yala drought
    return [0.19, 0.27, 0.22];
  }
  const t = Math.max(0, Math.min(1, elevNorm));
  let r: number;
  let g: number;
  let b: number;

  if (t < 0.22) {
    // Deep kattakaduwa wetland & paddy lowlands (#254d32 -> #3c6b42)
    const u = t / 0.22;
    r = 0.145 + u * (0.235 - 0.145);
    g = 0.302 + u * (0.420 - 0.302);
    b = 0.196 + u * (0.259 - 0.196);
  } else if (t < 0.52) {
    // Warm dry-zone scrubland (#3c6b42 -> #7d8548)
    const u = (t - 0.22) / 0.30;
    r = 0.235 + u * (0.490 - 0.235);
    g = 0.420 + u * (0.522 - 0.420);
    b = 0.259 + u * (0.282 - 0.259);
  } else if (t < 0.78) {
    // Dry-zone savannah & earthen bund ridges (#7d8548 -> #b07a45)
    const u = (t - 0.52) / 0.26;
    r = 0.490 + u * (0.690 - 0.490);
    g = 0.522 + u * (0.478 - 0.522);
    b = 0.282 + u * (0.270 - 0.282);
  } else {
    // Laterite ochre highland crests (#b07a45 -> #8c4a30)
    const u = (t - 0.78) / 0.22;
    r = 0.690 + u * (0.549 - 0.690);
    g = 0.478 + u * (0.290 - 0.478);
    b = 0.270 + u * (0.188 - 0.270);
  }

  // Subtle deterministic hillslope shading modulation
  const shade = 1 - Math.min(0.16, slopeHint * 0.04);
  return [r * shade, g * shade, b * shade];
}

/** Smoothly maps tank freeboard & risk into Wewa Teal -> Amber Warning -> Critical Crimson. */
function computeWaterColors(state: TankDynamicState): { base: THREE.Color; emissive: THREE.Color } {
  const teal = new THREE.Color(0x0ea5a4);
  const amber = new THREE.Color(0xf59e0b);
  const terracotta = new THREE.Color(0xea580c);
  const crimson = new THREE.Color(0xef4444);

  const fb = state.freeboard_m;
  let col: THREE.Color;
  if (state.risk_level === "critical" || fb <= 0.2) {
    col = crimson.clone();
  } else if (state.risk_level === "warning" || fb <= 0.42) {
    const t = Math.max(0, Math.min(1, (0.42 - fb) / 0.22));
    col = terracotta.clone().lerp(crimson, t * 0.5);
  } else if (state.risk_level === "watch" || fb <= 0.78) {
    const t = Math.max(0, Math.min(1, (0.78 - fb) / 0.36));
    col = teal.clone().lerp(amber, 0.45 + t * 0.55);
  } else {
    const t = Math.max(0, Math.min(1, (1.25 - fb) / 0.47));
    col = teal.clone().lerp(amber, t * 0.2);
  }

  const emissive = col.clone().multiplyScalar(state.risk_level === "critical" ? 0.42 : 0.16);
  return { base: col, emissive };
}

function buildBasinCellsGeometry(
  cells: [number, number][],
  rows: number,
  cols: number
): THREE.BufferGeometry {
  const stepX = (WORLD_SIZE / Math.max(1, cols - 1)) * 1.12;
  const stepZ = (WORLD_SIZE / Math.max(1, rows - 1)) * 1.12;
  const halfX = stepX * 0.5;
  const halfZ = stepZ * 0.5;

  const positions: number[] = [];
  const normals: number[] = [];

  for (const [r, c] of cells) {
    const [cx, cz] = gridToWorldXZ(r, c, rows, cols);
    // Two CCW triangles facing +Y
    const x0 = cx - halfX;
    const x1 = cx + halfX;
    const z0 = cz - halfZ;
    const z1 = cz + halfZ;

    positions.push(
      x0, 0, z0,
      x0, 0, z1,
      x1, 0, z1,
      x0, 0, z0,
      x1, 0, z1,
      x1, 0, z0
    );
    for (let k = 0; k < 6; k++) {
      normals.push(0, 1, 0);
    }
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geo.setAttribute("normal", new THREE.Float32BufferAttribute(normals, 3));
  geo.computeBoundingSphere();
  return geo;
}

interface TankSceneHandles {
  waterMesh: THREE.Mesh;
  waterMat: THREE.MeshStandardMaterial;
  beaconGroup: THREE.Group;
  beaconCrystal: THREE.Mesh;
  beaconRing: THREE.Mesh;
  beaconMat: THREE.MeshStandardMaterial;
  selectionRing: THREE.Mesh;
  centerXZ: [number, number];
  bedWorldY: number;
  spillWorldY: number;
  bundWorldY: number;
}

interface DrainageSceneHandles {
  fromTankId: TankId;
  tubeMat: THREE.MeshStandardMaterial;
  curve: THREE.CatmullRomCurve3;
  beads: THREE.Mesh[];
  beadMat: THREE.MeshBasicMaterial;
}

interface SceneRuntime {
  tanks: Map<TankId, TankSceneHandles>;
  channels: DrainageSceneHandles[];
  minElevM: number;
  camera: THREE.PerspectiveCamera;
  controls: OrbitControls;
  projectLabels: () => void;
}

function riskDotColor(risk: RiskLevel): string {
  switch (risk) {
    case "critical":
      return "#ef4444";
    case "warning":
      return "#ea580c";
    case "watch":
      return "#f59e0b";
    default:
      return "#10b981";
  }
}

export function Thirappane3DTwin({
  snapshot,
  lang,
  selectedTankId,
  onSelectTank,
  onSwitchTo2D,
}: Thirappane3DTwinProps): React.JSX.Element {
  const [dem, setDem] = useState<DemGridData | null>(null);
  const [demError, setDemError] = useState<string | null>(null);
  const [webglUnavailable, setWebglUnavailable] = useState<boolean>(false);
  const [motionPaused, setMotionPaused] = useState<boolean>(false);

  const canvasHostRef = useRef<HTMLDivElement | null>(null);
  const runtimeRef = useRef<SceneRuntime | null>(null);
  const pinRefs = useRef<Partial<Record<TankId, HTMLButtonElement | null>>>({});

  // Live refs read by rAF animation loop without recreating WebGL scene
  const snapshotRef = useRef<CascadeSnapshot>(snapshot);
  snapshotRef.current = snapshot;
  const selectedRef = useRef<TankId>(selectedTankId);
  selectedRef.current = selectedTankId;
  const onSelectRef = useRef(onSelectTank);
  onSelectRef.current = onSelectTank;
  const motionPausedRef = useRef<boolean>(motionPaused);
  motionPausedRef.current = motionPaused;

  const specsById = useMemo(() => {
    const map = new Map<TankId, TankStaticSpec>();
    for (const s of snapshot.tanks_static) map.set(s.id, s);
    return map;
  }, [snapshot.tanks_static]);

  const statesById = useMemo(() => {
    const map = new Map<TankId, TankDynamicState>();
    for (const st of snapshot.tanks_state) map.set(st.tank_id, st);
    return map;
  }, [snapshot.tanks_state]);

  // Fetch real Copernicus DEM grid once
  useEffect(() => {
    let cancelled = false;
    loadDemCached()
      .then((data) => {
        if (!cancelled) {
          setDem(data);
          setDemError(null);
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setDemError(err instanceof Error ? err.message : "Failed to load /api/geo/dem");
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  // Build Three.js scene once DEM arrives, clean up strictly on unmount
  useEffect(() => {
    if (!dem || !canvasHostRef.current) return;
    if (!isWebGlAvailable()) {
      setWebglUnavailable(true);
      return;
    }

    const host = canvasHostRef.current;
    const width = Math.max(320, host.clientWidth || 720);
    const height = Math.max(320, host.clientHeight || 490);

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({
        antialias: true,
        powerPreference: "high-performance",
        alpha: false,
      });
    } catch {
      setWebglUnavailable(true);
      return;
    }

    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(width, height);
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.08;
    host.appendChild(renderer.domElement);

    const handleContextLost = (ev: Event): void => {
      ev.preventDefault();
      setWebglUnavailable(true);
    };
    renderer.domElement.addEventListener("webglcontextlost", handleContextLost, false);

    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0x0c1520);
    scene.fog = new THREE.FogExp2(0x0c1520, 0.0062);

    const camera = new THREE.PerspectiveCamera(42, width / height, 0.4, 280);
    camera.position.set(36, 31, 40);

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.07;
    controls.target.set(0, 2.2, 0);
    controls.minDistance = 16;
    controls.maxDistance = 112;
    controls.maxPolarAngle = Math.PI * 0.475;
    controls.update();

    // Tropical dry-zone lighting rig with soft shadows
    const hemiLight = new THREE.HemisphereLight(0xdff2ff, 0x3b2d22, 0.78);
    scene.add(hemiLight);

    const sunLight = new THREE.DirectionalLight(0xfff1d6, 1.55);
    sunLight.position.set(34, 46, 26);
    sunLight.castShadow = true;
    sunLight.shadow.mapSize.width = 1024;
    sunLight.shadow.mapSize.height = 1024;
    sunLight.shadow.camera.near = 8;
    sunLight.shadow.camera.far = 140;
    sunLight.shadow.camera.left = -38;
    sunLight.shadow.camera.right = 38;
    sunLight.shadow.camera.top = 38;
    sunLight.shadow.camera.bottom = -38;
    sunLight.shadow.bias = -0.0005;
    scene.add(sunLight);

    const rimLight = new THREE.DirectionalLight(0x7cc4e8, 0.42);
    rimLight.position.set(-28, 22, -34);
    scene.add(rimLight);

    // 1. Vertex-colored 64x64 Copernicus DEM Terrain (PlaneGeometry(60, 60, 63, 63))
    const rows = dem.grid.rows;
    const cols = dem.grid.cols;
    const minElevM = dem.provenance.conditioned_stats_m_asl.min;
    const maxElevM = dem.provenance.conditioned_stats_m_asl.max;
    const elevSpan = Math.max(1, maxElevM - minElevM);

    const allBasinCells = new Set<string>();
    for (const tid of TANK_ORDER) {
      for (const [br, bc] of dem.basin_masks[tid] ?? []) {
        allBasinCells.add(`${br},${bc}`);
      }
    }

    const terrainGeo = new THREE.PlaneGeometry(WORLD_SIZE, WORLD_SIZE, cols - 1, rows - 1);
    terrainGeo.rotateX(-Math.PI / 2);

    const posAttr = terrainGeo.attributes.position as THREE.BufferAttribute;
    const colors = new Float32Array(posAttr.count * 3);

    for (let r = 0; r < rows; r++) {
      const elevRow = dem.elevation_m_asl[r];
      for (let c = 0; c < cols; c++) {
        const idx = r * cols + c;
        const elev = elevRow[c];
        const wy = elevToWorldY(elev, minElevM);
        posAttr.setY(idx, wy);

        const east = elevRow[Math.min(cols - 1, c + 1)];
        const south = dem.elevation_m_asl[Math.min(rows - 1, r + 1)][c];
        const slopeHint = Math.hypot(east - elev, south - elev);
        const norm = (elev - minElevM) / elevSpan;
        const [cr, cg, cb] = hypsometricDryZoneColor(norm, allBasinCells.has(`${r},${c}`), slopeHint);

        colors[idx * 3] = cr;
        colors[idx * 3 + 1] = cg;
        colors[idx * 3 + 2] = cb;
      }
    }
    terrainGeo.setAttribute("color", new THREE.BufferAttribute(colors, 3));
    terrainGeo.computeVertexNormals();

    const terrainMat = new THREE.MeshStandardMaterial({
      vertexColors: true,
      roughness: 0.88,
      metalness: 0.04,
      flatShading: false,
    });
    const terrainMesh = new THREE.Mesh(terrainGeo, terrainMat);
    terrainMesh.receiveShadow = true;
    terrainMesh.castShadow = true;
    scene.add(terrainMesh);

    // Subtle geological plinth slab underneath the 60x60 terrain table
    const plinthGeo = new THREE.BoxGeometry(WORLD_SIZE + 0.4, 2.2, WORLD_SIZE + 0.4);
    const plinthMat = new THREE.MeshStandardMaterial({
      color: 0x16202b,
      roughness: 0.92,
      metalness: 0.08,
    });
    const plinthMesh = new THREE.Mesh(plinthGeo, plinthMat);
    plinthMesh.position.set(0, -1.15, 0);
    plinthMesh.receiveShadow = true;
    scene.add(plinthMesh);

    // 2. Six Dynamic Translucent Water-Plane Basins + Selection Halos + Seepage Warning Beacons
    const tankHandles = new Map<TankId, TankSceneHandles>();
    const clickableMeshes: THREE.Object3D[] = [];

    for (const tid of TANK_ORDER) {
      const tankElev = dem.tank_elevations[tid];
      const maskCells = dem.basin_masks[tid] ?? [];
      if (!tankElev || maskCells.length === 0) continue;

      const [centerX, centerZ] = gridToWorldXZ(
        tankElev.center_row_col[0],
        tankElev.center_row_col[1],
        rows,
        cols
      );
      const bedWorldY = elevToWorldY(tankElev.bed_floor_m_asl, minElevM);
      const spillWorldY = elevToWorldY(tankElev.spill_crest_m_asl, minElevM);
      const bundWorldY = elevToWorldY(tankElev.bund_crest_m_asl, minElevM);

      const waterGeo = buildBasinCellsGeometry(maskCells, rows, cols);
      const waterMat = new THREE.MeshStandardMaterial({
        color: 0x0ea5a4,
        emissive: 0x064e4d,
        emissiveIntensity: 0.35,
        transparent: true,
        opacity: 0.84,
        roughness: 0.16,
        metalness: 0.14,
        side: THREE.DoubleSide,
      });
      const waterMesh = new THREE.Mesh(waterGeo, waterMat);
      waterMesh.position.y = spillWorldY;
      waterMesh.userData = { tankId: tid };
      waterMesh.receiveShadow = true;
      scene.add(waterMesh);
      clickableMeshes.push(waterMesh);

      // Selection ring hugging the basin perimeter
      const approxRadius = Math.max(1.5, Math.sqrt(maskCells.length) * 0.62);
      const selRingGeo = new THREE.RingGeometry(approxRadius, approxRadius + 0.32, 32);
      selRingGeo.rotateX(-Math.PI / 2);
      const selRingMat = new THREE.MeshBasicMaterial({
        color: 0x2dd4bf,
        side: THREE.DoubleSide,
        transparent: true,
        opacity: 0.9,
      });
      const selectionRing = new THREE.Mesh(selRingGeo, selRingMat);
      selectionRing.position.set(centerX, bundWorldY + 0.28, centerZ);
      selectionRing.visible = tid === selectedRef.current;
      scene.add(selectionRing);

      // Pulsing 3D Red Warning Beacon for Aluth Divulwewa seepage (bund_fragility_rho >= 0.55)
      const beaconGroup = new THREE.Group();
      beaconGroup.position.set(centerX, bundWorldY + 0.25, centerZ);
      beaconGroup.visible = false;

      const beaconMat = new THREE.MeshStandardMaterial({
        color: 0xef4444,
        emissive: 0xdc2626,
        emissiveIntensity: 1.5,
        roughness: 0.2,
        metalness: 0.1,
        transparent: true,
        opacity: 0.92,
      });

      const pillarGeo = new THREE.CylinderGeometry(0.12, 0.22, 3.8, 12);
      const pillarMesh = new THREE.Mesh(pillarGeo, beaconMat);
      pillarMesh.position.y = 1.9;
      beaconGroup.add(pillarMesh);

      const crystalGeo = new THREE.OctahedronGeometry(0.75, 0);
      const beaconCrystal = new THREE.Mesh(crystalGeo, beaconMat);
      beaconCrystal.position.y = 4.4;
      beaconCrystal.userData = { tankId: tid };
      beaconGroup.add(beaconCrystal);
      clickableMeshes.push(beaconCrystal);

      const warnRingGeo = new THREE.RingGeometry(approxRadius * 0.9, approxRadius * 1.12, 32);
      warnRingGeo.rotateX(-Math.PI / 2);
      const warnRingMat = new THREE.MeshBasicMaterial({
        color: 0xef4444,
        side: THREE.DoubleSide,
        transparent: true,
        opacity: 0.75,
      });
      const beaconRing = new THREE.Mesh(warnRingGeo, warnRingMat);
      beaconRing.position.y = 0.2;
      beaconGroup.add(beaconRing);

      scene.add(beaconGroup);

      tankHandles.set(tid, {
        waterMesh,
        waterMat,
        beaconGroup,
        beaconCrystal,
        beaconRing,
        beaconMat,
        selectionRing,
        centerXZ: [centerX, centerZ],
        bedWorldY,
        spillWorldY,
        bundWorldY,
      });
    }

    // 3. Five Glowing 3D Drainage Channel Tubes along real DEM drainage_paths
    const channelHandles: DrainageSceneHandles[] = [];
    for (const dpath of dem.drainage_paths) {
      if (dpath.cells.length < 2) continue;
      const pts = dpath.cells.map(([r, c]) => {
        const [x, z] = gridToWorldXZ(r, c, rows, cols);
        const y = elevToWorldY(dem.elevation_m_asl[r][c], minElevM) + 0.18;
        return new THREE.Vector3(x, y, z);
      });
      const curve = new THREE.CatmullRomCurve3(pts);
      const tubeGeo = new THREE.TubeGeometry(curve, Math.max(16, pts.length * 4), 0.25, 8, false);
      const tubeMat = new THREE.MeshStandardMaterial({
        color: 0x22d3ee,
        emissive: 0x0ea5e9,
        emissiveIntensity: 0.45,
        roughness: 0.25,
        metalness: 0.1,
        transparent: true,
        opacity: 0.88,
      });
      const tubeMesh = new THREE.Mesh(tubeGeo, tubeMat);
      scene.add(tubeMesh);

      // 3 deterministic flow-pulse beads gliding along each drainage channel
      const beadGeo = new THREE.SphereGeometry(0.32, 10, 10);
      const beadMat = new THREE.MeshBasicMaterial({ color: 0xe0f2fe });
      const beads: THREE.Mesh[] = [];
      for (let b = 0; b < 3; b++) {
        const bead = new THREE.Mesh(beadGeo, beadMat);
        bead.position.copy(curve.getPointAt(b / 3));
        scene.add(bead);
        beads.push(bead);
      }

      channelHandles.push({
        fromTankId: dpath.from_tank_id,
        tubeMat,
        curve,
        beads,
        beadMat,
      });
    }

    // Raycaster for clicking 3D tank basins
    const raycaster = new THREE.Raycaster();
    const pointerNdc = new THREE.Vector2();
    let pointerDownPos: [number, number] | null = null;

    const onPointerDown = (ev: PointerEvent): void => {
      pointerDownPos = [ev.clientX, ev.clientY];
    };

    const onPointerUp = (ev: PointerEvent): void => {
      if (!pointerDownPos) return;
      const moved = Math.hypot(ev.clientX - pointerDownPos[0], ev.clientY - pointerDownPos[1]);
      pointerDownPos = null;
      if (moved > 6) return; // Ignore camera orbit drags

      const rect = renderer.domElement.getBoundingClientRect();
      pointerNdc.x = ((ev.clientX - rect.left) / rect.width) * 2 - 1;
      pointerNdc.y = -((ev.clientY - rect.top) / rect.height) * 2 + 1;

      raycaster.setFromCamera(pointerNdc, camera);
      const hits = raycaster.intersectObjects(clickableMeshes, false);
      const firstHit = hits[0];
      const hitTankId = firstHit?.object.userData?.tankId as TankId | undefined;
      if (hitTankId) {
        onSelectRef.current(hitTankId);
      }
    };

    renderer.domElement.addEventListener("pointerdown", onPointerDown);
    renderer.domElement.addEventListener("pointerup", onPointerUp);

    // Project 3D tank labels onto 2D overlay without React re-renders per frame
    const tempVec = new THREE.Vector3();
    const projectLabels = (): void => {
      const w = renderer.domElement.clientWidth;
      const h = renderer.domElement.clientHeight;
      for (const tid of TANK_ORDER) {
        const el = pinRefs.current[tid];
        const handle = tankHandles.get(tid);
        if (!el || !handle) continue;
        tempVec.set(handle.centerXZ[0], handle.bundWorldY + 1.45, handle.centerXZ[1]);
        tempVec.project(camera);
        if (tempVec.z > 1) {
          el.style.visibility = "hidden";
          continue;
        }
        const sx = (tempVec.x * 0.5 + 0.5) * w;
        const sy = (-tempVec.y * 0.5 + 0.5) * h;
        el.style.visibility = "visible";
        el.style.transform = `translate3d(${sx.toFixed(1)}px, ${sy.toFixed(1)}px, 0) translate(-50%, -100%)`;
      }
    };

    runtimeRef.current = {
      tanks: tankHandles,
      channels: channelHandles,
      minElevM,
      camera,
      controls,
      projectLabels,
    };

    // ResizeObserver for responsive canvas
    const resizeObserver = new ResizeObserver((entries) => {
      const entry = entries[0];
      if (!entry) return;
      const nextW = Math.max(240, Math.floor(entry.contentRect.width));
      const nextH = Math.max(240, Math.floor(entry.contentRect.height));
      camera.aspect = nextW / nextH;
      camera.updateProjectionMatrix();
      renderer.setSize(nextW, nextH);
    });
    resizeObserver.observe(host);

    const reducedMotionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");

    let rafId = 0;
    const clock = new THREE.Clock();
    let elapsed = 0;

    const animate = (): void => {
      rafId = window.requestAnimationFrame(animate);
      const dt = Math.min(0.05, clock.getDelta());
      const allowMotion = !motionPausedRef.current && !reducedMotionQuery.matches;
      if (allowMotion) {
        elapsed += dt;
      }

      const snap = snapshotRef.current;
      const stateLookup = new Map<TankId, TankDynamicState>();
      for (const st of snap.tanks_state) stateLookup.set(st.tank_id, st);

      // Animate water ripple, beacon pulses, and drainage beads deterministically
      let tankIdx = 0;
      for (const tid of TANK_ORDER) {
        const handle = tankHandles.get(tid);
        const st = stateLookup.get(tid);
        if (!handle || !st) continue;

        handle.selectionRing.visible = tid === selectedRef.current;

        // Subtle deterministic surface shimmer when motion allowed
        if (allowMotion) {
          const baseWaterY = (handle.waterMesh.userData.targetY as number | undefined) ?? handle.spillWorldY;
          handle.waterMesh.position.y = baseWaterY + Math.sin(elapsed * 2.1 + tankIdx * 1.1) * 0.035;
        }

        // Pulsing 3D red warning beacon for seepage fragility rho >= 0.55
        if (st.bund_fragility_rho >= 0.55) {
          handle.beaconGroup.visible = true;
          const pulse = allowMotion ? 0.5 + 0.5 * Math.sin(elapsed * 4.2 + tankIdx) : 0.75;
          handle.beaconMat.emissiveIntensity = 0.8 + pulse * (1.2 + st.bund_fragility_rho);
          const ringScale = allowMotion ? 0.92 + pulse * 0.42 : 1.05;
          handle.beaconRing.scale.set(ringScale, ringScale, 1);
          if (allowMotion) {
            handle.beaconCrystal.rotation.y = elapsed * 1.6 + tankIdx;
          }
        } else {
          handle.beaconGroup.visible = false;
        }
        tankIdx += 1;
      }

      // Advance glowing drainage beads deterministically proportional to live outflow
      for (let cIdx = 0; cIdx < channelHandles.length; cIdx++) {
        const ch = channelHandles[cIdx];
        const upState = stateLookup.get(ch.fromTankId);
        const flowM3s = upState ? upState.outflow_sluice_m3s + upState.outflow_spill_m3s : 0;
        const speed = Math.min(0.65, 0.08 + Math.log1p(flowM3s * 2.5) * 0.24);
        const showBeads = flowM3s > 0.01;

        for (let b = 0; b < ch.beads.length; b++) {
          const bead = ch.beads[b];
          bead.visible = showBeads;
          if (showBeads) {
            const t = (b / ch.beads.length + elapsed * speed + cIdx * 0.13) % 1;
            bead.position.copy(ch.curve.getPointAt(t));
          }
        }
      }

      controls.update();
      renderer.render(scene, camera);
      projectLabels();
    };

    rafId = window.requestAnimationFrame(animate);

    return () => {
      window.cancelAnimationFrame(rafId);
      resizeObserver.disconnect();
      renderer.domElement.removeEventListener("pointerdown", onPointerDown);
      renderer.domElement.removeEventListener("pointerup", onPointerUp);
      renderer.domElement.removeEventListener("webglcontextlost", handleContextLost);
      controls.dispose();

      scene.traverse((obj) => {
        if (obj instanceof THREE.Mesh) {
          obj.geometry.dispose();
          if (Array.isArray(obj.material)) {
            for (const m of obj.material) m.dispose();
          } else {
            obj.material.dispose();
          }
        }
      });

      renderer.dispose();
      if (renderer.domElement.parentNode === host) {
        host.removeChild(renderer.domElement);
      }
      runtimeRef.current = null;
    };
  }, [dem]);

  // Synchronize live hydrology snapshot changes into 3D water levels, colors, and drainage glow
  useEffect(() => {
    const rt = runtimeRef.current;
    if (!rt || !dem) return;

    for (const tid of TANK_ORDER) {
      const handle = rt.tanks.get(tid);
      const st = statesById.get(tid);
      const spec = specsById.get(tid);
      const tankElev = dem.tank_elevations[tid];
      if (!handle || !st || !spec || !tankElev) continue;

      const depthFrac = st.water_level_m / Math.max(0.1, spec.spill_crest_m);
      const demDepth = tankElev.spill_crest_m_asl - tankElev.bed_floor_m_asl;
      const waterElevAsl = Math.max(
        tankElev.bed_floor_m_asl + 0.15,
        Math.min(tankElev.bund_crest_m_asl + 0.4, tankElev.bed_floor_m_asl + depthFrac * demDepth)
      );
      const targetY = elevToWorldY(waterElevAsl, rt.minElevM);
      handle.waterMesh.userData.targetY = targetY;
      handle.waterMesh.position.y = targetY;

      const { base, emissive } = computeWaterColors(st);
      handle.waterMat.color.copy(base);
      handle.waterMat.emissive.copy(emissive);
      handle.waterMat.opacity = st.fill_pct < 12 ? 0.62 : 0.86;
      handle.selectionRing.visible = tid === selectedTankId;
    }

    for (const ch of rt.channels) {
      const upState = statesById.get(ch.fromTankId);
      const sluice = upState?.outflow_sluice_m3s ?? 0;
      const spill = upState?.outflow_spill_m3s ?? 0;
      const totalFlow = sluice + spill;

      const intensity = Math.min(2.3, 0.14 + Math.log1p(totalFlow * 3.5) * 0.95);
      ch.tubeMat.emissiveIntensity = intensity;

      if (spill > 1.2 || upState?.risk_level === "critical") {
        ch.tubeMat.color.setHex(0xf97316);
        ch.tubeMat.emissive.setHex(0xef4444);
        ch.beadMat.color.setHex(0xfef2f2);
      } else if (spill > 0.05) {
        ch.tubeMat.color.setHex(0xf59e0b);
        ch.tubeMat.emissive.setHex(0xea580c);
        ch.beadMat.color.setHex(0xffedd5);
      } else {
        ch.tubeMat.color.setHex(0x22d3ee);
        ch.tubeMat.emissive.setHex(0x0ea5e9);
        ch.beadMat.color.setHex(0xe0f2fe);
      }
    }
  }, [snapshot, dem, selectedTankId, statesById, specsById]);

  const handleResetCamera = (): void => {
    const rt = runtimeRef.current;
    if (!rt) return;
    rt.camera.position.set(36, 31, 40);
    rt.controls.target.set(0, 2.2, 0);
    rt.controls.update();
  };

  const handleFocusSelected = (): void => {
    const rt = runtimeRef.current;
    if (!rt) return;
    const handle = rt.tanks.get(selectedTankId);
    if (!handle) return;
    const [cx, cz] = handle.centerXZ;
    rt.controls.target.set(cx, handle.spillWorldY + 0.5, cz);
    rt.camera.position.set(cx + 15, handle.bundWorldY + 14, cz + 17);
    rt.controls.update();
  };

  const handleRetryDem = (): void => {
    setDemError(null);
    cachedDemPromise = null;
    loadDemCached()
      .then((data) => setDem(data))
      .catch((err: unknown) => {
        setDemError(err instanceof Error ? err.message : "Failed to reload /api/geo/dem");
      });
  };

  const elevatedSeepageCount = snapshot.tanks_state.filter((s) => s.bund_fragility_rho >= 0.55).length;

  return (
    <section className="sp-card sp-stage-card" aria-label="3D Copernicus DEM Thirappane Digital Twin">
      <div className="sp-stage-head">
        <div>
          <h2 className="sp-stage-title">
            <Mountain size={17} aria-hidden="true" />
            Thirappane 3D Hydro-Conditioned Copernicus DEM Twin
          </h2>
          <p className="sp-muted" style={{ margin: "0.18rem 0 0", fontSize: "0.77rem" }}>
            {dem
              ? `${dem.grid.rows}×${dem.grid.cols} GLO-90 ENU (${dem.provenance.conditioned_stats_m_asl.min.toFixed(1)}–${dem.provenance.conditioned_stats_m_asl.max.toFixed(1)} m ASL) · Drag to orbit, scroll to zoom, click any basin`
              : "Loading real Copernicus DEM elevation matrix (/api/geo/dem)…"}
          </p>
        </div>

        <div className="sp-toolbar-group">
          {elevatedSeepageCount > 0 ? (
            <span className="sp-pill sp-pill-danger sp-mono">
              <TriangleAlert size={12} aria-hidden="true" />
              {elevatedSeepageCount} Seepage Beacon{elevatedSeepageCount > 1 ? "s" : ""} (ρ ≥ 0.55)
            </span>
          ) : null}
          <button
            type="button"
            className="sp-btn sp-btn-sm"
            onClick={() => setMotionPaused((p) => !p)}
          >
            {motionPaused ? <Play size={13} aria-hidden="true" /> : <Pause size={13} aria-hidden="true" />}
            {motionPaused ? "Resume motion" : "Pause motion"}
          </button>
        </div>
      </div>

      <div className="sp-3d-viewport">
        {demError ? (
          <div className="sp-3d-fallback" role="alert">
            <TriangleAlert size={28} color="var(--warn, #f59e0b)" aria-hidden="true" />
            <p style={{ margin: 0, fontWeight: 700 }}>Could not load Thirappane Copernicus DEM Grid</p>
            <p className="sp-muted sp-mono" style={{ margin: 0, fontSize: "0.78rem" }}>
              {demError}
            </p>
            <div className="sp-toolbar-group">
              <button type="button" className="sp-btn sp-btn-primary" onClick={handleRetryDem}>
                <RefreshCw size={14} aria-hidden="true" />
                Retry DEM Fetch
              </button>
              {onSwitchTo2D ? (
                <button type="button" className="sp-btn" onClick={onSwitchTo2D}>
                  Switch to 2D Topology
                </button>
              ) : null}
            </div>
          </div>
        ) : webglUnavailable ? (
          <div className="sp-3d-fallback" role="status">
            <Mountain size={28} color="var(--accent, #14b8a6)" aria-hidden="true" />
            <p style={{ margin: 0, fontWeight: 700 }}>
              WebGL 3D context is unavailable in this browser session
            </p>
            <p className="sp-muted" style={{ margin: 0, maxWidth: "46ch", fontSize: "0.82rem" }}>
              The hydro-conditioned 64×64 Copernicus DEM dataset (
              {dem
                ? `${dem.provenance.conditioned_stats_m_asl.min.toFixed(1)}–${dem.provenance.conditioned_stats_m_asl.max.toFixed(1)} m ASL`
                : "Thirappane EPSG:32644"}
              ) requires hardware or software WebGL acceleration. Use the 2D Cascade Hydro-Topology view for full
              interactive telemetry.
            </p>
            {onSwitchTo2D ? (
              <button type="button" className="sp-btn sp-btn-primary" onClick={onSwitchTo2D}>
                Open 2D Cascade Topology
              </button>
            ) : null}
          </div>
        ) : (
          <>
            <div ref={canvasHostRef} className="sp-3d-canvas-host" />

            {/* Top-left DEM Provenance & Hypsometric HUD */}
            <div className="sp-3d-hud-tl">
              <div className="sp-3d-hud-chip sp-mono">
                <Compass size={13} aria-hidden="true" />
                <span>+X East · +Y ASL · −Z North (EPSG:32644)</span>
              </div>
              {dem ? (
                <div className="sp-3d-hud-chip sp-mono">
                  <span>
                    Copernicus GLO-90 · {dem.provenance.points_fetched} real pts ·{" "}
                    {dem.provenance.conditioned_stats_m_asl.min.toFixed(0)}m–
                    {dem.provenance.conditioned_stats_m_asl.max.toFixed(0)}m
                  </span>
                </div>
              ) : null}
            </div>

            {/* Projected 3D Tank Label Pins (updated via transform3d in rAF loop) */}
            {dem ? (
              <div className="sp-3d-labels-layer">
                {TANK_ORDER.map((tid) => {
                  const spec = specsById.get(tid);
                  const st = statesById.get(tid);
                  if (!spec || !st) return null;
                  const shortName =
                    lang === "si"
                      ? spec.name_si
                      : lang === "ta"
                        ? spec.name_ta
                        : spec.name_en.replace(" Wewa", "");
                  return (
                    <button
                      key={tid}
                      type="button"
                      ref={(el) => {
                        pinRefs.current[tid] = el;
                      }}
                      className="sp-3d-pin"
                      data-selected={tid === selectedTankId ? "true" : "false"}
                      onClick={() => onSelectTank(tid)}
                    >
                      <span
                        className="sp-swatch-dot"
                        style={{ background: riskDotColor(st.risk_level), width: 7, height: 7 }}
                        aria-hidden="true"
                      />
                      <span lang={lang}>{shortName}</span>
                      <span className="sp-mono" style={{ opacity: 0.85 }}>
                        {st.fill_pct.toFixed(0)}%
                      </span>
                    </button>
                  );
                })}
              </div>
            ) : null}

            {/* Camera Controls Overlay */}
            <div className="sp-3d-hud-br">
              <button type="button" className="sp-btn sp-btn-sm" onClick={handleFocusSelected}>
                Focus Selected
              </button>
              <button type="button" className="sp-btn sp-btn-sm" onClick={handleResetCamera}>
                <RotateCcw size={12} aria-hidden="true" />
                Reset Orbit
              </button>
            </div>
          </>
        )}
      </div>

      <div className="sp-legend-row">
        <div className="sp-legend-items">
          <span className="sp-legend-swatch">
            <span className="sp-swatch-dot" style={{ background: "#2d5a3c" }} />
            Kattakaduwa Lowlands
          </span>
          <span className="sp-legend-swatch">
            <span className="sp-swatch-dot" style={{ background: "#7d8548" }} />
            Dry-Zone Scrub
          </span>
          <span className="sp-legend-swatch">
            <span className="sp-swatch-dot" style={{ background: "#b07a45" }} />
            Laterite Ochre Ridges
          </span>
          <span className="sp-legend-swatch">
            <span className="sp-swatch-dot" style={{ background: "#0ea5a4" }} />
            Wewa Teal → Amber → Crimson
          </span>
          <span className="sp-legend-swatch">
            <span className="sp-swatch-dot" style={{ background: "#ef4444" }} />
            3D Seepage Beacon (ρ ≥ 0.55)
          </span>
        </div>
        <span className="sp-mono" style={{ fontSize: "0.73rem" }}>
          6 Carved Basins · 5 Emissive Drainage Tubes
        </span>
      </div>
    </section>
  );
}
