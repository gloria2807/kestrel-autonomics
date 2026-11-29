import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { OrbitControls } from "@react-three/drei";
import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import type { SceneDesc } from "../types";

// MuJoCo is z-up; we keep that convention throughout the 3D view.
THREE.Object3D.DEFAULT_UP.set(0, 0, 1);

export type PoseSample = { pose: ArrayLike<number>; offset: number; push?: number[] | null; fell?: boolean };
export type PoseSource = () => PoseSample | null;

function mjQuat(q: ArrayLike<number>, o = 0) {
  return new THREE.Quaternion(q[o + 1], q[o + 2], q[o + 3], q[o + 0]);
}

function buildTerrain(scene: SceneDesc): THREE.Mesh {
  const h = scene.hfield;
  const [cx, cy] = h.center;
  const nr = h.nrow, nc = h.ncol;
  const geo = new THREE.BufferGeometry();
  const pos = new Float32Array(nr * nc * 3);
  for (let r = 0; r < nr; r++)
    for (let c = 0; c < nc; c++) {
      const i = (r * nc + c) * 3;
      pos[i] = cx - h.rx + (2 * h.rx * c) / (nc - 1);
      pos[i + 1] = cy - h.ry + (2 * h.ry * r) / (nr - 1);
      pos[i + 2] = h.data.length ? h.data[r * nc + c] : 0;
    }
  const idx: number[] = [];
  for (let r = 0; r < nr - 1; r++)
    for (let c = 0; c < nc - 1; c++) {
      const a = r * nc + c, b = a + 1, d = a + nc, e = d + 1;
      idx.push(a, b, e, a, e, d);
    }
  geo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  geo.setIndex(idx);
  geo.computeVertexNormals();
  // Height-tinted vertex colours so bumps are readable.
  const col = new Float32Array(nr * nc * 3);
  const max = Math.max(h.max, 1e-6);
  for (let i = 0; i < nr * nc; i++) {
    const t = h.data.length ? pos[i * 3 + 2] / max : 0;
    // paper (#ebf5ef) -> paper-3 (#d7ebdf) -> deeper sage on the highest bumps
    col[i * 3] = 0.92 - 0.2 * t;
    col[i * 3 + 1] = 0.96 - 0.12 * t;
    col[i * 3 + 2] = 0.94 - 0.16 * t;
  }
  geo.setAttribute("color", new THREE.BufferAttribute(col, 3));
  const m = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.95, metalness: 0 }));
  m.receiveShadow = true;
  return m;
}

// Recur palette by part name. Display colour only: geometry and poses still come from the MuJoCo model,
// and traces recorded before the recolour render the same way.
const PART_COLOURS: [RegExp, string][] = [
  [/^torso$/, "#163126"],
  [/^head$/, "#0e8a55"],
  [/_motor$/, "#0f2419"],
  [/_thigh$/, "#dcf0e4"],
  [/_calf$/, "#1f3d2f"],
  [/_foot$/, "#2bd98a"],
  [/^obstacle$/, "#b7cbbf"],
  [/^payload$/, "#a15c07"],
];

function geomMesh(g: SceneDesc["geoms"][number]): THREE.Object3D | null {
  const [r, gc, b, a] = g.rgba;
  const named = PART_COLOURS.find(([re]) => re.test(g.name));
  const mat = new THREE.MeshStandardMaterial({
    color: named ? new THREE.Color(named[1]) : new THREE.Color(r, gc, b),
    roughness: 0.55,
    metalness: 0.08,
    transparent: a < 1,
    opacity: a,
  });
  let geo: THREE.BufferGeometry;
  switch (g.type) {
    case 2:
      geo = new THREE.SphereGeometry(g.size[0], 20, 14);
      break;
    case 3:
      geo = new THREE.CapsuleGeometry(g.size[0], 2 * g.size[1], 6, 14);
      geo.rotateX(Math.PI / 2);
      break;
    case 5:
      geo = new THREE.CylinderGeometry(g.size[0], g.size[0], 2 * g.size[1], 20);
      geo.rotateX(Math.PI / 2);
      break;
    case 6:
      geo = new THREE.BoxGeometry(2 * g.size[0], 2 * g.size[1], 2 * g.size[2]);
      break;
    default:
      return null;
  }
  const mesh = new THREE.Mesh(geo, mat);
  mesh.position.set(g.pos[0], g.pos[1], g.pos[2]);
  mesh.quaternion.copy(mjQuat(g.quat));
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  return mesh;
}

function World({ scene, source, follow, accent }: { scene: SceneDesc; source: PoseSource; follow: boolean; accent: string }) {
  const { camera, controls } = useThree() as any;
  const built = useMemo(() => {
    const root = new THREE.Group();
    const bodies = scene.bodies.map(() => new THREE.Group());
    bodies.forEach((b) => root.add(b));
    for (const g of scene.geoms) {
      if (g.type === 1) {
        root.add(buildTerrain(scene));
        continue;
      }
      const m = geomMesh(g);
      if (!m) continue;
      (g.body >= 0 ? bodies[g.body] : root).add(m);
    }
    const arrow = new THREE.ArrowHelper(new THREE.Vector3(1, 0, 0), new THREE.Vector3(), 0.5, 0xb42318, 0.12, 0.08);
    arrow.visible = false;
    root.add(arrow);
    const ring = new THREE.Mesh(
      new THREE.RingGeometry(0.32, 0.36, 48),
      new THREE.MeshBasicMaterial({ color: new THREE.Color(accent), transparent: true, opacity: 0.85, side: THREE.DoubleSide })
    );
    root.add(ring);
    return { root, bodies, arrow, ring };
  }, [scene, accent]);

  useEffect(() => () => {
    built.root.traverse((o: any) => {
      o.geometry?.dispose?.();
      o.material?.dispose?.();
    });
  }, [built]);

  const tmp = useMemo(() => new THREE.Vector3(), []);
  useFrame(() => {
    const s = source();
    if (!s) return;
    const { pose, offset } = s;
    for (let i = 0; i < built.bodies.length; i++) {
      const o = offset + i * 7;
      built.bodies[i].position.set(pose[o], pose[o + 1], pose[o + 2]);
      built.bodies[i].quaternion.copy(mjQuat(pose, o + 3));
    }
    const torso = built.bodies[0].position;
    built.ring.position.set(torso.x, torso.y, 0.004);
    (built.ring.material as THREE.MeshBasicMaterial).color.set(s.fell ? "#b42318" : accent);
    const p = s.push;
    const mag = p ? Math.hypot(p[0], p[1]) : 0;
    if (p && mag > 1) {
      const dir = new THREE.Vector3(p[0], p[1], 0).normalize();
      const len = 0.25 + mag / 300;
      built.arrow.position.copy(torso).addScaledVector(dir, -len - 0.15);
      built.arrow.setDirection(dir);
      built.arrow.setLength(len, 0.12, 0.08);
      built.arrow.visible = true;
    } else built.arrow.visible = false;
    if (follow && controls) {
      tmp.set(torso.x, torso.y, 0.25);
      const delta = tmp.clone().sub(controls.target).multiplyScalar(0.08);
      controls.target.add(delta);
      camera.position.add(delta);
    }
  });
  return <primitive object={built.root} />;
}

// Cinema view (?cam=near) frames the robot closer for full-screen replays.
const CAMERA_POS: [number, number, number] =
  typeof location !== "undefined" && new URLSearchParams(location.search).get("cam") === "near"
    ? [-0.95, -1.5, 0.62]
    : [-1.4, -2.3, 1.15];

export default function RobotView({
  scene,
  source,
  follow = true,
  accent = "#0e8a55",
  label,
  overlay,
}: {
  scene: SceneDesc | null;
  source: PoseSource;
  follow?: boolean;
  accent?: string;
  label?: React.ReactNode;
  overlay?: React.ReactNode;
}) {
  return (
    <div className="viewport">
      <Canvas shadows camera={{ position: CAMERA_POS, fov: 42, near: 0.02, far: 200 }} dpr={[1, 2]}>
        <color attach="background" args={["#f7fbf8"]} />
        <fog attach="fog" args={["#f7fbf8", 8, 24]} />
        <hemisphereLight args={["#ffffff", "#c9dccf", 1.1]} />
        <directionalLight
          position={[3, -4, 6]}
          intensity={1.9}
          castShadow
          shadow-mapSize-width={2048}
          shadow-mapSize-height={2048}
          shadow-camera-left={-6}
          shadow-camera-right={6}
          shadow-camera-top={6}
          shadow-camera-bottom={-6}
        />
        <mesh position={[3, 0, -0.002]} receiveShadow>
          <planeGeometry args={[80, 80]} />
          <meshStandardMaterial color="#eef5f0" roughness={1} />
        </mesh>
        <gridHelper args={[40, 80, "#c9dccf", "#dfeae3"]} rotation={[Math.PI / 2, 0, 0]} position={[3, 0, 0.003]} />
        {/* task line: 2 m goal */}
        <mesh position={[2.0, 0, 0.004]}>
          <planeGeometry args={[0.03, 6]} />
          <meshBasicMaterial color="#0e8a55" transparent opacity={0.75} />
        </mesh>
        {scene && <World scene={scene} source={source} follow={follow} accent={accent} />}
        <OrbitControls makeDefault target={[0, 0, 0.25]} maxPolarAngle={Math.PI * 0.49} enableDamping />
      </Canvas>
      {label && <div className="vp-label">{label}</div>}
      {overlay}
    </div>
  );
}
