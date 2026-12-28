/* Mundos 3D programados. Cada fotograma depende solo de su instante: el resultado es siempre idéntico y exacto. */
import * as T from "./three.min.js";

export const MUNDOS={oceano:"Mar con barco",fondo_marino:"Fondo del mar",globo:"Globo terráqueo",montanas:"Montañas",
  ciudad:"Ciudad",espacio:"Espacio",particulas:"Partículas abstractas"};

const V3=(x,y,z)=>new T.Vector3(x,y,z),C=x=>new T.Color(x),{sin,cos,PI,sqrt,exp,min,max,floor}=Math;
const mezcla=(a,b,x)=>a+(b-a)*x,suave=(a,b,x)=>{x=min(1,max(0,(x-a)/(b-a)));return x*x*(3-2*x)};
function azar(s){return()=>{s=s+0x6D2B79F5|0;let t=Math.imul(s^s>>>15,1|s);t=t+Math.imul(t^t>>>7,61|t)^t;return((t^t>>>14)>>>0)/4294967296}}

const RUIDO=`
float h2(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
float ru(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h2(i),h2(i+vec2(1,0)),f.x),mix(h2(i+vec2(0,1)),h2(i+1.),f.x),f.y);}
float fbm(vec2 p){float a=.5,s=0.;for(int i=0;i<5;i++){s+=a*ru(p);p=mat2(.8,.6,-.6,.8)*p*2.03+7.1;a*=.5;}return s;}`;
const FIN=`
#include <tonemapping_fragment>
#include <colorspace_fragment>`;

/* Las mismas cuentas de ruido en JS, para apoyar objetos sobre el terreno. */
const fr=x=>x-floor(x);
function h2(x,y){x=fr(x*123.34);y=fr(y*456.21);const d=x*(x+45.32)+y*(y+45.32);return fr((x+d)*(y+d))}
function ru(x,y){const i=floor(x),j=floor(y);let f=x-i,g=y-j;f=f*f*(3-2*f);g=g*g*(3-2*g);
  return mezcla(mezcla(h2(i,j),h2(i+1,j),f),mezcla(h2(i,j+1),h2(i+1,j+1),f),g)}
function fbm(x,y){let a=.5,s=0;for(let i=0;i<5;i++){s+=a*ru(x,y);[x,y]=[(.8*x-.6*y)*2.03+7.1,(.6*x+.8*y)*2.03+7.1];a*=.5}return s}

/* ---------- cielo, compartido por el horizonte y por los reflejos del agua ---------- */
const HORAS={
  noche:{cen:"#01030a",hor:"#0c1c33",sol:"#cfe0ff",dir:[-.25,.3,-1],luz:1.1,amb:.35,est:1,nub:.35,disco:1.4,exp:1.25},
  atardecer:{cen:"#16305f",hor:"#d98a5c",sol:"#ffb066",dir:[.22,.1,-1],luz:2.4,amb:.7,est:.12,nub:.7,disco:5,exp:1},
  dia:{cen:"#1c5fae",hor:"#b9d6ea",sol:"#fff3da",dir:[.5,.75,-.8],luz:3,amb:1.5,est:0,nub:.6,disco:8,exp:.9},
  tormenta:{cen:"#070b11",hor:"#2b3641",sol:"#8fa3b8",dir:[-.3,.5,-1],luz:.8,amb:.6,est:0,nub:1,disco:0,exp:1.25}};
function cielo(p,defecto){
  const h=HORAS[p.tormenta?"tormenta":p.hora]||HORAS[defecto];
  return{h,u:{cen:{value:C(h.cen)},hor:{value:C(h.hor)},colSol:{value:C(h.sol)},sol:{value:V3(...h.dir).normalize()},
    est:{value:h.est},nub:{value:h.nub},disco:{value:h.disco},t:{value:0},rayo:{value:0}}}}
const CIELO=RUIDO+`
uniform vec3 cen,hor,colSol,sol;uniform float est,nub,disco,t,rayo;
vec3 cielo(vec3 d,float fino){
  float y=max(d.y,0.);float s=max(dot(d,sol),0.);
  vec3 c=mix(hor,cen,pow(min(y*1.6,1.),.55));
  c+=colSol*(pow(s,6.)*.10+pow(s,60.)*.25)*min(1.,.25+disco*.2);
  c+=colSol*smoothstep(.99965,.9998,s)*disco*fino;
  if(est>0.){vec2 q=vec2(atan(d.x,-d.z),asin(clamp(d.y,-1.,1.)))*170.;vec2 i=floor(q);float e=h2(i);
    vec2 o=vec2(h2(i+3.1),h2(i+9.7))*.6+.2;c+=est*fino*step(.965,e)*smoothstep(.16,.0,length(fract(q)-o))*(.3+fract(e*91.)*1.1)*smoothstep(.02,.2,y);}
  vec2 q=d.xz/(d.y+.16);float n=fbm(q*1.15+vec2(t*.012,t*.004));n=smoothstep(.42,.85,n+(nub-.5)*.3)*nub*smoothstep(.0,.14,y);
  vec3 cn=mix(hor*.75+cen*.3,hor+colSol*(.12+pow(s,8.)*.8),fbm(q*2.3+4.));
  c=mix(c,cn,n*.8);return c+rayo*vec3(.6,.7,1.)*(.12+n*.6);}`;
function boveda(u){
  const m=new T.Mesh(new T.SphereGeometry(4000,32,24),new T.ShaderMaterial({uniforms:u,side:T.BackSide,depthWrite:false,
    vertexShader:"varying vec3 d;void main(){d=position;gl_Position=projectionMatrix*vec4(mat3(viewMatrix)*position,1.);}",
    fragmentShader:CIELO+"varying vec3 d;void main(){gl_FragColor=vec4(cielo(normalize(d),1.),1.);"+FIN+"}"}));
  m.frustumCulled=false;m.renderOrder=-10;return m}
function luces(escena,h){
  const s=new T.DirectionalLight(h.sol,h.luz);s.position.set(...h.dir).multiplyScalar(100);
  escena.add(s,new T.HemisphereLight(C(h.hor).lerp(C("#ffffff"),.25),C(h.cen).multiplyScalar(.5),h.amb));return s}

/* ---------- agua ---------- */
const OCT=n=>`vec3 olas(vec2 p){float k=.045,a=alto;vec3 r=vec3(0);for(int i=0;i<${n};i++){float g=sin(float(i)*78.233)*1.25;vec2 d=vec2(cos(g),sin(g));
 float x=dot(d,p)*k+t*sqrt(9.8*k)*.8+float(i)*1.7;float e=a*exp(sin(x)-1.);r.x+=e;r.yz+=e*cos(x)*k*d;k*=1.34;a*=.755;}return r;}`;
function olas(x,z,t,alto,n=7){let k=.045,a=alto,h=0,dx=0,dz=0;for(let i=0;i<n;i++){const g=sin(i*78.233)*1.25,c=cos(g),s=sin(g),
  f=(c*x+s*z)*k+t*sqrt(9.8*k)*.8+i*1.7,e=a*exp(sin(f)-1);h+=e;dx+=e*cos(f)*k*c;dz+=e*cos(f)*k*s;k*=1.34;a*=.755}return[h,dx,dz]}
function agua(u,{alto=1.6,hondo="#04222e",turbio=0,lado=1600}={}){
  const g=new T.PlaneGeometry(2,2,300,300),q=g.attributes.position;
  for(let i=0;i<q.count;i++){const x=q.getX(i),y=q.getY(i);q.setXYZ(i,Math.sign(x)*Math.abs(x)**2.6*lado,0,Math.sign(y)*Math.abs(y)**2.6*lado)}
  const m=new T.Mesh(g,new T.ShaderMaterial({side:T.DoubleSide,uniforms:{...u,alto:{value:alto},hondo:{value:C(hondo)},turbio:{value:turbio}},
    vertexShader:"uniform float t,alto;varying vec3 w;"+OCT(7)+"void main(){vec4 p=modelMatrix*vec4(position,1.);float l=length(p.xz-cameraPosition.xz);p.y+=olas(p.xz).x*smoothstep(900.,150.,l);w=p.xyz;gl_Position=projectionMatrix*viewMatrix*p;}",
    fragmentShader:CIELO+"uniform float alto,turbio;uniform vec3 hondo;varying vec3 w;"+OCT(17)+`
void main(){vec3 v=cameraPosition-w;float l=length(v);v/=l;vec3 o=olas(w.xz);vec2 mic=vec2(ru(w.xz*3.+t*.9)-.5,ru(w.zx*3.4-t*.8)-.5)*.09;
 float lej=exp(-l*.0035);vec3 n=normalize(vec3(-o.y*(.25+.75*lej)-mic.x*lej,1.,-o.z*(.25+.75*lej)-mic.y*lej));
 float fr=.02+.98*pow(1.-max(dot(n,v),0.),5.);vec3 r=reflect(-v,n);r.y=abs(r.y)+.01;r=normalize(r);
 vec3 bajo=hondo*(.55+.5*hor+rayo)+hondo*max(0.,o.x/alto-1.7)*.8;
 vec3 c=mix(bajo,cielo(r,0.),min(1.,fr)*(1.-turbio*.45));
 float s=max(dot(r,sol),0.);c+=colSol*(pow(s,420.)*9.+pow(s,60.)*.35)*min(1.,disco*.4)*(1.-turbio*.6);
 float cr=smoothstep(2.65,3.4,o.x/alto+fbm(w.xz*.9+t*.2)*.6)*smoothstep(.15,.6,fbm(w.xz*5.5-t*.3));
 c=mix(c,(hor*.8+colSol*.18+.04)*.9,cr*.4*lej*smoothstep(2.4,7.,alto));
 c=mix(c,cielo(normalize(vec3(-v.x,.015,-v.z)),0.),1.-exp(-l*l*1.6e-6));gl_FragColor=vec4(c,1.);`+FIN+"}"}));
  m.frustumCulled=false;return m}

/* ---------- puntos: nieve marina, lluvia, chispas ---------- */
function puntos(n,R,f,{color="#ffffff",tam=6,op=.6,suma=true}={}){
  const g=new T.BufferGeometry(),p=new Float32Array(n*3),s=new Float32Array(n);
  for(let i=0;i<n;i++){f(i,p,i*3);s[i]=.35+R()*R()*1.4}
  g.setAttribute("position",new T.BufferAttribute(p,3));g.setAttribute("s",new T.BufferAttribute(s,1));
  const m=new T.Points(g,new T.ShaderMaterial({transparent:true,depthWrite:false,blending:suma?T.AdditiveBlending:T.NormalBlending,
    uniforms:{col:{value:C(color)},tam:{value:tam},op:{value:op},px:{value:1}},
    vertexShader:"attribute float s;uniform float tam,px;varying float a;void main(){vec4 v=modelViewMatrix*vec4(position,1.);gl_Position=projectionMatrix*v;float z=tam*s*px/max(.1,-v.z);a=min(1.,z*z/2.)*smoothstep(.4,2.5,-v.z);gl_PointSize=clamp(z,1.5,px*.05);}",
    fragmentShader:"uniform vec3 col;uniform float op;varying float a;void main(){float d=length(gl_PointCoord-.5)*2.;gl_FragColor=vec4(col,op*a*pow(max(0.,1.-d),1.6));"+FIN+"}"}));
  m.frustumCulled=false;return m}
function lluvia(R,n=5000){
  const g=new T.BufferGeometry(),p=new Float32Array(n*6),b=[];
  for(let i=0;i<n;i++)b.push([(R()-.5)*90,R()*50,(R()-.5)*90,.7+R()*.6]);
  g.setAttribute("position",new T.BufferAttribute(p,3));
  const m=new T.LineSegments(g,new T.LineBasicMaterial({color:"#a9bccd",transparent:true,opacity:.2,depthWrite:false}));m.frustumCulled=false;
  m.paso=(t,c)=>{for(let i=0;i<n;i++){const[x,y,z,v]=b[i],k=((y-t*42*v)%50+50)%50-22,j=i*6;
    p[j]=c.x+x+k*.08;p[j+1]=c.y+k;p[j+2]=c.z+z;p[j+3]=p[j]+.09;p[j+4]=p[j+1]+1.15*v;p[j+5]=p[j+2]}g.attributes.position.needsUpdate=true};
  return m}
let _halo;
function halo(color,tam,op=1){
  if(!_halo){const c=document.createElement("canvas");c.width=c.height=128;const x=c.getContext("2d"),g=x.createRadialGradient(64,64,0,64,64,64);
    g.addColorStop(0,"#fff");g.addColorStop(.12,"rgba(255,255,255,.55)");g.addColorStop(.4,"rgba(255,255,255,.12)");g.addColorStop(1,"rgba(255,255,255,0)");
    x.fillStyle=g;x.fillRect(0,0,128,128);_halo=new T.CanvasTexture(c)}
  const s=new T.Sprite(new T.SpriteMaterial({map:_halo,color,transparent:true,opacity:op,blending:T.AdditiveBlending,depthWrite:false,fog:false}));
  s.scale.setScalar(tam);return s}
const rayos=(R,dur)=>{const l=[];for(let x=1+R()*2;x<dur;x+=2.5+R()*4)l.push(x);
  return t=>l.reduce((s,x)=>{const d=t-x;return d<0||d>.6?s:s+exp(-d*9)*(.6+.4*sin(d*70))},0)};

/* ---------- objetos ---------- */
const mat=(color,r=.7,m=0,ex={})=>new T.MeshStandardMaterial({color,roughness:r,metalness:m,...ex});
const caja=(w,h,d,m,x,y,z)=>{const o=new T.Mesh(new T.BoxGeometry(w,h,d),m);o.position.set(x,y,z);return o};
function carguero(R){
  const g=new T.Group(),f=new T.Shape(),L=62,B=9;
  f.moveTo(-L,-B);f.lineTo(L*.72,-B);f.quadraticCurveTo(L*.95,-B*.7,L*1.12,0);f.quadraticCurveTo(L*.95,B*.7,L*.72,B);f.lineTo(-L,B);f.closePath();
  const casco=(h,m,y)=>{const o=new T.Mesh(new T.ExtrudeGeometry(f,{depth:h,bevelEnabled:false,curveSegments:16}),m);o.rotation.x=-PI/2;o.position.y=y;return o};
  g.add(casco(4,mat("#5e1713",.8),-4),casco(8,mat("#14212f",.55,.2),0),casco(.35,mat("#cfd3d6",.8),8));
  const col=["#8f2f24","#1f5a7d","#c08a2e","#3d6b4a","#8a8f94","#b4552a","#2b3f66"],q=new T.InstancedMesh(new T.BoxGeometry(11.6,2.5,2.35),mat("#ffffff",.75,.1),900);
  let n=0;const M=new T.Matrix4();
  for(let i=0;i<7;i++)for(let j=0;j<7;j++){const a=3+floor(R()*3.4);for(let k=0;k<a;k++){M.setPosition(-30+i*12.4,9.7+k*2.6,(j-3)*2.45);q.setMatrixAt(n,M);q.setColorAt(n++,C(col[floor(R()*7)]).multiplyScalar(.7+R()*.5))}}
  q.count=n;g.add(q);
  const bl=mat("#dfe3e6",.6),lu=new T.MeshBasicMaterial({color:C("#ffd9a0").multiplyScalar(2.2)});
  g.add(caja(9,17,15,bl,-47,16,0),caja(7,3,19,bl,-46,25.5,0),caja(.3,1.1,16.5,lu,-42.4,25.8,0),caja(5,8,5,mat("#1d3550"),-55,21,0),caja(.5,9,.5,bl,-47,31,0));
  for(let i=0;i<4;i++)for(let j=0;j<6;j++)if(R()>.3)g.add(caja(.2,.7,1,lu,-42.4,11+i*3.3,-6+j*2.4));
  for(const[x,y,z,c,s]of[[-47,36,0,"#ffffff",16],[66,14,0,"#fff1d0",12],[-46,27,9.6,"#46ff7d",9],[-46,27,-9.6,"#ff4a3a",9],[-41,22,0,"#ffc67a",26]]){const h=halo(c,s,.75);h.position.set(x,y,z);g.add(h)}
  return g}
function ancla(){
  const g=new T.Group(),m=mat("#6b5a4a",.85,.55),t=(r,a,b,x,y,rz=0)=>{const o=new T.Mesh(new T.CylinderGeometry(a,b,r,14),m);o.position.set(x,y,0);o.rotation.z=rz;g.add(o);return o};
  t(5.6,.26,.36,0,3.2);const ar=new T.Mesh(new T.TorusGeometry(.62,.16,10,28),m);ar.position.y=6.5;g.add(ar);t(3.4,.17,.17,0,5.3,PI/2);
  const br=new T.Mesh(new T.TorusGeometry(2.7,.33,12,40,PI*.86),m);br.rotation.z=PI*1.07;br.position.y=3.05;g.add(br);
  for(const s of[-1,1]){const u=new T.Mesh(new T.ConeGeometry(.85,2,4),m);u.scale.z=.4;u.position.set(s*2.65,2.75,0);u.rotation.z=-s*.25;g.add(u)}
  return g}

/* ---------- mundos ---------- */
const M={
oceano({R,p,alto,dur}){
  const e=new T.Scene(),c=new T.PerspectiveCamera(alto?52:36,1,.5,6000),{h,u}=cielo(p,"noche"),ola=p.tormenta?7:2.4;
  e.add(boveda(u),agua(u,{alto:ola,hondo:p.hora=="dia"?"#063a4f":"#04202c"}));luces(e,h);const re=new T.DirectionalLight(C(h.hor).lerp(C("#ffffff"),.45),h.luz*.9);re.position.set(-40,45,90);e.add(re);
  const b=p.barco===false?null:carguero(R);if(b)e.add(b);
  const ll=p.tormenta&&lluvia(R),ray=p.tormenta?rayos(R,dur):()=>0;if(ll)e.add(ll);
  return{e,c,exp:h.exp,paso(t,x){u.t.value=t;u.rayo.value=ray(t);
    const g=alto?mezcla(.98,.72,x):mezcla(-.5,-.12,x),d=mezcla(205,165,x)*(alto?1.2:1);
    if(b){const[y,dx,dz]=olas(0,0,t,ola,3);b.position.set(t*1.2-dur*.6,y-1.6+ola*.3,0);b.rotation.set(dz*.35+sin(t*.55)*.012,0,dx*.35+sin(t*.42)*.008);
      c.position.set(sin(g)*d+30,mezcla(17,27,x)+ola*.6,cos(g)*d);c.lookAt(8,alto?20:15,0)}
    else{c.position.set(0,9+ola*.5+sin(t*.5)*.4,-t*3);c.lookAt(sin(t*.1)*6,9,-t*3-100)}
    ll?.paso(t,c.position)}}},

fondo_marino({R,p,alto,dur}){
  const e=new T.Scene(),c=new T.PerspectiveCamera(alto?62:46,1,.1,300),bg="#021521";
  e.background=C(bg);e.fog=new T.FogExp2(bg,.024);
  const H=(x,z)=>(fbm(x*.045+9,z*.045+3)-.5)*9+(ru(x*.7,z*.7)-.5)*.35,g=new T.PlaneGeometry(200,200,320,320);g.rotateX(-PI/2);
  const q=g.attributes.position,k=new Float32Array(q.count*3);
  for(let i=0;i<q.count;i++){const x=q.getX(i),z=q.getZ(i);q.setY(i,H(x,z));const s=.45+ru(x*2.6,z*2.6)*.35+ru(x*9,z*9)*.25;k.set([s*.2,s*.165,s*.115],i*3)}
  g.computeVertexNormals();g.setAttribute("color",new T.BufferAttribute(k,3));
  e.add(new T.Mesh(g,mat("#ffffff",1,0,{vertexColors:true})),new T.HemisphereLight("#2f86a8","#03131c",.85));
  const rg=new T.DodecahedronGeometry(1,1),rp=rg.attributes.position;for(let i=0;i<rp.count;i++){const s=.75+h2(rp.getX(i)*7,rp.getY(i)*5+rp.getZ(i))*.4;rp.setXYZ(i,rp.getX(i)*s,rp.getY(i)*s,rp.getZ(i)*s)}rg.computeVertexNormals();
  const ro=new T.InstancedMesh(rg,mat("#4d4a42",1),260),o=new T.Object3D();
  for(let i=0;i<260;i++){const x=(R()-.5)*120,z=(R()-.5)*120,s=.15+R()**4*2.6;o.position.set(x,H(x,z)+s*.15,z);o.rotation.set(R()*6,R()*6,R()*6);o.scale.set(s,s*.7,s);const dz=z-4*sin(x*.06);if(dz>-2.6&&dz<15)o.scale.setScalar(.12);o.updateMatrix();ro.setMatrixAt(i,o.matrix)}e.add(ro);
  if(p.cable!==false){const l=[];for(let x=-95;x<=95;x+=1.5){const z=4*sin(x*.06);l.push(V3(x,H(x,z)+.2,z))}
    e.add(new T.Mesh(new T.TubeGeometry(new T.CatmullRomCurve3(l),900,.3,12),mat("#17191b",.38,.35)));
    for(let x=-88;x<92;x+=11){const z=4*sin(x*.06),a=new T.Mesh(new T.CylinderGeometry(.42,.42,1.1,16),mat("#d9971c",.5,.2));a.position.set(x,H(x,z)+.2,z);a.rotation.set(0,-.24*cos(x*.06),PI/2);e.add(a)}}
  const an=p.ancla&&ancla();if(an){an.scale.setScalar(.82);e.add(an)}
  const f=new T.SpotLight("#d8f1ff",300,70,.5,.75,1.7);e.add(f,f.target);
  const n=puntos(3500,R,(i,a,j)=>{a[j]=(R()-.5)*90;a[j+1]=R()*24-3;a[j+2]=(R()-.5)*50},{color:"#bfe6f2",tam:.07,op:.55});e.add(n);
  const az=puntos(26,R,(i,a,j)=>{a[j]=(R()-.5)*90;a[j+1]=14+R()*8;a[j+2]=-22-R()*22},{color:"#1d7ea3",tam:26,op:.05});e.add(az);
  return{e,c,exp:1.35,pts:[n,az],paso(t,x){
    const X=mezcla(-.5,.5,x)*min(34,dur*2.6),z=4*sin(X*.06);
    c.position.set(X-7,H(X-7,z+8)+3.1+sin(t*.6)*.15,z+(alto?9.5:8.2));c.lookAt(X+3.5,H(X+3.5,z)+(an?2.2:.7),z-1);
    f.position.copy(c.position).add(V3(-1,3.2,.5));f.target.position.set(X+3+sin(t*.5)*1.4,H(X+3,z),z-.5);
    if(an){const ax=min(34,dur*2.6)*.18+3,y=H(ax,1),k=suave(0,.62,x),ch=1-k;an.position.set(ax,y-.5+ch*13,-.6);an.rotation.set(.15+ch*.2*sin(t*1.3),.5,.32*k+ch*.18*sin(t*1.1))}
    n.position.set(X+sin(t*.2)*1.2,-t*.12,sin(t*.13));az.position.y=sin(t*.2)}}},

async globo({R,p,alto,tex}){
  const e=new T.Scene(),c=new T.PerspectiveCamera(alto?46:36,1,.05,200),[dia,noche]=await Promise.all([tex("tierra_dia.jpg"),tex("tierra_noche.jpg")]);
  const xyz=(la,lo,r=1)=>{const f=(90-la)*PI/180,g=(lo+180)*PI/180;return V3(-r*sin(f)*cos(g),r*cos(f),r*sin(f)*sin(g))};
  const pares=l=>Array.isArray(l)?l.filter(x=>Array.isArray(x)&&x.length>=2&&x.every(Number.isFinite)):[],lug=pares(p.lugares).slice(0,12),ru_=(Array.isArray(p.rutas)?p.rutas:[]).map(pares).filter(r=>r.length>1).slice(0,12);
  const foco=lug[0]||ru_[0]?.[0]||[-5.2,-80.6],fin=ru_[0]?.at(-1)||foco,sol={value:V3()};
  const tierra=new T.Mesh(new T.SphereGeometry(1,160,100),new T.ShaderMaterial({uniforms:{dia:{value:dia},noche:{value:noche},sol,de:{value:p.hora=="dia"?1:0}},
    vertexShader:"varying vec2 q;varying vec3 n,w;void main(){q=uv;n=normalize(mat3(modelMatrix)*normal);w=(modelMatrix*vec4(position,1.)).xyz;gl_Position=projectionMatrix*viewMatrix*vec4(w,1.);}",
    fragmentShader:`uniform sampler2D dia,noche;uniform vec3 sol;uniform float de;varying vec2 q;varying vec3 n,w;void main(){vec3 N=normalize(n),v=normalize(cameraPosition-w);float l=dot(N,sol),d=smoothstep(-.12,.35,l);
 vec3 a=texture2D(dia,q).rgb,b=texture2D(noche,q).rgb;float mar=smoothstep(.02,.12,a.b-a.r);
 vec3 c=a*(max(l,0.)*2.1+.02)+pow(b,vec3(1.35))*vec3(3.4,2.5,1.5)*(1.-d)+a*vec3(.05,.08,.14)*(1.-d);
 c+=mar*pow(max(dot(reflect(-sol,N),v),0.),28.)*vec3(1.,.85,.6)*.5*d;float r=pow(1.-max(dot(N,v),0.),2.6);c+=vec3(.16,.42,1.)*r*(.22+d*1.3);gl_FragColor=vec4(c,1.);`+FIN+"}"}));
  const aire=new T.Mesh(new T.SphereGeometry(1.16,96,64),new T.ShaderMaterial({side:T.BackSide,transparent:true,depthWrite:false,blending:T.AdditiveBlending,uniforms:{sol},
    vertexShader:"varying vec3 w;void main(){w=(modelMatrix*vec4(position,1.)).xyz;gl_Position=projectionMatrix*viewMatrix*vec4(w,1.);}",
    fragmentShader:"uniform vec3 sol;varying vec3 w;void main(){vec3 d=normalize(w-cameraPosition);float b=length(cross(cameraPosition,d));vec3 m=normalize(cameraPosition-d*dot(cameraPosition,d));float a=exp(-max(0.,b-1.)*26.)*smoothstep(.97,1.0,b);gl_FragColor=vec4(vec3(.2,.5,1.)*a*(.18+smoothstep(-.35,.6,dot(m,sol))*1.1),1.);"+FIN+"}"}));
  const est=puntos(3000,R,(i,a,j)=>{const v=V3(R()-.5,R()-.5,R()-.5).normalize().multiplyScalar(60+R()*60);a.set([v.x,v.y,v.z],j)},{tam:.55,op:.9});
  e.add(tierra,aire,est);
  const col=C("#ffb224"),marcas=lug.map(([a,b])=>{const s=halo(col,.16),o=new T.Mesh(new T.RingGeometry(.9,1,48),new T.MeshBasicMaterial({color:col,transparent:true,side:T.DoubleSide,depthWrite:false}));
    s.position.copy(xyz(a,b,1.008));o.position.copy(xyz(a,b,1.006));o.lookAt(0,0,0);e.add(s,o);return o});
  const arcos=ru_.flatMap(r=>r.slice(1).map((b,i)=>{const A=xyz(...r[i]),B=xyz(...b),an=A.angleTo(B),l=[];
    for(let k=0;k<=80;k++){const x=k/80,v=an<1e-3?A.clone():A.clone().multiplyScalar(sin((1-x)*an)/sin(an)).add(B.clone().multiplyScalar(sin(x*an)/sin(an)));l.push(v.normalize().multiplyScalar(1.004+(p.submarino?0:an*.13*sin(x*PI))))}
    const cu=new T.CatmullRomCurve3(l),o=new T.Mesh(new T.TubeGeometry(cu,160,.0042,6),new T.MeshBasicMaterial({color:C("#ffc24d").multiplyScalar(1.8)})),s=halo("#ffe0a0",.09);e.add(o,s);return{o,s,cu,tot:o.geometry.index.count}}));
  return{e,c,exp:1.1,pts:[est],paso(t,x){
    const la=mezcla(foco[0]*.55,(foco[0]+fin[0])/2,suave(0,1,x)),dl=((fin[1]-foco[1]+540)%360)-180,lo=mezcla(foco[1]-52,foco[1]+dl/2,suave(0,.95,x)),d=mezcla(5.4,arcos.length?3.3:alto?3.1:2.55,suave(0,1,x))*(alto?1:.95);
    c.position.copy(xyz(la,lo,d));c.lookAt(0,0,0);sol.value.copy(xyz(12,lo+(p.hora=="dia"?35:128)));
    marcas.forEach((o,i)=>{const k=fr(t*.55+i*.3);o.scale.setScalar(.012+k*.07);o.material.opacity=1-k});
    arcos.forEach((a,i)=>{const k=suave(.18+i*.05,.8,x);a.o.geometry.setDrawRange(0,floor(k*a.tot/36)*36);a.s.position.copy(a.cu.getPointAt(k));a.s.visible=k>0})}}},

montanas({R,p,alto,dur}){
  const e=new T.Scene(),c=new T.PerspectiveCamera(alto?58:42,1,.5,6000),{h,u}=cielo(p,"atardecer"),sx=R()*40,H=(x,z)=>{let a=1,s=0,f=.0032;for(let i=0;i<7;i++){const v=1-Math.abs(ru(x*f+sx+i*17,z*f+i*31)*2-1);s+=a*v*v*(i?min(1,s*.9):1);a*=.46;f*=2.07}return s*150*suave(18,260,Math.abs(x+45*sin(z*.006)))+s*10};
  const g=new T.PlaneGeometry(1500,1900,420,520);g.rotateX(-PI/2);g.translate(0,0,-750);const q=g.attributes.position;for(let i=0;i<q.count;i++)q.setY(i,H(q.getX(i),q.getZ(i)));g.computeVertexNormals();
  e.add(boveda(u),new T.Mesh(g,new T.ShaderMaterial({uniforms:{...u,amb:{value:h.amb},luz:{value:h.luz},verde:{value:p.nieve?0:1}},
    vertexShader:"varying vec3 w,n;void main(){w=position;n=normal;gl_Position=projectionMatrix*viewMatrix*vec4(w,1.);}",
    fragmentShader:CIELO+`uniform float amb,luz,verde;varying vec3 w,n;void main(){vec3 N=normalize(n+(vec3(ru(w.xz*.55),.5,ru(w.zx*.6+9.))-.5)*.5);float l=length(w-cameraPosition),f=fbm(w.xz*.05);
 vec3 ro=mix(vec3(.09,.075,.065),vec3(.2,.17,.145),f),hi=mix(vec3(.03,.055,.02),vec3(.09,.1,.035),fbm(w.xz*.21));
 vec3 c=mix(ro,hi,verde*smoothstep(.55,.82,N.y)*smoothstep(150.,60.,w.y+f*50.));c=mix(c,vec3(.8,.85,.92),smoothstep(.45,.7,N.y)*smoothstep(mix(20.,150.,verde),mix(90.,215.,verde),w.y+f*70.));
 c*=colSol*max(dot(N,sol),0.)*luz*.8+mix(hor,cen,.35)*(.4+.6*N.y)*amb+rayo*.4;
 vec3 d=normalize(w-cameraPosition);float ni=1.-exp(-l*.0006-max(0.,55.-w.y)*l*.000014);c=mix(c,cielo(normalize(vec3(d.x,max(d.y,.03),d.z)),0.),clamp(ni,0.,1.));gl_FragColor=vec4(c,1.);`+FIN+"}"})));
  const ll=p.tormenta&&lluvia(R),ray=p.tormenta?rayos(R,dur):()=>0;if(ll)e.add(ll);
  return{e,c,exp:h.exp,paso(t,x){u.t.value=t;u.rayo.value=ray(t);const z=120-x*min(260,dur*14),X=k=>-45*sin(k*.006);
    c.position.set(X(z),H(X(z),z)+mezcla(46,62,x),z);c.lookAt(X(z-190)*.8,mezcla(62,82,x),z-190);ll?.paso(t,c.position)}}},

ciudad({R,p,alto,dur}){
  const e=new T.Scene(),c=new T.PerspectiveCamera(alto?60:44,1,.3,6000),{h,u}=cielo(p,"noche"),dia=p.hora=="dia"&&!p.tormenta?1:0;e.add(boveda(u));
  const N=1500,m=new T.InstancedMesh(new T.BoxGeometry(1,1,1).translate(0,.5,0),new T.ShaderMaterial({uniforms:{...u,luz:{value:h.luz},amb:{value:h.amb},dia:{value:dia}},
    vertexShader:"varying vec3 w,n,o;varying float id;void main(){vec4 q=modelMatrix*instanceMatrix*vec4(position,1.);w=q.xyz;n=normal;o=vec3(instanceMatrix[3]);id=fract(o.x*.137+o.z*.071);gl_Position=projectionMatrix*viewMatrix*q;}",
    fragmentShader:CIELO+`uniform float luz,amb,dia;varying vec3 w,n,o;varying float id;void main(){vec3 N=normalize(n);float l=length(w-cameraPosition);
 vec3 b=mix(vec3(.12,.12,.13),mix(vec3(.3,.23,.18),vec3(.22,.26,.3),step(.5,fract(id*7.))),fract(id*13.))*(.8+.4*fbm(w.xy*.3+w.z*.3));vec3 em=vec3(0);
 if(abs(N.y)<.5){vec2 q=vec2(abs(N.x)>.5?w.z:w.x,w.y)/vec2(2.3,3.3);vec2 i=floor(q),f=fract(q);float v=step(.16,f.x)*step(f.x,.84)*step(.24,f.y)*step(f.y,.8);float k=h2(i+floor(o.xz)+N.xz*7.);
  float aa=smoothstep(420.,160.,l);v=mix(.35,v,aa);b=mix(b,mix(vec3(.02,.03,.045),cielo(normalize(reflect(w-cameraPosition,N)*vec3(1,1,1)+vec3(0,.2,0)),0.)*.6,.5),v*.85);
  float on=mix(.33,step(.66,k),aa);em=v*on*mix(vec3(1.,.58,.24),vec3(.62,.8,1.),step(.86,h2(i*1.7+3.)))*(.35+h2(i+5.)*1.5)*(1.-dia*.93);}
 vec3 c=b*(colSol*max(dot(N,sol),0.)*luz*.6+mix(hor,cen,.3)*(.6+.4*N.y)*amb+rayo*.5)+em;c+=vec3(1.,.5,.18)*exp(-w.y*.16)*.12*(1.-dia);
 c=mix(c,mix(hor,cen,.15)*(1.+rayo)+vec3(.05,.03,.02)*(1.-dia),1.-exp(-l*mix(.0032,.0009,dia)));gl_FragColor=vec4(c,1.);`+FIN+"}"}),N),o=new T.Object3D();
  let n=0;for(let i=-13;i<=13&&n<N;i++)for(let j=0;j<55&&n<N;j++){if(!i)continue;const x=i*26-Math.sign(i)*4+(R()-.5)*3,z=90-j*24+(R()-.5)*3,a=exp(-((i/7)**2))*(.35+R()**2.2);
    o.position.set(x,-1,z);o.scale.set(13+R()*7,9+a*95,13+R()*6);o.updateMatrix();m.setMatrixAt(n++,o.matrix)}m.count=n;m.frustumCulled=false;e.add(m);
  const agu=!!p.inundada,su=agu?agua(u,{alto:.32,hondo:"#3a2a18",turbio:1,lado:1300}):new T.Mesh(new T.PlaneGeometry(3000,3000),new T.ShaderMaterial({uniforms:{...u,dia:{value:dia}},vertexShader:"varying vec3 w;void main(){w=(modelMatrix*vec4(position,1.)).xyz;gl_Position=projectionMatrix*viewMatrix*vec4(w,1.);}",
    fragmentShader:CIELO+"uniform float dia;varying vec3 w;void main(){float l=length(w-cameraPosition);vec3 c=mix(vec3(.02,.021,.025),vec3(.16),dia)*(.7+.6*fbm(w.xz*.8));float r=step(abs(w.x),.16)*step(.45,fract(w.z*.12));c=mix(c,vec3(.55),r*.7*mix(.4,1.,dia));c+=vec3(1.,.5,.18)*.05*(1.-dia)*(1.+fbm(w.xz*.2));c=mix(c,mix(hor,cen,.15)+vec3(.05,.03,.02)*(1.-dia),1.-exp(-l*mix(.0032,.0016,dia)));gl_FragColor=vec4(c,1.);"+FIN+"}"}));
  if(!agu)su.rotation.x=-PI/2;else su.position.y=.6;e.add(su);
  const co=[];if(!agu&&!dia)for(let i=0;i<70;i++){const s=i%2?1:-1,g=halo(s>0?"#ff3a22":"#fff0cf",2.4,.9);g.d=[s*(3+(i%4>1?3.2:0)),R()*600,9+R()*6,s];co.push(g);e.add(g)}
  if(!dia)for(let i=0;i<44;i++){const g=halo("#ff9a3d",7,.55);g.position.set((i%2?1:-1)*11.5,7.5,80-floor(i/2)*26);e.add(g)}
  const ll=(p.tormenta||p.lluvia)&&lluvia(R),ray=p.tormenta?rayos(R,dur):()=>0;if(ll)e.add(ll);
  return{e,c,exp:h.exp,paso(t,x){u.t.value=t;u.rayo.value=ray(t);const z=70-x*min(150,dur*9);
    c.position.set(sin(x*2.4)*2.4,agu?mezcla(5.5,8,x):mezcla(9,20,x),z);c.lookAt(0,agu?mezcla(9,13,x):mezcla(17,26,x),z-90);
    for(const g of co){const[a,b,v,s]=g.d;g.position.set(a,1.1,100-(((b+s*v*t)%600)+600)%600)}ll?.paso(t,c.position)}}},

espacio({R,p,alto}){
  const e=new T.Scene(),c=new T.PerspectiveCamera(alto?52:38,1,.1,900),sol=V3(-.75,.35,.5).normalize(),col=C(/^#[0-9a-f]{6}$/i.test(p.color)?p.color:"#c8794a"),t0={value:0};
  const f=new T.Mesh(new T.SphereGeometry(500,32,24),new T.ShaderMaterial({side:T.BackSide,depthWrite:false,uniforms:{col:{value:col}},vertexShader:"varying vec3 d;void main(){d=position;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}",
    fragmentShader:RUIDO+"uniform vec3 col;varying vec3 d;void main(){vec3 v=normalize(d);vec2 q=v.xy*2.2+v.z;float n=fbm(q+fbm(q*1.7)*1.4),b=exp(-pow(v.y*1.6+v.x*.7,2.)*3.);vec3 c=mix(vec3(.004,.006,.014),mix(vec3(.05,.09,.22),col*.32,smoothstep(.35,.75,fbm(q*1.3+8.))),b*smoothstep(.35,.85,n));gl_FragColor=vec4(c,1.);"+FIN+"}"}));
  const pl=new T.Mesh(new T.SphereGeometry(1,128,96),new T.ShaderMaterial({uniforms:{sol:{value:sol},col:{value:col},t:t0},vertexShader:"varying vec3 n,w,l;void main(){l=position;n=normalize(mat3(modelMatrix)*normal);w=(modelMatrix*vec4(position,1.)).xyz;gl_Position=projectionMatrix*viewMatrix*vec4(w,1.);}",
    fragmentShader:RUIDO+"uniform vec3 sol,col;uniform float t;varying vec3 n,w,l;void main(){vec3 N=normalize(n),v=normalize(cameraPosition-w);vec2 q=vec2(atan(l.x,l.z)*1.3,l.y*5.5);float a=fbm(vec2(q.x*1.6+t*.01,q.y*1.5)+fbm(q*2.)*1.1),b=fbm(vec2(q.x*.5,q.y*5.));vec3 c=mix(col*.35,mix(col,vec3(.95,.85,.72),.55),smoothstep(.25,.75,a*.6+b*.45));float d=max(dot(N,sol),0.);c*=pow(d,.8)*1.7+.006;c+=(col*.6+vec3(.1,.2,.45))*pow(1.-max(dot(N,v),0.),3.)*smoothstep(-.2,.5,dot(N,sol))*1.2;gl_FragColor=vec4(c,1.);"+FIN+"}"}));
  pl.rotation.z=.35;const an=new T.Mesh(new T.RingGeometry(1.35,2.25,180,1),new T.ShaderMaterial({side:T.DoubleSide,transparent:true,depthWrite:false,uniforms:{sol:{value:sol},col:{value:col}},vertexShader:"varying vec3 l,w;void main(){l=position;w=(modelMatrix*vec4(position,1.)).xyz;gl_Position=projectionMatrix*viewMatrix*vec4(w,1.);}",
    fragmentShader:RUIDO+"uniform vec3 sol,col;varying vec3 l,w;void main(){float r=length(l.xy),a=ru(vec2(r*46.,1.))*.6+ru(vec2(r*130.,5.))*.4;a*=smoothstep(1.35,1.45,r)*smoothstep(2.25,2.1,r)*(1.-.85*smoothstep(.03,.0,abs(r-1.86)-.02));float p=dot(w,sol),s=p<0.&&length(w-sol*p)<1.?.04:1.;gl_FragColor=vec4(mix(col,vec3(.95,.88,.78),.6)*s*1.1,a*.85);"+FIN+"}"}));
  an.rotation.set(-PI/2+.32,.2,0);
  const es=puntos(5000,R,(i,a,j)=>{const v=V3(R()-.5,R()-.5,R()-.5).normalize().multiplyScalar(90+R()*160);a.set([v.x,v.y,v.z],j)},{tam:.9,op:.95}),po=puntos(500,R,(i,a,j)=>{a.set([(R()-.5)*14,(R()-.5)*9,(R()-.5)*14],j)},{color:"#ffd9b0",tam:.012,op:.35});
  e.add(f,es,pl,po);if(p.anillos!==false)e.add(an);
  return{e,c,exp:1.15,pts:[es,po],paso(t,x){t0.value=t;pl.rotation.y=t*.03;const g=mezcla(-.35,.4,x),d=mezcla(alto?9:6.6,alto?6.2:4.6,suave(0,1,x));c.position.set(sin(g)*d,mezcla(1.5,.85,x),cos(g)*d);c.lookAt(alto?0:.5,0,0)}}},

particulas({R,p,alto}){
  const e=new T.Scene(),c=new T.PerspectiveCamera(alto?60:45,1,.1,100),A=C(/^#[0-9a-f]{6}$/i.test(p.color)?p.color:"#ffb224"),n=9000,b=[];e.background=C("#05070d");
  for(let i=0;i<n;i++)b.push([(R()-.5)*26,(R()-.5)*22,R()*6.3]);
  const f=(i,a,j,t)=>{const[x,z,k]=b[i];a[j]=x;a[j+2]=z;a[j+1]=(fbm(x*.16+t*.05,z*.16+4)-.5)*7+sin(x*.5+t*.5)*.3+sin(k+t*.4)*.06};
  const q=puntos(n,R,(i,a,j)=>f(i,a,j,0),{color:A,tam:.13,op:1}),bo=puntos(60,R,(i,a,j)=>{a.set([(R()-.5)*18,(R()-.5)*8+1,(R()-.5)*14],j)},{color:A.clone().lerp(C("#5a8cff"),.6),tam:1.6,op:.16});e.add(q,bo);
  return{e,c,exp:1.2,pts:[q,bo],paso(t,x){const o=q.geometry.attributes.position;for(let i=0;i<n;i++)f(i,o.array,i*3,t);o.needsUpdate=true;const g=mezcla(-.3,.3,x);c.position.set(sin(g)*10,mezcla(3.6,2.6,x),cos(g)*10);c.lookAt(0,-.4,0);bo.position.y=sin(t*.2)*.4}}}};

/* ---------- lienzo ---------- */
export function lienzo(canvas){
  const r=new T.WebGLRenderer({canvas,antialias:true,powerPreference:"high-performance"});r.toneMapping=T.ACESFilmicToneMapping;r.setPixelRatio(1);
  const cache={},tex=n=>cache[n]??=new T.TextureLoader().loadAsync(new URL(n,import.meta.url).href).then(x=>{x.colorSpace=T.SRGBColorSpace;x.wrapS=T.RepeatWrapping;x.anisotropy=8;return x});
  let m,dur;
  const vaciar=()=>{m?.e.traverse(o=>{o.geometry?.dispose();o.material?.dispose();o.dispose?.()});m=null};
  return{
    async montar({tipo,params={},w,h,dur:d,semilla=1}){vaciar();dur=d;r.setSize(w,h,false);
      m=await M[tipo]({R:azar(semilla*7919),p:params,alto:h>w,dur:d,tex});m.c.aspect=w/h;m.c.updateProjectionMatrix();r.toneMappingExposure=m.exp;
      for(const q of m.pts||[])q.material.uniforms.px.value=h/(2*Math.tan(m.c.fov*PI/360))},
    pintar(t){m.paso(t,min(1,t/dur));r.render(m.e,m.c);if(r.getContext().isContextLost())throw Error("El teléfono se quedó sin memoria gráfica; prueba con 720p")},
    cerrar(){vaciar();r.dispose();r.forceContextLoss()}}}
