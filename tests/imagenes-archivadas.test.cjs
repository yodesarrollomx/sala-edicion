const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const {archivada,rescatar}=require('../medios-publicos.js');
const base='https://yodesarrollomx.github.io/sala-edicion/index.html';
test('una lámina retirada se busca una sola vez en la versión fija',()=>{
  const im={tagName:'IMG',src:'https://yodesarrollomx.github.io/sala-edicion/laminas/a-n2026-09-28/L1-1.jpg?v=1'};let frenos=0;
  const ev={target:im,stopImmediatePropagation(){frenos++}};
  assert.equal(rescatar(ev,base),true);
  assert.equal(im.src,'https://raw.githubusercontent.com/yodesarrollomx/sala-edicion/0958c157904070103055c8d65d1afbba680f38c0/laminas/a-n2026-09-28/L1-1.jpg');
  assert.equal(rescatar(ev,base),false);assert.equal(frenos,1);
});
test('no rescata otros sitios, videos ni rutas raras',()=>{
  for(const u of ['https://drive.google.com/laminas/a/L1.jpg','video/a.mp4','laminas/..%2f..%2fx.jpg','datos/x.json','icono-192.png'])assert.equal(archivada(u,base),'');
});
test('«Cómo va» lee el motivo aunque la evidencia llegue como texto',()=>{
  const html=fs.readFileSync('index.html','utf8'),i=html.indexOf('function motivoFallo'),ctx={};
  vm.runInNewContext(html.slice(i,html.indexOf('function evidenciaSrc',i))+';this.m=motivoFallo',ctx);
  assert.match(ctx.m({evidencia:'{"error":"requiere reescritura; ubicación vetada en corte.promesa: X"}'}),/hay que reescribirlo/);
  assert.equal(ctx.m({evidencia:'{"error":"cuota"}'}),'cuota');
  assert.equal(ctx.m({evidencia:'no-json',bloqueado_por:'falta_voz'}),'falta voz');
  assert.equal(ctx.m({}),'sin detalle');
});
