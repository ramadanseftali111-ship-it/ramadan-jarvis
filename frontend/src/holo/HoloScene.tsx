import { Suspense, useEffect, useMemo, useState } from "react";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { Bloom, EffectComposer, Vignette } from "@react-three/postprocessing";
import * as THREE from "three";
import ImageRigAvatar from "@/avatar/ImageRigAvatar";
import GltfAvatar from "@/avatar/GltfAvatar";
import { AVATAR_SOURCE } from "@/avatar/rig";
import type { AvatarController } from "@/avatar/controller";
import Environment from "@/holo/Environment";
import { FOV, computeFraming } from "@/holo/framing";

interface Props { controller: AvatarController; pointer: { x: number; y: number }; lowPower: boolean }

function Rig({ controller, pointer }: Omit<Props, "lowPower">) {
  const { camera, size } = useThree();
  const framing = useMemo(() => computeFraming(size.width, size.height), [size.width, size.height]);
  useFrame((_, dt) => {
    controller.update(dt); // the single animation tick for every renderer
    const scroll = window.scrollY / Math.max(window.innerHeight, 1);
    const targetY = framing.baseY - scroll * framing.vh;
    camera.position.x += (pointer.x * 0.1 - camera.position.x) * (1 - Math.exp(-2.5 * dt));
    camera.position.y = targetY + pointer.y * 0.05;
    camera.position.z = framing.z;
    camera.lookAt(0, targetY, 0);
  });
  return null;
}

function Scene({ controller, pointer, lowPower }: Props) {
  const { size } = useThree();
  const framing = useMemo(() => computeFraming(size.width, size.height), [size.width, size.height]);
  return (
    <>
      <Rig controller={controller} pointer={pointer} />
      <Environment controller={controller} framing={framing} particles={lowPower ? 900 : 2200} />
      <Suspense fallback={null}>
        {AVATAR_SOURCE.kind === "gltf"
          ? <GltfAvatar controller={controller} url={AVATAR_SOURCE.url} />
          : <ImageRigAvatar controller={controller} segments={lowPower ? [180, 270] : [300, 450]} />}
      </Suspense>
      <EffectComposer multisampling={0} resolutionScale={lowPower ? 0.5 : 1}>
        <Bloom mipmapBlur intensity={0.85} luminanceThreshold={0.55} luminanceSmoothing={0.25} resolutionScale={lowPower ? 0.5 : 1} />
        <Vignette offset={0.2} darkness={0.78} />
      </EffectComposer>
    </>
  );
}

/** True for CPU rasterisers (SwiftShader / llvmpipe) — used to drop mesh density, DPR and bloom cost. */
export function softwareRenderer() {
  try {
    const gl = document.createElement("canvas").getContext("webgl");
    const info = gl?.getExtension("WEBGL_debug_renderer_info");
    const name = info && gl ? String(gl.getParameter(info.UNMASKED_RENDERER_WEBGL)) : "";
    return /swiftshader|llvmpipe|software/i.test(name);
  } catch {
    return false;
  }
}

export function webglSupported() {
  try {
    const canvas = document.createElement("canvas");
    return !!(canvas.getContext("webgl2") || canvas.getContext("webgl"));
  } catch {
    return false;
  }
}

export default function HoloScene(props: Props) {
  const [ready, setReady] = useState(false);
  useEffect(() => { const id = window.setTimeout(() => setReady(true), 30); return () => window.clearTimeout(id); }, []);
  return (
    <div className="holo-canvas" data-testid="holo-canvas" data-ready={ready}>
      <Canvas
        dpr={props.lowPower ? 1 : [1, 1.75]}
        camera={{ fov: FOV, near: 0.1, far: 80, position: [0, 0, 7] }}
        gl={{ antialias: false, alpha: false, powerPreference: "high-performance", toneMapping: THREE.NoToneMapping }}
        onCreated={({ gl }) => gl.setClearColor("#020409")}
      >
        <Scene {...props} />
      </Canvas>
    </div>
  );
}
