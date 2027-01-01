// 3D 空間的材質：共用貼圖、烘好的光影圖（兩組可混合）、盒形投影反射圖、地板平面反射。
//
// 著色器都改在這個檔案：升級 three.js 時，找不到要替換的片段會直接丟錯，不會默默變成別的樣子。
// 光影圖：第二組 UV（uv1）；檔案＝sRGB(值 ÷ range)。Blender 烘出來的是「照度 ÷ π」，three.js 會再乘 1/π，所以強度是 range × π。
// 反射圖：等距圓柱、畫面中央朝 −Z，編碼和光影圖相同。
import { loadModule } from '../../core/download.js';
import { addTone } from './tonemap.js';
import { SKY_GLSL } from './sky.js';

export const MAX_PROBES = 2;

const DARK = 0.3;            // 光影圖的值低於這個，反射跟著變暗（暗角才不會反光）
const PROBE_BLEND = 0.4;     // 兩張反射圖的交界前後各多寬慢慢換過去（公尺）
const MIRROR_BLUR = 120;     // 粗糙度² × 這個值 → 倒影模糊的級數（起始值，打樣時對照片調）
const MIRROR_BEND = 0.12;    // 法線把倒影扭動多少
const BUMP_NOISE = [0.006, 0.04];  // 法線偏這麼少（前者以下）的當成平的，到後者完全照原樣。貼圖壓縮的誤差大約在這個範圍
const BUMP_GLOSS = [0.25, 0.5];    // 只管亮面：粗糙度到前者全管，超過後者不管

const PAPER_FRONT = 0.35;    // 紙門的光最多有多少算這側反射的：暗處這側的光也弱，不能全算反射。燈直接照到的那面在 materials.json 用 paper.most 調高
const LAMP_CLIP = 0.3;         // 光影圖最亮只記到 range（8），燈旁邊其實更亮：5 以上往上推，8 推成約 11，才會是白的不是灰的
const AT_ONCE = 6;           // 家具貼圖同時抓幾個檔
const STAIN_ALPHA = 64;       // 底色圖平均透明度（0～255）低於這個值的當作污漬

// 照貼圖透明度去背的材質（樹葉、照片輪廓）：靠反鋸齒磨平邊緣。這樣輸出的 alpha 不到 1，寫進畫布會透出頁面底色、變成一圈白邊，所以只寫顏色，畫布原本的 alpha 不動
export function softCut(THREE, m) {
  if (m.alphaTest > 0) Object.assign(m, { alphaToCoverage: true, blending: THREE.CustomBlending, blendSrc: THREE.OneFactor, blendDst: THREE.ZeroFactor, blendSrcAlpha: THREE.ZeroFactor, blendDstAlpha: THREE.OneFactor });
}
const SAMPLES = 1500;        // 算畫面占比時，一個模型最多看幾個三角形
const MINOR = 0.003;         // 隔壁外殼的貼圖，走到抓得完的地方都還占不到畫面這麼多：先用平均色
const BLUR = 1.25;           // 小圖的一格在螢幕上超過這麼多點就看得出糊：換成大圖
const BLURRED = 0.005;       // 糊掉的地方占不到畫面這麼多：先不換
const RECHECK = 0.2;         // 走了這麼多公尺才重算一次要不要換
const GLANCE = 0.002;        // 站在門口看隔壁：一種家具材質占得到畫面這麼多，就先貼小圖（掛畫、匾額只有平均色會是一整塊灰）
const GLANCE_BYTES = 80000;  // 沒有小圖的，整組貼圖不超過這個大小就直接抓（512 的蕾絲門簾、花紗約 75,000）
const VIEW = 1.72;           // 75° 正方形畫面的立體角
const LAMP_AMBIENT = 0.25;   // 四周反彈光相當於多強的燈（1／公尺²）：越小，凹凸的明暗越明顯

function swap(source, find, put, what) {
  if (!find.test(source)) throw new Error(`three.js 的著色器和預期不同（${what}），space3d/materials.js 要重新對照`);
  return source.replace(find, () => put);
}

// 正反面共用同一格固定的螢幕雜訊，丟掉的像素不寫深度，窗紗和玻璃照原本順序畫。
function fadeMaterial(m, group) {
  const compile = m.onBeforeCompile, key = m.customProgramCacheKey();
  m.customProgramCacheKey = () => key + '|nearFade';
  m.onBeforeCompile = function (shader, renderer) {
    compile.call(this, shader, renderer);
    shader.uniforms.nearCoverage = group.coverage;
    shader.fragmentShader = 'uniform float nearCoverage;\n' + swap(shader.fragmentShader, /#include <clipping_planes_fragment>/, `
      #include <clipping_planes_fragment>
      if (nearCoverage < 1.0 && fract(52.982 * fract(dot(gl_FragCoord.xy, vec2(0.06711056, 0.00583715)))) >= nearCoverage) discard;
    `, 'clipping_planes_fragment');
  };
  return m;
}

// 沒標記就不下載。選配功能載不到時，仍要顯示原本的家具。
async function fadeGroups(THREE, nodes, trash, released) {
  try {
    const { hanging } = await loadModule(new URL('near-fade.js', import.meta.url));
    return released() ? null : hanging(THREE, nodes, trash);
  } catch (error) {
    console.warn('[space3d] 掛物淡出無法啟用，保留原貌', error);
    return null;
  }
}

// 沒有烘焙的 GLB 保留原材質，只有標記物要和共用同一材質的其他家具分開。
export async function fadePlain(THREE, root, trash, released) {
  const nodes = [];
  root.traverse(o => { if (o.userData.nearFade === true) nodes.push(o); });
  if (!nodes.length) return;
  const fades = await fadeGroups(THREE, nodes, trash, released);
  if (fades) for (const [mesh, group] of fades) mesh.material = fadeMaterial(mesh.material.clone(), group);
}

function applyGain(shader, light, tint) {
  shader.uniforms.spaceLight = light;
  shader.uniforms.spaceTint = tint;
  shader.fragmentShader = 'uniform float spaceLight;\nuniform vec3 spaceTint;\n' + swap(shader.fragmentShader, /#include <opaque_fragment>/,
    'outgoingLight *= spaceLight * spaceTint;\n#include <opaque_fragment>', 'opaque_fragment');
}

// 灰模沒有烘焙材質，沿用原本材質（含掛物淡出），只替設定了倍率的空間補上同一個線性乘法。
export function lightPlain(root, gain) {
  const materials = new Set();
  root.traverse(o => { if (o.isMesh) materials.add(o.material); });
  for (const m of materials) {
    const compile = m.onBeforeCompile, key = m.customProgramCacheKey();
    m.customProgramCacheKey = () => key + '|viewLight';
    m.onBeforeCompile = function (shader, renderer) {
      compile.call(this, shader, renderer);
      applyGain(shader, gain.light, gain.tint);
    };
  }
}

const VERTEX_PARS = `varying vec3 vSpacePos;
#ifdef LAMPS
	attribute vec3 _flat;         // 光影圖一格裡的平均方向（tools/build3d/normals.mjs）；模型沒有就是 0
	varying vec3 vFlat;
#endif
`;
const VERTEX_MAIN = `#include <project_vertex>
	#ifdef USE_INSTANCING
		vSpacePos = ( modelMatrix * instanceMatrix * vec4( transformed, 1.0 ) ).xyz;
	#else
		vSpacePos = ( modelMatrix * vec4( transformed, 1.0 ) ).xyz;
	#endif
	#ifdef LAMPS
		vFlat = mat3( modelMatrix ) * _flat / length( modelMatrix[ 0 ].xyz );
	#endif`;

const FRAGMENT_PARS = `varying vec3 vSpacePos;
#ifdef USE_LIGHTMAP
	uniform sampler2D lightMapB;
	uniform float lightMix;
#endif
#ifdef LAMPS
	uniform vec3 lamps[ LAMPS ];
	varying vec3 vFlat;
	// 光影圖不記光從哪來，凹凸會變平：比較實際的表面（含法線貼圖）和光影圖看到的平面各自對著燈多少，補回明暗
	float reliefLight( vec3 bumped, vec3 flat_ ) {
		vec2 s = vec2( 0.0 );
		for ( int i = 0; i < LAMPS; i ++ ) {
			vec3 d = lamps[ i ] - vSpacePos;
			float q = 1.0 / max( dot( d, d ), 0.01 );
			d *= sqrt( q );
			s += q * max( vec2( dot( bumped, d ), dot( flat_, d ) ), 0.0 );
		}
		return clamp( ( s.x + LAMP_AMBIENT ) / ( s.y + LAMP_AMBIENT ), 0.4, 2.5 );
	}
#endif
#ifdef PAPER
	uniform vec3 paper[ 6 ];      // 竹紋、紙底各自的：底色貼圖的顏色、反射、透光
	uniform vec3 paperLight;      // 竹紋占的面積、眼睛這側的光（反射出來的亮度）、最多占幾成
	// 頭尾裁掉一點：紙底的細紋和壓縮雜訊不算竹紋，不然暗處會起斑
	// 紙的亮度＝這側的光 × 反射＋另一側的光 × 透光，兩者的竹紋深淺不同。光影圖只有總和，這裡拆開再重新上花樣
	vec3 paperTint( vec3 total, vec3 color ) {
		float m = smoothstep( 0.2, 0.8, dot( color - paper[ 1 ], vec3( 1.0 ) ) / dot( paper[ 0 ] - paper[ 1 ], vec3( 1.0 ) ) ), c = paperLight.x;
		float front = clamp( paperLight.y / max( luminance( total * mix( paper[ 1 ], paper[ 0 ], c ) ), 1e-4 ), 0.0, paperLight.z );
		vec3 r = mix( paper[ 3 ], paper[ 2 ], m ) / mix( paper[ 3 ], paper[ 2 ], c ), t = mix( paper[ 5 ], paper[ 4 ], m ) / mix( paper[ 5 ], paper[ 4 ], c );
		return mix( paper[ 1 ], paper[ 0 ], c ) * mix( t, r, front ) / max( color, vec3( 0.01 ) );
	}
#endif
#ifdef MIRROR
	${SKY_GLSL}
	uniform sampler2D mirrorMap;
	uniform sampler2D mirrorDepth;
	uniform mat4 mirrorMatrix;
	uniform mat4 mirrorInverse;
	uniform float mirrorOn;
	uniform bool mirrorVR;
	uniform vec3 mirrorBackground;
#endif
`;

// 接在 cube_uv_reflection_fragment、envmap_common_pars_fragment 之後（要用到 textureCubeUV 與 envMap）
const PROBE_PARS = `#include <envmap_common_pars_fragment>
#if defined( PROBES ) && defined( ENVMAP_TYPE_CUBE_UV )
	uniform vec3 probeCenter[ PROBES ];
	uniform vec3 probeMin[ PROBES ];
	uniform vec3 probeMax[ PROBES ];
	#if PROBES > 1
		uniform sampler2D envMapB;
	#endif
	// 反射光線打到房間盒子的哪裡，就從反射圖的中心看向那一點
	// w：粗糙度的倍率。反射圖是從中心拍的，表面離反射到的東西比中心遠，倒影就要更糊（天花燈才不會在櫃門上變成一塊白）
	vec4 probeDir( vec3 dir, int i ) {
		vec3 p = clamp( vSpacePos, probeMin[ i ] + 0.001, probeMax[ i ] - 0.001 );
		vec3 d = mix( dir, vec3( 1e-5 ), vec3( lessThan( abs( dir ), vec3( 1e-5 ) ) ) );
		vec3 t = max( ( probeMax[ i ] - p ) / d, ( probeMin[ i ] - p ) / d );
		float far = min( min( t.x, t.y ), t.z );
		vec3 v = p + d * far - probeCenter[ i ];
		return vec4( normalize( vec3( - v.z, v.y, v.x ) ), clamp( far / length( v ), 0.5, 3.0 ) );   // three.js 的圖中央是 +X，我們的是 −Z
	}
	vec3 probeSample( sampler2D map, vec3 dir, float roughness, int i ) {
		vec4 q = probeDir( dir, i );
		return textureCubeUV( map, q.xyz, min( roughness * q.w, 1.0 ) ).rgb;
	}
	float probeOutside( int i ) {
		vec3 d = max( probeMin[ i ] - vSpacePos, vSpacePos - probeMax[ i ] );
		return max( max( d.x, d.y ), d.z );
	}
	vec3 probeRadiance( vec3 dir, float roughness ) {
		#if PROBES > 1
			float w = smoothstep( - ${PROBE_BLEND.toFixed(2)}, ${PROBE_BLEND.toFixed(2)}, probeOutside( 0 ) - probeOutside( 1 ) );
			vec3 c = vec3( 0.0 );
			if ( w < 1.0 ) c += ( 1.0 - w ) * probeSample( envMap, dir, roughness, 0 );
			if ( w > 0.0 ) c += w * probeSample( envMapB, dir, roughness, 1 );
			return c;
		#else
			return probeSample( envMap, dir, roughness, 0 );
		#endif
	}
#endif`;

let chunks = null;
function patchedChunks(THREE) {
  if (chunks) return chunks;
  let lights = THREE.ShaderChunk.lights_fragment_maps;
  // 光都烘好了：不要再加場景裡的即時燈光，也不要再加一次環境漫射光
  lights = swap(lights, /vec4 lightMapTexel = texture2D\( lightMap, vLightMapUv \);\s*vec3 lightMapIrradiance = lightMapTexel\.rgb \* lightMapIntensity;/, `
		irradiance = vec3( 0.0 );
		reflectedLight.directDiffuse = vec3( 0.0 );
		reflectedLight.directSpecular = vec3( 0.0 );
		vec3 bakedLight = texture2D( lightMap, vLightMapUv ).rgb;
		if ( lightMix > 0.0 ) bakedLight = mix( bakedLight, texture2D( lightMapB, vLightMapUv ).rgb, lightMix );
		float brightest = max( max( bakedLight.r, bakedLight.g ), bakedLight.b ) * lightMapIntensity * RECIPROCAL_PI;
		float clipped = max( brightest - 5.0, 0.0 );
		bakedLight *= 1.0 + ${LAMP_CLIP.toFixed(2)} * clipped * clipped / max( brightest, 1.0 );
		#ifdef PAPER
			bakedLight *= paperTint( bakedLight * lightMapIntensity * RECIPROCAL_PI, diffuseColor.rgb );
		#endif
		vec3 lightMapIrradiance = bakedLight * lightMapIntensity;
		#ifdef LAMPS
			lightMapIrradiance *= reliefLight( inverseTransformDirection( normal, viewMatrix ), dot( vFlat, vFlat ) > 0.0 ? vFlat : inverseTransformDirection( nonPerturbedNormal, viewMatrix ) );
		#endif`, 'lightMap');
  // 斜著看亮面：一部分的光變成反光，漫射就要少一點。three.js 只對環境光這樣算，光影圖沒有，斜看的木牆會偏亮偏橘
  lights = swap(lights, /irradiance \+= lightMapIrradiance;/, `
		#ifdef RE_IndirectSpecular
			vec3 shineOnce = vec3( 0.0 ), shineMore = vec3( 0.0 );
			computeMultiscattering( geometryNormal, geometryViewDir, material.specularColor, material.specularF90, material.roughness, shineOnce, shineMore );
			irradiance += lightMapIrradiance * ( 1.0 - shineOnce - shineMore );
		#else
			irradiance += lightMapIrradiance;
		#endif`, 'irradiance');
  lights = swap(lights, /iblIrradiance \+= getIBLIrradiance\( geometryNormal \);/, `
			#ifndef USE_LIGHTMAP
				iblIrradiance += getIBLIrradiance( geometryNormal );
			#endif`, 'iblIrradiance');
  lights += `
#if defined( RE_IndirectSpecular ) && defined( USE_LIGHTMAP )
	radiance *= clamp( luminance( lightMapIrradiance ) * RECIPROCAL_PI / ${DARK.toFixed(2)}, 0.15, 1.0 );
#endif
#if defined( RE_IndirectSpecular ) && defined( MIRROR )
	if ( mirrorOn > 0.0 ) {
		vec4 mirrorPos = mirrorMatrix * vec4( vSpacePos, 1.0 );
		vec2 mirrorUv = mirrorPos.xy / mirrorPos.w;
		// 倒影裡的東西離地板多遠：貼著地板的清楚、遠的才糊，牆腳才不會抹進牆外的亮光
		vec4 mirrorHit = mirrorInverse * vec4( vec3( mirrorUv, texture2D( mirrorDepth, mirrorUv ).r ) * 2.0 - 1.0, 1.0 );
		float away = distance( mirrorHit.xyz / mirrorHit.w, vSpacePos );
		away /= away + distance( cameraPosition, vSpacePos );
		vec2 bend = inverseTransformDirection( geometryNormal, viewMatrix ).xz * away * ${MIRROR_BEND.toFixed(2)};
		vec4 reflected = textureLod( mirrorMap, mirrorUv + bend, log2( 1.0 + away * material.roughness * material.roughness * ${MIRROR_BLUR.toFixed(1)} ) );
		radiance = reflected.rgb;
		if ( reflected.a < 1.0 ) {
			vec3 ray = normalize( vSpacePos - cameraPosition ) * vec3( 1.0, -1.0, 1.0 );
			radiance += ( 1.0 - reflected.a ) * ( mirrorVR ? mirrorBackground : skyLight( ray ) );
		}
		// 倒影已使用各物件的曝光，抵銷最後整個地板再乘一次的倍率。
		radiance /= spaceLight * spaceTint;
	}
#endif
`;
  const env = swap(THREE.ShaderChunk.envmap_physical_pars_fragment,
    /vec4 envMapColor = textureCubeUV\( envMap, envMapRotation \* reflectVec, roughness \);/, `
			#ifdef PROBES
				vec4 envMapColor = vec4( probeRadiance( reflectVec, roughness ), 1.0 );
			#else
				vec4 envMapColor = textureCubeUV( envMap, envMapRotation * reflectVec, roughness );
			#endif`, 'getIBLRadiance');
  // 亮面：法線圖壓縮後，平的地方也會有一點點亂數，倒影就變成一格一格的雜點。很小的凹凸當成平的；真的凹凸和不亮的表面不變
  const bumps = swap(THREE.ShaderChunk.normal_fragment_maps, /mapN\.xy \*= normalScale;/, `mapN.xy *= normalScale;
	mapN.xy *= mix( smoothstep( ${BUMP_NOISE[0].toFixed(3)}, ${BUMP_NOISE[1].toFixed(3)}, length( mapN.xy ) ), 1.0, smoothstep( ${BUMP_GLOSS[0].toFixed(2)}, ${BUMP_GLOSS[1].toFixed(2)}, roughnessFactor ) );`, 'normalScale');
  return (chunks = { lights, env, bumps });
}

// 一個空間的材質。
//   defs：materials.json（材質名稱 → 設定，見 docs/tour-schema.md）；meta：space.json
//   textures：{ has(file), acquire(file, srgb) → Promise<Texture|null>, release(file, srgb) }，全屋共用、有引用計數
//   mirror：這台裝置要不要做地板平面反射
//   borrowProbes(空間 id) → Promise<{ textures, boxes, range }|null>：材質 extras 的 probe 用，借那個空間的反射圖
//   eye（{ position, lead, sharp, hidden }，隔壁才有）：底色先用小圖，approach() 時看得出糊才換大圖。sharp()：1 公尺遠的 1 公尺在螢幕上是幾點；
//     hidden(物件)：這裡看不到、現在不畫的（tour.json 的 hides），貼圖也先不抓
export function createSpaceMaterials({ THREE, defs, meta, textures, mirror, borrowProbes, eye: viewer = null }) {
  const range = meta.range || 8, baked = !!meta.lightmaps, probes = (meta.probes || []).slice(0, MAX_PROBES);
  const vec = (k, list) => list.map(p => new THREE.Vector3(...p[k]));
  const boxes = list => ({ probeCenter: { value: vec('center', list) }, probeMin: { value: vec('min', list) }, probeMax: { value: vec('max', list) } });
  const uniforms = {
    lightMapB: { value: null }, lightMix: { value: 0 }, spaceLight: { value: 1 }, spaceTint: { value: [1, 1, 1] },
    envMapB: { value: null }, ...boxes(probes),
    mirrorMap: { value: null }, mirrorDepth: { value: null }, mirrorMatrix: { value: new THREE.Matrix4() }, mirrorInverse: { value: new THREE.Matrix4() }, mirrorOn: { value: 0 },
    mirrorVR: { value: false }, mirrorBackground: { value: new THREE.Color() },
    skyGain: { value: 1 },
    lamps: { value: (meta.lights || []).map(p => new THREE.Vector3(...p)) },
  };
  const made = new Map();      // 名稱 → Promise<材質>
  const all = new Set(), used = [], pending = [], standIns = new Set(), waiting = [], surfaces = [];
  const follows = new Map();   // 空間 id → 那個空間的亮度：材質 extras 的 lightAs 用（大門朝外那一面跟騎樓一樣亮，不跟屋裡壓暗）
  let minor = [], soft = [];   // soft：底色現在用小圖的
  let checked = null, glanced = null;
  let light = null, env = null, gone = false, detail = null;

  async function texture(file, srgb) {
    if (!file) return null;
    used.push([file, srgb]);
    return textures.acquire(file, srgb);
  }

  // 貼圖還沒到時的替身：1×1 的平均色（壓縮時算好，寫在 materials.json 的 average）。沒有平均色就回傳 null
  function standIn(kind, average) {
    const c = kind === 'normal' ? [128, 128, 255] : average && average[kind];
    if (!c) return null;
    const t = new THREE.DataTexture(new Uint8Array([c[0], c[1], c[2], c[3] ?? 255]), 1, 1);
    if (kind === 'basecolor') t.colorSpace = THREE.SRGBColorSpace;
    t.needsUpdate = true;
    standIns.add(t);
    return t;
  }

  // 污漬、水痕：疊在牆上的薄片，幾乎全透明，平均透明度不到四分之一（紗和玻璃都高得多）。
  // 沒有底色圖就沒有透明的地方，會變成一大片實心色塊蓋住牆，所以載不到時整層不畫
  const isStain = def => !!def.basecolor && (def.average?.basecolor?.[3] ?? 255) < STAIN_ALPHA;

  // 真的貼圖到了就換上（real 裡沒有的不動），著色器相同，不會閃。載不到的繼續用平均色
  function fill(m, stand, real) {
    if (gone) return;
    for (const [slots, i] of [[['map'], 0], [['normalMap'], 1], [['aoMap', 'roughnessMap', 'metalnessMap'], 2]]) {
      if (!real[i] || !standIns.has(stand[i])) continue;
      slots.forEach(s => { if (m[s]) m[s] = real[i]; });
      stand[i].dispose();
      standIns.delete(stand[i]);
    }
    if (m.normalMap && [THREE.RGFormat, THREE.RG11_EAC_Format, THREE.RED_GREEN_RGTC2_Format].includes(m.normalMap.format)) m.needsUpdate = true;   // 雙色版的法線圖要換著色器
  }

  const hidden = o => !!(viewer && viewer.hidden && viewer.hidden(o));

  // 一種材質最多占畫面多少：從 from 往它走了 lead 公尺以後（不管面向哪裡、有沒有被擋住，寧可高估）
  function share(meshes, from, lead) {
    const [a, b, c, n] = [0, 1, 2, 3].map(() => new THREE.Vector3());
    let sum = 0;
    for (const o of meshes) {
      if (hidden(o)) continue;
      const { index, attributes: { position } } = o.geometry, count = index ? index.count : position.count, at = i => (index ? index.getX(i) : i);
      const skip = Math.ceil(count / 3 / SAMPLES);
      o.updateWorldMatrix(true, false);
      for (let i = 0; i < count; i += 3 * skip) {
        [a, b, c].forEach((v, k) => v.fromBufferAttribute(position, at(i + k)).applyMatrix4(o.matrixWorld).sub(from));
        const near = Math.min(a.length(), b.length(), c.length());
        n.copy(b).sub(a).cross(c.sub(a));
        sum += skip * n.length() / 2 / Math.max(near - lead, 0.3) ** 2;
      }
    }
    return sum / VIEW;
  }

  // 這些面的三角形攤平存起來（世界座標），加上每公尺有幾格貼圖（小圖的）。形狀不會動，算一次就好
  function patchesOf(meshes, width, height) {
    const list = [], [a, b, c] = [0, 1, 2].map(() => new THREE.Vector2());
    for (const o of meshes) {
      const { index, attributes: { position, uv } } = o.geometry, count = index ? index.count : position.count, at = i => (index ? index.getX(i) : i);
      if (!uv) continue;
      const skip = Math.ceil(count / 3 / SAMPLES), oneSide = o.material.side !== THREE.DoubleSide;
      o.updateWorldMatrix(true, false);
      for (let i = 0; i + 2 < count; i += 3 * skip) {
        const t = new THREE.Triangle(...[0, 1, 2].map(k => new THREE.Vector3().fromBufferAttribute(position, at(i + k)).applyMatrix4(o.matrixWorld))), area = t.getArea();
        if (area < 1e-8) continue;
        [a, b, c].forEach((v, k) => v.fromBufferAttribute(uv, at(i + k)));
        const texels = Math.abs((b.x - a.x) * (c.y - a.y) - (c.x - a.x) * (b.y - a.y)) / 2 * width * height;
        list.push({ o, t, area: area * skip, density: Math.sqrt(texels / area), plane: oneSide ? t.getPlane(new THREE.Plane()) : null });
      }
    }
    return list;
  }

  // 走到大圖抓得完的地方時，小圖糊得看出來的面占畫面多少。不管面向哪裡，原地轉頭才不會多抓；背對人的面看不到，不算
  function blurred(w, from, lead, sharp) {
    const image = w.m.map.image, near = new THREE.Vector3();
    w.patches ||= patchesOf(w.meshes, image.width, image.height);
    const away = new Set(w.meshes.filter(hidden));
    let sum = 0;
    for (const { o, t, area, density, plane } of w.patches) {
      if (away.has(o)) continue;
      if (plane && plane.distanceToPoint(from) < 0) continue;
      const d = Math.max(t.closestPointToPoint(from, near).distanceTo(from) - lead, 0.3);
      if (sharp / d > density * BLUR) sum += area / d ** 2;
    }
    return sum / VIEW;
  }

  // 小圖換成大圖：大圖整張到了才換，不會閃。載不到就繼續用小圖
  async function sharpen(w) {
    const real = await texture(w.file, true);
    if (gone || !real) return;
    w.m.map = real;
    used.splice(used.findIndex(([f]) => f === w.small), 1);
    textures.release(w.small, true);
  }
  function sharpenNear(all) {
    if (!soft.length) return;
    const from = viewer && viewer.position(), sharp = viewer && viewer.sharp();
    if (viewer && !all && checked && checked.count === soft.length && checked.from.distanceTo(from) < RECHECK && Math.abs(sharp / checked.sharp - 1) < 0.1) return;
    const now = soft.filter(w => !viewer || textures.has(w.file) || blurred(w, from, viewer.lead(w.bytes), sharp) >= BLURRED);
    soft = soft.filter(w => !now.includes(w));
    checked = viewer && { from: from.clone(), sharp, count: soft.length };
    now.forEach(sharpen);
  }

  // 一種材質在畫面上大約占多大：每個三角形的面積 ÷ 距離平方，畫面外的只算一成。不管遮擋，排先後用
  function onScreen(meshes, camera) {
    const eye = camera.getWorldPosition(new THREE.Vector3()), ahead = camera.getWorldDirection(new THREE.Vector3());
    const [a, b, c, c2, n] = [0, 1, 2, 3, 4].map(() => new THREE.Vector3());
    let sum = 0;
    for (const o of meshes) {
      const { index, attributes: { position } } = o.geometry, count = index ? index.count : position.count, at = i => (index ? index.getX(i) : i);
      const skip = Math.ceil(count / 3 / SAMPLES);           // 三角形太多就跳著取
      o.updateWorldMatrix(true, false);
      for (let i = 0; i < count; i += 3 * skip) {
        [a, b, c].forEach((v, k) => v.fromBufferAttribute(position, at(i + k)).applyMatrix4(o.matrixWorld));
        n.subVectors(b, a).cross(c2.subVectors(c, a));
        a.add(b).add(c).divideScalar(3).sub(eye);
        const d = Math.max(a.length(), 0.3);
        sum += skip * Math.abs(n.dot(a)) / d ** 3 * (a.dot(ahead) > 0.6 * d ? 1 : 0.1);
      }
    }
    return sum;
  }

  // 家具的貼圖：先抓底色，畫面上占得大的排前面；法線和粗糙度最後。一次抓 AT_ONCE 個，先要的才會先到
  async function showDetail(camera) {
    // 隔壁有些家具站在這裡看不到：留給 approach()，看得到的地方再抓
    const later = waiting.filter(w => w.bytes && w.meshes.every(hidden));
    minor.push(...later);
    const list = waiting.filter(w => !later.includes(w)).map(w => ({ ...w, size: onScreen(w.meshes, camera) })).sort((a, b) => b.size - a.size);
    const jobs = [...list.map(w => () => w.load([0])), ...list.map(w => () => w.load([1, 2]))];
    const lane = async () => { while (jobs.length && !gone) await jobs.shift()(); };
    await Promise.all([...pending, ...Array.from({ length: AT_ONCE }, lane)]);
  }

  // 去背的材質沒有底色圖就會變成整片方塊，和污漬一樣不畫
  const needsMap = (src, def) => src.alphaTest > 0 || isStain(def);

  // 底色只抓一次：站在門口時可能已經先抓過
  function once(load) {
    let color = null;
    return slots => {
      if (!color) { const got = load(slots); if (slots.includes(0)) color = got; return got; }
      const rest = slots.filter(i => i !== 0);
      return rest.length ? Promise.all([color, load(rest)]) : color;
    };
  }

  // later：不等貼圖，先用平均色，記在這個清單裡（waiting 或 minor）
  async function make(src, lit, later, meshes) {
    // 變色版：貼圖用 extras.texture 那個材質的，顏色乘 GLB 裡的；自己名稱的設定可以再覆蓋，但貼圖一律用指定的那組（自己名稱可能也有舊貼圖，別間在用）
    const base = src.userData.texture;
    if (base && !defs[base]) console.warn(`[space3d] ${src.name} 要用 ${base} 的貼圖，但 materials.json 沒有`);
    const from = defs[base], def = { ...from, ...defs[src.name], ...(from && { basecolor: from.basecolor, normal: from.normal, arm: from.arm, average: from.average, small: from.small }) };
    const files = [def.basecolor, def.normal, def.arm], stand = later && ['basecolor', 'normal', 'arm'].map((k, i) => (files[i] ? standIn(k, k === 'basecolor' && src.alphaTest > 0 && def.average?.basecolor ? { basecolor: [...def.average.basecolor.slice(0, 3), 0] } : def.average) : null));      // 去背的先整片不畫，貼圖到了才出現
    const ready = !stand || files.some((f, i) => f && !stand[i]);
    // 隔壁的底色先用小圖；大圖別間已經載好的直接用
    const mild = () => viewer && def.small && !textures.has(def.basecolor);
    const get = slots => Promise.all(files.map(async (f, i) => {
      if (gone || !slots.includes(i)) return null;
      if (i || !mild()) return texture(f, i === 0);
      const t = await texture(def.small, true);
      if (t && !gone) soft.push({ get m() { return mine; }, meshes, small: def.small, file: f, bytes: def.bytes || 0 });
      return t || texture(f, true);
    }));
    let mine = null;
    const [map, normalMap, arm] = ready ? await get([0, 1, 2]) : stand;
    const m = new THREE.MeshStandardMaterial({
      name: src.name, vertexColors: !!meshes[0].geometry.attributes.color,
      color: map && !base ? 0xffffff : src.color, map, normalMap, aoMap: arm, roughnessMap: arm, metalnessMap: def.metal ? arm : null,
      roughness: def.roughness ?? (arm ? 1 : src.roughness), metalness: def.metalness ?? (arm ? +!!def.metal : src.metalness),
      emissive: src.emissive, emissiveIntensity: src.emissiveIntensity, side: src.side,
      opacity: def.opacity ?? src.opacity, transparent: !!def.blend || src.transparent, alphaTest: src.alphaTest,
    });
    mine = m;
    softCut(THREE, m);
    if (ready && !map && needsMap(src, def)) m.visible = false;
    if (def.normalScale !== undefined) m.normalScale.setScalar(def.normalScale);
    // 半透明的紙、窗紗：只混色、不寫深度，後面的東西才看得到
    if (m.transparent) m.depthWrite = false;
    m.defines = { ...m.defines };
    if (lit) { m.lightMap = light; m.lightMapIntensity = range * Math.PI; }
    const lent = src.userData.probe ? await borrowProbes(src.userData.probe) : null;
    if (lent) { m.envMap = lent.textures[0]; m.envMapIntensity = lent.range || 8; m.defines.PROBES = lent.boxes.length; }
    else if (probes.length) { m.envMap = env; m.envMapIntensity = range; m.defines.PROBES = probes.length; }
    if (mirror && meta.mirror === src.name) m.defines.MIRROR = '';
    if (lit && def.relief && normalMap && meta.lights?.length) Object.assign(m.defines, { LAMPS: meta.lights.length, LAMP_AMBIENT });
    const own = lent ? { envMapB: { value: lent.textures[1] || null }, ...boxes(lent.boxes) } : {};
    if (lit && def.paper) {
      const { cover, front, most = PAPER_FRONT, leaf, base } = def.paper;
      m.defines.PAPER = '';
      own.paper = { value: [leaf.color, base.color, leaf.reflect, base.reflect, leaf.transmit, base.transmit].map(c => new THREE.Vector3(...c)) };
      own.paperLight = { value: new THREE.Vector3(cover, front, most) };
    }
    const as = src.userData.lightAs;
    if (as && !follows.has(as)) follows.set(as, { light: { value: 1 }, tint: { value: [1, 1, 1] } });
    const gain = follows.get(as) || { light: uniforms.spaceLight, tint: uniforms.spaceTint };
    m.onBeforeCompile = shader => {
      const { lights, env: envPars, bumps } = patchedChunks(THREE);
      Object.assign(shader.uniforms, uniforms, own);
      addTone(shader);
      shader.vertexShader = VERTEX_PARS + swap(shader.vertexShader, /#include <project_vertex>/, VERTEX_MAIN, 'project_vertex');
      let f = shader.fragmentShader;
      f = swap(f, /#include <envmap_common_pars_fragment>/, PROBE_PARS, 'envmap_common_pars');
      f = swap(f, /#include <normal_fragment_maps>/, bumps, 'normal_fragment_maps');
      f = swap(f, /#include <envmap_physical_pars_fragment>/, envPars, 'envmap_physical_pars');
      f = swap(f, /#include <lights_fragment_maps>/, lights, 'lights_fragment_maps');
      shader.fragmentShader = FRAGMENT_PARS + f;
      applyGain(shader, gain.light, gain.tint);
    };
    all.add(m);
    if (!ready) {
      const load = slots => get(slots).then(real => { fill(m, stand, real); if (slots.includes(0) && !real[0] && !gone && needsMap(src, def)) m.visible = false; });
      if (files.every(f => !f || textures.has(f))) pending.push(load([0, 1, 2]));      // 別間已經載好的直接用
      else later.push({ load: once(load), meshes, bytes: def.bytes || 0, quick: !!def.basecolor && (!!def.small || def.bytes <= GLANCE_BYTES) });
    }
    return m;
  }

  return {
    all, uniforms,

    // 把 root 底下的材質換成我們的（依名稱）。模型原本的材質會釋放。later：貼圖沒到就先用平均色，叫了 showDetail() 才去抓
    // eye（{ position, lead }，隔壁的外殼用）：在畫面上小到看不出來的先用平均色，approach() 時再決定
    async dress(root, later = false, eye = null) {
      const meshes = [], old = new Set(), nodes = [];
      root.traverse(o => {
        if (o.isMesh) meshes.push(o);
        if (o.userData.nearFade === true) nodes.push(o);
      });
      const fades = nodes.length ? await fadeGroups(THREE, nodes, surfaces, () => gone) : null;
      if (gone) return;
      await Promise.all(meshes.map(async o => {
        const src = o.material, lit = baked && !!o.geometry.attributes.uv1, group = fades?.get(o);
        const key = `${src.name}|${lit}` + (group ? '|fade' + group.id : '');
        old.add(src);
        if (!made.has(key)) {
          const mine = meshes.filter(x => x.material === src), bytes = defs[src.name]?.bytes;
          const tiny = eye && bytes && share(mine, eye.position(), eye.lead(bytes)) < MINOR;
          const material = make(src, lit, later ? waiting : tiny && minor, mine);
          made.set(key, group ? material.then(m => fadeMaterial(m, group)) : material);
        }
        o.material = await made.get(key);
      }));
      old.forEach(m => m.dispose());
    },

    // 走近了：外殼上原本小到看不出來的貼圖，快看得出來就去抓。eye = null：全部抓
    // 底色用小圖的，快看得出糊就換大圖。原地轉頭不會多抓
    approach(eye) {
      viewer = eye;
      sharpenNear();
      if (!minor.length) return;
      const now = minor.filter(w => !eye || share(w.meshes, eye.position(), eye.lead(w.bytes)) >= MINOR);
      minor = minor.filter(w => !now.includes(w));
      now.forEach(w => w.load([0, 1, 2]));
    },

    // 看得到的隔壁：還沒走近，先給看得出來的家具貼小圖的底色。站的位置變了才重算
    glance() {
      const from = viewer && viewer.position();
      if (!from || detail || glanced && glanced.distanceTo(from) < RECHECK) return;
      glanced = from.clone();
      for (const w of waiting) if (w.quick && !w.seen && share(w.meshes, from, 0) >= GLANCE) { w.seen = true; w.load([0]); }
    },

    // 去抓家具的貼圖；全部換好才完成。camera：現在的鏡頭，看得最明顯的先抓
    showDetail: camera => detail ||= showDetail(camera),

    // 平常那組光影圖（拉門打開）。舊的那張由這裡釋放
    setLight(t) {
      const old = light;
      light = t;
      if (!uniforms.lightMapB.value || uniforms.lightMapB.value === old) uniforms.lightMapB.value = t;
      for (const m of all) if (m.lightMap) m.lightMap = t;
      if (old) old.dispose();
    },
    // 拉門關上那組；mix：0 = 全用打開那組、1 = 全用關上那組
    setClosedLight(t) { uniforms.lightMapB.value = t; },
    get hasClosedLight() { return !!uniforms.lightMapB.value && uniforms.lightMapB.value !== light; },
    setMix(v) { uniforms.lightMix.value = this.hasClosedLight ? v : 0; },

    // 整間的亮度倍率和色偏（tour.json 的 outsideLight、viewLight）
    // levels：{ room(id), tint(id) }，每個空間現在的亮度；沒有就是 1
    setBrightness(v, tint = [1, 1, 1], levels = null) {
      uniforms.spaceLight.value = v; uniforms.spaceTint.value = tint;
      if (levels) for (const [id, g] of follows) { g.light.value = levels.room(id); g.tint.value = levels.tint(id); }
    },

    // 做好的反射圖（PMREM，順序和 meta.probes 相同）。要在 dress 之前設
    setProbes(list) { env = list[0] || null; uniforms.envMapB.value = list[1] || null; },

    dispose() {
      gone = true;
      surfaces.forEach(s => s.dispose());
      standIns.forEach(t => t.dispose());
      if (this.hasClosedLight) uniforms.lightMapB.value.dispose();
      if (light) light.dispose();
      light = uniforms.lightMapB.value = null;
      all.forEach(m => m.dispose());
      used.forEach(([file, srgb]) => textures.release(file, srgb));
    },
  };
}
