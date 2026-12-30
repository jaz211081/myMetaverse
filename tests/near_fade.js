// 假房間，藍底、綠色窗紗、紅布。以實際畫出來的顏色檢查薄布正反面和後方半透明物件。
async ({ tagged, bench, blend }) => {
  const T = await import('three');
  const { createSpaceMaterials } = await import('/js/viewer/space3d/materials.js');
  const { MIRROR_LAYER } = await import('/js/viewer/space3d/reflection.js');
  const renderer = new T.WebGLRenderer({preserveDrawingBuffer:true});
  renderer.setSize(160, 120);
  const gl = renderer.getContext(), pixels = new Uint8Array(160*120*4);
  const scene = new T.Scene(), camera = new T.PerspectiveCamera(60, 4/3, .001, 20);
  scene.background = new T.Color(0x0000ff);
  const cloth = new T.MeshStandardMaterial({name:'cloth', emissive:0xff0000, side:T.DoubleSide});
  const glass = new T.MeshStandardMaterial({name:'glass', emissive:0x00ff00, transparent:true, opacity:.5});
  const plane = new T.PlaneGeometry(1,1);
  function sheet(x, y, z, w, h, material, mark=false) {
    const m = new T.Mesh(plane, material);
    m.position.set(x,y,z);
    m.scale.set(w,h,1);
    if (mark && tagged) m.userData = {nearFade:true, nearFadeGroup:'one'};
    m.layers.enable(MIRROR_LAYER);
    scene.add(m);
    return m;
  }
  // 鏡頭靠近布面，中心點仍在一公尺外。正反兩層與另一個節點一起淡出。
  const front = sheet(0,1,0,2,4,cloth,true);
  sheet(0,1,-.008,2,4,cloth,true);
  sheet(0,1,-.35,2,4,new T.MeshStandardMaterial({name:'trim',emissive:0xff0000}),true);
  const other = sheet(4,0,0,2,2,cloth);
  sheet(0,0,-2,8,6,glass);
  const options = {THREE:T, defs:{}, meta:{}, textures:{}, mirror:false};
  const mats = createSpaceMaterials(options);
  const original = bench && scene.clone();
  await mats.dress(scene, true);
  if (blend) {
    for (const mesh of scene.children.slice(0,3)) {
      Object.assign(mesh.material, {transparent:true, depthWrite:false, opacity:.5});
    }
  }
  function draw(z, x=0, reverse=false, mirror=false) {
    camera.layers.set(mirror ? MIRROR_LAYER : 0);
    camera.position.set(x,0,z);
    camera.rotation.y = reverse ? Math.PI : 0;
    if (gl.isContextLost()) throw Error(`WebGL context lost before render z=${z} error=${gl.getError()}`);
    renderer.render(scene,camera);
    gl.readPixels(0,0,160,120,gl.RGBA,gl.UNSIGNED_BYTE,pixels);
    if (gl.isContextLost()) throw Error(`WebGL context lost after readPixels z=${z} error=${gl.getError()}`);
    let red=0, green=0, hash=0, mean=0;
    for (let i=0;i<pixels.length;i+=4) {
      if (pixels[i]>240) red++;
      mean += pixels[i];
      if (pixels[i+1]>90 && pixels[i+2]>90) green++;
      hash = (hash*31+pixels[i])|0;
    }
    return { red:red/19200, glass:green/19200, mean:mean/(255*19200), hash, calls:renderer.info.render.calls };
  }
  if (blend) return draw(.425);
  const out = {far:draw(.70), start:draw(.60), half:draw(.425), close:draw(.25),
    inside:draw(-.004), behind:draw(-.16,0,true), leaving:draw(-1.1,0,true),
    turned:draw(.425,0,true), back:draw(.425), mirror:draw(.25,0,false,true),
    restored:draw(.7), other:draw(.15,4), separated:front.material!==other.material,
    transparent:front.material.transparent, depth:front.material.depthWrite};
  out.edge = [.5999,.6001,.5999,.6001].map(z=>draw(z).red);
  out.hit = new T.Raycaster(new T.Vector3(0,0,.1),new T.Vector3(0,0,-1)).intersectObject(front).length;
  if (tagged && !bench) {
    // 兩眼在不同位置，共用頭部位置計算遮蔽率。
    const head = new T.Matrix4().makeTranslation(0,0,.425);
    const xr = {isPresenting:true, getCamera:()=>({matrixWorld:head})};
    out.eyes = [.395,.455].map(z=>{
      camera.position.z=z; camera.updateMatrixWorld();
      front.onBeforeRender({xr},scene,camera);
      return renderer.properties.get(front.material).uniforms.nearCoverage.value;
    });
  }
  if (bench) {
    const old = (await import('/js/viewer/space3d/old-materials.js')).createSpaceMaterials(options);
    await old.dress(original, true);
    renderer.setSize(390,844);
    camera.aspect=390/844;
    camera.updateProjectionMatrix();
    function measure(room) {
      const start = performance.now();
      renderer.render(room,camera);
      gl.readPixels(0,0,1,1,gl.RGBA,gl.UNSIGNED_BYTE,pixels);
      return performance.now()-start;
    }
    out.pairs = [];
    for (let i=0; i<90; i++) {
      camera.position.z = [.8,.425,.2][i%3];
      const pair = i%2 ? [measure(original),measure(scene)] : [measure(scene),measure(original)].reverse();
      if (i>=12) out.pairs.push(pair);
      if (i===12 || i===13) {
        if (i===12) out.oldCalls = renderer.info.render.calls;
        else out.newCalls = renderer.info.render.calls;
      }
    }
    const program = o => renderer.properties.get(o.material).currentProgram;
    out.same = !!program(front) && program(original.children[0]) === program(front);
    out.hook = front.onBeforeRender !== original.children[0].onBeforeRender;
    old.dispose();
  }
  mats.dispose(); plane.dispose(); renderer.dispose(); renderer.forceContextLoss();
  return out;
}
