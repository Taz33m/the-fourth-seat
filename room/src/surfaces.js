// Every surface in the room. The light was worked out ahead of time, so a surface only looks up
// how bright it is and adds a reflection of the room.
import * as T from 'three';
const V = T.Vector3;
export const squeeze = 'vec3 sq(vec3 c){ c=max(c,0.); return c/(1.+max(c.r,max(c.g,c.b))); }';
export const shared = { env: { value: null }, boxEnv: { value: null }, envLod: { value: 6 }, spot: { value: 0 }, mirror: { value: null }, mirrorPV: { value: new T.Matrix4() }, clipZ: { value: -10 }, mirrorOn: { value: 0 }, K: { value: 64 } };

const common = /* glsl */`
uniform float K; uniform samplerCube env; uniform float envLod;
${squeeze}
float lum(vec3 c){ return dot(c, vec3(.2126,.7152,.0722)); }
vec3 dec(vec3 c, float top){ return (exp2(c*log2(1.+K*top))-1.)/K; }
vec2 ab(float r, float nv){ vec4 c=r*vec4(-1.,-.0275,-.572,.022)+vec4(1.,.0425,1.04,-.04); float a=min(c.x*c.x,exp2(-9.28*nv))*c.x+c.y; return vec2(-1.04,1.04)*a+c.zw; }`;
const vert = /* glsl */`
varying vec3 vP; centroid varying vec3 vN; varying vec2 vUv; varying vec3 vL; varying vec3 vRest; varying vec3 vRN;
#ifdef LIT
attribute vec3 lit;
#endif
#ifdef SUIT
attribute vec3 lit1; attribute vec4 skinIndex; attribute vec4 skinWeight; uniform mat4 bones[7]; uniform float raised;
#endif
void main(){
  vec3 p=position, n=normal; vUv=uv; vRest=position; vRN=normal; vL=vec3(1.);
  #ifdef LIT
  vL=lit;
  #endif
  #ifdef SUIT
  mat4 m=mat4(0.); for(int i=0;i<4;i++) m+=bones[int(skinIndex[i]*255.+.5)]*skinWeight[i];
  p=(m*vec4(p,1.)).xyz; n=mat3(m)*n; vL=mix(lit,lit1,clamp(raised,0.,1.));
  #endif
  vec4 w=modelMatrix*vec4(p,1.); vP=w.xyz; vN=normalize(mat3(modelMatrix)*n); gl_Position=projectionMatrix*viewMatrix*w;
}`;
const frag = /* glsl */`
varying vec3 vP; centroid varying vec3 vN; varying vec2 vUv; varying vec3 vL; varying vec3 vRest; varying vec3 vRN;
uniform vec3 base; uniform float rough, metal, coat, top, spotTop, spot, gain, clipZ, boost; uniform sampler2D map, occ, spotMap, light, weave, mirror, label; uniform mat4 mirrorPV; uniform float mirrorOn;
uniform float weaveScale, weaveValue, stripe; uniform vec3 eyes; uniform vec3 mouthA, mouthB; uniform vec3 emit;
${common}
vec3 roomDir(vec3 p, vec3 r){ // the room is a box, so a reflection can be traced to the wall it really hits
  vec3 lo=vec3(-7.45,-10.4,-.0), hi=vec3(7.45,8.6,6.7), s=1./(r+vec3(1e-5)); vec3 q=max((hi-p)*s,(lo-p)*s); float d=min(min(q.x,q.y),q.z); return p+r*d-vec3(0.,0.,1.6); }
vec3 look(vec3 d, float r){ r=clamp(r,0.,1.); return textureLod(env, d, envLod*r*(2.-r)).rgb; }
float smax(float a,float b,float k){ float h=clamp(.5-.5*(b-a)/k,0.,1.); return mix(b,a,h)+k*h*(1.-h); }
#ifdef HEAD
float crescent(vec2 p, vec2 c, float r, float th){ return smax(length(p-c)-r, -(length(p-c+vec2(0.,th))-r*1.02), .006); }
float eye(vec2 p){ vec2 q=vec2(abs(p.x),p.y), c=vec2(.160,.030);
  float happy=crescent(q,vec2(c.x,c.y-.02),.074,.052), open=length((q-c)/vec2(.80,1.))-.052, blink=max(abs(q.x-c.x)-.052,abs(q.y-c.y+.012+3.6*(q.x-c.x)*(q.x-c.x))-.007)-.004;
  return happy*eyes.x+open*eyes.y+blink*eyes.z; }
float mouth(vec2 p){ float z=p.y+.128, x=p.x;
  float grin=smax(length(vec2(x,z*1.3))-.128, z+.030-2.1*x*x, .007), smile=smax(length(vec2(x,z-.10))-.165, -(length(vec2(x,z-.135))-.172), .006), talk=length(vec2(x/1.25,z+.045))-.048,
  wide=smax(length(vec2(x,z*1.12))-.105, z+.012-x*x, .012), o=length(vec2(x/.85,z+.040))-.046, flat_=max(abs(x)-.062,abs(z+.03)-.010)-.004;
  return grin*mouthA.x+smile*mouthA.y+talk*mouthA.z+wide*mouthB.x+o*mouthB.y+flat_*mouthB.z; }
#endif
#ifdef WEAVE
float cloth(vec3 p, vec3 n){ vec3 w=pow(abs(n),vec3(4.)); w/=w.x+w.y+w.z; p*=weaveScale; return pow(texture2D(weave,p.yz).r,2.2)*w.x+pow(texture2D(weave,p.xz).r,2.2)*w.y+pow(texture2D(weave,p.xy).r,2.2)*w.z; }
#endif
void main(){
  if(vP.z<clipZ) discard;
  vec3 N=normalize(vN), V=normalize(cameraPosition-vP); 
  #ifdef TWO
  if(!gl_FrontFacing) N=-N;
  #endif
  vec3 alb=base, col=vec3(0.), li=vec3(0.); float r=rough, oc=1.;
  #ifdef BAKED
    vec3 b=dec(texture2D(map,vUv).rgb,top); 
    #ifdef SPOT
    b+=dec(texture2D(spotMap,vUv).rgb,spotTop)*spot;
    #endif
    float o=texture2D(occ,vUv).r; oc=clamp(o*o*1.6/.32,0.,1.25); col=b*(1.-metal);
    #ifdef STONE
      float s=lum(b)/max(o*o*1.6,.02); r=clamp(rough+(.45-s)*.5,.09,.30);
    #endif
  #elif defined(PHOTO)
    col=dec(texture2D(map,vUv).rgb,top)*vL.r; oc=0.;
  #elif defined(FLAT)
    li=(exp2(vL*log2(1.+K*4.))-1.)/K; col=li; oc=clamp(lum(li)*3.,0.,1.);
  #elif defined(SUIT)
    li=(exp2(vL*log2(1.+K*6.))-1.)/K;
    #ifdef WEAVE
      float h=cloth(vRest,vRN), f=mix(.45,1.5,clamp(h/.35,0.,1.))*weaveValue; alb*=f;
      vec3 dx=dFdx(vP), dy=dFdy(vP); float hx=dFdx(h), hy=dFdy(h); vec3 g=cross(dy,N)*hx+cross(N,dx)*hy; float dt=dot(dx,cross(dy,N)); N=normalize(abs(dt)*N-sign(dt)*g*.0009*boost);
      #ifdef STRIPE
        float q=abs(mod(vRest.x,stripe*2.)-stripe), a=fwidth(vRest.x)*.8+1e-5; alb=mix(alb,vec3(.55,.60,.72),.55*(1.-smoothstep(.0011-a,.0011+a,q))*min(1.,.0022/a));
      #endif
    #endif
    col=alb*li; float nv0=max(dot(N,V),0.); oc=clamp(lum(li)/.32,0.,1.); 
    #ifdef WEAVE
      col+=li*pow(1.-nv0,4.)*.10*mix(vec3(1.),base*4.,.4);
    #endif
  #elif defined(HEAD) || defined(PROBE)
    vec2 e=vec2(atan(N.x,N.y)/6.2831853+.5, asin(clamp(N.z,-1.,1.))/3.14159265+.5); li=texture2D(light,e).rgb*gain; 
    #ifdef LABEL
      vec4 t=texture2D(label,vUv); alb=t.rgb;
    #endif
    li+=vec3(1.,.8,.52)*boost*max(N.z*.6+.5,0.); col=alb*li; oc=clamp(lum(li)/.32,0.,1.);
  #else
    li=vec3(gain); oc=gain; 
  #endif
  float nv=max(dot(N,V),.06); vec3 R=reflect(-V,N); vec3 D=R;
  #ifdef INROOM
    D=roomDir(vP,R);
  #endif
  vec3 F0=mix(vec3(.04),base,metal); vec2 e2=ab(r,nv); vec3 sp=look(D,r);
  float cr=max(.1,r*.35);
  #ifdef MIRROR
    if(mirrorOn>.5 && N.z>.95){ vec4 q=mirrorPV*vec4(vP,1.); vec2 u=q.xy/q.w*.5+.5; vec4 m=textureLod(mirror,u,2.0+r*5.); vec4 m2=textureLod(mirror,u,1.2); m.rgb/=max(1.-max(m.r,max(m.g,m.b)),.1); m2.rgb/=max(1.-max(m2.r,max(m2.g,m2.b)),.1); sp=sp*(1.-clamp(m.a,0.,1.))+m.rgb; col+=m2.rgb*coat*(.04*ab(cr,nv).x+ab(cr,nv).y)*oc; }
  #endif
  col+=sp*(F0*e2.x+e2.y)*oc;
  if(coat>0.){ vec2 c2=ab(cr,nv); col+=look(D,cr)*coat*(.04*c2.x+c2.y)*oc; }
  #ifdef BAKED
    if(N.z>.8){ // low sun glancing off the floor and the table, wherever the stored light says the sun gets in
      vec3 L=normalize(vec3(3.3,10.,3.)), H=normalize(L+V); float lit=smoothstep(.60,.95,o*o*1.6), nh=max(dot(N,H),0.), nl=max(dot(N,L),0.), f=pow(1.-max(dot(H,V),0.),5.); 
      float a=max(r*r,.012), q=nh*nh*(a*a-1.)+1., d=a*a/(3.14159*q*q), k=a*.5, g=1./((nl*(1.-k)+k)*(nv*(1.-k)+k)*4.); vec3 sun=vec3(1.,.58,.29)*10.*nl*lit;
      col+=min(sun*d*g*(F0+(1.-F0)*f),vec3(6.)); if(coat>0.){ float a2=max(cr*cr,.012), q2=nh*nh*(a2*a2-1.)+1.; col+=min(sun*a2*a2/(3.14159*q2*q2)*g*coat*(.04+.96*f),vec3(4.)); }
      #ifdef SOFT
        col+=(sun*.05+look(R,.95)*.22)*pow(1.-nv,2.);
      #endif
    }
  #endif
  #ifdef HEAD
    { float d=min(eye(vRest.xz),mouth(vRest.xz)), a=clamp(fwidth(d)*.75,1e-5,.02); d+=vRest.y<-.05?0.:1.; col=mix(col,vec3(2.2,2.167,2.09)+.35*li,1.-smoothstep(-a,a,d)); }
  #endif
  gl_FragColor=vec4(sq(col+emit),1.);
}`;
const black = new T.DataTexture(new Uint8Array([0, 0, 0, 255]), 1, 1); black.needsUpdate = true;
export function surface(o = {}) {
  const m = new T.ShaderMaterial({ vertexShader: vert, fragmentShader: frag, side: o.two ? T.DoubleSide : T.FrontSide, defines: { ...Object.fromEntries((o.is || []).map(k => [k, ''])) } });
  if (o.two) m.defines.TWO = '';
  const u = { base: new V(1, 1, 1), rough: .5, metal: 0, coat: 0, top: 1, spotTop: 1, gain: 1, boost: 0, weaveScale: 1, weaveValue: 1, stripe: .0135, map: black, occ: black, spotMap: black, light: black, weave: black, label: black, eyes: new V(1, 0, 0), mouthA: new V(0, 1, 0), mouthB: new V(), emit: new V(), raised: 0, bones: null };
  for (const k in u) if (!(k === 'bones' && !o.bones)) m.uniforms[k] = { value: o[k] !== undefined ? (Array.isArray(o[k]) && k !== 'bones' ? new V(...o[k]) : o[k]) : u[k] };
  Object.assign(m.uniforms, { K: shared.K, env: o.boxEnv ? shared.boxEnv : shared.env, envLod: shared.envLod, spot: shared.spot, mirror: shared.mirror, mirrorPV: shared.mirrorPV, mirrorOn: shared.mirrorOn, clipZ: shared.clipZ });
  return m;
}
export const plainLight = (rgb) => new T.ShaderMaterial({ uniforms: { c: { value: new V(...rgb) }, clipZ: shared.clipZ }, vertexShader: 'varying vec3 q; void main(){ vec4 w=modelMatrix*vec4(position,1.); q=w.xyz; gl_Position=projectionMatrix*viewMatrix*w; }', fragmentShader: squeeze + 'uniform vec3 c; uniform float clipZ; varying vec3 q; void main(){ if(q.z<clipZ) discard; gl_FragColor=vec4(sq(c),1.); }', side: T.DoubleSide });

// Manhattan: a photograph looked up by the direction you look in, so it behaves like a far-off city from every spot in the room
export function skyline(tex) {
  return new T.ShaderMaterial({ uniforms: { t: { value: tex } }, side: T.DoubleSide, vertexShader: 'varying vec3 q; void main(){ q=position; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }', fragmentShader: /* glsl */`${squeeze}
    varying vec3 q; uniform sampler2D t; const float D=.01745329;
    void main(){ vec3 d=normalize(q-cameraPosition); float az=atan(d.x,d.y), el=atan(d.z,length(d.xy)), w=31.*D*1.5, r=step(0.,q.x);
      vec2 u=vec2(mix((az+17.5*D)/w+.49,(az-17.5*D)/w+.765,r), el/(31.*D)+1.-.355); vec3 c=texture2D(t,u).rgb; c=pow(c,vec3(2.2)); float m=max(c.r,max(c.g,c.b)); c=max(m-(m-c)*1.18,0.)*1.15; gl_FragColor=vec4(sq(c),1.); }` });
}
export function envMaker(tex, top) {
  return new T.ShaderMaterial({ side: T.BackSide, depthWrite: false, uniforms: { t: { value: tex }, top: { value: top }, K: shared.K }, vertexShader: 'varying vec3 d; void main(){ d=position; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }', fragmentShader: 'varying vec3 d; uniform sampler2D t; uniform float top,K; void main(){ vec3 n=normalize(d); vec2 u=vec2(atan(n.x,n.y)/6.2831853+.5, asin(n.z)/3.14159265+.5); gl_FragColor=vec4((exp2(textureLod(t,u,0.).rgb*log2(1.+K*top))-1.)/K,1.); }' });
}
