// 自編街景與落地窗，不載入導覽、模型或照片。以真正的 AgX、平面反射和地板材質繪製。
async ({ before, shots, gain }) => {
  const THREE = await import('/vendor/three-0.184.0/three.module.min.js');
  const base = '/js/viewer/space3d/';
  const { blenderAgX } = await import(base + 'tonemap.js');
  const { createReflection, MIRROR_LAYER } = await import(base + 'reflection.js');
  const { createSpaceMaterials } = await import(base + 'materials.js');
  const { SUN } = await import(base + 'sun.js');
  const tone = blenderAgX(THREE);
  await tone.ready;
  const renderer = new THREE.WebGLRenderer({ preserveDrawingBuffer: true });
  renderer.debug.onShaderError = (gl, program, vertex, fragment) => {
    throw Error([gl.getProgramInfoLog(program), gl.getShaderInfoLog(vertex), gl.getShaderInfoLog(fragment)].join('\n'));
  };
  renderer.toneMapping = tone.toneMapping;
  renderer.info.autoReset = false;
  const gl = renderer.getContext(), pixel = new Uint8Array(4);
  const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(65, 1, 0.02, 100);
  scene.background = new THREE.Color('#a6bfdd');
  const reflection = createReflection({ THREE, renderer, scene });
  const sky = before ? null : (await import(base + 'sky.js')).createSky(THREE);
  if (gain !== undefined) sky.material.uniforms.skyGain.value = gain;
  if (sky) { sky.visible = true; scene.add(sky); }
  function size(w, h) {
    renderer.setSize(w, h);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
  }
  function read() {
    gl.readPixels(gl.drawingBufferWidth >> 1, gl.drawingBufferHeight >> 1, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, pixel);
    if (gl.isContextLost()) throw Error('測量中 WebGL 上下文遺失');
    const error = gl.getError();
    if (error) throw Error('讀取像素時的 WebGL 錯誤 ' + error);
    return Array.from(pixel.slice(0, 3));
  }
  function face(x, y, z) {
    camera.lookAt(camera.position.x + x, camera.position.y + y, camera.position.z + z);
    camera.updateMatrixWorld();
  }
  function sample(dir) {
    face(...dir);
    renderer.render(scene, camera);
    return read();
  }
  size(129, 129);
  const colors = {
    high: sample([0, 1, 0]), low: sample([0, 0, 1]), middle: sample([0, 0.42, 1]),
    sun: sample(SUN), away: sample([-SUN[0], SUN[1], -SUN[2]]),
  };
  const wall = new THREE.Group(), street = new THREE.Group();
  scene.add(wall, street);
  const cube = new THREE.BoxGeometry(), paints = new Map();
  function block(parent, x, y, z, w, h, d, color) {
    if (!paints.has(color)) paints.set(color, new THREE.MeshBasicMaterial({ color }));
    const m = new THREE.Mesh(cube, paints.get(color));
    m.position.set(x, y, z);
    m.scale.set(w, h, d);
    m.layers.enable(MIRROR_LAYER);
    parent.add(m);
  }
  for (let i = -4; i <= 4; i++) {
    const x = i * 4, z = 13 + Math.abs(i % 3), y = [1.8, 3.6, 2.4, 4.7, 3][Math.abs(i)];
    block(street, x, y / 2 - 1, z, 3.99, y + 2, 4, ['#c6bdb0','#9caeb0','#decfb7'][Math.abs(i % 3)]);
    block(street, x, y, z, 4.1, .15, 4.4, '#ece4cf');
    for (const dx of [-1.1, 0, 1.1]) {
      block(street, x + dx, y - .94, z - 2.06, .8, 1.18, .1, '#475967');
      block(street, x + dx, y - .94, z - 2.12, .045, 1.18, .05, '#a5b3b6');
    }
    block(street, x, y - 1.65, z - 2.2, 4, .14, .6, '#e4dccf');
  }
  block(street, 0, -.3, 11, 60, .3, 22, '#918f83');
  for (const sign of [-1, 1]) {
    block(wall, sign * 6.1, 2, 0, 8, 5, .3, '#a18973');
    block(wall, sign * 2.09, 1.8, 0, .12, 3.6, .38, '#513d32');
    block(wall, sign * 1.27, 1.8, 0, .055, 3.6, .12, '#3a312c');
    block(wall, sign * 2.17, 1.8, -.18, .044, 3.6, .045, '#c1ae91');
  }
  block(wall, 0, 6.6, 0, 20, 6, .32, '#998573');
  block(wall, 0, 3.55, 0, 4.2, .14, .4, '#503b30');
  block(wall, 0, .065, 0, 4.2, .13, .4, '#503b30');
  block(wall, 0, 2.94, 0, 4.2, .05, .1, '#3a312c');
  block(wall, 0, 3.64, -5, 20, .1, 10, '#8f7966');
  const floorMat = new THREE.MeshStandardMaterial({ color: 0xffffff, metalness: 1, roughness: 0.08 });
  floorMat.name = 'glass';
  const panel = new THREE.Mesh(new THREE.PlaneGeometry(20, 10), floorMat);
  panel.rotation.x = -Math.PI / 2;
  panel.position.z = -5;
  scene.add(panel);
  const materials = createSpaceMaterials({ THREE, defs: {}, meta: {mirror:'glass'}, textures: {}, mirror: true });
  await materials.dress(panel);
  const floor = { uniforms: materials.uniforms, box: new THREE.Box3().setFromObject(panel) };
  if (gain !== undefined) floor.uniforms.skyGain.value = gain;
  function draw(mirror) {
    renderer.info.reset();
    if (mirror) reflection.render(camera, floor, true, !!sky?.visible);
    renderer.render(scene, camera);
  }
  camera.position.set(0, 1.2, -4);
  wall.visible = street.visible = false;
  face(SUN[0], -SUN[1], SUN[2]);
  draw(true);
  colors.reflected = read();
  face(-SUN[0], -SUN[1], -SUN[2]);
  draw(true);
  colors.back = read();
  if (sky) {
    floor.uniforms.mirrorVR.value = true;
    sky.visible = false;
    renderer.render(scene, camera);
    colors.vrFloor = read();
    sky.visible = true;
    floor.uniforms.mirrorVR.value = false;
  }
  const result = { colors, frames: {}, images: {} };
  if (gain !== undefined) {
    const room = createSpaceMaterials({ THREE, defs: {}, meta: {}, textures: {}, mirror: false });
    const target = new THREE.Mesh(new THREE.PlaneGeometry(20, 20),
      new THREE.MeshStandardMaterial({ emissive: 0x777777, side: THREE.DoubleSide }));
    target.position.set(0, 3, 4);
    target.layers.enable(MIRROR_LAYER);
    scene.add(target);
    await room.dress(target);
    room.setBrightness(gain);
    colors.direct = sample([0, .45, 1]);
    face(0, -.45, 1);
    draw(true);
    colors.bounce = read();
    result.calls = renderer.info.render.calls;
    target.geometry.dispose();
    room.dispose();
  }
  if (shots) {
    street.visible = true;
    for (const [shape, w, h] of [['portrait',390,844], ['landscape',844,390]]) {
      size(w,h);
      for (const [name, z, pitch, yaw] of [['up',1,52,12], ['level',1,4,0], ['window',w<h?-3.8:-2.1,9,0], ['floor',-4,-19,0]]) {
        wall.visible = z < 0;
        panel.visible = name === 'floor';
        camera.position.set(0, 1.2, z);
        face(Math.sin(yaw * Math.PI/180), Math.tan(pitch * Math.PI/180), Math.cos(yaw * Math.PI/180));
        const key = shape + '-' + name;
        draw(panel.visible);
        result.images[key] = renderer.domElement.toDataURL().split(',')[1];
        if (name === 'up' || name === 'window' || name === 'floor') {
          draw(panel.visible); read();
          const ms = [], off = [];
          // 新程式另做同一瀏覽器內的交錯對照，減少分開執行時其他工作負載的影響。
          function measure(on) {
            if (sky) sky.visible = on;
            const start = performance.now();
            draw(panel.visible);
            read();
            (on ? ms : off).push(performance.now() - start);
          }
          for (let i = 0; i < 15; i++) {
            if (sky && i % 2 === 0) measure(false);
            measure(true);
            if (sky && i % 2 === 1) measure(false);
          }
          result.frames[key] = { calls: renderer.info.render.calls, triangles: renderer.info.render.triangles,
            textures: renderer.info.memory.textures, ms, off };
        }
      }
    }
  }
  reflection.dispose();
  renderer.dispose();
  renderer.forceContextLoss();
  return result;
}
