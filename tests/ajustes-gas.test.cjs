// Ajustes desde la Sala (28-nov-2026): un editor cambia sólo los ajustes de la lista cerrada, con valores acotados.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const test=require('node:test');
function backend(filasIniciales){
  const c=vm.createContext({});
  vm.runInContext(fs.readFileSync('gas/Code.gs','utf8'),c);
  const filas=[['nombre','valor','descripcion'],...(filasIniciales||[['consejo_tope_vueltas','2','x'],['imagen_motores','cloudflare','no tocar']])];
  const bitacora=[];
  const hojaReglas={getDataRange:()=>({getValues:()=>filas.map(f=>f.slice())}),
    getRange:(fila,col)=>({setValue:v=>{filas[fila-1][col-1]=v}}),appendRow:f=>{filas.push(f.slice())}};
  c.validarContenidoEntrada_=()=>'';c.invalidarDia_=()=>{};c.hoy=()=>'2026-11-28';
  c.rolDe=k=>({'k-editor':'editor','k-sayri':'editor2','k-lector':'lector','k-agente':'agente','k-consejo':'consejo'})[k]||null;
  c.rolPorPortero_=()=>null;c.rolPorGracia_=()=>null;c.nombreDe=r=>r==='editor'?'Alejandro':r==='editor2'?'Sayri':r;
  c.json=x=>JSON.parse(JSON.stringify(x));
  c.hoja=n=>n==='REGLAS'?hojaReglas:null;c.bitacora=(e,d)=>bitacora.push([e,d||'']);
  const poner=(clave,set)=>c.doPost({postData:{contents:JSON.stringify({accion:'regla',clave,set})}});
  const valor=n=>(filas.find(f=>f[0]===n)||[])[1];
  return {c,filas,bitacora,poner,valor};
}
test('un editor cambia un ajuste de la lista y queda en la bitácora con su nombre',()=>{
  const b=backend();
  assert.deepEqual(b.poner('k-editor',{consejo_tope_vueltas:'3'}),{ok:true,editadas:1});
  assert.equal(b.valor('consejo_tope_vueltas'),'3');
  assert.deepEqual(b.bitacora,[['Reglas editadas: consejo_tope_vueltas','desde Ajustes · Alejandro']]);
  assert.deepEqual(b.poner('k-sayri',{cambio_en_monton:' Espera '}),{ok:true,editadas:1});
  assert.equal(b.valor('cambio_en_monton'),'espera','una regla que no existía se agrega, ya limpia');
  assert.match(b.filas.find(f=>f[0]==='cambio_en_monton')[2],/Ajustes de la Sala/,'con su descripción');
});
test('un editor no toca reglas fuera de la lista ni manda valores fuera de rango',()=>{
  for(const set of [{imagen_motores:'openai_broker'},{omni_flash_tope_dia:'50'},{nube_ejecuta_etapas:'voz,escena,corte'},
    {consejo_tope_vueltas:'99'},{consejo_tope_vueltas:'-1'},{cambio_en_monton:'siempre'},{semillero_activo:'tal vez'},
    {consejo_nube_cartas:'0'},{salida_activa:{a:1}},{__proto__:'1'},{constructor:'1'},{},
    {consejo_tope_vueltas:'3',imagen_motores:'openai_broker'}]){
    const b=backend(), antes=JSON.stringify(b.filas);
    assert.deepEqual(b.poner('k-editor',set),{error:'ese ajuste no se cambia desde la Sala'},JSON.stringify(set));
    assert.equal(JSON.stringify(b.filas),antes,'nada se escribe, ni la parte válida de un envío mixto');
    assert.deepEqual(b.bitacora,[]);
  }
});
test('lector y consejo no editan; el agente sigue editando cualquier regla como antes',()=>{
  for(const k of ['k-lector','k-consejo']){
    const b=backend();
    assert.deepEqual(b.poner(k,{consejo_tope_vueltas:'3'}),{error:'solo el agente edita reglas'});
    assert.equal(b.valor('consejo_tope_vueltas'),'2');
  }
  const b=backend();
  assert.deepEqual(b.poner('k-agente',{imagen_motores:'cloudflare,gemini',consejo_tope_vueltas:'99'}),{ok:true,editadas:2});
  assert.equal(b.valor('imagen_motores'),'cloudflare,gemini');assert.equal(b.valor('consejo_tope_vueltas'),'99');
  assert.deepEqual(b.bitacora,[['Reglas editadas: imagen_motores, consejo_tope_vueltas','']]);
});
test('la escalera y el video también se cambian desde Ajustes, sólo con sus valores (28-nov)',()=>{
  const b=backend();
  assert.deepEqual(b.poner('k-editor',{escalera_activa:'1'}),{ok:true,editadas:1});
  assert.deepEqual(b.poner('k-sayri',{nube_ejecuta_etapas:'voz,escena,corte,prospecto'}),{ok:true,editadas:1});
  assert.equal(b.valor('nube_ejecuta_etapas'),'voz,escena,corte,prospecto');
  assert.deepEqual(b.poner('k-editor',{nube_ejecuta_etapas:'prospecto'}),{ok:true,editadas:1});
  assert.equal(b.valor('nube_ejecuta_etapas'),'prospecto','en pausa');
  assert.deepEqual(b.poner('k-editor',{escalera_video_a_la_vez:'5'}),{ok:true,editadas:1});
  assert.deepEqual(b.poner('k-sayri',{escalera_video_hablado:'1'}),{ok:true,editadas:1});
  assert.equal(b.valor('escalera_video_hablado'),'1','voz integrada');
  assert.ok(b.poner('k-editor',{escalera_video_hablado:'si'}).error,'sólo 1 o 0');
  for(const set of [{nube_ejecuta_etapas:'escena'},{nube_ejecuta_etapas:''},{nube_ejecuta_etapas:'voz,escena,corte,prospecto,otro'},
    {escalera_activa:'2'},{escalera_video_a_la_vez:'0'},{escalera_video_a_la_vez:'6'}]){
    const c=backend(), antes=JSON.stringify(c.filas);
    assert.deepEqual(c.poner('k-editor',set),{error:'ese ajuste no se cambia desde la Sala'},JSON.stringify(set));
    assert.equal(JSON.stringify(c.filas),antes);
  }
});
