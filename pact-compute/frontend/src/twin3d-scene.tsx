// The WebGL part of the 3D digital twin (three.js through @react-three/fiber). Loaded only when the 3D view opens, so
// the console's main bundle does not carry three.js. Renders on demand (no animation loop) to stay light on laptops.
import { useEffect, useLayoutEffect, useMemo, useRef } from 'react';
import { Canvas, useThree } from '@react-three/fiber';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { layout, STATE_COLOR, type Scene } from './twin3d-model';

export type ViewCommand = { kind: 'rotate' | 'zoom' | 'reset'; by: number; n: number };

type Props = { scene: Scene; selected: number | null; onSelect: (gpu: number) => void; command: ViewCommand | null };

export default function Twin3DCanvas({ scene, selected, onSelect, command }: Props) {
  const l = useMemo(() => layout(scene), [scene]);
  const real = l.placed.filter(p => scene.gpus[p.gpu].provenance === 'real');
  const sel = selected != null ? l.placed[selected] : null;
  const racks = useMemo(() => l.racks.map(r => ({ at: [r.x, r.h / 2, r.z] as [number, number, number], geometry: edges(r.w, r.h, r.d) })),
    [l.racks.map(r => [r.x, r.z, r.w, r.h, r.d].join()).join('|')]);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => racks.forEach(r => r.geometry.dispose()), [racks]);
  const selKey = sel ? [sel.w, sel.h, sel.d].join() : '';
  const selGeometry = useMemo(() => sel ? edges(sel.w * 1.35, sel.h + 0.12, sel.d * 1.3) : null, [selKey]);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => selGeometry?.dispose(), [selGeometry]);
  return <Canvas frameloop="demand" dpr={[1, 1.75]} camera={{ fov: 40, near: 0.1, far: 500, position: [l.center[0] + l.radius * 0.7, l.radius * 0.65, l.center[2] + l.radius]}}
    gl={{ antialias: true, powerPreference: 'low-power' }} aria-hidden="true">
    <ambientLight intensity={0.75} />
    <directionalLight position={[l.radius, l.radius * 2, l.radius]} intensity={0.9} />
    <Controls center={l.center} radius={l.radius} command={command} />
    <mesh rotation={[-Math.PI / 2, 0, 0]} position={[l.center[0], -0.02, l.center[2]]}>
      <planeGeometry args={[l.radius * 2.2, l.radius * 2.2]} /><meshStandardMaterial color="#64748b" transparent opacity={0.12} />
    </mesh>
    {racks.map((r, i) => <lineSegments key={i} position={r.at} geometry={r.geometry}><lineBasicMaterial color="#64748b" /></lineSegments>)}
    <Instances key={'slots' + l.placed.length} count={l.placed.length} items={l.placed.map(p => ({ ...p, h: 0.02, y: p.y - 0.03, color: '#334155' }))} />
    <Instances key={'gpus' + l.placed.length} count={l.placed.length} onSelect={onSelect}
      items={l.placed.map(p => ({ ...p, color: STATE_COLOR[scene.gpus[p.gpu].state], dim: scene.gpus[p.gpu].state === 'idle' }))} />
    {real.map(p => <mesh key={p.gpu} position={[p.x, p.y + p.h + 0.09, p.z]} onClick={e => { e.stopPropagation(); onSelect(p.gpu); }}>
      <octahedronGeometry args={[0.06]} /><meshStandardMaterial color="#facc15" emissive="#a16207" />
    </mesh>)}
    {sel && selGeometry && <lineSegments position={[sel.x, sel.y + sel.h / 2, sel.z]} geometry={selGeometry}><lineBasicMaterial color="#0ea5e9" /></lineSegments>}
  </Canvas>;
}

function edges(w: number, h: number, d: number) {
  const box = new THREE.BoxGeometry(w, h, d);
  const out = new THREE.EdgesGeometry(box);
  box.dispose();
  return out;
}

type Item = { x: number; y: number; z: number; w: number; d: number; h: number; color: string; dim?: boolean };

function Instances({ items, count, onSelect }: { items: Item[]; count: number; onSelect?: (i: number) => void }) {
  const ref = useRef<THREE.InstancedMesh>(null);
  const invalidate = useThree(s => s.invalidate);
  useLayoutEffect(() => {
    const mesh = ref.current;
    if (!mesh) return;
    const o = new THREE.Object3D(), c = new THREE.Color();
    items.forEach((it, i) => {
      o.position.set(it.x, it.y + it.h / 2, it.z);
      o.scale.set(it.w, it.h, it.d);
      o.updateMatrix();
      mesh.setMatrixAt(i, o.matrix);
      c.set(it.color);
      if (it.dim) c.lerp(new THREE.Color('#e2e8f0'), 0.35);
      mesh.setColorAt(i, c);
    });
    mesh.instanceMatrix.needsUpdate = true;
    if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
    mesh.computeBoundingSphere();
    invalidate();
  }, [items, invalidate]);
  return <instancedMesh ref={ref} args={[undefined, undefined, Math.max(1, count)]}
    onClick={onSelect ? e => { e.stopPropagation(); if (e.instanceId != null) onSelect(e.instanceId); } : undefined}
    onPointerOver={onSelect ? () => { document.body.style.cursor = 'pointer'; } : undefined}
    onPointerOut={onSelect ? () => { document.body.style.cursor = ''; } : undefined}>
    <boxGeometry args={[1, 1, 1]} /><meshStandardMaterial roughness={0.6} metalness={0.1} />
  </instancedMesh>;
}

/** Drag to orbit, wheel to zoom (three.js OrbitControls); the page's keys send rotate/zoom/reset commands here. */
function Controls({ center, radius, command }: { center: [number, number, number]; radius: number; command: ViewCommand | null }) {
  const { camera, gl, invalidate } = useThree();
  const controls = useRef<OrbitControls | null>(null);
  const where = center.map(v => v.toFixed(2)).join() + '/' + radius.toFixed(2);  // a live poll rebuilds the scene; keep the controls
  useEffect(() => {
    const c = new OrbitControls(camera, gl.domElement);
    c.target.set(...center);
    c.enableDamping = false;
    c.maxPolarAngle = Math.PI / 2.05;
    c.minDistance = radius * 0.2;
    c.maxDistance = radius * 3;
    c.update();
    const redraw = () => invalidate();
    c.addEventListener('change', redraw);
    controls.current = c;
    return () => { c.removeEventListener('change', redraw); c.dispose(); document.body.style.cursor = ''; };
  }, [camera, gl, where, invalidate]);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const c = controls.current;
    if (!c || !command) return;
    const offset = camera.position.clone().sub(c.target);
    if (command.kind === 'reset') {
      camera.position.set(center[0] + radius * 0.7, radius * 0.65, center[2] + radius);
      c.target.set(...center);
    } else if (command.kind === 'rotate') {
      offset.applyAxisAngle(new THREE.Vector3(0, 1, 0), command.by);
      camera.position.copy(c.target).add(offset);
    } else {
      offset.multiplyScalar(command.by);
      if (offset.length() > c.minDistance && offset.length() < c.maxDistance) camera.position.copy(c.target).add(offset);
    }
    c.update();
    invalidate();
  }, [command]);  // eslint-disable-line react-hooks/exhaustive-deps
  return null;
}
