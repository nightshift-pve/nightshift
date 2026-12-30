// The night in 3D: plain WebGL 2, no libraries. City(canvas) gives back draw(T, seconds, pointer), project() and pick(), or null when the browser cannot do it.
'use strict';
const City=(cv,calm)=>{
const gl=cv.getContext('webgl2',{antialias:false,alpha:false,powerPreference:'high-performance'});if(!gl)return null;
const F=gl.getExtension('EXT_color_buffer_float'),HF=!F&&gl.getExtension('EXT_color_buffer_half_float');
const [IF,FM,TY]=F?[gl.R11F_G11F_B10F,gl.RGB,gl.HALF_FLOAT]:HF?[gl.RGBA16F,gl.RGBA,gl.HALF_FLOAT]:[gl.RGBA8,gl.RGBA,gl.UNSIGNED_BYTE];
const{ROWS,SLOTS,M,twin1,twin2,broken,state,seen,rnd}=Night;

// ---------- Shaders
const HEAD=`#version 300 es
precision highp float;precision highp int;
uniform mat4 uVP;uniform mat3 uV;uniform vec3 uEye,uS0,uS1,uS2,uS3,uDisc,uSunCol,uLight;uniform float uT,uDay,uSun,uNight,uTime,uDiscA;
float h1(float n){return fract(sin(n)*43758.5453);}float h2(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
float ns(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h2(i),h2(i+vec2(1,0)),f.x),mix(h2(i+vec2(0,1)),h2(i+vec2(1,1)),f.x),f.y);}
float fbm(vec2 p){float a=.5,s=0.;for(int i=0;i<4;i++){s+=a*ns(p);p=p*2.03+17.;a*=.5;}return s;}
vec2 discUv(vec3 d){vec3 v=uV*d;return v.z>-.01?vec2(99.):(v.xy/-v.z-uDisc.xy)/uDisc.z;}
vec3 air(vec3 d){float e=max(d.y,0.);vec3 c=mix(uS3,uS2,smoothstep(0.,.13,e));c=mix(c,uS1,smoothstep(.08,.36,e));c=mix(c,uS0,smoothstep(.25,.85,e));float r=length(discUv(d));
 return c+uSunCol*uDiscA*(.42*exp(-r*1.15)+.09*exp(-r*.34))*(uSun>.5?.95:.3);}
`,FOG=`vec3 fog(vec3 c,vec3 p){vec3 d=p-uEye;float l=length(d),f=1.-exp(-max(l-16.,0.)*mix(.0105,.0085,uDay));f*=mix(1.,.55,clamp(p.y/22.,0.,1.));float far=smoothstep(90.,170.,l);f=max(f,far);return mix(c,air(normalize(vec3(d.x,mix(max(d.y,0.)*.35+.012*l,0.,far),d.z)))*mix(mix(.8,.96,uDay),1.,far),f);}
`,FS=`#version 300 es
precision highp float;out vec2 u;void main(){vec2 p=vec2(gl_VertexID==1?3.:-1.,gl_VertexID==2?3.:-1.);u=p*.5+.5;gl_Position=vec4(p,.99999,1);}`;
const prog=(v,f)=>{const p=gl.createProgram();for(const[t,s]of[[gl.VERTEX_SHADER,v],[gl.FRAGMENT_SHADER,f]]){const o=gl.createShader(t);gl.shaderSource(o,s);gl.compileShader(o);if(!gl.getShaderParameter(o,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(o)+s.split('\n').map((l,i)=>i+1+' '+l).slice(0,0));gl.attachShader(p,o)}gl.linkProgram(p);if(!gl.getProgramParameter(p,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(p));const U={};for(let i=gl.getProgramParameter(p,gl.ACTIVE_UNIFORMS);i--;){const n=gl.getActiveUniform(p,i).name.replace('[0]','');U[n]=gl.getUniformLocation(p,n)}return{p,U}};

const SKY=prog(FS,HEAD+`uniform mat4 uInv;in vec2 u;out vec4 o;
void main(){vec4 a=uInv*vec4(u*2.-1.,1,1);vec3 d=normalize(a.xyz/a.w-uEye),c=air(d);
 // stars, and the milky way that slowly turns
 if(uNight>.01&&d.y>0.){float an=uT*.07;vec3 q=vec3(d.x,d.y*cos(an)-d.z*sin(an),d.y*sin(an)+d.z*cos(an));vec3 z=abs(q);vec2 g=z.y>max(z.x,z.z)?q.xz/z.y:z.x>z.z?q.yz/z.x+7.:q.xy/z.z+13.;
  float mw=pow(max(0.,1.-abs(q.x*.55+q.y*.62-.28+.1*fbm(g*3.))*2.6),3.)*fbm(g*5.+3.);c+=vec3(.05,.045,.075)*mw*uNight*1.7;
  for(int i=0;i<2;i++){float s=i==0?70.:150.;vec2 k=g*s,id=floor(k),f=fract(k)-.5;float r=h2(id+float(i)*9.);if(r>(i==0?.86:.8)-mw*.14){vec2 of=vec2(h1(r*91.),h1(r*57.))*.6-.3;float m=pow(h1(r*313.),3.),l=length(f-of);
   c+=mix(vec3(1.,.82,.66),vec3(.75,.84,1.),h1(r*7.))*(.1+m*2.2)*smoothstep(.17,0.,l)*smoothstep(.0,.16,d.y)*uNight*(.72+.28*sin(uTime*(1.+r*3.)+r*90.));}}}
 // thin clouds, lit by the sun
 float cl=fbm(vec2(d.x/(abs(d.y)+.16)*1.1+uTime*.006+uT*.25,1./(abs(d.y)+.16)*1.5));float r0=length(discUv(d));cl=smoothstep(.5,.86,cl)*smoothstep(.02,.16,d.y)*smoothstep(.75,.2,d.y);c=mix(c,mix(uS2*1.1,uSunCol*1.5+uS3*.4,exp(-r0*.55)),cl*mix(.12,.5,uDay));
 // the mark: a disc cut in layers, moon by night and sun in the morning
 vec2 p=discUv(d);float r=length(p),w=max(fwidth(p.y),.002)*.8,y=12.-p.y*11.,k=0.;w*=11.;
 k+=smoothstep(-w,w,y-.0)*smoothstep(w,-w,y-6.95);k+=smoothstep(-w,w,y-7.99)*smoothstep(w,-w,y-12.65);k+=smoothstep(-w,w,y-13.88)*smoothstep(w,-w,y-17.37);k+=smoothstep(-w,w,y-18.79)*smoothstep(w,-w,y-21.12);k+=smoothstep(-w,w,y-22.74)*smoothstep(w,-w,y-24.);
 k*=smoothstep(1.+w*.1,1.-w*.1,r)*uDiscA*smoothstep(-.01,.012,d.y);float gy=clamp(p.y*.5+.5,0.,1.);
 vec3 moon=mix(vec3(.42,.16,.075),vec3(.68,.45,.3),smoothstep(0.,.85,gy))*(.84+.3*fbm(p*3.+4.)),sun=mix(vec3(1.5,.24,.075),vec3(1.75,.68,.26),smoothstep(.05,.95,gy));
 c=mix(c,uSun>.5?sun:moon,k*(1.-cl*.25));o=vec4(c,1);}`);

const BOX=prog(HEAD+`layout(location=0)in vec3 a;layout(location=1)in vec3 n;layout(location=2)in vec3 c;layout(location=3)in vec3 s;layout(location=4)in vec2 k;out vec3 vP,vN;out vec2 vU;flat out vec2 vK;flat out vec3 vS;
void main(){vP=c+a*s;vN=n;vK=k;vS=s;vU=abs(n.x)>.5?vec2(a.z*s.z,a.y*s.y):abs(n.y)>.5?a.xz*s.xz:vec2(a.x*s.x,a.y*s.y);gl_Position=uVP*vec4(vP,1);}`,HEAD+FOG+`in vec3 vP,vN;in vec2 vU;flat in vec2 vK;flat in vec3 vS;uniform sampler2D uSpill;uniform vec4 uHost;out vec4 o;
void main(){vec3 N=normalize(vN),V=normalize(uEye-vP);float hemi=.5+.5*N.y,dl=max(dot(N,uLight),0.);vec3 amb=mix(uS2,uS0,hemi)*.55+uS3*.07;vec3 base,c;float seed=vK.y;
 if(vK.x<.5){ // the city around: every building its own rhythm of lit rooms
  base=mix(vec3(.034,.034,.06),vec3(.12,.09,.14),uDay)*(.7+.5*h1(seed*3.1));c=base*(amb*1.7+uSunCol*dl*mix(.12,.8,uDay));
  if(abs(N.y)<.5){vec2 g=vec2(2.3+h1(seed)*1.4,2.2+h1(seed*5.)),q=vU*g,id=floor(q),f=fract(q);float r=h2(id+seed*37.+N.xz*9.),on=step(mix(.62,.9,smoothstep(1.,4.8,uT))+uDay*.12,r),b=smoothstep(.14,.24,f.x)*smoothstep(.86,.76,f.x)*smoothstep(.22,.32,f.y)*smoothstep(.82,.72,f.y);
   float far=smoothstep(.9,.25,max(fwidth(q.x),fwidth(q.y)));b=mix(.3,b,far);vec3 l=mix(vec3(1.,.55,.22),vec3(1.,.8,.55),h1(r*77.));l=r>.985?vec3(.4,.6,1.):l;c+=l*on*b*(.1+h1(r*31.)*h1(r*13.)*.62)*(1.-uDay*.9);c*=1.-.25*(1.-smoothstep(0.,3.,vP.y));}
 }else if(vK.x<1.5){ // a host: dark metal, seams, and the light that falls out of its windows
  float host=seed;base=mix(vec3(.034,.037,.062),vec3(.07,.055,.095),uDay);vec2 g=vec2(vU.x,vP.y);float seam=smoothstep(.02,.0,abs(fract(g.y/1.02-.155)-.5)*1.02-.0)*.35;float br=.92+.16*ns(vU*vec2(22.,1.4))+.06*ns(vU*7.);
  float ao=smoothstep(-.2,2.4,vP.y);float spec=pow(max(dot(reflect(-V,N),uLight),0.),18.);float fr=pow(1.-max(dot(N,V),0.),4.);
  c=base*br*(1.-seam)*(amb*2.1*ao+uSunCol*dl*mix(.3,1.2,uDay))+uSunCol*spec*mix(.05,.16,uDay)+air(reflect(-V,N))*fr*.16;
  if(abs(N.y)<.5){float edge=min(vU.x+vS.x*.5,vS.x*.5-vU.x);c+=uSunCol*smoothstep(.05,.0,edge)*mix(.10,.22,uDay);float fin=smoothstep(.03,.0,abs(abs(vU.x)-1.98)-.015);c+=uSunCol*fin*.035;}
  if(N.z>.5){vec2 q=vec2((vU.x/1.32+1.5+1.+host*5.)/15.,(vP.y-1.35)/1.02/13.+1.5/13.);vec3 s=texture(uSpill,q).rgb;c+=s*s*.2*br*(1.-uDay*.85);c+=s*.012;}
  if(abs(N.x)>.5){float row=fract((vP.y-1.35)/1.02+.5),id=floor((vP.y-1.35)/1.02+.5),z=vU.x;float slot=smoothstep(.46,.44,abs(row-.5))*smoothstep(.36,.39,abs(row-.5));if(vP.y>1.&&vP.y<vS.y-.6)c+=vec3(1.,.62,.32)*slot*smoothstep(1.8,1.75,abs(z))*.045*(1.-uDay)*(uHost[int(host)]);}
  float sweep=uHost.w;if(host>.5&&host<1.5&&sweep>-.5){float d=vP.y-sweep*vS.y;c*=mix(.18,1.,smoothstep(0.,-.1,d));c+=vec3(1.,.72,.42)*(3.2*exp(-abs(d)*7.)+.55*exp(d*1.1)*step(d,0.));}
  else c*=mix(.35,1.,uHost[int(host)]);
 }else if(vK.x<2.5){ // quay and roofs
  base=mix(vec3(.05,.04,.065),vec3(.2,.13,.15),uDay)*(.85+.3*ns(vU*3.));c=base*(amb*1.8+uSunCol*dl*mix(.2,1.,uDay));if(N.z>.5&&vP.y<.6)c+=vec3(1.,.6,.3)*smoothstep(.05,.02,abs(vP.y-.3))*.5*(1.-uDay*.9);
 }else c=vec3(.02,.015,.025)+amb*.2;
 o=vec4(fog(c,vP),1);}`);

const PANE=prog(HEAD+`layout(location=0)in vec2 a;layout(location=1)in vec3 p;layout(location=2)in vec2 s;layout(location=3)in vec3 r;layout(location=4)in vec4 k;layout(location=5)in vec4 t;out vec2 vA,vUv;out vec3 vL,vP;flat out vec4 vK;flat out vec2 vS;
mat3 rot(vec3 r){float a=cos(r.x),b=sin(r.x),c=cos(r.y),d=sin(r.y),e=cos(r.z),f=sin(r.z);return mat3(a,0,-b,0,1,0,b,0,a)*mat3(1,0,0,0,c,d,0,-d,c)*mat3(e,f,0,-f,e,0,0,0,1);}
void main(){mat3 R=rot(r);vA=a;vK=k;vS=s;vP=p+R*vec3(a*s*.5,0);vL=transpose(R)*(uEye-p);vUv=mix(t.xy,t.zw,vec2(a.x*.5+.5,.5-a.y*.5));gl_Position=uVP*vec4(vP,1);}`,HEAD+FOG+`in vec2 vA,vUv;in vec3 vL,vP;flat in vec4 vK;flat in vec2 vS;uniform sampler2D uAtlas;out vec4 o;
// vK: kind, progress, strength, seed. A lit window is a real little room: a rack against the wall with blinking lights
void main(){float k=vK.x,pr=vK.y,st=vK.z,sd=vK.w;vec2 e=vS*.5-abs(vA*vS*.5);float edge=min(e.x,e.y);
 if(k>7.5){float a=texture(uAtlas,vUv).a;if(k>8.5){o=vec4(vec3(1.,.93,.84)*st,1);float m=smoothstep(.02,.035,min(edge,abs(vA.x*vS.x*.5)+.02));o.rgb*=mix(.25,1.,m);return;}o=vec4(vec3(1.35,.72,.34)*a*st,a);return;}
 if(k>6.5){float l=smoothstep(.028,.0,edge),f=.06+.1*smoothstep(.4,0.,edge);float sw=smoothstep(.12,0.,abs(vA.x*.5+vA.y*.4-(pr*3.-1.5)));o=vec4(vec3(1.,.72,.44)*(l*1.05+f*.55+sw*.22)*st,(l+f)*st);return;}
 vec3 P=vec3(vA*vS*.5,0.),D=normalize(P-vL);vec3 c;float D3=.95;vec2 hs=vS*.5;
 vec3 L=vec3(0);float pulse=.5+.5*sin(uTime*1.3+sd*40.);
 if(k<.5)L=vec3(.012,.011,.02);else if(k<1.5)L=vec3(.16,.13,.24);else if(k<2.5)L=vec3(1.15,.47,.09)*(.92+.14*pulse);else if(k<3.5)L=vec3(.5,.33,.2);else if(k<4.5)L=vec3(.86,.5,.27)*(.92+.05*pulse);else if(k<5.5)L=vec3(1.9,.1,.07)*(.45+.55*pow(.5+.5*sin(uTime*5.),2.));else L=vec3(.28,.46,1.5)*(.55+.45*step(.35,ns(vec2(uTime*17.,sd))));
 L*=st;
 vec3 q=(sign(D)*vec3(hs,D3)-vec3(P.xy,D.z<0.?0.:-D3))/D;float tx=((D.x>0.?hs.x:-hs.x)-P.x)/D.x,ty=((D.y>0.?hs.y:-hs.y)-P.y)/D.y,tz=-D3/min(D.z,-1e-4),tt=min(min(tx,ty),tz);vec3 H=P+D*tt;
 float px=fwidth(vA.x)*vS.x*.5;float near=smoothstep(.03,.006,px);
 float lamp=1./(1.+7.*dot(H-vec3(0,hs.y*.9,-.45),H-vec3(0,hs.y*.9,-.45)));vec3 wall=tt==tz?vec3(.85):tt==ty?(D.y>0.?vec3(1.15):vec3(.42)):vec3(.6);c=L*wall*(.3+1.35*lamp);
 if(tt==ty&&D.y>0.){float s=smoothstep(.1,.07,abs(H.x))*smoothstep(.38,.34,abs(H.z+.45));c+=L*s*2.6;}
 // the rack
 float tr=(-.62)/min(D.z,-1e-4);vec3 R=P+D*tr;float rw=hs.x*.62,ox=(h1(sd*17.)-.5)*hs.x*.4;if(tr<tt&&abs(R.x-ox)<rw&&R.y<hs.y*.62){vec2 g=vec2((R.x-ox)/rw*4.,(R.y+hs.y)/.062);float un=fract(g.y),id=floor(g.y);vec3 b=L*(.07+.09*step(.16,un))*(.6+lamp);float led=smoothstep(.22,.1,length(vec2(fract(g.x*2.)-.5,(un-.55)*.9)))*step(1.6,g.x+.0)*step(.35,h2(vec2(floor(g.x*2.),id)+sd));float bl=step(.45,h2(vec2(floor(g.x*2.)+id*7.,floor(uTime*(2.+3.*h1(id+sd))+sd*9.))));vec3 lc=k>4.5&&k<5.5?vec3(2.5,.2,.1):k>5.5?vec3(.5,.9,2.8):vec3(.5,2.,1.1);b+=lc*led*(.25+bl)*step(.6,k)*st;c=mix(mix(c,L*.24,.75),b,near);}
 // updating: the window fills with light
 if(k>2.5&&k<3.5){float y=vA.y*.5+.5,wv=.012*sin(vA.x*5.+uTime*4.+sd*20.),l=pr+wv;vec3 f=vec3(1.25,.78,.4)*(.75+.5*smoothstep(l-.5,l,y));c=mix(c,f*st,smoothstep(l+.012,l-.012,y));c+=vec3(3.2,2.4,1.5)*exp(-abs(y-l)*42.)*st;c+=vec3(1.,.6,.3)*.5*exp(-max(y-l,0.)*4.)*st;}
 if(k>1.5&&k<2.5&&pr>0.){float a=texture(uAtlas,vUv).a;c=mix(c,vec3(1.,.42,.09)*.78,pr*.9);c=mix(c,vec3(.012,.004,.003),smoothstep(.25,.7,a)*pr);}
 // glass and frame
 vec3 N=vec3(0,0,1);float fr=.05+.95*pow(1.-max(-D.z,0.),5.);vec3 rd=reflect(D,N);c+=air(normalize(vec3(rd.x,abs(rd.y),.4)))*fr*(k<.5?1.1:.4)+uS1*.02;c*=1.-uDay*.32;if(k<.5)c+=mix(vec3(0),uS2*.16,uDay);
 float fm=smoothstep(.012,.03,edge)*smoothstep(.004,.016,abs(vA.x*vS.x*.5));c=mix(uS1*.12+vec3(.006),c,fm);
 o=vec4(fog(c,vP),1);}`);

const SEA=prog(HEAD+`in vec2 a;out vec3 vP;void main(){vP=vec3(a.x*260.,0.,a.y*200.-60.);gl_Position=uVP*vec4(vP,1);}`,HEAD+FOG+`in vec3 vP;uniform sampler2D uMir;uniform vec2 uRes;out vec4 o;
float wv(vec2 p){float t=uTime;return ns(p*vec2(.55,1.6)+vec2(t*.22,t*.35))*.6+ns(p*vec2(1.5,4.1)-vec2(t*.3,-t*.55))*.28+ns(p*vec2(4.5,10.)+vec2(t*.5,t*.9))*.12;}
void main(){vec3 d=vP-uEye;float l=length(d);vec3 V=-d/l;vec2 p=vP.xz;float e=.03+l*.0022,h=wv(p);vec2 g=vec2(wv(p+vec2(e,0))-h,wv(p+vec2(0,e))-h)/e;float fade=1./(1.+l*.035);
 vec2 u=gl_FragCoord.xy/uRes,df=vec2(g.x*.012,g.y*.022)*fade*1.15;vec3 r=vec3(0);float w=0.;for(int i=0;i<5;i++){float k=float(i)-2.;float ww=1.-abs(k)*.22;r+=texture(uMir,clamp(u+df+vec2(0,k*(.0042+.006*abs(g.y)*.3)*(.4+fade)),.002,.998)).rgb*ww;w+=ww;}r/=w;
 vec3 N=normalize(vec3(-g.x*.05,1.,-g.y*.05));float fr=.06+.94*pow(1.-max(dot(N,V),0.),3.4);vec3 deep=mix(vec3(.006,.006,.014),uS1*.2+vec3(.03,.015,.03),uDay);
 vec3 c=mix(deep,r*mix(.86,.9,uDay),clamp(fr*1.25+.1,0.,.93));o=vec4(fog(c,vP),1);}`);

const DOT=prog(HEAD+`layout(location=0)in vec2 a;layout(location=1)in vec4 p;layout(location=2)in vec4 c;uniform vec2 uPx;out vec2 vA;out vec4 vC;void main(){vA=a;vC=c;vec4 q=uVP*vec4(p.xyz,1);q.xy+=a*uPx*max(p.w,q.w*.0011);gl_Position=q;}`,HEAD+`in vec2 vA;in vec4 vC;out vec4 o;void main(){float r=dot(vA,vA);if(r>1.)discard;float f=exp(-r*5.)-.0067;o=vec4(vC.rgb*f*vC.a,1);}`);
const BIRD=prog(HEAD+`layout(location=0)in vec3 a;uniform float uA;void main(){float i=float(gl_InstanceID),s=h1(i*3.7),k=fract(uTime*.011+i*.0021+.1)*1.;float row=floor((i+1.)*.5),side=mod(i,2.)*2.-1.;vec3 c=vec3(-34.+k*76.,11.+sin(uTime*.3+s)*.7+s*.8-row*.12,-2.-row*side*1.15);c.x-=row*1.2+s*.7;c.y+=k*4.;float fl=sin(uTime*7.5+s*6.)*.55;vec3 p=vec3(a.z*.2,abs(a.x)*fl*.5,a.x*.8);gl_Position=uVP*vec4(c+p*.62,1);}`,HEAD+`uniform float uA;out vec4 o;void main(){o=vec4(vec3(.055,.03,.06)+uS2*.12,uA);}`);

const DOWN=prog(FS,`#version 300 es
precision highp float;in vec2 u;uniform sampler2D uX;uniform vec2 uP;uniform float uTh;out vec4 o;void main(){vec3 c=texture(uX,u).rgb*.25;for(int i=0;i<4;i++){vec2 d=vec2(i<2?-1.:1.,i%2==0?-1.:1.);c+=texture(uX,u+d*uP).rgb*.125+texture(uX,u+d*uP*.5).rgb*.0625;}if(uTh>0.){float m=max(c.r,max(c.g,c.b));c*=max(m-uTh,0.)/max(m,1e-4);c=min(c,vec3(9.));}o=vec4(c,1);}`);
const UP=prog(FS,`#version 300 es
precision highp float;in vec2 u;uniform sampler2D uX;uniform vec2 uP;uniform float uG;out vec4 o;void main(){vec3 c=vec3(0);for(int y=-1;y<2;y++)for(int x=-1;x<2;x++)c+=texture(uX,u+vec2(x,y)*uP).rgb*float((2-abs(x))*(2-abs(y)));o=vec4(c/16.*uG,1);}`);
const RAYS=prog(FS,`#version 300 es
precision highp float;in vec2 u;uniform sampler2D uX;uniform vec2 uC;uniform float uK;out vec4 o;void main(){vec2 d=(uC-u)/30.;vec2 p=u+d*fract(52.98*fract(dot(gl_FragCoord.xy,vec2(.067,.0058))));vec3 c=vec3(0);float w=1.;for(int i=0;i<30;i++){vec2 q=step(0.,p)*step(p,vec2(1.));c+=min(texture(uX,p).rgb,vec3(3.))*w*q.x*q.y;w*=.955;p+=d;}o=vec4(c/30.*uK,1);}`);
const END=prog(FS,`#version 300 es
precision highp float;in vec2 u;uniform sampler2D uX,uB,uR;uniform float uTime,uShade,uDay,uE,uV2;uniform vec3 uTint;out vec4 o;
vec3 tm(vec3 x){return clamp((x*(2.51*x+.03))/(x*(2.43*x+.59)+.14),0.,1.);}
void main(){vec2 k=u-.5;vec3 c;float ab=uV2*dot(k,k);c.r=texture(uX,u-k*ab).r;c.g=texture(uX,u).g;c.b=texture(uX,u+k*ab).b;c+=texture(uB,u).rgb*mix(1.,.55,uDay)+texture(uR,u).rgb;
 // the side with the words stays quiet
 if(uShade>.5){float s=smoothstep(.66,.12,u.x);c=mix(c,uTint,s*mix(.86,.8,uDay));}else c=mix(c,uTint*.6,smoothstep(.56,.34,u.y)*.9);
 c*=uE*(1.-dot(k,k)*.62);c=pow(tm(c),vec3(1./2.2));c+=(fract(sin(dot(gl_FragCoord.xy+fract(uTime)*61.,vec2(12.9898,78.233)))*43758.5453)-.5)*.017;o=vec4(c,1);}`);

// ---------- Geometry
const buf=(d,u=gl.STATIC_DRAW)=>{const b=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,b);gl.bufferData(gl.ARRAY_BUFFER,d,u);return b},attr=(l,n,s,o,d)=>{gl.enableVertexAttribArray(l);gl.vertexAttribPointer(l,n,gl.FLOAT,false,s*4,o*4);if(d)gl.vertexAttribDivisor(l,1)};
const cube=[];for(const[n,a,b]of[[[0,0,1],[1,0,0],[0,1,0]],[[0,0,-1],[-1,0,0],[0,1,0]],[[1,0,0],[0,0,-1],[0,1,0]],[[-1,0,0],[0,0,1],[0,1,0]],[[0,1,0],[1,0,0],[0,0,-1]]])for(const[i,j]of[[-1,-1],[1,-1],[1,1],[-1,-1],[1,1],[-1,1]])cube.push(...[0,1,2].map(q=>(n[q]+a[q]*i+b[q]*j)*.5+(q===1?.5:0)),...n);
const boxes=[],box=(x,y,z,w,h,d,k,s)=>boxes.push(x,y,z,w,h,d,k,s),HH=ROWS.map(n=>n*1.02+1.75);
HH.forEach((h,i)=>{const x=(i-1)*5.6;box(x,.3,0,4.5,h,4.5,1,i);box(x,.3+h,0,4.62,.14,4.62,2,9);box(x+.6,.3+h,-.9,1.7,.75,1.5,2,3+i);box(x-1.2,.3+h,-1,.9,.45,.9,2,5+i);box(x+1.35,.3+h,-1.2,.06,2.4+i%2,.06,3,1);for(const q of[-1.2,1.2])box(x+q,.3+h,1.9,.05,.5,.05,3,1)});
box(0,0,.4,20.5,.3,8.6,2,1);box(0,0,-42,300,.22,68,2,2);
for(let z=-10;z>-74;z-=3.1+rnd())for(let x=-100+rnd()*4;x<100;){const w=1.7+rnd()*2.9,near=Math.min(1,Math.abs(x)/38),h=(1.4+rnd()**2.2*(z<-34?15:8))*(.5+near*.75)*(rnd()<.05?1.6:1)*(x<-14&&z>-40?.62:1);if(rnd()<.8)box(x+w/2,.2,z+rnd()*1.6,w,h,1.8+rnd()*2,0,rnd()*97);x+=w+.35+rnd()*2.2}
for(let i=0;i<70;i++){const s=i%2?1:-1,x=s*(21+rnd()*50),z=-8+rnd()*13-(Math.abs(x)-21)*.1;box(x,.2,z,2+rnd()*2.4,1.2+rnd()**2*(s<0?3.4:7),2+rnd()*2,0,rnd()*97)}box(60,0,-2,76,.22,20,2,4);box(-60,0,-2,76,.22,20,2,4);
const NB=boxes.length/8,vBox=gl.createVertexArray();gl.bindVertexArray(vBox);buf(new Float32Array(cube));attr(0,3,6,0);attr(1,3,6,3);buf(new Float32Array(boxes));attr(2,3,8,0,1);attr(3,3,8,3,1);attr(4,2,8,6,1);
const quad=buf(new Float32Array([-1,-1,1,-1,-1,1,1,1]));
const PB=new Float32Array(16*420),vPane=gl.createVertexArray(),bPane=buf(PB.byteLength,gl.DYNAMIC_DRAW);gl.bindVertexArray(vPane);gl.bindBuffer(gl.ARRAY_BUFFER,quad);attr(0,2,2,0);gl.bindBuffer(gl.ARRAY_BUFFER,bPane);
const paneAt=o=>{gl.bindBuffer(gl.ARRAY_BUFFER,bPane);attr(1,3,16,o,1);attr(2,2,16,o+3,1);attr(3,3,16,o+5,1);attr(4,4,16,o+8,1);attr(5,4,16,o+12,1)};paneAt(0);
const DB=new Float32Array(8*2600),vDot=gl.createVertexArray(),bDot=buf(DB.byteLength,gl.DYNAMIC_DRAW);gl.bindVertexArray(vDot);gl.bindBuffer(gl.ARRAY_BUFFER,quad);attr(0,2,2,0);gl.bindBuffer(gl.ARRAY_BUFFER,bDot);attr(1,4,8,0,1);attr(2,4,8,4,1);
const vSea=gl.createVertexArray();gl.bindVertexArray(vSea);gl.bindBuffer(gl.ARRAY_BUFFER,quad);attr(gl.getAttribLocation(SEA.p,'a'),2,2,0);
const vBird=gl.createVertexArray();gl.bindVertexArray(vBird);buf(new Float32Array([0,0,.5,0,0,-.5,1,0,-.35,0,0,.5,-1,0,-.35,0,0,-.5]));attr(0,3,3,0);
const vNone=gl.createVertexArray();

// ---------- Textures: numbers and rooftop signs from one canvas, and the light that spills from the windows onto the wall
const tex=(f=gl.LINEAR)=>{const t=gl.createTexture();gl.bindTexture(gl.TEXTURE_2D,t);for(const[a,b]of[[gl.TEXTURE_MIN_FILTER,f],[gl.TEXTURE_MAG_FILTER,gl.LINEAR],[gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE],[gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE]])gl.texParameteri(gl.TEXTURE_2D,a,b);return t};
const ac=document.createElement('canvas');ac.width=1024;ac.height=1024;const q=ac.getContext('2d'),face='Inter,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif';q.fillStyle='#fff';q.textAlign='center';q.textBaseline='middle';q.font='600 62px '+face;for(let i=0;i<48;i++)q.fillText(i,(i%8)*128+64,(i>>3)*85+44);
q.font='500 116px '+face;['node-01','node-02','node-03'].forEach((s,i)=>q.fillText(s,(i%2)*512+256,590+(i>>1)*200));
const atlas=tex(gl.LINEAR_MIPMAP_LINEAR);gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL,false);gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,ac);gl.generateMipmap(gl.TEXTURE_2D);
const num=n=>[(n%8)*.125,(n>>3)*85/1024,(n%8+1)*.125,((n>>3)+1)*85/1024],sign=i=>[(i%2)*.5,(510+(i>>1)*200)/1024,(i%2+1)*.5,(670+(i>>1)*200)/1024];
const SP=new Uint8Array(15*13*4),spill=tex();gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,15,13,0,gl.RGBA,gl.UNSIGNED_BYTE,SP);

// ---------- Targets
let W=1,H=1,cw=1,ch=1,scale=1,small=false,R={};
const target=(w,h,ms)=>{const f=gl.createFramebuffer(),o={f,w,h};gl.bindFramebuffer(gl.FRAMEBUFFER,f);if(ms){o.c=gl.createRenderbuffer();gl.bindRenderbuffer(gl.RENDERBUFFER,o.c);gl.renderbufferStorageMultisample(gl.RENDERBUFFER,ms,IF,w,h);gl.framebufferRenderbuffer(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.RENDERBUFFER,o.c)}else{o.t=tex();gl.texImage2D(gl.TEXTURE_2D,0,IF,w,h,0,FM,TY,null);gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.TEXTURE_2D,o.t,0)}
 if(ms!==undefined){o.d=gl.createRenderbuffer();gl.bindRenderbuffer(gl.RENDERBUFFER,o.d);gl.renderbufferStorageMultisample(gl.RENDERBUFFER,ms||0,gl.DEPTH_COMPONENT24,w,h);gl.framebufferRenderbuffer(gl.FRAMEBUFFER,gl.DEPTH_ATTACHMENT,gl.RENDERBUFFER,o.d)}return o};
const drop=o=>{if(!o)return;gl.deleteFramebuffer(o.f);if(o.t)gl.deleteTexture(o.t);if(o.c)gl.deleteRenderbuffer(o.c);if(o.d)gl.deleteRenderbuffer(o.d)};
function size(){cw=innerWidth;ch=cv.clientHeight||innerHeight;const phone=cw<=900||ch<500;small=cw<=900&&!(ch<500&&cw>ch);const d=Math.min(devicePixelRatio||1,phone?1.75:2,Math.sqrt((phone?1.6e6:3.6e6)/(cw*ch)))*scale;W=Math.max(2,cw*d|0);H=Math.max(2,ch*d|0);cv.width=W;cv.height=H;for(const k in R)k==='m'?R.m.forEach(drop):drop(R[k]);
 const ms=Math.min(4,gl.getInternalformatParameter(gl.RENDERBUFFER,IF,gl.SAMPLES)?.[0]||0);R={a:target(W,H,ms||undefined),s:target(W,H),r:target(W>>1,H>>1,0),m:[1,2,3,4,5,6].map(i=>target(Math.max(2,W>>i),Math.max(2,H>>i))),g:target(W>>2||1,H>>2||1)};if(!ms){drop(R.a);R.a=target(W,H,0)}R.ms=0;delete R.ms}

// ---------- Camera: a path through the night, [T, eye, look at, lens]
const wb=broken.s.p,CAM=[[0,[6,2.4,31],[0,6.9,0],.36],[.75,[-5,6.5,28],[0,6.6,0],.35],[1.15,[-10.5,9.5,24],[0,6.6,0],.355],[1.85,[-7,5,23],[0,6.7,0],.36],[2.15,[10,6.4,20.5],[0,6.6,1],.36],[2.85,[15.5,9,16.5],[.6,6.6,1],.37],[3.15,[9.5,15.5,21],[0,6.4,0],.37],[3.6,[-2,5.5,26],[0,7.4,0],.355],[3.95,[-11,2.1,20],[0,7.8,0],.4],[4.2,[-2,7,25],[0,7.3,1],.345],[4.85,[3,7.8,24],[0,7.3,1],.345],[5.12,[wb[0]+.9,wb[1]+.35,9],[wb[0],wb[1],2],.3],[5.3,[wb[0]+.55,wb[1]+.14,5.1],[wb[0]+.02,wb[1]-.02,2],.29],[5.66,[wb[0]-.6,wb[1]+.2,5],[wb[0]+.02,wb[1]-.02,2],.29],[5.95,[-10,9,21],[-.6,6.6,0],.35],[6.12,[-11.5,12.5,23.5],[0,6.8,0],.37],[6.45,[-1,9.5,26],[0,7,0],.36],[6.8,[10.5,8.5,23.5],[0,7,0],.37],[7.2,[8,3,28],[0,7,0],.36],[8,[0,2.1,32],[0,7.3,0],.37]];
const cam=T=>{let i=0;while(i<CAM.length-2&&T>CAM[i+1][0])i++;const g=j=>CAM[clamp(j,0,CAM.length-1)],a=g(i-1),b=g(i),c=g(i+1),d=g(i+2),u=span(T,b[0],c[0]),dt=c[0]-b[0];const f=(A,B,C,D)=>{const m0=i?(C-A)/(c[0]-a[0])*dt:0,m1=i<CAM.length-2?(D-B)/(d[0]-b[0])*dt:0,u2=u*u,u3=u2*u;return(2*u3-3*u2+1)*B+(u3-2*u2+u)*m0+(3*u2-2*u3)*C+(u3-u2)*m1};
 return{e:[0,1,2].map(k=>f(a[1][k],b[1][k],c[1][k],d[1][k])),l:[0,1,2].map(k=>f(a[2][k],b[2][k],c[2][k],d[2][k])),z:f(a[3],b[3],c[3],d[3])}};
// Where the disc hangs on the screen (x, y, size), relative to the middle of the scene
const ORB=[[0,0,.13,.62],[.7,-.45,.5,.36],[1.1,-.62,.62,.2],[1.9,-.35,.66,.18],[2.5,-.55,.62,.17],[3.2,-.1,.72,.17],[3.9,.35,.62,.18],[4.5,.42,.6,.18],[5.9,.5,.5,.18],[6.2,.56,.2,.2],[6.5,.6,-.35,.22]],SUN=[[6.5,0,-1.15,.64],[7.1,0,-.45,.66],[7.6,0,.06,.66],[8,0,.2,.62]];
const along=(L,T)=>{let i=0;while(i<L.length-2&&T>L[i+1][0])i++;const a=L[i],b=L[i+1],t=soft(span(T,a[0],b[0]));return a.slice(1).map((x,k)=>lerp(x,b[k+1],t))};
const lin=h=>[1,3,5].map(i=>(parseInt(h.slice(i,i+2),16)/255)**2.2),DAY=[[0,'#0c0a1c','#231836','#5e3350','#b8644f'],[1,'#080714','#171130','#3a2444','#7a4350'],[3,'#04050d','#0c0c1e','#1d1a38','#3c2c4a'],[5.4,'#04050d','#0d0e22','#1f2044','#443555'],[6.5,'#0c1230','#2c2756','#7a4a72','#d07a66'],[7.2,'#2a3a78','#7c5a90','#e88f7a','#ffcf94'],[8,'#5583bd','#a9a2c6','#ffb994','#ffd6ac']].map(([t,...c])=>[t,...c.map(lin)]);
const tone=T=>{let i=0;while(i<DAY.length-2&&T>DAY[i+1][0])i++;const a=DAY[i],b=DAY[i+1],t=span(T,a[0],b[0]);return[1,2,3,4].map(k=>a[k].map((x,j)=>lerp(x,b[k][j],t)))};

const mul=(a,b)=>{const o=new Float32Array(16);for(let c=0;c<4;c++)for(let r=0;r<4;r++)for(let k=0;k<4;k++)o[c*4+r]+=a[k*4+r]*b[c*4+k];return o},sub=(a,b)=>a.map((x,i)=>x-b[i]),dot=(a,b)=>a[0]*b[0]+a[1]*b[1]+a[2]*b[2],cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]],unit=a=>{const l=Math.hypot(...a);return a.map(x=>x/l)};
const inv=m=>{const o=new Float32Array(16),s=[];for(let r=0;r<4;r++)s.push([0,1,2,3].map(c=>m[c*4+r]).concat([0,1,2,3].map(c=>+(c===r))));for(let i=0;i<4;i++){let p=i;for(let r=i;r<4;r++)if(Math.abs(s[r][i])>Math.abs(s[p][i]))p=r;[s[i],s[p]]=[s[p],s[i]];const d=s[i][i];s[i]=s[i].map(x=>x/d);for(let r=0;r<4;r++)if(r!==i){const f=s[r][i];s[r]=s[r].map((x,k)=>x-f*s[i][k])}}for(let r=0;r<4;r++)for(let c=0;c<4;c++)o[c*4+r]=s[r][c+4];return o};

// ---------- One frame
let VP=null,eye=[0,0,0],pn=0,dn=0,born=0,px=0,py=0,last=0,lastT=0,rush=0;const sparks=[],shots=[],box3=new Map();
const pane=(p,s,r,k,uv=[0,0,0,0])=>{if(pn<420)PB.set([...p,...s,...r,...k,...uv],16*pn++)},dotp=(p,s,c,a)=>{if(dn<2600&&a>.003)DB.set([p[0],p[1],p[2],s,c[0],c[1],c[2],a],8*dn++)};
const GOLD=[1.7,1.05,.52],HOT=[3.4,2.6,1.7],BLUE=[.8,1.3,3.4],RED=[3,.35,.2],WS=[1.04,.68],KN={new:1,wait:2,busy:3,ok:4,bad:5,fix:6},SC={new:[60,50,90],wait:[255,140,50],busy:[255,215,160],ok:[215,150,100],bad:[255,40,30],fix:[80,130,255]};
const bez=(a,b,c,d,k)=>{const j=1-k;return[0,1,2].map(i=>j*j*j*a[i]+3*j*j*k*b[i]+3*j*k*k*c[i]+k*k*k*d[i])};
function scene(T,t,dt,hover){pn=dn=0;box3.clear();SP.fill(0);const day=span(T,6.7,7.7),night=1-day,l6=T-6,up=calm?9:(t-born)/2.4;
 const spillAt=(s,c,a)=>{const i=((ROWS[s.h]-1-s.r+1)*15+s.h*5+1+s.c)*4;for(let k=0;k<3;k++)SP[i+k]=c[k]*a},away=[];
 for(const s of SLOTS){let m=s.m;if(m&&m.to&&T>=m.f0&&T<m.b1){away.push(m);m=null}const on=m?clamp((up-.25-(1-s.r/11)*.7-m.ph*.5)*4):0;if(!m||on<=0){pane(s.p,WS,[0,0,0],[0,0,1,.3]);continue}
  const[st,p]=state(m,T),kick=st==='ok'&&m.t1&&T<m.t1+.06?1+2.2*(1-(T-m.t1)/.06):1;let n=0;if(st==='wait'){const a=seen(m);n=span(T,a+.02,a+.08)*(1-span(T,1.94,2.05))}
  pane(s.p,WS,[0,0,0],[KN[st],st==='wait'?n:p,on*kick,m.ph],num(m.up));spillAt(s,SC[st],on*(st==='ok'?.8:1));box3.set(m,s.p);
  if(m===hover)pane([s.p[0],s.p[1],s.p[2]+.12],[1.2,.84],[0,0,0],[7,(t*.6)%1,1.6,0]);
  if(st==='busy'&&!calm&&Math.random()<dt*9&&sparks.length<700)sparks.push({p:[s.p[0]+(Math.random()-.5)*.9,s.p[1]+.3,s.p[2]+.1],v:[(Math.random()-.5)*.3,.5+Math.random()*.9,.15+Math.random()*.5],l:1,d:.45,c:GOLD,s:.05});
  if(st==='fix'&&!calm&&Math.random()<dt*70)for(let i=0;i<3;i++)sparks.push({p:[s.p[0]+(p-.5)*.8,s.p[1]-.05,s.p[2]+.06],v:[(Math.random()-.5)*2,.6+Math.random()*1.5,.5+Math.random()*1.6],l:1,d:1.5,c:Math.random()<.5?BLUE:HOT,s:.022,g:4})}
 // machines on the move, tumbling through the air
 for(const m of away){let a,b,p;if(T<m.f1)a=m.s.p,b=m.to.p,p=(T-m.f0)/(m.f1-m.f0);else if(T<m.b0){pane(m.to.p,WS,[0,0,0],[4,1,1,m.ph]);spillAt(m.to,SC.ok,.8);box3.set(m,m.to.p);continue}else a=m.to.p,b=m.s.p,p=(T-m.b0)/(m.b1-m.b0);
  const side=(b[0]-a[0])*.18,c1=[a[0]+side,a[1]+1.2+m.ph*2,a[2]+3+m.ph*4.5],c2=[b[0]-side,b[1]+1.4+m.ph*2,b[2]+3.4+m.ph*4],k=ease(p),z=1+.35*Math.sin(p*Math.PI),pos=bez(a,c1,c2,b,k);pos[2]+=.02;pane(pos,[WS[0]*z,WS[1]*z],[Math.sin(k*Math.PI*2)*.55,Math.sin(k*Math.PI*2)*.4,k*Math.PI*2*(m.ph>.5?1:-1)],[4,1,1.75*(1-day*.4),m.ph]);
  for(let i=1;i<26;i++){const q=clamp(k-i*.0115);dotp(bez(a,c1,c2,b,q),.42*(1-i/27)+.05,GOLD,(1-i/26)*.42*Math.sin(clamp(p*1.02)*Math.PI)**.5)}}
 // a copy of every machine that is about to change: panes of glass that lift off the wall
 const l2=T-2;if(l2>.02&&l2<1.12)for(const m of M)if(m.up){const d=(m.s.r+m.s.c*.6)*.03,a=out(span(l2,.06+d,.42+d)),b=ease(span(l2,.74+d*.4,1.04+d*.4));if(a>0&&b<1)for(let i=1;i<4;i++){const z=a*(1-b)*i*(.62+.2*m.ph);pane([m.s.p[0],m.s.p[1],m.s.p[2]+z],WS,[0,0,0],[7,span(l2,.06+d,.62+d),(1.15-i*.24)*Math.min(1,a*3)*(1-b),m.ph])}}
 // rooftop signs
 ROWS.forEach((n,i)=>{const off=i===1?span(l6,.33,.36)*(1-span(l6,.6,.62)):0,fl=i===1&&l6>.58&&l6<.66?(Math.sin(l6*900)>.0?1:.2):1;pane([(i-1)*5.6,.3+HH[i]+.86,1.92],[3.3,1.03],[0,0,0],[8,0,(1-off)*fl*(1-day*.72)*clamp((up-.9-i*.15)*3),0],sign(i))});
 // the lights that never sleep
 for(let i=0;i<54;i++){const L=i%2,v=((t*(L?.013:-.011)*(1+(i%5)*.08)+i*.137)%1+1)%1,x=(v-.5)*180;dotp([x,.55,-8.6-L*.5],.085,L?[2.6,2.1,1.5]:[2.4,.3,.15],.75*night+.1)}
 HH.forEach((h,i)=>{const dark=i===1&&l6>.33&&l6<.6,b=calm?1:Math.max(0,Math.sin(t*1.9+i*2.1))**3;if(!dark)dotp([(i-1)*5.6+1.35,h+2.75+i%2,-1.2],.5,RED,(.12+b*.9)*(night*.9+.1))});
 // updates come down as comets
 for(const m of M)if(m.up){const a=(T-(m.t0-.15))/.15;if(a>0&&a<1.25){const e=m.s.p,o=orb0,c1=[lerp(o[0],e[0],.35)+(m.ph-.5)*16,Math.max(o[1]*.55,e[1]+7),lerp(o[2],e[2],.4)],c2=[e[0]+(m.ph-.5)*5,e[1]+3.5,e[2]+5+m.ph*4],k=a<1?a*a*(1.6-.6*a):1;for(let i=0;i<46;i++){const q=k-i*.0062*(1+a);if(q<0||a>=1)break;dotp(bez(o,c1,c2,e,q),(i?.26*(1-i/46)+.03:.36),i<4?HOT:GOLD,(1-i/46)**1.6*.85)}
   if(a>=1){const f=1-(a-1)/.25;dotp([e[0],e[1],e[2]+.2],1.9*(1.4-f*.4),HOT,f*f*.8)}}}
 // the twins, tied together over the roofs
 const l4=span(T,4.04,4.2)*(1-span(T,4.95,5.05));if(l4>0){const a=twin1.s.p,b=twin2.s.p,c1=[a[0]+1.2,a[1]+3,a[2]+5.5],c2=[b[0]-1.2,b[1]+3,b[2]+5.5];for(let i=0;i<=150;i++){const k=i/150;if(k>l4*1.01)break;const w=(k*3-t*.45)%1,g=Math.exp(-((w<0?w+1:w)**2)*40);dotp(bez(a,c1,c2,b,k),.055+g*.13,g>.2?HOT:GOLD,(.5+g*.9)*l4)}
  for(const m of[twin1,twin2])pane([m.s.p[0],m.s.p[1],m.s.p[2]+.1],[1.2,.84],[0,0,0],[7,(t*.5)%1,l4*1.5,0])}
 if(T>5.24&&T<5.42&&!calm){const k=(t*.9)%1;pane([wb[0],wb[1],wb[2]+.06],[1.1+k*.9,.74+k*.9],[0,0,0],[7,2,(1-k)*.7,0])}
 // the host starts again: light runs up the building
 if(l6>.42&&l6<.64&&!calm&&Math.random()<dt*60){const y=.3+ease(span(l6,.43,.6))*HH[1];sparks.push({p:[(Math.random()-.5)*4.4,y,2.35],v:[(Math.random()-.5)*.8,.6+Math.random(),.3+Math.random()],l:1,d:.9,c:GOLD,s:.05})}
 for(let i=sparks.length;i--;){const s=sparks[i];s.l-=dt*s.d;if(s.l<=0){sparks.splice(i,1);continue}if(s.g)s.v[1]-=s.g*dt;for(let k=0;k<3;k++)s.p[k]+=s.v[k]*dt;dotp(s.p,s.s*(.5+s.l),s.c,s.l*s.l*1.2)}
 for(let i=shots.length;i--;){const s=shots[i],a=(t-s.t)/1.15;if(a>1){shots.splice(i,1);continue}for(let j=0;j<40;j++){const k=out(a)-j*.0085;if(k<0)break;dotp([0,1,2].map(q=>s.a[q]+s.b[q]*k),j?.3:.5,j<3?HOT:GOLD,Math.sin(a*Math.PI)*(1-j/40)**2*night)}}
 // dust in the air, close to the lens
 if(!calm)for(let i=0;i<70;i++){const f=k=>{const x=Math.sin(i*127.1+k*311.7)*43758.5453;return x-Math.floor(x)},x=(f(1)*24+t*.12*(1+f(4)))%24-12,y=(f(2)*12+t*.05)%12,z=f(3)*14+3;dotp([x+eye[0]*.45,y,z],.018+f(5)*.02,GOLD,.16*night*(.5+.5*Math.sin(t+i)))}
 return{day,night}}
let orb0=[0,20,-60];
// fin: the closing scene, the same city from across the water; k is how far the moon is up
function draw(T,t,ptr={x:0,y:0},hover=null,fin=null){if(!born)born=t;const dt=Math.min(.05,Math.max(0,t-last));last=t;px+=(ptr.x-px)*Math.min(1,dt*3.2);py+=(ptr.y-py)*Math.min(1,dt*3.2);rush+=(Math.min(1,Math.abs(T-lastT)/Math.max(dt,.004)*.5)-rush)*Math.min(1,dt*6);lastT=T;if(fin)rush=0;
 const C=fin?{e:[lerp(-9,0,fin.k),lerp(6.5,3.4,fin.k),lerp(52,60,fin.k)],l:[0,6,0],z:.36}:cam(T),asp=W/H,sx=small||fin?0:.41,sy=fin?(small?-.33:-.37):small?.40:0,near=T>5.05&&T<5.9?.35:1,intro=calm||fin?0:(1-out(clamp((t-born)/3.4)))*(1-span(T,0,.5));
 let e=C.e.slice(),l=C.l.slice();const vx=sub(l,e),ln=Math.hypot(...vx),sd=unit(cross(vx,[0,1,0])),idle=calm?0:1;const ox=(px*.055+Math.sin(t*.21)*.012*idle)*ln*near,oy=(-py*.03+Math.sin(t*.17+1)*.006*idle)*ln*near;e=e.map((x,i)=>x+sd[i]*ox);e[1]=Math.max(.7,e[1]+oy);e[1]+=intro*15;e[2]+=intro*16;l[1]+=intro*5;eye=e;
 const f=unit(sub(l,e)),r=unit(cross(f,[0,1,0])),u=cross(r,f),V=new Float32Array([r[0],u[0],-f[0],0,r[1],u[1],-f[1],0,r[2],u[2],-f[2],0,-dot(r,e),-dot(u,e),dot(f,e),1]);
 const th=C.z*Math.max(1,fin?.62/asp:.98/(asp*(small?1:.6)))*(1+rush*.05),n=.12,fa=400,P=new Float32Array([1/(th*asp),0,0,0,0,1/th,0,0,-sx,-sy,(fa+n)/(n-fa),-1,0,0,2*fa*n/(n-fa),0]);VP=mul(P,V);const flip=new Float32Array([1,0,0,0,0,-1,0,0,0,0,1,0,0,0,0,1]),VM=mul(VP,flip);
 const sunny=T>=6.5,O=fin?[0,lerp(-.62,.13,fin.k),.4]:along(sunny?SUN:ORB,T),fit=small?asp*1.15/.62*.62:1,qx=(O[0]*(small?.62:1)*asp*(small?1:.62)*th),qy=O[1]*th*(small?.55:1),qr=O[2]*th*(small?Math.min(1,asp*1.42):1),da=sunny||fin?1:1-span(T,6.3,6.5);
 const vd=[qx,qy,-1],wd=[0,1,2].map(i=>r[i]*vd[0]+u[i]*vd[1]-f[i]*vd[2]),wu=unit(wd);orb0=[0,1,2].map(i=>e[i]+wu[i]*70);if(orb0[1]<4)orb0[1]=4;
 const S=tone(fin?.12:T),{day,night}=scene(T,t,dt,hover),sc=sunny?[1.0,.52,.22].map((x,i)=>lerp([1,.35,.16][i],[1,.62,.32][i],day)*1.15):[.75,.52,.38];const li=unit(sunny?[wu[0]*.6-.35,Math.max(.25,wu[1]),.35]:[wu[0]*.5,.6,.55]);
 const l6=T-6,dark=1-span(l6,.33,.39),boot=l6>.42&&l6<.62?ease(span(l6,.43,.6))*1.06:-1,host=[1,l6>.33&&l6<.61?(l6<.42?dark:.0):1,1,boot];
 gl.bindBuffer(gl.ARRAY_BUFFER,bPane);gl.bufferSubData(gl.ARRAY_BUFFER,0,PB,0,pn*16);gl.bindBuffer(gl.ARRAY_BUFFER,bDot);gl.bufferSubData(gl.ARRAY_BUFFER,0,DB,0,dn*8);gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,spill);gl.texSubImage2D(gl.TEXTURE_2D,0,0,0,15,13,gl.RGBA,gl.UNSIGNED_BYTE,SP);
 const VR=new Float32Array([V[0],V[1],V[2],V[4],V[5],V[6],V[8],V[9],V[10]]);
 const use=(p,vp)=>{gl.useProgram(p.p);const U=p.U;gl.uniformMatrix4fv(U.uVP,false,vp);gl.uniformMatrix3fv(U.uV,false,VR);gl.uniform3fv(U.uEye,vp===VM?[e[0],-e[1],e[2]]:e);S.forEach((c,i)=>gl.uniform3fv(U['uS'+i],c));gl.uniform3f(U.uDisc,qx,qy,qr);gl.uniform3fv(U.uSunCol,sc);gl.uniform3fv(U.uLight,li);for(const[k,v]of[['uT',T],['uDay',day],['uSun',+sunny],['uNight',night],['uTime',calm?0:t],['uDiscA',da]])gl.uniform1f(U[k],v);return U};
 // opaque panes first, then glass and signs
 const solid=[],glass=[];for(let i=0;i<pn;i++)(PB[16*i+8]>6.5&&PB[16*i+8]<8.5?glass:solid).push(i);const arr=new Float32Array(pn*16);[...solid,...glass].forEach((j,i)=>arr.set(PB.subarray(16*j,16*j+16),16*i));gl.bindBuffer(gl.ARRAY_BUFFER,bPane);gl.bufferSubData(gl.ARRAY_BUFFER,0,arr);
 const world=(vp,mir)=>{gl.enable(gl.DEPTH_TEST);gl.depthMask(true);gl.disable(gl.BLEND);gl.clear(gl.DEPTH_BUFFER_BIT);
  let U=use(BOX,vp);gl.uniform1i(U.uSpill,0);gl.bindTexture(gl.TEXTURE_2D,spill);gl.uniform4fv(U.uHost,host);gl.bindVertexArray(vBox);gl.drawArraysInstanced(gl.TRIANGLES,0,30,NB);
  U=use(PANE,vp);gl.uniform1i(U.uAtlas,0);gl.bindTexture(gl.TEXTURE_2D,atlas);gl.bindVertexArray(vPane);paneAt(0);gl.drawArraysInstanced(gl.TRIANGLE_STRIP,0,4,solid.length);
  if(!mir){U=use(SEA,vp);gl.uniform1i(U.uMir,0);gl.uniform2f(U.uRes,W,H);gl.bindTexture(gl.TEXTURE_2D,R.r.t);gl.bindVertexArray(vSea);gl.drawArrays(gl.TRIANGLE_STRIP,0,4)}
  gl.depthFunc(gl.LEQUAL);U=use(SKY,vp);gl.uniformMatrix4fv(U.uInv,false,inv(vp));gl.bindVertexArray(vNone);gl.drawArrays(gl.TRIANGLES,0,3);
  gl.depthMask(false);gl.enable(gl.BLEND);gl.blendFunc(gl.ONE,gl.ONE);U=use(PANE,vp);gl.uniform1i(U.uAtlas,0);gl.bindTexture(gl.TEXTURE_2D,atlas);gl.bindVertexArray(vPane);paneAt(solid.length*16);gl.drawArraysInstanced(gl.TRIANGLE_STRIP,0,4,glass.length);
  U=use(DOT,vp);gl.uniform2f(U.uPx,P[0],P[5]);gl.bindVertexArray(vDot);gl.drawArraysInstanced(gl.TRIANGLE_STRIP,0,4,dn);
  if(day>.12&&!calm){gl.blendFunc(gl.SRC_ALPHA,gl.ONE_MINUS_SRC_ALPHA);U=use(BIRD,vp);gl.uniform1f(U.uA,span(day,.12,.4));gl.bindVertexArray(vBird);gl.drawArraysInstanced(gl.TRIANGLES,0,6,15)}gl.disable(gl.BLEND);gl.depthMask(true)};
 gl.bindFramebuffer(gl.FRAMEBUFFER,R.r.f);gl.viewport(0,0,R.r.w,R.r.h);world(VM,true);
 gl.bindFramebuffer(gl.FRAMEBUFFER,R.a.f);gl.viewport(0,0,W,H);world(VP,false);
 gl.bindFramebuffer(gl.READ_FRAMEBUFFER,R.a.f);gl.bindFramebuffer(gl.DRAW_FRAMEBUFFER,R.s.f);gl.blitFramebuffer(0,0,W,H,0,0,W,H,gl.COLOR_BUFFER_BIT,gl.NEAREST);
 // light that glows, and rays past the towers
 gl.disable(gl.DEPTH_TEST);gl.bindVertexArray(vNone);const pass=(p,src,dst)=>{gl.bindFramebuffer(gl.FRAMEBUFFER,dst?dst.f:null);gl.viewport(0,0,dst?dst.w:W,dst?dst.h:H);gl.useProgram(p.p);gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,src.t);gl.uniform1i(p.U.uX,0)},tri=()=>gl.drawArrays(gl.TRIANGLES,0,3);
 let src=R.s;R.m.forEach((d,i)=>{pass(DOWN,src,d);gl.uniform2f(DOWN.U.uP,1/src.w,1/src.h);gl.uniform1f(DOWN.U.uTh,i?0:.62);tri();src=d});
 pass(RAYS,R.m[1],R.g);gl.uniform2f(RAYS.U.uC,(qx/(th*asp)+sx)*.5+.5,(qy/th+sy)*.5+.5);gl.uniform1f(RAYS.U.uK,sunny?.42*span(T,6.6,7.2):.2*da*(1-span(T,4.9,5.1)));tri();
 gl.enable(gl.BLEND);gl.blendFunc(gl.ONE,gl.ONE);for(let i=5;i>0;i--){pass(UP,R.m[i],R.m[i-1]);gl.uniform2f(UP.U.uP,1/R.m[i].w,1/R.m[i].h);gl.uniform1f(UP.U.uG,i>3?.85:.72);tri()}gl.disable(gl.BLEND);
 pass(END,R.s,null);const U=END.U;[[R.m[0].t,'uB'],[R.g.t,'uR']].forEach(([x,k],i)=>{gl.activeTexture(gl.TEXTURE1+i);gl.bindTexture(gl.TEXTURE_2D,x);gl.uniform1i(U[k],i+1)});gl.uniform1f(U.uTime,calm?0:t);gl.uniform1f(U.uShade,+!(small||fin));gl.uniform1f(U.uDay,day);gl.uniform1f(U.uE,lerp(1.18,.98,day));gl.uniform1f(U.uV2,.0016+rush*.02);gl.uniform3fv(U.uTint,[0,1,2].map(i=>lerp([.0032,.0028,.0095][i],[.03,.012,.04][i],day)));tri();gl.activeTexture(gl.TEXTURE0)}
const project=p=>{const x=VP[0]*p[0]+VP[4]*p[1]+VP[8]*p[2]+VP[12],y=VP[1]*p[0]+VP[5]*p[1]+VP[9]*p[2]+VP[13],w=VP[3]*p[0]+VP[7]*p[1]+VP[11]*p[2]+VP[15];return w<.1?null:[(x/w*.5+.5)*cw,(.5-y/w*.5)*ch,w]};
const pick=(x,y)=>{let b=null,bd=1e9;if(VP)for(const[m,p]of box3){const a=project([p[0]-.55,p[1]+.37,p[2]]),c=project([p[0]+.55,p[1]-.37,p[2]]);if(a&&c&&x>Math.min(a[0],c[0])-2&&x<Math.max(a[0],c[0])+2&&y>a[1]-2&&y<c[1]+2&&a[2]<bd){b=m;bd=a[2]}}return b};
const shoot=(x,y,t)=>{const nx=x/cw*2-1,ny=1-y/ch*2,I=inv(VP),q=(a,b)=>{const v=[0,1,2,3].map(i=>I[i]*a+I[4+i]*b+I[8+i]*.9+I[12+i]);return unit(sub([v[0]/v[3],v[1]/v[3],v[2]/v[3]],eye))},a=q(nx-.35,ny+.4),b=q(nx+.05,ny-.05),A=eye.map((e,i)=>e+a[i]*55),B=eye.map((e,i)=>e+b[i]*55);shots.push({t,a:A,b:sub(B,A)})};
size();draw(0,0);born=0;
return{draw,project,pick,shoot,size,slower(){if(scale<.55)return false;scale*=.82;size();return true},where:m=>box3.get(m),get small(){return small},height:HH}};
