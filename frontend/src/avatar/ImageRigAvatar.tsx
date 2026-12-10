import { useEffect, useMemo } from "react";
import { useFrame, useLoader } from "@react-three/fiber";
import * as THREE from "three";
import { IMAGE_RIG, IMAGE_RIG_WORLD_WIDTH } from "@/avatar/rig";
import { createImageRigMaterial } from "@/avatar/imageRigShader";
import type { AvatarController } from "@/avatar/controller";

/** 2.5D renderer: reads controller channels every frame and feeds the deformer-layer shader. */
export default function ImageRigAvatar({ controller, segments }: { controller: AvatarController; segments: [number, number] }) {
  const [texture, mask] = useLoader(THREE.TextureLoader, [IMAGE_RIG.image, IMAGE_RIG.mask]);
  const material = useMemo(() => {
    texture.colorSpace = THREE.SRGBColorSpace;
    texture.anisotropy = 8;
    mask.colorSpace = THREE.NoColorSpace;
    return createImageRigMaterial(texture, mask);
  }, [texture, mask]);
  useEffect(() => () => material.dispose(), [material]);

  useFrame((state, delta) => {
    const u = material.uniforms;
    const c = controller.channels;
    u.uTime.value = state.clock.elapsedTime;
    u.uReveal.value = Math.min(1, u.uReveal.value + delta * 0.42);
    (u.uHead.value as THREE.Vector3).set(c.headYaw, c.headPitch, c.headRoll);
    u.uBreath.value = c.breath;
    u.uSway.value = c.sway;
    u.uJaw.value = c.jaw;
    u.uWide.value = c.mouthWide;
    u.uRound.value = c.mouthRound;
    u.uBlinkL.value = c.blinkL;
    u.uBlinkR.value = c.blinkR;
    u.uEyeGlow.value = c.eyeGlow;
    u.uTalk.value = c.talkGlow;
    (u.uArmL.value as THREE.Vector4).set(c.armL.shoulder, c.armL.elbow, c.armL.lift, c.armL.wrist);
    (u.uArmR.value as THREE.Vector4).set(c.armR.shoulder, c.armR.elbow, c.armR.lift, c.armR.wrist);
    (u.uOpen.value as THREE.Vector2).set(c.armL.open, c.armR.open);
    (u.uRaise.value as THREE.Vector2).set(c.armL.raise, c.armR.raise);
    (u.uBody.value as THREE.Vector2).set(c.lean, c.turn);
  });

  return (
    <mesh material={material} renderOrder={2}>
      <planeGeometry args={[IMAGE_RIG_WORLD_WIDTH, IMAGE_RIG.worldHeight, segments[0], segments[1]]} />
    </mesh>
  );
}
