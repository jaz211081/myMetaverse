// 只給有窗外遠景的 3D 空間。主畫面與平面反射共用線性亮度，最後各自隨材質做一次 AgX。
import { SUN } from './sun.js';
import { addTone } from './tonemap.js';

export const SKY_GLSL = `
uniform float skyGain;
vec3 skyLight( vec3 dir ) {
  const vec3 sun = vec3( ${SUN.join(', ')} );
  float h = clamp( dir.y, 0.0, 1.0 );
  vec3 air = mix( vec3( 0.28, 0.79, 2.05 ), vec3( 0.045, 0.31, 1.35 ), h );
  vec3 sky = mix( vec3( 1.86, 1.72, 1.55 ), air, smoothstep( 0.0, 0.40, h ) );
  float glow = max( dot( dir, sun ), 0.0 );
  glow *= glow;
  glow *= glow;
  glow *= glow;
  float haze = glow * glow;
  return skyGain * ( sky + vec3( 0.46, 0.38, 0.26 ) * glow + vec3( 1.30, 1.10, 0.84 ) * haze * haze );
}
`;

// 全螢幕一個三角形，深度放最遠，讓已經畫過的實心物件擋住天空，透明窗紗稍後再畫。
export function createSky(THREE) {
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.Float32BufferAttribute([-1, -1, 0, 3, -1, 0, -1, 3, 0], 3));
  const material = new THREE.ShaderMaterial({
    uniforms: { skyGain: { value: 1 } },
    depthWrite: false,
    vertexShader: `
      varying vec3 direction;
      void main() {
        vec2 xy = ( position.xy + projectionMatrix[2].xy ) / vec2( projectionMatrix[0].x, projectionMatrix[1].y );
        direction = vec3( xy, -1.0 ) * mat3( viewMatrix );
        gl_Position = vec4( position.xy, 1.0, 1.0 );
      }`,
    fragmentShader: `
      varying vec3 direction;
      ${SKY_GLSL}
      void main() {
        gl_FragColor = vec4( skyLight( normalize( direction ) ), 1.0 );
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
        // 螢幕座標固定的微量雜訊，移動時不閃爍。
        float grain = fract( 52.982 * fract( dot( gl_FragCoord.xy, vec2( 0.06711056, 0.00583715 ) ) ) );
        gl_FragColor.rgb += ( grain - 0.5 ) * ( 1.6 / 255.0 );
      }`,
  });
  material.onBeforeCompile = addTone;
  const mesh = new THREE.Mesh(geometry, material);
  mesh.name = 'window-sky';
  mesh.frustumCulled = false;
  mesh.renderOrder = 10000;
  mesh.visible = false;
  return mesh;
}
