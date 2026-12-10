import { useMemo, useRef, useState } from "react";
import { Canvas, useFrame } from "@react-three/fiber";
import * as THREE from "three";

/** Gear outline with N trapezoid teeth and a centre bore, extruded with a bevel for a machined metal look. */
function gearGeometry(teeth = 12, outer = 1, root = 0.8, bore = 0.32) {
  const shape = new THREE.Shape();
  const step = (Math.PI * 2) / teeth;
  for (let i = 0; i < teeth; i++) {
    const a = i * step;
    const pts: [number, number][] = [[root, a], [outer, a + step * 0.18], [outer, a + step * 0.5], [root, a + step * 0.68]];
    pts.forEach(([r, t], j) => {
      const x = Math.cos(t) * r;
      const y = Math.sin(t) * r;
      if (i === 0 && j === 0) shape.moveTo(x, y); else shape.lineTo(x, y);
    });
  }
  shape.closePath();
  const hole = new THREE.Path();
  hole.absarc(0, 0, bore, 0, Math.PI * 2, true);
  shape.holes.push(hole);
  const geo = new THREE.ExtrudeGeometry(shape, { depth: 0.26, bevelEnabled: true, bevelThickness: 0.06, bevelSize: 0.045, bevelSegments: 3, curveSegments: 24 });
  geo.center();
  return geo;
}

function Gear({ rotate, hover }: { rotate: boolean; hover: React.RefObject<boolean> }) {
  const group = useRef<THREE.Group>(null);
  const gear = useRef<THREE.Mesh>(null);
  const ring = useRef<THREE.Mesh>(null);
  const key = useRef<THREE.PointLight>(null);
  const geo = useMemo(() => gearGeometry(), []);
  const metal = useMemo(() => new THREE.MeshStandardMaterial({ color: "#8aa2bd", metalness: 0.78, roughness: 0.26, emissive: "#0b3a66", emissiveIntensity: 0.35 }), []);
  useFrame((_, dt) => {
    const h = hover.current ? 1 : 0;
    if (gear.current && rotate) gear.current.rotation.z -= dt * (0.32 + h * 0.9);
    if (ring.current) ring.current.rotation.z += dt * (rotate ? 0.5 : 0);
    if (group.current) {
      const s = THREE.MathUtils.lerp(group.current.scale.x, 1 + h * 0.12, 1 - Math.exp(-8 * dt));
      group.current.scale.setScalar(s);
    }
    if (key.current) key.current.intensity = THREE.MathUtils.lerp(key.current.intensity, 26 + h * 40, 1 - Math.exp(-6 * dt));
    metal.emissiveIntensity = THREE.MathUtils.lerp(metal.emissiveIntensity, 0.35 + h * 0.5, 1 - Math.exp(-6 * dt));
  });
  return (
    <group ref={group} rotation={[-0.42, 0.5, 0]}>
      <mesh ref={gear} geometry={geo} material={metal} />
      {/* neon hub + edge ring: the blue light signature of the JARVIS palette */}
      <mesh position={[0, 0, 0.2]}><torusGeometry args={[0.31, 0.035, 12, 48]} /><meshBasicMaterial color="#67e8f9" toneMapped={false} /></mesh>
      <mesh position={[0, 0, -0.2]}><torusGeometry args={[0.31, 0.02, 10, 48]} /><meshBasicMaterial color="#3b82f6" toneMapped={false} /></mesh>
      <mesh ref={ring} position={[0, 0, 0.05]}><torusGeometry args={[1.22, 0.012, 8, 96, Math.PI * 1.6]} /><meshBasicMaterial color="#38bdf8" transparent opacity={0.85} toneMapped={false} /></mesh>
      <pointLight ref={key} position={[1.6, 1.4, 2.2]} color="#7dd3fc" intensity={26} />
      <pointLight position={[-1.8, -1, 1.2]} color="#2563eb" intensity={14} />
    </group>
  );
}

export default function SettingsGear({ rotate, dimmed, onOpen }: { rotate: boolean; dimmed: boolean; onOpen: () => void }) {
  const hover = useRef(false);
  const [hot, setHot] = useState(false);
  const setHover = (v: boolean) => { hover.current = v; setHot(v); };
  return (
    <button className={`holo-gear${hot ? " is-hot" : ""}${dimmed ? " is-dimmed" : ""}`} onClick={onOpen} aria-label="Ayarlar Merkezi'ni aç"
      onPointerEnter={() => setHover(true)} onPointerLeave={() => setHover(false)} onFocus={() => setHover(true)} onBlur={() => setHover(false)}
      data-testid="settings-gear-button" data-rotating={rotate}>
      <span className="holo-gear-halo" aria-hidden />
      <Canvas className="holo-gear-canvas" dpr={[1, 2]} camera={{ position: [0, 0, 4.1], fov: 38 }} gl={{ alpha: true, antialias: true }}>
        <ambientLight intensity={0.55} color="#93c5fd" />
        <Gear rotate={rotate} hover={hover} />
      </Canvas>
      <span className="holo-gear-label">AYARLAR</span>
    </button>
  );
}
