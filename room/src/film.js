// The last step of every frame: a little glow round the lights, then the same film look the still was graded with.
import * as T from 'three';
const tri = () => { const g = new T.BufferGeometry(); g.setAttribute('position', new T.BufferAttribute(new Float32Array([-1, -1, 0, 3, -1, 0, -1, 3, 0]), 3)); return g; };
const un = 'vec3 un(vec3 c){ return c/max(1.-max(c.r,max(c.g,c.b)),.004); } ';
const vs = 'varying vec2 u; void main(){ u=position.xy*.5+.5; gl_Position=vec4(position.xy,0.,1.); }';
export class Film {
  constructor(gl, look) {
    this.gl = gl; this.cam = new T.OrthographicCamera(); this.quad = new T.Mesh(tri()); this.quad.frustumCulled = false; this.scene = new T.Scene(); this.scene.add(this.quad);
    const n = look.height, c = document.createElement('canvas'); c.width = n * n; c.height = n; const x = c.getContext('2d', { willReadFrequently: true }); x.drawImage(look, 0, 0); const s = x.getImageData(0, 0, n * n, n).data, d = new Uint8Array(n * n * n * 4);
    for (let b = 0; b < n; b++) for (let g = 0; g < n; g++) for (let r = 0; r < n; r++) { const i = ((n - 1 - g) * n * n + b * n + r) * 4, o = (b * n * n + g * n + r) * 4; d[o] = s[i]; d[o + 1] = s[i + 1]; d[o + 2] = s[i + 2]; d[o + 3] = 255; }
    const t = this.lut = new T.Data3DTexture(d, n, n, n); t.minFilter = t.magFilter = T.LinearFilter; t.unpackAlignment = 1; t.needsUpdate = true;
    const mat = (u, f) => new T.ShaderMaterial({ uniforms: u, vertexShader: vs, fragmentShader: f, depthTest: false, depthWrite: false });
    this.down = mat({ t: { value: null }, px: { value: new T.Vector2() }, first: { value: 0 } }, un + 'varying vec2 u; uniform sampler2D t; uniform vec2 px; uniform float first; vec3 s(float x,float y){ vec3 c=texture2D(t,u+px*vec2(x,y)).rgb; return first>.5?min(un(c),vec3(12.)):c; } void main(){ vec3 c=s(0.,0.)*.25+(s(-1.,-1.)+s(1.,-1.)+s(-1.,1.)+s(1.,1.))*.125+(s(-2.,0.)+s(2.,0.)+s(0.,-2.)+s(0.,2.))*.0625; if(first>.5){ float m=max(c.r,max(c.g,c.b)); c*=smoothstep(1.1,3.2,m); } gl_FragColor=vec4(c,1.); }');
    this.up = mat({ t: { value: null }, b: { value: null }, px: { value: new T.Vector2() }, k: { value: .6 } }, 'varying vec2 u; uniform sampler2D t,b; uniform vec2 px; uniform float k; void main(){ vec3 c=vec3(0.); for(int x=-1;x<2;x++) for(int y=-1;y<2;y++) c+=texture2D(t,u+px*vec2(float(x),float(y))).rgb*(x==0?2.:1.)*(y==0?2.:1.)/16.; gl_FragColor=vec4(texture2D(b,u).rgb+c*k,1.); }');
    this.last = mat({ t: { value: null }, b: { value: null }, lut: { value: t }, n: { value: n }, time: { value: 0 }, dim: { value: 0 } }, `precision highp sampler3D; ${un} varying vec2 u; uniform sampler2D t,b; uniform sampler3D lut; uniform float n,time,dim;
      float h(vec2 p){ p=fract(p*vec2(443.897,441.423)); p+=dot(p,p.yx+19.19); return fract((p.x+p.y)*p.x); }
      void main(){ vec3 c=un(max(texture2D(t,u).rgb,0.))+texture2D(b,u).rgb*.055; vec3 s=clamp((log2(c/.18+1e-7)+10.)/16.5,0.,1.); c=texture(lut,(s*(n-1.)+.5)/n).rgb;
      vec2 p=u*2.-1.; c*=1.-.16*clamp(p.x*p.x*.8+p.y*p.y*.7-.35,0.,1.); c*=1.-dim; c+=(h(u*vec2(1931.,1097.)+time)-.5)*.014; gl_FragColor=vec4(c,1.); }`);
  }
  size(w, h, px, samples) {
    const W = Math.round(w * px), H = Math.round(h * px); this.free(); const o = { type: T.HalfFloatType, minFilter: T.LinearFilter, magFilter: T.LinearFilter, depthBuffer: false };
    this.main = new T.WebGLRenderTarget(W, H, { ...o, depthBuffer: true, samples }); this.a = []; this.b = []; let x = W, y = H; for (let i = 0; i < 6; i++) { x = Math.max(2, x >> 1); y = Math.max(2, y >> 1); this.a.push(new T.WebGLRenderTarget(x, y, o)); this.b.push(new T.WebGLRenderTarget(x, y, o)); }
  }
  free() { for (const r of [this.main, ...(this.a || []), ...(this.b || [])]) r && r.dispose(); }
  pass(m, to) { this.quad.material = m; this.gl.setRenderTarget(to); this.gl.render(this.scene, this.cam); }
  render(scene, camera, time) {
    const { gl } = this; gl.setRenderTarget(this.main); gl.render(scene, camera); this.finish(time);
  }
  finish(time) {
    const { a, b, down, up, last } = this; let src = this.main;
    a.forEach((r, i) => { down.uniforms.t.value = src.texture; down.uniforms.px.value.set(1 / src.width, 1 / src.height); down.uniforms.first.value = i ? 0 : 1; this.pass(down, r); src = r; });
    for (let i = a.length - 2; i >= 0; i--) { up.uniforms.t.value = src.texture; up.uniforms.b.value = a[i].texture; up.uniforms.px.value.set(1 / src.width, 1 / src.height); up.uniforms.k.value = .85; this.pass(up, b[i]); src = b[i]; }
    last.uniforms.t.value = this.main.texture; last.uniforms.b.value = src.texture; last.uniforms.time.value = time % 7; this.pass(last, null);
  }
}
