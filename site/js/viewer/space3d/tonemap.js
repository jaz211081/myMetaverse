// 和 Blender 5.3 的 AgX 對齊的色調轉換，用在 three.js 的 CustomToneMapping。
//
// three.js 內建的 AgXToneMapping 是另一個版本，同一份原始亮度會比 Blender 亮、淡（打樣機位平均差 12／255）。
// 主要靠查色表 assets/3d/agx-33.bin：33 格立方、每格 RGB 各 1 byte（sRGB 編碼，紅最快、藍最慢），108 KB。
// 做法是把格點的顏色交給 Blender 轉換一次（tools/build3d/agx-table.py）。32 個空間的算圖平均差 0.5／255，最差的顏色 4／255。
// 表還沒到或載不到時用擬合的公式：平均差 1.3／255，但很飽和的木頭會偏紅，黃褐色最多差 29／255。
// 兩種都先用同一個矩陣與對數（toLog），改了矩陣就要重做查色表。
// 公式的係數是擬合出來的：用 Blender 轉換一張涵蓋所有顏色的色票，再加上實際算圖的原始亮度（EXR）與輸出的 PNG。
// 暗處（x < 0.52，線性亮度約 0.07 以下）另用一條從 0 開始、一路往上的曲線：七次式在那裡會先掉到負值、全黑時又翹起來，
// 很暗的木頭會變紅、角落變藍。用 30 個空間算圖的暗部對過，平均差 0.1～1.2／255。
const SIDE = 33;
const WAIT_MS = 8000;       // 查色表最多等這麼久就先用公式進房；晚到的表到了會自己換上
const TABLE = new URL('../../../assets/3d/agx-33.bin', import.meta.url);
const AGX = `uniform highp sampler3D agxTable;
uniform float agxReady;
vec3 CustomToneMapping( vec3 color ) {
	const mat3 toLog = mat3( 0.78810, 0.04259, 0.02645, 0.09334, 0.88135, 0.13142, 0.06967, 0.04307, 0.80376 );
	const mat3 fromLog = mat3( 20.45467, -0.50020, -0.87573, -0.48529, 16.97366, -2.99032, -1.98520, 1.44972, 21.82364 );
	vec3 x = log2( max( toLog * ( color * toneMappingExposure ), vec3( 1e-10 ) ) );
	x = clamp( ( x + 12.47393 ) / 16.5, 0.0, 1.0 );
	if ( agxReady > 0.5 ) {
		vec3 c = texture( agxTable, ( x * ${ SIDE - 1 }.0 + 0.5 ) / ${ SIDE }.0 ).rgb;
		return mix( pow( ( c + 0.055 ) / 1.055, vec3( 2.4 ) ), c / 12.92, step( c, vec3( 0.04045 ) ) );
	}
	vec3 y = ( ( ( ( ( ( -12.16161 * x + 49.73516 ) * x - 81.27814 ) * x + 67.31349 ) * x - 29.60606 ) * x + 6.64927 ) * x - 0.60088 ) * x + 0.00505;
	x = mix( x * x * ( ( 0.48078 * x - 0.35592 ) * x + 0.11960 ), y, step( 0.52, x ) );
	return clamp( pow( max( fromLog * x, vec3( 0.0 ) ), vec3( 2.4 ) ), 0.0, 1.0 );
}`;
const PLACE = 'vec3 CustomToneMapping( vec3 color ) { return color; }';

const uniforms = { agxTable: { value: null }, agxReady: { value: 0 } };       // 所有材質共用
let ready = null;

// 自己有 onBeforeCompile 的材質要在裡面呼叫
export const addTone = shader => Object.assign(shader.uniforms, uniforms);

// 回傳 { toneMapping：要設給 renderer.toneMapping 的值, ready：查色表載好（載不到或超過 8 秒也會結束，改用公式）}。
// 只做一次；要在 3D 的材質編譯之前呼叫。查色表很小，離開 3D 也留著
export function blenderAgX(THREE) {
  const pars = THREE.ShaderChunk.tonemapping_pars_fragment;
  if (!pars.includes(AGX)) {
    if (!pars.includes(PLACE)) throw new Error('three.js 的 CustomToneMapping 和預期不同，space3d/tonemap.js 要重新對照');
    THREE.ShaderChunk.tonemapping_pars_fragment = pars.replace(PLACE, () => AGX);
    THREE.Material.prototype.onBeforeCompile = addTone;       // 沒有自己改著色器的材質（墊底、遠景）也要拿得到查色表
  }
  ready ||= new Promise(done => {
    const timer = setTimeout(() => { console.warn('[space3d] 查色表超過 8 秒還沒到，先用公式'); done(); }, WAIT_MS);
    load(THREE).catch(e => console.warn('[space3d] 查色表載不到，改用公式', e)).then(() => { clearTimeout(timer); done(); });
  });
  return { toneMapping: THREE.CustomToneMapping, ready };
}

async function load(THREE) {
  const r = await fetch(TABLE);
  if (!r.ok) throw new Error(`${r.status} ${TABLE}`);
  const rgb = new Uint8Array(await r.arrayBuffer()), rgba = new Uint8Array(SIDE ** 3 * 4).fill(255);
  if (rgb.length !== SIDE ** 3 * 3) throw new Error('查色表大小不對');
  for (let i = 0; i < SIDE ** 3; i++) rgba.set(rgb.subarray(i * 3, i * 3 + 3), i * 4);
  const t = new THREE.Data3DTexture(rgba, SIDE, SIDE, SIDE);
  t.minFilter = t.magFilter = THREE.LinearFilter;
  t.needsUpdate = true;
  uniforms.agxTable.value = t;
  uniforms.agxReady.value = 1;
}
