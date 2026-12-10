// Future renderer for a real rigged 3D model (GLB / VRM exported as glTF). It consumes the SAME RigChannels as the
// 2.5D rig, so switching is one line in rig.ts (AVATAR_SOURCE). Expected: humanoid skeleton + ARKit-style blendshapes.
import { useEffect, useMemo } from "react";
import { useFrame, useLoader } from "@react-three/fiber";
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import type { AvatarController } from "@/avatar/controller";

const BONE_ALIASES: Record<string, string[]> = {
  head: ["Head", "mixamorigHead", "J_Bip_C_Head"],
  neck: ["Neck", "mixamorigNeck", "J_Bip_C_Neck"],
  chest: ["Spine2", "Chest", "mixamorigSpine2", "J_Bip_C_Chest"],
  upperArmL: ["RightArm", "mixamorigRightArm", "J_Bip_R_UpperArm"], // the model's right arm is on the screen left
  foreArmL: ["RightForeArm", "mixamorigRightForeArm", "J_Bip_R_LowerArm"],
  handL: ["RightHand", "mixamorigRightHand", "J_Bip_R_Hand"],
  upperArmR: ["LeftArm", "mixamorigLeftArm", "J_Bip_L_UpperArm"],
  foreArmR: ["LeftForeArm", "mixamorigLeftForeArm", "J_Bip_L_LowerArm"],
  handR: ["LeftHand", "mixamorigLeftHand", "J_Bip_L_Hand"],
};

type BoneKey = keyof typeof BONE_ALIASES;

export default function GltfAvatar({ controller, url }: { controller: AvatarController; url: string }) {
  const gltf = useLoader(GLTFLoader, url);
  const rig = useMemo(() => {
    const bones = {} as Partial<Record<BoneKey, { bone: THREE.Object3D; rest: THREE.Quaternion }>>;
    const meshes: THREE.Mesh[] = [];
    gltf.scene.traverse((obj) => {
      const name = obj.name.replace(/[:.]/g, "");
      (Object.keys(BONE_ALIASES) as BoneKey[]).forEach((key) => {
        if (!bones[key] && BONE_ALIASES[key].includes(name)) bones[key] = { bone: obj, rest: obj.quaternion.clone() };
      });
      if ((obj as THREE.Mesh).isMesh && (obj as THREE.Mesh).morphTargetDictionary) meshes.push(obj as THREE.Mesh);
    });
    return { bones, meshes };
  }, [gltf]);
  useEffect(() => () => { gltf.scene.clear(); }, [gltf]);

  const euler = useMemo(() => new THREE.Euler(), []);
  const q = useMemo(() => new THREE.Quaternion(), []);
  const pose = (key: BoneKey, x: number, y: number, z: number) => {
    const entry = rig.bones[key];
    if (!entry) return;
    q.setFromEuler(euler.set(x, y, z));
    entry.bone.quaternion.copy(entry.rest).multiply(q);
  };
  const morph = (names: string[], value: number) => {
    rig.meshes.forEach((mesh) => {
      const dict = mesh.morphTargetDictionary;
      const inf = mesh.morphTargetInfluences;
      if (!dict || !inf) return;
      names.forEach((n) => { if (dict[n] !== undefined) inf[dict[n]] = value; });
    });
  };

  useFrame(() => {
    const c = controller.channels;
    pose("head", -c.headPitch * 0.7, c.headYaw * 0.7, c.headRoll);
    pose("neck", -c.headPitch * 0.3, c.headYaw * 0.3, 0);
    pose("chest", c.breath * 0.015, 0, c.sway);
    pose("upperArmL", 0, 0, -c.armL.shoulder);
    pose("foreArmL", -c.armL.lift, 0, -c.armL.elbow);
    pose("handL", 0, 0, -c.armL.wrist);
    pose("upperArmR", 0, 0, c.armR.shoulder);
    pose("foreArmR", -c.armR.lift, 0, c.armR.elbow);
    pose("handR", 0, 0, c.armR.wrist);
    morph(["eyeBlinkLeft", "eyeBlink_L", "blink_L"], c.blinkR);
    morph(["eyeBlinkRight", "eyeBlink_R", "blink_R"], c.blinkL);
    morph(["jawOpen", "mouthOpen", "viseme_aa"], c.jaw);
    morph(["mouthFunnel", "mouthPucker", "viseme_U"], c.mouthRound);
    morph(["mouthStretchLeft", "mouthStretchRight", "viseme_I"], Math.max(0, c.mouthWide) * 0.6);
  });

  return <primitive object={gltf.scene} />;
}
