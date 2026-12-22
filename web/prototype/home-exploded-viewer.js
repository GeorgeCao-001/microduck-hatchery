(function (root) {
  'use strict';

  const assetRoot = 'assets/microduck-reference/';
  let enginePromise = null;
  let assetPromise = null;
  let activeInstance = null;

  const escape = value => String(value ?? '').replace(/[&<>"']/g, ch => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  })[ch]);

  function embeddedAssets() {
    return root.HatcheryStandaloneViewer || null;
  }

  function loadEngine() {
    if (root.THREE) return Promise.resolve(root.THREE);
    if (!enginePromise) {
      enginePromise = new Promise((resolve, reject) => {
        const script = document.createElement('script');
        const inline = embeddedAssets();
        script.src = inline ? inline.engineURL : 'vendor/three-0.160.0.min.js';
        script.onload = () => root.THREE ? resolve(root.THREE) : reject(new Error('3D 引擎未能加载'));
        script.onerror = () => {
          script.remove();
          enginePromise = null;
          reject(new Error('本地 3D 引擎资源不可用'));
        };
        document.head.append(script);
      }).catch(err => {
        enginePromise = null;
        throw err;
      });
    }
    return enginePromise;
  }

  function loadAssets() {
    if (!assetPromise) {
      assetPromise = (async () => {
        const inline = embeddedAssets();
        let model, binary;
        if (inline) {
          model = inline.model;
          const decoded = atob(inline.meshesBase64);
          const bytes = new Uint8Array(decoded.length);
          for (let i = 0; i < bytes.length; i += 1) bytes[i] = decoded.charCodeAt(i);
          binary = bytes.buffer;
        } else {
          const responses = await Promise.all([
            fetch(assetRoot + 'model.json'),
            fetch(assetRoot + 'meshes.bin')
          ]);
          if (responses.some(r => !r.ok)) throw new Error('本地参考模型资源不可用');
          [model, binary] = await Promise.all([responses[0].json(), responses[1].arrayBuffer()]);
        }
        root.JointViewerGeometry.validateModel(model);
        return { model, binary };
      })().catch(err => {
        assetPromise = null;
        throw err;
      });
    }
    return assetPromise;
  }

  function renderMarkup(fallbackPhotoHtml) {
    const D = root.ExplodedViewerData;
    const scopeButtons = Object.values(D.SCOPES)
      .map(s => `<button type="button" class="exp-tab" data-exp-scope="${s.id}" aria-pressed="${s.id === 'all'}">${s.label}</button>`)
      .join('');
    return `
<div class="exploded-viewer" data-home-exploded>
  <div class="exp-toolbar">
    <div class="exp-tabs" role="group" aria-label="分部展示">${scopeButtons}</div>
    <div class="exp-tools">
      <div class="exp-views" role="group" aria-label="快捷视角">
        <button type="button" data-exp-view="front" title="正面视角">正面</button>
        <button type="button" data-exp-view="side" title="侧面视角">侧面</button>
        <button type="button" data-exp-view="top" title="俯视视角">俯视</button>
      </div>
      <button type="button" class="exp-wire-toggle" data-exp-wires aria-pressed="true" title="显示或隐藏内部三芯走线">走线</button>
      <button type="button" class="exp-icon-btn" data-exp-reset title="复位视角与装配" aria-label="复位视角与装配">↺</button>
    </div>
  </div>
  <div class="exp-stage" data-exp-stage>
    <div class="exp-status" data-exp-status role="status"><span>正在载入 3D 装配与走线模型…</span></div>
    <div class="exp-fallback" data-exp-fallback hidden>${fallbackPhotoHtml || ''}</div>
    <div class="exp-overlay" data-exp-overlay></div>
    <div class="exp-axis-legend" aria-hidden="true">
      <span><b class="ax-x">X</b> 前</span>
      <span><b class="ax-y">Y</b> 左</span>
      <span><b class="ax-z">Z</b> 上</span>
      <span class="exp-sep">·</span>
      <span class="exp-wire-legend" data-exp-wire-legend><i class="w-gnd"></i>GND <i class="w-pwr"></i>VIN <i class="w-dat"></i>DATA</span>
    </div>
    <div class="exp-pick-pill" data-exp-pick aria-live="polite"></div>
  </div>
  <div class="exp-controls">
    <button type="button" class="exp-toggle-btn" data-exp-toggle disabled>
      <span data-exp-toggle-label>爆炸展开</span>
    </button>
    <label class="exp-slider-wrap">
      <span class="exp-slider-label">展开度</span>
      <input type="range" min="0" max="100" value="0" step="1" data-exp-range aria-label="爆炸展开程度" disabled>
      <output data-exp-amount>0%</output>
    </label>
  </div>
</div>`;
  }

  function computeCameraPose(THREE, target, yaw, pitch, radius) {
    return new THREE.Vector3(
      target.x + radius * Math.cos(pitch) * Math.cos(yaw),
      target.y + radius * Math.cos(pitch) * Math.sin(yaw),
      target.z + radius * Math.sin(pitch)
    );
  }

  function buildBoardMesh(THREE, spec) {
    const group = new THREE.Group();
    const [sx, sy, sz] = spec.size;
    const boardMat = new THREE.MeshStandardMaterial({
      color: spec.color,
      roughness: 0.45,
      metalness: 0.14
    });
    const board = new THREE.Mesh(new THREE.BoxGeometry(sx, sy, sz), boardMat);
    board.userData.pickable = true;
    board.userData.kind = 'board';
    board.userData.boardId = spec.id;
    board.userData.name = spec.label;
    board.userData.detail = spec.detail;
    board.userData.scopes = spec.scopes;
    board.userData.originalColor = boardMat.color.clone();
    group.add(board);

    const edge = new THREE.LineSegments(
      new THREE.EdgesGeometry(board.geometry, 30),
      new THREE.LineBasicMaterial({ color: 0xe8efe5, transparent: true, opacity: 0.42 })
    );
    edge.raycast = () => {};
    board.add(edge);

    // Schematic details so each board is immediately recognizable.
    if (spec.id === 'imu') {
      // IMU_TO_DXL v1.2: 4 white 3-pin bus sockets on the front (+X) face:
      // 2 on top, 1 on left (+Y), 1 on right (-Y), plus central IMU IC.
      const sockMat = new THREE.MeshStandardMaterial({ color: 0xeeede6, roughness: 0.5 });
      const socketCoords = [
        [0.0024, 0.0036, 0.0082, 0.0038, 0.0044, 0.0068],
        [0.0024, -0.0036, 0.0082, 0.0038, 0.0044, 0.0068],
        [0.0024, 0.0086, -0.0008, 0.0038, 0.0068, 0.0044],
        [0.0024, -0.0086, -0.0008, 0.0038, 0.0068, 0.0044]
      ];
      socketCoords.forEach(([px, py, pz, dx, dy, dz]) => {
        const sock = new THREE.Mesh(new THREE.BoxGeometry(dx, dy, dz), sockMat);
        sock.position.set(px, py, pz);
        sock.raycast = () => {};
        group.add(sock);
      });
      const chipMat = new THREE.MeshStandardMaterial({ color: 0x0f1316, roughness: 0.35, metalness: 0.25 });
      const chip = new THREE.Mesh(new THREE.BoxGeometry(0.0016, 0.0055, 0.0055), chipMat);
      chip.position.set(0.0016, 0, -0.0015);
      chip.raycast = () => {};
      group.add(chip);
    } else if (spec.id === 'hat' || spec.id === 'zero') {
      const hdrMat = new THREE.MeshStandardMaterial({ color: 0x1e2428, roughness: 0.5 });
      const hdr = new THREE.Mesh(new THREE.BoxGeometry(0.004, 0.044, 0.0042), hdrMat);
      hdr.position.set(spec.id === 'hat' ? -0.0025 : 0.0025, 0, 0.0085);
      hdr.raycast = () => {};
      group.add(hdr);
    }

    return { group, mesh: board };
  }

  function buildConductorTubes(THREE, points, signals, radius) {
    const D = root.ExplodedViewerData;
    const curve = new THREE.CatmullRomCurve3(points, false, 'catmullrom', 0.35);
    const steps = Math.max(18, Math.min(44, Math.ceil(curve.getLength() / 0.003)));
    const sampled = curve.getSpacedPoints(steps);
    const frames = curve.computeFrenetFrames(steps, false);
    const spacing = radius * 2.35;
    const meshes = [];

    signals.forEach((sig, lane) => {
      const offset = (lane - (signals.length - 1) / 2) * spacing;
      const lanePts = sampled.map((pt, i) => pt.clone().addScaledVector(frames.binormals[i], offset));
      const laneCurve = new THREE.CatmullRomCurve3(lanePts, false, 'catmullrom', 0.35);
      const geom = new THREE.TubeGeometry(laneCurve, steps, radius, 6, false);
      const mat = new THREE.MeshStandardMaterial({
        color: D.SIGNAL_COLORS[sig],
        roughness: 0.55,
        metalness: 0.08
      });
      const mesh = new THREE.Mesh(geom, mat);
      mesh.raycast = () => {};
      meshes.push(mesh);
    });
    return meshes;
  }

  function createScene(THREE, container, { model, binary }) {
    const D = root.ExplodedViewerData;
    const stage = container.querySelector('[data-exp-stage]');
    const overlay = container.querySelector('[data-exp-overlay]');
    const status = container.querySelector('[data-exp-status]');
    const pickEl = container.querySelector('[data-exp-pick]');
    const rangeEl = container.querySelector('[data-exp-range]');
    const amountEl = container.querySelector('[data-exp-amount]');
    const toggleBtn = container.querySelector('[data-exp-toggle]');
    const toggleLabel = container.querySelector('[data-exp-toggle-label]');
    const wireBtn = container.querySelector('[data-exp-wires]');
    const wireLegend = container.querySelector('[data-exp-wire-legend]');

    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'high-performance' });
    renderer.setPixelRatio(Math.min(root.devicePixelRatio || 1, 2));
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.06;
    renderer.setClearColor(0x000000, 0);
    stage.prepend(renderer.domElement);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(36, 1, 0.005, 12);
    camera.up.set(0, 0, 1);

    scene.add(new THREE.HemisphereLight(0xf3f7ff, 0x3b444b, 1.85));
    const keyLight = new THREE.DirectionalLight(0xffffff, 2.05);
    keyLight.position.set(0.38, -0.46, 0.85);
    scene.add(keyLight);
    const rimLight = new THREE.DirectionalLight(0xdbe8ff, 1.05);
    rimLight.position.set(-0.55, 0.42, 0.30);
    scene.add(rimLight);
    const warmFill = new THREE.DirectionalLight(0xffecd4, 0.72);
    warmFill.position.set(0.45, 0.38, 0.28);
    scene.add(warmFill);

    const grid = new THREE.GridHelper(0.9, 18, 0x3b4b52, 0x222d33);
    grid.rotation.x = Math.PI / 2;
    grid.position.z = -0.001;
    grid.material.transparent = true;
    grid.material.opacity = 0.55;
    scene.add(grid);

    const geometries = new Map();
    const disposableGeoms = [];
    const disposableMats = [];
    Object.keys(model.meshes).forEach(name => {
      const decoded = root.JointViewerGeometry.decodeMesh(model.meshes[name], binary);
      const geometry = new THREE.BufferGeometry();
      geometry.setAttribute('position', new THREE.BufferAttribute(decoded.positions, 3));
      geometry.setIndex(new THREE.BufferAttribute(decoded.indices, 1));
      geometry.computeVertexNormals();
      geometry.computeBoundingBox();
      geometry.computeBoundingSphere();
      geometries.set(name, geometry);
      disposableGeoms.push(geometry);
    });

    const duckRoot = new THREE.Group();
    scene.add(duckRoot);

    const bodies = [];
    const allMeshes = [];
    const pickables = [];
    const servoMeshes = new Map();
    const printedEntries = [];
    let batteryMesh = null;

    model.bodies.forEach((body, bodyIndex) => {
      const group = new THREE.Group();
      group.position.fromArray(body.pos);
      group.quaternion.set(body.quat[1], body.quat[2], body.quat[3], body.quat[0]).normalize();
      (body.parent < 0 ? duckRoot : bodies[body.parent]).add(group);
      bodies.push(group);

      body.geoms.forEach((geom, geomIndex) => {
        const meshName = geom.mesh;
        const isServo = meshName === 'xl330';
        const isBattery = meshName === 'np_f970';
        const isShell = D.SHELL_MESHES.has(meshName);
        const isOrange = D.ORANGE_MESHES.has(meshName);
        const isPrinted = D.PRINTED_MESHES.has(meshName);
        const jointId = isServo ? D.SERVO_GEOM_MAP[`${bodyIndex}:${geomIndex}`] ?? -1 : -1;

        let colorHex;
        if (isServo) colorHex = 0x455260;
        else if (isBattery) colorHex = 0x252c33;
        else if (meshName === 'lens') colorHex = 0x1b2228;
        else if (isOrange) colorHex = 0xf57c28;
        else colorHex = 0xf3f1e9;

        const material = new THREE.MeshStandardMaterial({
          color: colorHex,
          roughness: isServo ? 0.42 : isBattery ? 0.58 : 0.72,
          metalness: isServo ? 0.28 : isBattery ? 0.14 : 0.02,
          side: THREE.DoubleSide
        });
        disposableMats.push(material);

        const mesh = new THREE.Mesh(geometries.get(meshName), material);
        mesh.position.fromArray(geom.pos);
        mesh.quaternion.set(geom.quat[1], geom.quat[2], geom.quat[3], geom.quat[0]).normalize();
        mesh.userData.pickable = true;
        mesh.userData.kind = isServo ? 'servo' : isBattery ? 'battery' : 'part';
        mesh.userData.meshName = meshName;
        mesh.userData.jointId = jointId;
        mesh.userData.name = jointId >= 0
          ? `${D.JOINT_LABELS[jointId]} · ID ${jointId}`
          : (D.MESH_NAMES[meshName] || meshName);
        mesh.userData.detail = jointId >= 0
          ? `飞特 HD-1910 总线舵机 · 物理 ID ${jointId}`
          : isBattery
            ? 'NP-F 电池包 · 向躯干 IMU 分线板供电'
            : (isShell ? '3D 打印外壳件' : '3D 打印结构件');
        mesh.userData.scopes = D.scopesForPart(bodyIndex, jointId);
        mesh.userData.isShell = isShell;
        mesh.userData.originalColor = material.color.clone();

        if (isShell) {
          const edgeGeom = new THREE.EdgesGeometry(geometries.get(meshName), 32);
          const edgeMat = new THREE.LineBasicMaterial({
            color: 0xa2b3ba,
            transparent: true,
            opacity: 0.28,
            depthWrite: false
          });
          disposableGeoms.push(edgeGeom);
          disposableMats.push(edgeMat);
          const outline = new THREE.LineSegments(edgeGeom, edgeMat);
          outline.raycast = () => {};
          mesh.add(outline);
          mesh.userData.outline = outline;
        }

        group.add(mesh);
        allMeshes.push(mesh);
        pickables.push(mesh);
        if (jointId >= 0) servoMeshes.set(jointId, mesh);
        if (isBattery) batteryMesh = mesh;
        if (isPrinted) printedEntries.push({ mesh, meshName, parent: group });
      });
    });

    duckRoot.updateMatrixWorld(true);
    const fullBox = new THREE.Box3().setFromObject(duckRoot);
    if (Number.isFinite(fullBox.min.z)) duckRoot.position.z = -fullBox.min.z;
    duckRoot.updateMatrixWorld(true);

    const rootOrigin = duckRoot.localToWorld(new THREE.Vector3(0, 0, 0));
    const transitions = [];
    printedEntries.forEach(entry => {
      const center = new THREE.Box3().setFromObject(entry.mesh).getCenter(new THREE.Vector3());
      duckRoot.worldToLocal(center);
      const deltaArr = D.separationVector(entry.meshName, center.y);
      if (!deltaArr) return;
      const endWorld = duckRoot.localToWorld(new THREE.Vector3(...deltaArr));
      const localOffset = entry.parent.worldToLocal(endWorld.clone())
        .sub(entry.parent.worldToLocal(rootOrigin.clone()));
      transitions.push({
        mesh: entry.mesh,
        rest: entry.mesh.position.clone(),
        offset: localOffset
      });
    });

    const rootCenterOf = mesh => {
      const c = new THREE.Box3().setFromObject(mesh).getCenter(new THREE.Vector3());
      return duckRoot.worldToLocal(c);
    };

    // Place internal electronics:
    // - Integrated trunk IMU+distributor (IMU_TO_DXL v1.2) mounted vertically on the
    //   inner/front face of the battery backplate (between hip servos 10/20 and battery).
    // - Head HAT + ZERO 3W stack behind face_part.
    const electronicsGroup = new THREE.Group();
    duckRoot.add(electronicsGroup);

    const batteryRestBox = batteryMesh
      ? new THREE.Box3().setFromObject(batteryMesh)
      : null;
    const batteryFrontX = batteryRestBox
      ? duckRoot.worldToLocal(new THREE.Vector3(batteryRestBox.max.x, 0, 0)).x
      : -0.025;
    const batteryRestCenter = batteryMesh
      ? rootCenterOf(batteryMesh)
      : new THREE.Vector3(-0.036, 0, 0.116);
    const imuPos = new THREE.Vector3(batteryFrontX + 0.0022, 0, batteryRestCenter.z - 0.011);

    const servo34Pos = rootCenterOf(servoMeshes.get(34));
    const hatPos = new THREE.Vector3(servo34Pos.x + 0.016, 0, servo34Pos.z + 0.015);
    const zeroPos = new THREE.Vector3(hatPos.x + 0.0075, 0, hatPos.z);

    const boards = {};
    const boardPositions = { imu: imuPos, hat: hatPos, zero: zeroPos };
    Object.values(D.ELECTRONICS).forEach(spec => {
      const built = buildBoardMesh(THREE, spec);
      built.group.position.copy(boardPositions[spec.id]);
      electronicsGroup.add(built.group);
      boards[spec.id] = built;
      allMeshes.push(built.mesh);
      pickables.push(built.mesh);
    });

    // Build 3-core wiring harness converging directly on the integrated trunk IMU board
    const wireGroup = new THREE.Group();
    duckRoot.add(wireGroup);
    const wireEntries = [];

    function endpointPos(key) {
      if (typeof key === 'number') {
        const s = servoMeshes.get(key);
        return s ? rootCenterOf(s) : new THREE.Vector3();
      }
      if (key === 'battery') {
        const c = batteryMesh ? rootCenterOf(batteryMesh) : batteryRestCenter.clone();
        return c.clone().add(new THREE.Vector3(0.008, 0, 0.022));
      }
      if (key === 'imu-top-l') return boards.imu.group.position.clone().add(new THREE.Vector3(0.003, 0.0036, 0.010));
      if (key === 'imu-top-r') return boards.imu.group.position.clone().add(new THREE.Vector3(0.003, -0.0036, 0.010));
      if (key === 'imu-left') return boards.imu.group.position.clone().add(new THREE.Vector3(0.003, 0.0105, -0.0008));
      if (key === 'imu-right') return boards.imu.group.position.clone().add(new THREE.Vector3(0.003, -0.0105, -0.0008));
      if (key === 'hat') return boards.hat.group.position.clone().add(new THREE.Vector3(-0.003, 0, -0.008));
      return new THREE.Vector3();
    }

    function buildSingleWire(seg) {
      const a = endpointPos(seg.from);
      const b = endpointPos(seg.to);
      const mid = a.clone().lerp(b, 0.5).add(new THREE.Vector3(...seg.arch));
      const p1 = a.clone().lerp(mid, 0.55);
      const p2 = mid.clone().lerp(b, 0.45);
      const tubes = buildConductorTubes(THREE, [a, p1, mid, p2, b], seg.signals, 0.00058);
      const g = new THREE.Group();
      tubes.forEach(t => g.add(t));
      return { group: g, meshes: tubes };
    }

    D.WIRE_SEGMENTS.forEach(seg => {
      const dynamic = seg.from === 'battery';
      const built = buildSingleWire(seg);
      wireGroup.add(built.group);
      wireEntries.push({ seg, group: built.group, meshes: built.meshes, dynamic });
    });

    function rebuildDynamicWires() {
      for (const entry of wireEntries) {
        if (!entry.dynamic) continue;
        wireGroup.remove(entry.group);
        entry.meshes.forEach(m => { m.geometry.dispose(); m.material.dispose(); });
        const rebuilt = buildSingleWire(entry.seg);
        entry.group = rebuilt.group;
        entry.meshes = rebuilt.meshes;
        wireGroup.add(rebuilt.group);
      }
    }

    const servoTags = [];
    servoMeshes.forEach((servo, jointId) => {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'exp-servo-tag';
      btn.hidden = true;
      btn.textContent = String(jointId);
      btn.title = `${D.JOINT_LABELS[jointId]} · ID ${jointId}`;
      btn.setAttribute('aria-label', btn.title);
      btn.addEventListener('click', ev => {
        ev.stopPropagation();
        selectMesh(servo);
      });
      overlay.append(btn);
      const localCenter = servo.geometry.boundingBox.getCenter(new THREE.Vector3());
      servoTags.push({ jointId, servo, btn, localCenter });
    });

    const defaultTarget = new THREE.Vector3(0, 0, 0.142);
    const view = {
      yaw: D.SCOPES.all.camera.yaw,
      pitch: D.SCOPES.all.camera.pitch,
      radius: D.SCOPES.all.camera.radius,
      target: defaultTarget.clone()
    };

    const reducedMotion = root.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    let scope = 'all';
    let showWires = true;
    let selected = null;
    let amount = 0;
    let targetAmount = 0;
    let cameraAnim = null;
    let rafId = 0;
    let disposed = false;
    let inViewport = true;

    const HIGHLIGHT_COLOR = new THREE.Color(0xf2b544);
    const HIGHLIGHT_EMISSIVE = new THREE.Color(0xb86d10);

    function isInScope(scopesList) {
      return scope === 'all' || (Array.isArray(scopesList) && scopesList.includes(scope));
    }

    function applyCamera() {
      camera.position.copy(computeCameraPose(THREE, view.target, view.yaw, view.pitch, view.radius));
      camera.lookAt(view.target);
    }

    function animateCameraTo(nextYaw, nextPitch, nextRadius, nextTarget) {
      if (reducedMotion) {
        view.yaw = nextYaw;
        view.pitch = nextPitch;
        view.radius = nextRadius;
        view.target.copy(nextTarget);
        cameraAnim = null;
        applyCamera();
        requestRender();
        return;
      }
      let dy = nextYaw - view.yaw;
      while (dy > Math.PI) dy -= Math.PI * 2;
      while (dy < -Math.PI) dy += Math.PI * 2;
      cameraAnim = {
        start: performance.now(),
        duration: 420,
        fromYaw: view.yaw,
        toYaw: view.yaw + dy,
        fromPitch: view.pitch,
        toPitch: nextPitch,
        fromRadius: view.radius,
        toRadius: nextRadius,
        fromTarget: view.target.clone(),
        toTarget: nextTarget.clone()
      };
      requestRender();
    }

    function applyExplosion(value) {
      for (const item of transitions) {
        item.mesh.position.copy(item.rest).addScaledVector(item.offset, value);
        item.mesh.updateMatrix();
      }
      duckRoot.updateMatrixWorld(true);
      rebuildDynamicWires();
      applyStyling();
    }

    function applyStyling() {
      const sel = selected;

      // Isolate boards by scope
      Object.values(D.ELECTRONICS).forEach(spec => {
        boards[spec.id].group.visible = isInScope(spec.scopes);
      });

      for (const mesh of allMeshes) {
        const visible = isInScope(mesh.userData.scopes);
        if (mesh.userData.kind !== 'board') mesh.visible = visible;
        if (!visible) continue;

        const isSel = mesh === sel;
        mesh.material.color.copy(mesh.userData.originalColor);
        mesh.material.emissive.setHex(0x000000);
        mesh.material.emissiveIntensity = 0;

        let opacity = 1;
        if (mesh.userData.isShell) {
          const baseShellOpacity = 0.40 + amount * 0.36;
          opacity = sel && !isSel ? 0.18 : isSel ? 0.96 : baseShellOpacity;
        } else if (sel && !isSel && mesh.userData.kind === 'part') {
          opacity = 0.55;
        }

        if (isSel) {
          mesh.material.color.copy(HIGHLIGHT_COLOR);
          mesh.material.emissive.copy(HIGHLIGHT_EMISSIVE);
          mesh.material.emissiveIntensity = 0.45;
        }

        mesh.material.transparent = opacity < 0.99;
        mesh.material.opacity = opacity;
        mesh.material.depthWrite = opacity >= 0.99;
        mesh.renderOrder = isSel ? 3 : opacity < 0.99 ? 2 : 0;

        if (mesh.userData.outline) {
          mesh.userData.outline.material.opacity = isSel ? 0.65 : (0.28 + amount * 0.16);
        }
      }

      wireGroup.visible = showWires;
      if (showWires) {
        for (const entry of wireEntries) {
          const visible = isInScope(entry.seg.scopes);
          entry.group.visible = visible;
        }
      }
    }

    function updateServoTags() {
      const showTags = scope !== 'all' || amount > 0.2;
      const w = renderer.domElement.clientWidth;
      const h = renderer.domElement.clientHeight;
      if (!showTags || !w || !h) {
        servoTags.forEach(t => { t.btn.hidden = true; });
        return;
      }

      const active = [];
      const tmp = new THREE.Vector3();
      for (const tag of servoTags) {
        if (!isInScope(D.scopesForJoint(tag.jointId))) {
          tag.btn.hidden = true;
          continue;
        }
        tmp.copy(tag.localCenter).applyMatrix4(tag.servo.matrixWorld).project(camera);
        const x = (tmp.x + 1) * w * 0.5;
        const y = (1 - tmp.y) * h * 0.5;
        if (tmp.z < -1 || tmp.z > 1 || x < 16 || y < 16 || x > w - 16 || y > h - 16) {
          tag.btn.hidden = true;
          continue;
        }
        active.push({ x, y, tag });
      }

      const minGap = 26;
      for (let pass = 0; pass < 4; pass += 1) {
        for (let i = 0; i < active.length; i += 1) {
          for (let j = i + 1; j < active.length; j += 1) {
            const a = active[i], b = active[j];
            const dx = b.x - a.x, dy = b.y - a.y;
            const dist = Math.hypot(dx, dy);
            if (dist < minGap) {
              const push = (minGap - dist) * 0.5;
              const nx = dist > 0.01 ? dx / dist : 0;
              const ny = dist > 0.01 ? dy / dist : 1;
              a.x -= nx * push; a.y -= ny * push;
              b.x += nx * push; b.y += ny * push;
            }
          }
        }
      }

      for (const item of active) {
        item.tag.btn.hidden = false;
        item.tag.btn.setAttribute('aria-pressed', String(selected === item.tag.servo));
        item.tag.btn.style.transform = `translate(${Math.round(item.x)}px, ${Math.round(item.y)}px) translate(-50%, -50%)`;
      }
    }

    function selectMesh(mesh) {
      selected = selected === mesh ? null : mesh;
      if (selected) {
        pickEl.innerHTML = `<strong>${escape(selected.userData.name)}</strong><span>${escape(selected.userData.detail)}</span>`;
      } else {
        pickEl.innerHTML = '';
      }
      applyStyling();
      requestRender();
    }

    function setScope(nextScope) {
      if (!D.SCOPES[nextScope]) return;
      scope = nextScope;
      selected = null;
      pickEl.innerHTML = '';
      container.querySelectorAll('[data-exp-scope]').forEach(btn => {
        btn.setAttribute('aria-pressed', String(btn.dataset.expScope === scope));
      });
      applyStyling();

      // Frame the camera cleanly around ONLY the visible isolated parts
      const box = new THREE.Box3();
      allMeshes.forEach(m => {
        if (isInScope(m.userData.scopes)) box.expandByObject(m);
      });
      const nextTarget = box.isEmpty() ? defaultTarget.clone() : box.getCenter(new THREE.Vector3());
      const preset = D.SCOPES[scope].camera;
      animateCameraTo(preset.yaw, preset.pitch, preset.radius, nextTarget);
    }

    function syncAmountUI(val) {
      const pct = Math.round(val * 100);
      rangeEl.value = String(pct);
      amountEl.textContent = `${pct}%`;
      toggleLabel.textContent = val > 0.5 ? '收拢装配' : '爆炸展开';
      toggleBtn.classList.toggle('is-expanded', val > 0.5);
    }

    function tick(now) {
      rafId = 0;
      if (disposed || !inViewport || document.hidden) return;
      let needsMore = false;

      if (Math.abs(targetAmount - amount) > 0.002) {
        if (reducedMotion) {
          amount = targetAmount;
        } else {
          amount += (targetAmount - amount) * 0.16;
          if (Math.abs(targetAmount - amount) <= 0.002) amount = targetAmount;
          else needsMore = true;
        }
        applyExplosion(amount);
        syncAmountUI(amount);
      }

      if (cameraAnim) {
        const t = Math.min(1, (now - cameraAnim.start) / cameraAnim.duration);
        const ease = 1 - Math.pow(1 - t, 3);
        view.yaw = cameraAnim.fromYaw + (cameraAnim.toYaw - cameraAnim.fromYaw) * ease;
        view.pitch = cameraAnim.fromPitch + (cameraAnim.toPitch - cameraAnim.fromPitch) * ease;
        view.radius = cameraAnim.fromRadius + (cameraAnim.toRadius - cameraAnim.fromRadius) * ease;
        view.target.lerpVectors(cameraAnim.fromTarget, cameraAnim.toTarget, ease);
        applyCamera();
        if (t < 1) needsMore = true;
        else cameraAnim = null;
      }

      renderer.render(scene, camera);
      updateServoTags();

      if (needsMore) requestRender();
    }

    function requestRender() {
      if (disposed || !inViewport || document.hidden || rafId) return;
      rafId = requestAnimationFrame(tick);
    }

    function resize() {
      if (disposed) return;
      const w = Math.max(1, stage.clientWidth);
      const h = Math.max(1, stage.clientHeight);
      renderer.setSize(w, h, false);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      requestRender();
    }

    const abort = new AbortController();
    const signal = abort.signal;
    const canvas = renderer.domElement;
    const raycaster = new THREE.Raycaster();
    let drag = null;

    canvas.tabIndex = 0;
    canvas.setAttribute('role', 'img');
    canvas.setAttribute('aria-label', 'MicroDuck 3D 机械结构与走线爆炸图，拖动旋转，滚轮缩放，点击选中零件');

    canvas.addEventListener('pointerdown', ev => {
      if (drag || ev.button !== 0) return;
      cameraAnim = null;
      drag = { id: ev.pointerId, x: ev.clientX, y: ev.clientY, sx: ev.clientX, sy: ev.clientY, moved: false };
      canvas.setPointerCapture(ev.pointerId);
    }, { signal });

    canvas.addEventListener('pointermove', ev => {
      if (!drag || ev.pointerId !== drag.id) return;
      const dx = ev.clientX - drag.x;
      const dy = ev.clientY - drag.y;
      drag.moved ||= Math.hypot(ev.clientX - drag.sx, ev.clientY - drag.sy) > 4;
      drag.x = ev.clientX;
      drag.y = ev.clientY;
      view.yaw -= dx * 0.0085;
      view.pitch = Math.max(-1.35, Math.min(1.42, view.pitch + dy * 0.0085));
      applyCamera();
      requestRender();
    }, { signal });

    canvas.addEventListener('pointerup', ev => {
      if (!drag || ev.pointerId !== drag.id) return;
      const wasClick = !drag.moved;
      drag = null;
      if (wasClick) {
        const rect = canvas.getBoundingClientRect();
        const ndc = new THREE.Vector2(
          ((ev.clientX - rect.left) / rect.width) * 2 - 1,
          1 - ((ev.clientY - rect.top) / rect.height) * 2
        );
        raycaster.setFromCamera(ndc, camera);
        const visiblePickables = pickables.filter(m => isInScope(m.userData.scopes));
        const hits = raycaster.intersectObjects(visiblePickables, false);
        const preferred = hits.find(h => h.object.userData.kind === 'servo' || h.object.userData.kind === 'board')
          || hits[0];
        if (preferred) selectMesh(preferred.object);
        else if (selected) selectMesh(selected);
      }
    }, { signal });

    canvas.addEventListener('pointercancel', () => { drag = null; }, { signal });

    canvas.addEventListener('wheel', ev => {
      ev.preventDefault();
      cameraAnim = null;
      const factor = Math.exp(Math.sign(ev.deltaY) * 0.09);
      view.radius = Math.max(0.12, Math.min(1.15, view.radius * factor));
      applyCamera();
      requestRender();
    }, { passive: false, signal });

    container.querySelectorAll('[data-exp-scope]').forEach(btn => {
      btn.addEventListener('click', () => setScope(btn.dataset.expScope), { signal });
    });

    container.querySelectorAll('[data-exp-view]').forEach(btn => {
      btn.addEventListener('click', () => {
        const preset = D.VIEW_PRESETS[btn.dataset.expView];
        if (!preset) return;
        animateCameraTo(preset.yaw, preset.pitch, view.radius, view.target);
      }, { signal });
    });

    wireBtn.addEventListener('click', () => {
      showWires = !showWires;
      wireBtn.setAttribute('aria-pressed', String(showWires));
      if (wireLegend) wireLegend.hidden = !showWires;
      applyStyling();
      requestRender();
    }, { signal });

    container.querySelector('[data-exp-reset]').addEventListener('click', () => {
      targetAmount = 0;
      if (amount <= 0.001) {
        applyExplosion(0);
        syncAmountUI(0);
      }
      setScope('all');
      requestRender();
    }, { signal });

    toggleBtn.addEventListener('click', () => {
      targetAmount = targetAmount > 0.5 ? 0 : 1;
      requestRender();
    }, { signal });

    rangeEl.addEventListener('input', () => {
      amount = Number(rangeEl.value) / 100;
      targetAmount = amount;
      applyExplosion(amount);
      syncAmountUI(amount);
      requestRender();
    }, { signal });

    const resizeObserver = new ResizeObserver(resize);
    resizeObserver.observe(stage);

    const visObserver = new IntersectionObserver(entries => {
      inViewport = entries.some(e => e.isIntersecting);
      if (inViewport) requestRender();
    }, { rootMargin: '120px' });
    visObserver.observe(container);

    const onVisibility = () => {
      if (!document.hidden && inViewport) requestRender();
    };
    document.addEventListener('visibilitychange', onVisibility, { signal });

    status.hidden = true;
    toggleBtn.disabled = false;
    rangeEl.disabled = false;
    applyStyling();
    applyCamera();
    resize();

    return {
      dispose() {
        disposed = true;
        if (rafId) cancelAnimationFrame(rafId);
        abort.abort();
        resizeObserver.disconnect();
        visObserver.disconnect();
        for (const entry of wireEntries) {
          entry.meshes.forEach(m => { m.geometry.dispose(); m.material.dispose(); });
        }
        disposableGeoms.forEach(g => g.dispose());
        disposableMats.forEach(m => m.dispose());
        renderer.dispose();
        renderer.domElement.remove();
        overlay.replaceChildren();
      }
    };
  }

  function showFallback(container, reason) {
    const status = container.querySelector('[data-exp-status]');
    const fallback = container.querySelector('[data-exp-fallback]');
    if (status) status.hidden = true;
    if (fallback) fallback.hidden = false;
    const pick = container.querySelector('[data-exp-pick]');
    if (pick && reason) pick.textContent = '当前环境未启用 WebGL，已回退显示装配参考图';
  }

  function mount(host) {
    unmount();
    if (!host) return;
    const container = host.querySelector('[data-home-exploded]');
    if (!container) return;

    let cancelled = false;
    let sceneHandle = null;

    const startLoad = async () => {
      try {
        const [THREE, assets] = await Promise.all([loadEngine(), loadAssets()]);
        if (cancelled) return;
        sceneHandle = createScene(THREE, container, assets);
      } catch (err) {
        if (!cancelled) showFallback(container, err?.message);
      }
    };

    let lazyObserver = null;
    if (typeof IntersectionObserver === 'function') {
      lazyObserver = new IntersectionObserver(entries => {
        if (entries.some(e => e.isIntersecting)) {
          lazyObserver.disconnect();
          lazyObserver = null;
          startLoad();
        }
      }, { rootMargin: '320px' });
      lazyObserver.observe(container);
    } else {
      startLoad();
    }

    activeInstance = {
      dispose() {
        cancelled = true;
        if (lazyObserver) lazyObserver.disconnect();
        if (sceneHandle) sceneHandle.dispose();
      }
    };
  }

  function unmount() {
    if (activeInstance) {
      activeInstance.dispose();
      activeInstance = null;
    }
  }

  root.HomeExplodedViewer = {
    render: renderMarkup,
    mount,
    unmount
  };
})(window);
