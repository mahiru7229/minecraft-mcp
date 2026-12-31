import React, { useEffect, useRef } from 'react';
import * as THREE from 'three';
import { MeshPayload } from '../types';

interface Viewport3DProps {
  mesh: MeshPayload | null;
  layerY: number;
  ghostOpacity: number;
  foliageStrip: boolean;
  showAiFrustum: boolean;
}

export const Viewport3D: React.FC<Viewport3DProps> = ({
  mesh,
  layerY,
  ghostOpacity,
  foliageStrip,
  showAiFrustum,
}) => {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const rotRef = useRef({ theta: 0.78, phi: 0.58, radius: 22, dragging: false, lastX: 0, lastY: 0 });

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const width = el.clientWidth || 640;
    const height = el.clientHeight || 420;
    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0x0f172a);

    const camera = new THREE.PerspectiveCamera(45, width / height, 0.1, 500);
    const renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setSize(width, height);
    el.innerHTML = '';
    el.appendChild(renderer.domElement);

    const grid = new THREE.GridHelper(32, 32, 0x38bdf8, 0x1e293b);
    scene.add(grid);

    const axes = new THREE.AxesHelper(6);
    scene.add(axes);

    const center = new THREE.Vector3(
      mesh ? mesh.dimensions.width / 2 : 0,
      mesh ? mesh.dimensions.height / 2 : 0,
      mesh ? mesh.dimensions.depth / 2 : 0
    );

    if (mesh && mesh.positions.length > 0) {
      const solidPos: number[] = [];
      const solidNorm: number[] = [];
      const solidCol: number[] = [];
      const ghostPos: number[] = [];
      const ghostNorm: number[] = [];
      const ghostCol: number[] = [];

      for (let i = 0; i < mesh.positions.length; i += 9) {
        const yAvg = (mesh.positions[i + 1] + mesh.positions[i + 4] + mesh.positions[i + 7]) / 3;
        if (yAvg > layerY + 0.99) continue;
        const vIdx = i / 3;
        const lbl = mesh.labels[vIdx] ?? 1;
        if (foliageStrip && lbl === 4) continue;
        const targetPos = lbl === 4 ? ghostPos : solidPos;
        const targetNorm = lbl === 4 ? ghostNorm : solidNorm;
        const targetCol = lbl === 4 ? ghostCol : solidCol;
        for (let k = 0; k < 9; k++) {
          targetPos.push(mesh.positions[i + k]);
          targetNorm.push(mesh.normals[i + k]);
          targetCol.push(mesh.colors[i + k]);
        }
      }

      if (solidPos.length > 0) {
        const geom = new THREE.BufferGeometry();
        geom.setAttribute('position', new THREE.Float32BufferAttribute(solidPos, 3));
        geom.setAttribute('normal', new THREE.Float32BufferAttribute(solidNorm, 3));
        geom.setAttribute('color', new THREE.Float32BufferAttribute(solidCol, 3));
        const mat = new THREE.MeshBasicMaterial({ vertexColors: true, side: THREE.DoubleSide });
        scene.add(new THREE.Mesh(geom, mat));
      }

      if (ghostPos.length > 0 && ghostOpacity > 0.01) {
        const gGeom = new THREE.BufferGeometry();
        gGeom.setAttribute('position', new THREE.Float32BufferAttribute(ghostPos, 3));
        gGeom.setAttribute('normal', new THREE.Float32BufferAttribute(ghostNorm, 3));
        gGeom.setAttribute('color', new THREE.Float32BufferAttribute(ghostCol, 3));
        const gMat = new THREE.MeshBasicMaterial({
          vertexColors: true,
          transparent: true,
          opacity: ghostOpacity,
          depthWrite: false,
          side: THREE.DoubleSide,
        });
        scene.add(new THREE.Mesh(gGeom, gMat));
      }

      const boxGeom = new THREE.BoxGeometry(mesh.dimensions.width, mesh.dimensions.height, mesh.dimensions.depth);
      const edges = new THREE.EdgesGeometry(boxGeom);
      const line = new THREE.LineSegments(edges, new THREE.LineBasicMaterial({ color: 0x475569 }));
      line.position.copy(center);
      scene.add(line);
    } else {
      // Sample placeholder wireframe box so empty viewport shows scale & axes cleanly
      const boxGeom = new THREE.BoxGeometry(9, 10, 9);
      const edges = new THREE.EdgesGeometry(boxGeom);
      const line = new THREE.LineSegments(edges, new THREE.LineBasicMaterial({ color: 0x38bdf8 }));
      line.position.set(0, 5, 0);
      scene.add(line);
    }

    if (showAiFrustum) {
      const fGeo = new THREE.ConeGeometry(2.2, 4.0, 4);
      fGeo.rotateX(Math.PI / 2);
      const fEdges = new THREE.EdgesGeometry(fGeo);
      const frustum = new THREE.LineSegments(fEdges, new THREE.LineBasicMaterial({ color: 0x38bdf8 }));
      frustum.position.set(center.x + 8, center.y + 6, center.z + 8);
      frustum.lookAt(center);
      scene.add(frustum);
    }

    const updateCam = () => {
      const r = rotRef.current;
      camera.position.set(
        center.x + r.radius * Math.sin(r.theta) * Math.cos(r.phi),
        center.y + r.radius * Math.sin(r.phi),
        center.z + r.radius * Math.cos(r.theta) * Math.cos(r.phi)
      );
      camera.lookAt(center);
    };

    const onDown = (e: MouseEvent) => {
      rotRef.current.dragging = true;
      rotRef.current.lastX = e.clientX;
      rotRef.current.lastY = e.clientY;
    };
    const onUp = () => {
      rotRef.current.dragging = false;
    };
    const onMove = (e: MouseEvent) => {
      if (!rotRef.current.dragging) return;
      rotRef.current.theta -= (e.clientX - rotRef.current.lastX) * 0.01;
      rotRef.current.phi = Math.max(-1.45, Math.min(1.45, rotRef.current.phi + (e.clientY - rotRef.current.lastY) * 0.01));
      rotRef.current.lastX = e.clientX;
      rotRef.current.lastY = e.clientY;
    };
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      rotRef.current.radius = Math.max(4, Math.min(120, rotRef.current.radius + e.deltaY * 0.02));
    };

    renderer.domElement.addEventListener('mousedown', onDown);
    window.addEventListener('mouseup', onUp);
    window.addEventListener('mousemove', onMove);
    renderer.domElement.addEventListener('wheel', onWheel, { passive: false });

    let rafId = 0;
    const animate = () => {
      rafId = requestAnimationFrame(animate);
      updateCam();
      renderer.render(scene, camera);
    };
    animate();

    return () => {
      cancelAnimationFrame(rafId);
      renderer.domElement.removeEventListener('mousedown', onDown);
      window.removeEventListener('mouseup', onUp);
      window.removeEventListener('mousemove', onMove);
      renderer.domElement.removeEventListener('wheel', onWheel);
      renderer.dispose();
    };
  }, [mesh, layerY, ghostOpacity, foliageStrip, showAiFrustum]);

  return (
    <div
      ref={containerRef}
      className="w-full h-full cursor-grab active:cursor-grabbing rounded border border-border overflow-hidden bg-canvas"
      aria-label="Interactive 3D Voxel Viewport"
    />
  );
};
