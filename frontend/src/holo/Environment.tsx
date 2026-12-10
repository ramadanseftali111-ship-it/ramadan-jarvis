// Holographic environment: one continuous vertical space. Zone 0 = core (robot), zone 1 = operations stratum,
// zone 2 = knowledge archive. Every object is real geometry with additive light — nothing here is a CSS fake.
import { useMemo, useRef } from "react";
import { useFrame } from "@react-three/fiber";
import * as THREE from "three";
import type { AvatarController } from "@/avatar/controller";
import type { Framing } from "@/holo/framing";

const CYAN = new THREE.Color("#22d3ee");
const BLUE = new THREE.Color("#3b82f6");
const additive = (color: THREE.Color, opacity: number) =>
  new THREE.MeshBasicMaterial({ color, transparent: true, opacity, blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide, toneMapped: false });

function Backdrop() {
  const material = useMemo(() => new THREE.ShaderMaterial({
    depthWrite: false,
    uniforms: { uTime: { value: 0 } },
    vertexShader: "varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }",
    fragmentShader: `varying vec2 vUv; uniform float uTime;
      void main(){
        vec2 p = vUv - vec2(0.5, 0.86);
        float core = exp(-dot(p * vec2(2.2, 4.0), p * vec2(2.2, 4.0)) * 3.0);
        vec2 q = vUv - vec2(0.5, 0.48);
        float mid = exp(-dot(q * vec2(2.4, 5.0), q * vec2(2.4, 5.0)) * 3.5);
        vec2 r = vUv - vec2(0.5, 0.12);
        float deep = exp(-dot(r * vec2(2.0, 4.5), r * vec2(2.0, 4.5)) * 3.0);
        vec3 col = vec3(0.0005, 0.001, 0.003);
        col += vec3(0.003, 0.018, 0.05) * core * (0.9 + 0.1 * sin(uTime * 0.4));
        col += vec3(0.0, 0.012, 0.025) * mid + vec3(0.004, 0.008, 0.03) * deep;
        gl_FragColor = vec4(col, 1.0);
      }`,
  }), []);
  useFrame((s) => { material.uniforms.uTime.value = s.clock.elapsedTime; });
  return <mesh position={[0, -9, -14]} material={material} renderOrder={-10}><planeGeometry args={[60, 46]} /></mesh>;
}

function Particles({ count }: { count: number }) {
  const { geometry, material } = useMemo(() => {
    const g = new THREE.BufferGeometry();
    const pos = new Float32Array(count * 3);
    const seed = new Float32Array(count);
    for (let i = 0; i < count; i++) {
      pos[i * 3] = (Math.random() - 0.5) * 16;
      pos[i * 3 + 1] = 5 - Math.random() * 30;
      pos[i * 3 + 2] = -10 + Math.random() * 11;
      seed[i] = Math.random();
    }
    g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    g.setAttribute("aSeed", new THREE.BufferAttribute(seed, 1));
    const m = new THREE.ShaderMaterial({
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      uniforms: { uTime: { value: 0 }, uPixel: { value: Math.min(window.devicePixelRatio, 2) } },
      vertexShader: `attribute float aSeed; uniform float uTime; uniform float uPixel; varying float vA; varying float vS;
        void main(){
          vec3 p = position;
          p.y = mod(p.y + uTime * (0.04 + aSeed * 0.08) + 25.0, 30.0) - 25.0;
          p.x += sin(uTime * 0.2 + aSeed * 40.0) * 0.15;
          vec4 mv = modelViewMatrix * vec4(p, 1.0);
          gl_Position = projectionMatrix * mv;
          gl_PointSize = (1.2 + aSeed * 2.6) * uPixel * (7.0 / -mv.z);
          vA = 0.25 + 0.75 * (0.5 + 0.5 * sin(uTime * (0.6 + aSeed * 2.0) + aSeed * 60.0));
          vS = aSeed;
        }`,
      fragmentShader: `varying float vA; varying float vS;
        void main(){
          float d = length(gl_PointCoord - 0.5);
          float a = smoothstep(0.5, 0.0, d) * vA * 0.75;
          vec3 c = mix(vec3(0.13, 0.83, 0.93), vec3(0.23, 0.51, 0.96), vS);
          gl_FragColor = vec4(c * a, a);
        }`,
    });
    return { geometry: g, material: m };
  }, [count]);
  useFrame((s) => { material.uniforms.uTime.value = s.clock.elapsedTime; });
  return <points geometry={geometry} material={material} />;
}

function Arc({ radius, width, start, length, color, opacity }: { radius: number; width: number; start: number; length: number; color: THREE.Color; opacity: number }) {
  const material = useMemo(() => additive(color, opacity), [color, opacity]);
  return <mesh material={material}><ringGeometry args={[radius, radius + width, 160, 1, start, length]} /></mesh>;
}

function HaloRings({ controller }: { controller: AvatarController }) {
  const a = useRef<THREE.Group>(null);
  const b = useRef<THREE.Group>(null);
  const c = useRef<THREE.Group>(null);
  const speed = useRef(1);
  useFrame((_, dt) => {
    const target = controller.mood === "thinking" ? 4 : controller.mood === "speaking" ? 1.8 : 1;
    speed.current += (target - speed.current) * (1 - Math.exp(-3 * dt));
    if (a.current) a.current.rotation.z += dt * 0.08 * speed.current;
    if (b.current) b.current.rotation.z -= dt * 0.05 * speed.current;
    if (c.current) c.current.rotation.z += dt * 0.025 * speed.current;
  });
  return (
    <group position={[0, 1.02, -1.1]}>
      <group ref={a}>
        <Arc radius={0.92} width={0.008} start={0.2} length={2.4} color={CYAN} opacity={0.55} />
        <Arc radius={0.92} width={0.008} start={3.3} length={1.6} color={CYAN} opacity={0.4} />
      </group>
      <group ref={b}>
        <Arc radius={1.12} width={0.035} start={0.9} length={0.5} color={BLUE} opacity={0.35} />
        <Arc radius={1.12} width={0.004} start={0} length={Math.PI * 2} color={BLUE} opacity={0.22} />
        <Arc radius={1.12} width={0.035} start={4.2} length={0.9} color={CYAN} opacity={0.3} />
      </group>
      <group ref={c}>
        {Array.from({ length: 48 }, (_, i) => (
          <mesh key={i} rotation={[0, 0, (i / 48) * Math.PI * 2]} position={[Math.cos((i / 48) * Math.PI * 2) * 1.45, Math.sin((i / 48) * Math.PI * 2) * 1.45, 0]} material={additive(CYAN, i % 6 === 0 ? 0.5 : 0.18)}>
            <planeGeometry args={[i % 6 === 0 ? 0.07 : 0.03, 0.006]} />
          </mesh>
        ))}
      </group>
    </group>
  );
}

function ProjectorRing() {
  const ref = useRef<THREE.Group>(null);
  useFrame((s) => { if (ref.current) ref.current.rotation.z = s.clock.elapsedTime * 0.06; });
  return (
    <group position={[0, -1.62, 0.1]} rotation={[-Math.PI / 2.15, 0, 0]}>
      <group ref={ref}>
        <Arc radius={1.55} width={0.012} start={0} length={Math.PI * 2} color={CYAN} opacity={0.45} />
        <Arc radius={1.75} width={0.05} start={0.4} length={1.2} color={BLUE} opacity={0.25} />
        <Arc radius={1.75} width={0.05} start={3.6} length={1.8} color={BLUE} opacity={0.25} />
        <Arc radius={2.2} width={0.006} start={0} length={Math.PI * 2} color={CYAN} opacity={0.16} />
      </group>
      <mesh material={additive(new THREE.Color("#0e7490"), 0.08)}><circleGeometry args={[1.55, 96]} /></mesh>
    </group>
  );
}

function LightPillars() {
  const material = useMemo(() => new THREE.ShaderMaterial({
    transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, uniforms: { uTime: { value: 0 } },
    vertexShader: "varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }",
    fragmentShader: `varying vec2 vUv; uniform float uTime;
      void main(){ float x = 1.0 - abs(vUv.x - 0.5) * 2.0; float a = pow(x, 3.0) * (0.35 + 0.65 * vUv.y) * (0.75 + 0.25 * sin(uTime * 0.7 + vUv.y * 6.0));
        gl_FragColor = vec4(vec3(0.1, 0.45, 0.95) * a * 0.35, a * 0.35); }`,
  }), []);
  useFrame((s) => { material.uniforms.uTime.value = s.clock.elapsedTime; });
  return (
    <group>
      {[-3.6, -5.6, 3.6, 5.6].map((x, i) => (
        <mesh key={x} position={[x, -6, -5 - (i % 2) * 2]} material={material}><planeGeometry args={[0.35 + (i % 2) * 0.25, 30]} /></mesh>
      ))}
    </group>
  );
}

function GridFloor({ y }: { y: number }) {
  const material = useMemo(() => new THREE.ShaderMaterial({
    transparent: true, depthWrite: false, uniforms: { uTime: { value: 0 } },
    vertexShader: "varying vec3 vW; void main(){ vec4 w = modelMatrix * vec4(position,1.0); vW = w.xyz; gl_Position = projectionMatrix * viewMatrix * w; }",
    fragmentShader: `varying vec3 vW; uniform float uTime;
      void main(){ vec2 g = abs(fract(vW.xz * 1.2 - 0.5) - 0.5) / fwidth(vW.xz * 1.2);
        float line = 1.0 - min(min(g.x, g.y), 1.0);
        float fade = exp(-length(vW.xz) * 0.16);
        float pulse = 0.6 + 0.4 * sin(length(vW.xz) * 2.0 - uTime * 1.2);
        float a = line * fade * 0.4 * pulse;
        gl_FragColor = vec4(vec3(0.13, 0.7, 0.95) * a, a); }`,
  }), []);
  useFrame((s) => { material.uniforms.uTime.value = s.clock.elapsedTime; });
  return <mesh position={[0, y, -3]} rotation={[-Math.PI / 2, 0, 0]} material={material}><planeGeometry args={[40, 40]} /></mesh>;
}

function OpsStratum({ y }: { y: number }) {
  const ref = useRef<THREE.Group>(null);
  useFrame((s) => { if (ref.current) ref.current.rotation.y = s.clock.elapsedTime * 0.1; });
  return (
    <group position={[0, y, -2.5]}>
      <group ref={ref} rotation={[0.35, 0, 0]}>
        {[1.4, 2.1, 2.9].map((r, i) => (
          <group key={r} rotation={[Math.PI / 2, 0, i * 0.7]}>
            <Arc radius={r} width={0.01 + i * 0.004} start={0} length={Math.PI * (1.2 + i * 0.3)} color={i % 2 ? BLUE : CYAN} opacity={0.4} />
          </group>
        ))}
      </group>
      <mesh rotation={[0, 0, 0]} material={new THREE.MeshBasicMaterial({ color: CYAN, wireframe: true, transparent: true, opacity: 0.045, blending: THREE.AdditiveBlending, toneMapped: false })}>
        <cylinderGeometry args={[0.5, 0.5, 2.2, 16, 6, true]} />
      </mesh>
    </group>
  );
}

function ArchiveCore({ y }: { y: number }) {
  const core = useRef<THREE.Group>(null);
  const orbit = useRef<THREE.Group>(null);
  useFrame((s, dt) => {
    if (core.current) { core.current.rotation.y += dt * 0.15; core.current.rotation.x = Math.sin(s.clock.elapsedTime * 0.2) * 0.3; }
    if (orbit.current) orbit.current.rotation.y -= dt * 0.12;
  });
  const wire = useMemo(() => new THREE.MeshBasicMaterial({ color: CYAN, wireframe: true, transparent: true, opacity: 0.35, blending: THREE.AdditiveBlending, toneMapped: false }), []);
  const node = useMemo(() => new THREE.MeshBasicMaterial({ color: new THREE.Color("#7dd3fc"), toneMapped: false }), []);
  return (
    <group position={[2.4, y, -3]}>
      <group ref={core}>
        <mesh material={wire}><icosahedronGeometry args={[1.1, 1]} /></mesh>
        <mesh material={additive(BLUE, 0.1)}><sphereGeometry args={[0.32, 32, 32]} /></mesh>
        <mesh material={additive(CYAN, 0.6)}><sphereGeometry args={[0.07, 16, 16]} /></mesh>
      </group>
      <group ref={orbit}>
        {Array.from({ length: 8 }, (_, i) => (
          <mesh key={i} position={[Math.cos((i / 8) * Math.PI * 2) * 1.9, Math.sin(i * 1.3) * 0.3, Math.sin((i / 8) * Math.PI * 2) * 1.9]} material={node}>
            <octahedronGeometry args={[0.07, 0]} />
          </mesh>
        ))}
      </group>
    </group>
  );
}

export default function Environment({ controller, framing, particles }: { controller: AvatarController; framing: Framing; particles: number }) {
  return (
    <>
      <Backdrop />
      <Particles count={particles} />
      <LightPillars />
      <HaloRings controller={controller} />
      <ProjectorRing />
      <GridFloor y={-2.4} />
      <OpsStratum y={framing.baseY - framing.vh * 1.3} />
      <ArchiveCore y={framing.baseY - framing.vh * 2.1} />
    </>
  );
}
