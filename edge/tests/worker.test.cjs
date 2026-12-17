'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const { pathToFileURL } = require('node:url');

let workerMod;

async function loadWorker() {
  if (!workerMod) {
    const fileUrl = pathToFileURL(path.resolve(__dirname, '../src/worker.js')).href;
    workerMod = await import(fileUrl);
  }
  return workerMod;
}

function createMemoryKV(initial = {}) {
  const store = new Map();
  for (const [k, v] of Object.entries(initial)) {
    store.set(k, typeof v === 'string' ? v : JSON.stringify(v));
  }
  const puts = [];
  return {
    store,
    puts,
    async get(key, type) {
      if (!store.has(key)) return null;
      const raw = store.get(key);
      if (type === 'json') {
        try {
          return JSON.parse(raw);
        } catch (_e) {
          return null;
        }
      }
      return raw;
    },
    async put(key, value) {
      const str = typeof value === 'string' ? value : JSON.stringify(value);
      puts.push({ key, value: str });
      store.set(key, str);
    },
    async delete(key) {
      store.delete(key);
    }
  };
}

function createMockCtx() {
  const promises = [];
  return {
    promises,
    waitUntil(p) {
      promises.push(Promise.resolve(p));
    },
    async flush() {
      await Promise.all(promises);
    }
  };
}

function makeJsonResponse(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json' }
  });
}

function buildBaseEnv(kv) {
  return {
    EMBUDO_KV: kv || createMemoryKV(),
    PORTERO_URL: 'https://portero.test.local/exec',
    MEDIOS_URL: 'https://static.test.local/medios-publicos.json',
    EMBUDO_JSON_URL: 'https://static.test.local/embudo.json',
    SALA_GAS_EXEC: 'https://sala.test.local/exec',
    SALA_CLAVE_AGENTE: 'agente_secret_demo_12345',
    AURUM_BOARD_GAS: 'https://aurum.test.local/exec',
    AURUM_BOARD_KEY: 'board_secret_demo_98765'
  };
}

function samplePayloads() {
  return {
    medios: { schema: 1, repo: 'yodesarrollomx/sala-edicion', entries: { 'img/a.jpg': { url: 'https://example.test/a.jpg' } } },
    embudo: { semana: '2026-W50', piezas_publicadas: 6 },
    dia: { fecha: '2026-12-16', propuestas: [{ id: 'p-1', titulo: 'Carrusel PPP' }] },
    expedientes: { ok: true, expedientes: { 'pieza-01': { estado: 'lista' } }, publicadas: [] },
    board: {
      kpis: { leads: 42, citas: 9, clientes: 3 },
      gasto: { semana_actual: 4500 },
      auto_ppp: {
        activo: true,
        periodo: 'ultimos_30_dias',
        citas_total: 9,
        citas_calendar: 8,
        citas_con_grabacion: 6,
        cierres_total: 3,
        cierres_flujo: 3,
        cierres_facturas: 2,
        ultima_sincronizacion: '2026-12-16T15:00:00.000Z',
        fuentes: ['Google Calendar', 'Grabaciones y notas Meet', 'Flujo (pagos PPP)', 'Gmail (facturas y comprobantes)']
      }
    }
  };
}

test('GET /health responde 200 con metadatos del servicio', async () => {
  const mod = await loadWorker();
  mod.clearSessionCache();

  const req = new Request('https://edge.test/health', { method: 'GET' });
  const res = await mod.handleRequest(req, buildBaseEnv(), createMockCtx());
  assert.equal(res.status, 200);
  const body = await res.json();
  assert.deepEqual(body, {
    ok: true,
    service: 'yod-embudo-edge',
    version: '1.0.0'
  });
});

test('CORS estricto: permite sólo los 3 orígenes oficiales y rechaza otros sin reflejarlos', async () => {
  const mod = await loadWorker();
  mod.clearSessionCache();

  for (const allowed of ['https://yodesarrollomx.github.io', 'https://tableros.yodesarrollo.mx', 'https://yod-portal.pages.dev']) {
    const preflight = new Request('https://edge.test/snapshot', {
      method: 'OPTIONS',
      headers: { Origin: allowed }
    });
    const preRes = await mod.handleRequest(preflight, buildBaseEnv(), createMockCtx());
    assert.equal(preRes.status, 204);
    assert.equal(preRes.headers.get('Access-Control-Allow-Origin'), allowed);
    assert.equal(preRes.headers.get('Vary'), 'Origin');

    const getReq = new Request('https://edge.test/health', {
      method: 'GET',
      headers: { Origin: allowed }
    });
    const getRes = await mod.handleRequest(getReq, buildBaseEnv(), createMockCtx());
    assert.equal(getRes.status, 200);
    assert.equal(getRes.headers.get('Access-Control-Allow-Origin'), allowed);
  }

  const badOrigins = [
    'https://evil.example.com',
    'https://yodesarrollomx.github.io.evil.com',
    'http://yodesarrollomx.github.io',
    'https://tableros.yodesarrollo.mx.attacker.test',
    'https://yod-portal.pages.dev.evil.com',
    'https://evil-yod-portal.pages.dev'
  ];

  for (const bad of badOrigins) {
    const req = new Request('https://edge.test/health', {
      method: 'GET',
      headers: { Origin: bad }
    });
    const res = await mod.handleRequest(req, buildBaseEnv(), createMockCtx());
    assert.equal(res.status, 403);
    assert.equal(res.headers.get('Access-Control-Allow-Origin'), null);
    const body = await res.json();
    assert.equal(body.ok, false);
    assert.equal(body.error, 'origen_no_permitido');
  }
});

test('GET /snapshot es fail-closed: sin token, token inválido, Portero caído y usuario sin permiso MK', async () => {
  const mod = await loadWorker();
  mod.clearSessionCache();

  const kv = createMemoryKV({
    [mod.SNAPSHOT_KEY]: {
      schema: 1,
      dia: { propuestas: [] },
      expedientes: { expedientes: {} },
      medios: {},
      embudo: {},
      marketing: { kpis: { leads: 1 } },
      auto_ppp: null,
      updated_at: '2026-12-16T15:00:00.000Z',
      source_status: {}
    }
  });
  const env = buildBaseEnv(kv);

  // 1. Sin token -> 401
  const noTokRes = await mod.handleRequest(
    new Request('https://edge.test/snapshot'),
    env,
    createMockCtx(),
    { fetchImpl: async () => { throw new Error('no debe llamar red'); } }
  );
  assert.equal(noTokRes.status, 401);

  // 2. Token inválido (ok: false) -> 401
  const invalidRes = await mod.handleRequest(
    new Request('https://edge.test/snapshot', {
      headers: { Authorization: 'Bearer tok_invalido' }
    }),
    env,
    createMockCtx(),
    {
      fetchImpl: async () => makeJsonResponse({ ok: false, error: 'expirado' }, 200)
    }
  );
  assert.equal(invalidRes.status, 401);

  // 3. Token enviado sólo por query ?k= (sin Authorization: Bearer) -> rechazado 401 [BAJO-3]
  const queryTokRes = await mod.handleRequest(
    new Request('https://edge.test/snapshot?k=tok_en_query'),
    env,
    createMockCtx(),
    { fetchImpl: async () => { throw new Error('no debe aceptar token por query string'); } }
  );
  assert.equal(queryTokRes.status, 401);
  assert.equal((await queryTokRes.json()).error, 'token_requerido');

  // 4. Portero caído (HTTP 500 / red) -> fail-closed 503
  const downRes = await mod.handleRequest(
    new Request('https://edge.test/snapshot', {
      headers: { Authorization: 'Bearer tok_portero_caido' }
    }),
    env,
    createMockCtx(),
    {
      fetchImpl: async () => makeJsonResponse({ error: 'internal' }, 500)
    }
  );
  assert.equal(downRes.status, 503);

  // 4. Usuario autenticado pero sin MK ni * ni admin -> 403
  const noMkRes = await mod.handleRequest(
    new Request('https://edge.test/snapshot', {
      headers: { Authorization: 'Bearer tok_sin_mk' }
    }),
    env,
    createMockCtx(),
    {
      fetchImpl: async () => makeJsonResponse({ ok: true, rol: 'vista', boards: 'TA,FL' }, 200)
    }
  );
  assert.equal(noMkRes.status, 403);
  const noMkBody = await noMkRes.json();
  assert.equal(noMkBody.error, 'sin_permiso_comercial');
});

test('GET /snapshot lee rápido desde KV y cachea sesión por SHA-256 sin guardar token en claro en KV', async () => {
  const mod = await loadWorker();
  mod.clearSessionCache();

  const preloaded = {
    schema: 1,
    dia: { fecha: '2026-12-16', propuestas: [{ id: 'p-kv' }] },
    expedientes: { expedientes: { 'pieza-kv': { estado: 'lista' } } },
    medios: { schema: 1, entries: {} },
    embudo: { piezas_publicadas: 4 },
    marketing: { kpis: { leads: 10, citas: 2, clientes: 1 } },
    auto_ppp: { activo: true, citas_total: 2, cierres_total: 1 },
    updated_at: '2026-12-16T15:10:00.000Z',
    source_status: { dia: { status: 'ok', updated_at: '2026-12-16T15:10:00.000Z', checked_at: '2026-12-16T15:10:00.000Z', error: null } }
  };
  const kv = createMemoryKV({ [mod.SNAPSHOT_KEY]: preloaded });
  const env = buildBaseEnv(kv);

  const rawToken = 'secreto_usuario_mk_001';
  let porteroCalls = 0;
  let otherCalls = 0;

  const fetchImpl = async (url) => {
    if (String(url).startsWith(env.PORTERO_URL)) {
      porteroCalls++;
      return makeJsonResponse({ ok: true, rol: 'vista', boards: 'TA,MK' }, 200);
    }
    otherCalls++;
    throw new Error('No debía consultar fuentes upstream cuando KV ya tiene snapshot');
  };

  // Primera petición vía Bearer
  const res1 = await mod.handleRequest(
    new Request('https://edge.test/snapshot', {
      headers: {
        Origin: 'https://yodesarrollomx.github.io',
        Authorization: `Bearer ${rawToken}`
      }
    }),
    env,
    createMockCtx(),
    { fetchImpl }
  );
  assert.equal(res1.status, 200);
  assert.equal(res1.headers.get('X-Embudo-Source'), 'kv');
  const data1 = await res1.json();
  assert.equal(data1.dia.propuestas[0].id, 'p-kv');
  assert.equal(porteroCalls, 1);
  assert.equal(otherCalls, 0);

  // Segunda petición con el mismo token vía Bearer -> usa caché SHA-256 en memoria
  const res2 = await mod.handleRequest(
    new Request('https://edge.test/snapshot', {
      headers: {
        Origin: 'https://tableros.yodesarrollo.mx',
        Authorization: `Bearer ${rawToken}`
      }
    }),
    env,
    createMockCtx(),
    { fetchImpl }
  );
  assert.equal(res2.status, 200);
  assert.equal(porteroCalls, 1);

  // Verificar que el token en claro NO existe ni en claves de caché ni en KV
  const expectedHash = await mod.sha256Hex(rawToken);
  const cacheInfo = mod.getSessionCacheSnapshot();
  assert.ok(cacheInfo.keys.includes(expectedHash));
  assert.ok(!cacheInfo.keys.includes(rawToken));
  for (const [k, v] of kv.store.entries()) {
    assert.ok(!k.includes(rawToken), 'KV key no debe contener token en claro');
    assert.ok(!v.includes(rawToken), 'KV value no debe contener token en claro');
  }
});

test('GET /snapshot con KV vacío ejecuta refresco bajo demanda una vez y guarda snapshot:embudo:v1', async () => {
  const mod = await loadWorker();
  mod.clearSessionCache();

  const kv = createMemoryKV();
  const env = buildBaseEnv(kv);
  const payloads = samplePayloads();

  const fetchImpl = async (url) => {
    const u = String(url);
    if (u.startsWith(env.PORTERO_URL)) {
      return makeJsonResponse({ ok: true, rol: 'admin', boards: '*' });
    }
    if (u.startsWith(env.MEDIOS_URL)) return makeJsonResponse(payloads.medios);
    if (u.startsWith(env.EMBUDO_JSON_URL)) return makeJsonResponse(payloads.embudo);
    if (u.startsWith(env.SALA_GAS_EXEC) && u.includes('recurso=dia')) return makeJsonResponse(payloads.dia);
    if (u.startsWith(env.SALA_GAS_EXEC) && u.includes('recurso=expedientes')) return makeJsonResponse(payloads.expedientes);
    if (u.startsWith(env.AURUM_BOARD_GAS) && u.includes('recurso=board')) return makeJsonResponse(payloads.board);
    return makeJsonResponse({ error: 'unexpected_url' }, 404);
  };

  const res = await mod.handleRequest(
    new Request('https://edge.test/snapshot', {
      headers: { Authorization: 'Bearer tok_admin_ondemand' }
    }),
    env,
    createMockCtx(),
    { fetchImpl, nowIso: '2026-12-16T16:00:00.000Z' }
  );

  assert.equal(res.status, 200);
  assert.equal(res.headers.get('X-Embudo-Source'), 'on-demand');
  const body = await res.json();
  assert.equal(body.updated_at, '2026-12-16T16:00:00.000Z');
  assert.equal(body.dia.propuestas[0].id, 'p-1');
  assert.equal(body.expedientes.expedientes['pieza-01'].estado, 'lista');
  assert.equal(body.medios.schema, 1);
  assert.equal(body.embudo.piezas_publicadas, 6);
  assert.equal(body.marketing.kpis.leads, 42);
  assert.equal(body.auto_ppp.citas_total, 9);
  assert.equal(body.auto_ppp.cierres_total, 3);
  assert.equal(body.source_status.dia.status, 'ok');
  assert.equal(body.source_status.marketing.status, 'ok');

  // Guardado en KV bajo snapshot:embudo:v1
  const saved = await kv.get(mod.SNAPSHOT_KEY, 'json');
  assert.ok(saved);
  assert.equal(saved.auto_ppp.cierres_total, 3);
});

test('POST /accion bloquea solo-lectura (403), bloquea acciones desconocidas (400) y reenvía válidas + waitUntil', async () => {
  const mod = await loadWorker();
  mod.clearSessionCache();

  const initialSnap = {
    schema: 1,
    dia: { fecha: '2026-12-16', propuestas: [{ id: 'vieja' }] },
    expedientes: { ok: true, expedientes: { 'pieza-01': { estado: 'lista' } } },
    medios: { schema: 1, entries: { keep: true } },
    embudo: { semana: '2026-W50' },
    marketing: { kpis: { leads: 20 } },
    auto_ppp: { activo: true, citas_total: 5, cierres_total: 2 },
    updated_at: '2026-12-16T15:00:00.000Z',
    source_status: {
      medios: { status: 'ok', updated_at: '2026-12-16T15:00:00.000Z', checked_at: '2026-12-16T15:00:00.000Z', error: null },
      marketing: { status: 'ok', updated_at: '2026-12-16T15:00:00.000Z', checked_at: '2026-12-16T15:00:00.000Z', error: null }
    }
  };
  const kv = createMemoryKV({ [mod.SNAPSHOT_KEY]: initialSnap });
  const env = buildBaseEnv(kv);

  // 1. Rol vista/lector -> 403 aunque tenga MK
  for (const readOnlyRole of ['vista', 'lector']) {
    mod.clearSessionCache();
    const resRO = await mod.handleRequest(
      new Request('https://edge.test/accion', {
        method: 'POST',
        headers: { Authorization: `Bearer tok_${readOnlyRole}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ accion: 'decidir', fecha: '2026-12-16' })
      }),
      env,
      createMockCtx(),
      {
        fetchImpl: async () => makeJsonResponse({ ok: true, rol: readOnlyRole, boards: 'MK' })
      }
    );
    assert.equal(resRO.status, 403);
    const bodyRO = await resRO.json();
    assert.equal(bodyRO.error, 'rol_solo_lectura');
  }

  // 2. Acción fuera de lista blanca -> 400
  mod.clearSessionCache();
  const resBadAction = await mod.handleRequest(
    new Request('https://edge.test/accion', {
      method: 'POST',
      headers: { Authorization: 'Bearer tok_editor_bad', 'Content-Type': 'application/json' },
      body: JSON.stringify({ accion: 'eliminar_todo' })
    }),
    env,
    createMockCtx(),
    {
      fetchImpl: async () => makeJsonResponse({ ok: true, rol: 'editor', boards: 'MK' })
    }
  );
  assert.equal(resBadAction.status, 400);
  const bodyBad = await resBadAction.json();
  assert.equal(bodyBad.error, 'accion_no_permitida');

  // 3. Acción permitida (decidir) por editor con MK -> reenvía a SALA_GAS_EXEC + waitUntil actualiza KV
  mod.clearSessionCache();
  const ctx = createMockCtx();
  let capturedPostBody = null;
  const refreshedUrls = [];

  const fetchImpl = async (url, init = {}) => {
    const u = String(url);
    if (u.startsWith(env.PORTERO_URL)) {
      return makeJsonResponse({ ok: true, rol: 'editor', boards: 'MK', token: 'tok_canjeado_editor' });
    }
    if (u === env.SALA_GAS_EXEC && init.method === 'POST') {
      capturedPostBody = JSON.parse(init.body);
      return makeJsonResponse({ ok: true, guardado: true });
    }
    if (u.startsWith(env.SALA_GAS_EXEC) && u.includes('recurso=dia')) {
      refreshedUrls.push('dia');
      return makeJsonResponse({ fecha: '2026-12-16', propuestas: [{ id: 'nueva_post_accion' }] });
    }
    if (u.startsWith(env.SALA_GAS_EXEC) && u.includes('recurso=expedientes')) {
      refreshedUrls.push('expedientes');
      return makeJsonResponse({ ok: true, expedientes: { 'pieza-02': { estado: 'aprobada' } } });
    }
    throw new Error(`URL inesperada: ${u}`);
  };

  const resOk = await mod.handleRequest(
    new Request('https://edge.test/accion', {
      method: 'POST',
      headers: {
        Origin: 'https://yodesarrollomx.github.io',
        Authorization: 'Bearer tok_editor_ok',
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({ accion: 'decidir', clave: 'intento_spoof', fecha: '2026-12-16', propuestas: {} })
    }),
    env,
    ctx,
    { fetchImpl, nowIso: '2026-12-16T16:05:00.000Z' }
  );

  assert.equal(resOk.status, 200);
  const bodyOk = await resOk.json();
  assert.equal(bodyOk.ok, true);
  assert.equal(bodyOk.accion, 'decidir');
  assert.equal(bodyOk.refreshed_async, true);

  // Verifica que el reenvío usa el token validado (nunca SALA_CLAVE_AGENTE ni clave spoofeada)
  assert.equal(capturedPostBody.clave, 'tok_canjeado_editor');
  assert.notEqual(capturedPostBody.clave, env.SALA_CLAVE_AGENTE);
  assert.equal(capturedPostBody.quien, 'editor');

  // Espera a que termine waitUntil
  assert.equal(ctx.promises.length, 1);
  await ctx.flush();
  assert.deepEqual(refreshedUrls.sort(), ['dia', 'expedientes']);

  const afterKv = await kv.get(mod.SNAPSHOT_KEY, 'json');
  assert.equal(afterKv.dia.propuestas[0].id, 'nueva_post_accion');
  assert.equal(afterKv.expedientes.expedientes['pieza-02'].estado, 'aprobada');
  // Conserva fuentes que no eran parte del refresco parcial
  assert.equal(afterKv.medios.entries.keep, true);
  assert.equal(afterKv.auto_ppp.cierres_total, 2);
});

test('scheduled aplica «No contestó nunca es no hay nada»: conserva último dato bueno cuando falla una fuente', async () => {
  const mod = await loadWorker();
  mod.clearSessionCache();

  const kv = createMemoryKV();
  const env = buildBaseEnv(kv);
  const payloads = samplePayloads();

  // Corrida 1: todas las fuentes sanas
  const ctx1 = createMockCtx();
  await mod.handleScheduled(
    { cron: '*/5 * * * *' },
    env,
    ctx1,
    {
      nowIso: '2026-12-16T16:10:00.000Z',
      fetchImpl: async (url) => {
        const u = String(url);
        if (u.startsWith(env.MEDIOS_URL)) return makeJsonResponse(payloads.medios);
        if (u.startsWith(env.EMBUDO_JSON_URL)) return makeJsonResponse(payloads.embudo);
        if (u.startsWith(env.SALA_GAS_EXEC) && u.includes('recurso=dia')) return makeJsonResponse(payloads.dia);
        if (u.startsWith(env.SALA_GAS_EXEC) && u.includes('recurso=expedientes')) return makeJsonResponse(payloads.expedientes);
        if (u.startsWith(env.AURUM_BOARD_GAS) && u.includes('recurso=board')) return makeJsonResponse(payloads.board);
        return makeJsonResponse({ error: '404' }, 404);
      }
    }
  );
  await ctx1.flush();

  const snap1 = await kv.get(mod.SNAPSHOT_KEY, 'json');
  assert.equal(snap1.dia.propuestas.length, 1);
  assert.equal(snap1.marketing.kpis.leads, 42);
  assert.equal(snap1.auto_ppp.citas_total, 9);
  assert.equal(snap1.source_status.dia.status, 'ok');
  assert.equal(snap1.source_status.marketing.status, 'ok');

  // Corrida 2: fallan `dia` (error 500) y `marketing` (error de red con secreto en mensaje); `embudo` se actualiza
  const ctx2 = createMockCtx();
  await mod.handleScheduled(
    { cron: '*/5 * * * *' },
    env,
    ctx2,
    {
      nowIso: '2026-12-16T16:15:00.000Z',
      fetchImpl: async (url) => {
        const u = String(url);
        if (u.startsWith(env.MEDIOS_URL)) return makeJsonResponse(payloads.medios);
        if (u.startsWith(env.EMBUDO_JSON_URL)) return makeJsonResponse({ semana: '2026-W51', piezas_publicadas: 8 });
        if (u.startsWith(env.SALA_GAS_EXEC) && u.includes('recurso=dia')) return makeJsonResponse({ error: 'timeout' }, 500);
        if (u.startsWith(env.SALA_GAS_EXEC) && u.includes('recurso=expedientes')) return makeJsonResponse(payloads.expedientes);
        if (u.startsWith(env.AURUM_BOARD_GAS)) {
          throw new Error(`Fallo al conectar con ${env.AURUM_BOARD_GAS}?k=${env.AURUM_BOARD_KEY}`);
        }
        return makeJsonResponse({ error: '404' }, 404);
      }
    }
  );
  await ctx2.flush();

  const snap2 = await kv.get(mod.SNAPSHOT_KEY, 'json');
  // Fuentes sanas se actualizaron
  assert.equal(snap2.embudo.piezas_publicadas, 8);
  assert.equal(snap2.source_status.embudo.status, 'ok');
  assert.equal(snap2.source_status.embudo.updated_at, '2026-12-16T16:15:00.000Z');

  // Fuentes caídas CONSERVARON el último dato bueno (nunca [] ni 0 ni null)
  assert.equal(snap2.dia.propuestas.length, 1);
  assert.equal(snap2.dia.propuestas[0].id, 'p-1');
  assert.equal(snap2.source_status.dia.status, 'stale');
  assert.equal(snap2.source_status.dia.updated_at, '2026-12-16T16:10:00.000Z');
  assert.equal(snap2.source_status.dia.checked_at, '2026-12-16T16:15:00.000Z');

  assert.equal(snap2.marketing.kpis.leads, 42);
  assert.equal(snap2.auto_ppp.citas_total, 9);
  assert.equal(snap2.auto_ppp.cierres_total, 3);
  assert.equal(snap2.source_status.marketing.status, 'stale');
  // Verifica que NO se filtró el secreto ni la URL en el error guardado en KV
  assert.ok(!String(snap2.source_status.marketing.error).includes(env.AURUM_BOARD_KEY));
  assert.ok(!String(snap2.source_status.marketing.error).includes(env.AURUM_BOARD_GAS));
});

test('scheduled sin datos previos deja null (no [] ni 0) y marca status error', async () => {
  const mod = await loadWorker();
  const kv = createMemoryKV();
  const env = buildBaseEnv(kv);

  await mod.handleScheduled(
    { cron: '*/5 * * * *' },
    env,
    createMockCtx(),
    {
      nowIso: '2026-12-16T16:20:00.000Z',
      fetchImpl: async () => makeJsonResponse({ error: 'caido' }, 503)
    }
  );

  const snap = await kv.get(mod.SNAPSHOT_KEY, 'json');
  assert.equal(snap.dia, null);
  assert.equal(snap.expedientes, null);
  assert.equal(snap.marketing, null);
  assert.equal(snap.auto_ppp, null);
  assert.equal(snap.updated_at, null);
  assert.equal(snap.source_status.dia.status, 'error');
  assert.equal(snap.source_status.marketing.status, 'error');
});

test('export default expone fetch y scheduled; POST /accion sin éxito upstream no refresca KV; board opcional sin AURUM_BOARD_KEY', async () => {
  const mod = await loadWorker();
  assert.equal(typeof mod.default.fetch, 'function');
  assert.equal(typeof mod.default.scheduled, 'function');

  // 1. POST /accion con error en SALA_GAS_EXEC -> 502 y NO dispara waitUntil
  mod.clearSessionCache();
  const kv = createMemoryKV();
  const env = buildBaseEnv(kv);
  const ctxFail = createMockCtx();

  const resFail = await mod.handleRequest(
    new Request('https://edge.test/accion', {
      method: 'POST',
      headers: { Authorization: 'Bearer tok_admin_err', 'Content-Type': 'application/json' },
      body: JSON.stringify({ accion: 'produccion', pieza: 'p-1', estado: 'publicada' })
    }),
    env,
    ctxFail,
    {
      fetchImpl: async (url, init = {}) => {
        if (String(url).startsWith(env.PORTERO_URL)) {
          return makeJsonResponse({ ok: true, rol: 'admin', boards: '*' });
        }
        if (init.method === 'POST') {
          return makeJsonResponse({ ok: false, error: 'hoja_bloqueada' }, 200);
        }
        throw new Error('No debía refrescar fuentes');
      }
    }
  );
  assert.equal(resFail.status, 502);
  assert.equal(ctxFail.promises.length, 0);

  // 2. Editor sin MK -> 403 sin_permiso_comercial
  mod.clearSessionCache();
  const resNoMkEditor = await mod.handleRequest(
    new Request('https://edge.test/accion', {
      method: 'POST',
      headers: { Authorization: 'Bearer tok_editor_nomk', 'Content-Type': 'application/json' },
      body: JSON.stringify({ accion: 'expediente', pieza: 'salida:plan', expediente: {} })
    }),
    env,
    createMockCtx(),
    {
      fetchImpl: async () => makeJsonResponse({ ok: true, rol: 'editor', boards: 'TA' })
    }
  );
  assert.equal(resNoMkEditor.status, 403);
  assert.equal((await resNoMkEditor.json()).error, 'sin_permiso_comercial');

  // 3. scheduled sin AURUM_BOARD_KEY omite board limpiamente y marca unconfigured
  const envNoBoardKey = { ...buildBaseEnv(createMemoryKV()), AURUM_BOARD_KEY: '' };
  const payloads = samplePayloads();
  let boardCalled = false;
  await mod.handleScheduled(
    { cron: '*/5 * * * *' },
    envNoBoardKey,
    createMockCtx(),
    {
      nowIso: '2026-12-16T16:25:00.000Z',
      fetchImpl: async (url) => {
        const u = String(url);
        if (u.startsWith(envNoBoardKey.AURUM_BOARD_GAS)) {
          boardCalled = true;
          return makeJsonResponse(payloads.board);
        }
        if (u.startsWith(envNoBoardKey.MEDIOS_URL)) return makeJsonResponse(payloads.medios);
        if (u.startsWith(envNoBoardKey.EMBUDO_JSON_URL)) return makeJsonResponse(payloads.embudo);
        if (u.includes('recurso=dia')) return makeJsonResponse(payloads.dia);
        if (u.includes('recurso=expedientes')) return makeJsonResponse(payloads.expedientes);
        return makeJsonResponse({}, 404);
      }
    }
  );
  assert.equal(boardCalled, false);
  const snapNoBoard = await envNoBoardKey.EMBUDO_KV.get(mod.SNAPSHOT_KEY, 'json');
  assert.equal(snapNoBoard.source_status.dia.status, 'ok');
  assert.equal(snapNoBoard.source_status.marketing.status, 'unconfigured');
  assert.equal(snapNoBoard.marketing, null);
});

test('[ALTO-2] GET /snapshot seguido inmediatamente de POST /accion sin limpiar caché revalida Portero en vivo y envía upstreamToken', async () => {
  const mod = await loadWorker();
  mod.clearSessionCache();

  const preloaded = {
    schema: 1,
    dia: { fecha: '2026-12-16', propuestas: [{ id: 'p-1' }] },
    expedientes: { ok: true, expedientes: {} },
    medios: { schema: 1, entries: {} },
    embudo: { semana: '2026-W50' },
    marketing: { kpis: { leads: 12 } },
    auto_ppp: null,
    updated_at: '2026-12-16T16:00:00.000Z',
    source_status: {}
  };
  const kv = createMemoryKV({ [mod.SNAPSHOT_KEY]: preloaded });
  const env = buildBaseEnv(kv);

  const token = 'tok_editor_secuencia_viva';
  let porteroCalls = 0;
  let capturedPostBody = null;
  let revoked = false;

  const fetchImpl = async (url, init = {}) => {
    const u = String(url);
    if (u.startsWith(env.PORTERO_URL)) {
      porteroCalls++;
      if (revoked) {
        return makeJsonResponse({ ok: false, error: 'revocado' }, 200);
      }
      return makeJsonResponse({
        ok: true,
        rol: 'editor',
        boards: 'MK',
        actor: 'editor.verificado',
        token: `upstream_live_token_${porteroCalls}`
      });
    }
    if (u === env.SALA_GAS_EXEC && init.method === 'POST') {
      capturedPostBody = JSON.parse(init.body);
      return makeJsonResponse({ ok: true, guardado: true });
    }
    if (u.startsWith(env.SALA_GAS_EXEC) && u.includes('recurso=dia')) {
      return makeJsonResponse({ fecha: '2026-12-16', propuestas: [{ id: 'p-1' }] });
    }
    if (u.startsWith(env.SALA_GAS_EXEC) && u.includes('recurso=expedientes')) {
      return makeJsonResponse({ ok: true, expedientes: {} });
    }
    throw new Error(`URL inesperada: ${u}`);
  };

  // 1. GET /snapshot llena la caché en memoria
  const snapRes = await mod.handleRequest(
    new Request('https://edge.test/snapshot', {
      headers: { Authorization: `Bearer ${token}` }
    }),
    env,
    createMockCtx(),
    { fetchImpl }
  );
  assert.equal(snapRes.status, 200);
  assert.equal(porteroCalls, 1);

  // 2. Inmediatamente después (SIN clearSessionCache), POST /accion DEBE revalidar contra Portero
  const ctxPost = createMockCtx();
  const postRes = await mod.handleRequest(
    new Request('https://edge.test/accion', {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${token}`,
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({
        accion: 'decidir',
        pieza: 'p-1',
        sello: 's-123',
        decision: 'si',
        motivo: 'Aprobada'
      })
    }),
    env,
    ctxPost,
    { fetchImpl }
  );
  await ctxPost.flush();

  assert.equal(postRes.status, 200);
  assert.equal(porteroCalls, 2, 'POST /accion debe saltarse caché y revalidar en vivo contra Portero');
  assert.equal(capturedPostBody.clave, 'upstream_live_token_2', 'Debe entregar el upstreamToken vivo a SALA_GAS_EXEC');
  assert.equal(capturedPostBody.quien, 'editor.verificado');

  // 3. Si el token es revocado en Portero, POST /accion falla de inmediato con 401 sin esperar 60 s
  revoked = true;
  const revokedRes = await mod.handleRequest(
    new Request('https://edge.test/accion', {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${token}`,
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({ accion: 'decidir', pieza: 'p-1', decision: 'no' })
    }),
    env,
    createMockCtx(),
    { fetchImpl }
  );
  assert.equal(revokedRes.status, 401);
  assert.equal(porteroCalls, 3);
});

test('[MEDIO-4] POST /accion aplica esquema estricto por acción, fija quien desde Portero y exige pieza salida:plan en expediente', async () => {
  const mod = await loadWorker();
  mod.clearSessionCache();

  const kv = createMemoryKV();
  const env = buildBaseEnv(kv);
  const sentPayloads = [];

  const fetchImpl = async (url, init = {}) => {
    const u = String(url);
    if (u.startsWith(env.PORTERO_URL)) {
      return makeJsonResponse({
        ok: true,
        rol: 'admin',
        boards: '*',
        nombre: 'Direccion YOD',
        token: 'tok_admin_vivo'
      });
    }
    if (u === env.SALA_GAS_EXEC && init.method === 'POST') {
      sentPayloads.push(JSON.parse(init.body));
      return makeJsonResponse({ ok: true });
    }
    if (u.includes('recurso=dia')) return makeJsonResponse({ propuestas: [] });
    if (u.includes('recurso=expedientes')) return makeJsonResponse({ ok: true, expedientes: {} });
    return makeJsonResponse({}, 404);
  };

  // 1. decidir: campos arbitrarios (extra_hack, borrar, quien spoofeado) NO se reenvían
  const ctx1 = createMockCtx();
  const rDec = await mod.handleRequest(
    new Request('https://edge.test/accion', {
      method: 'POST',
      headers: { Authorization: 'Bearer tok_a', 'Content-Type': 'application/json' },
      body: JSON.stringify({
        accion: 'decidir',
        pieza: 'pieza-77',
        sello: 'abc-1',
        decision: 'si',
        motivo: 'Cumple guion',
        nota: 'Publicar martes',
        quien: 'suplantado_externo',
        clave: 'clave_falsa',
        extra_hack: 'no_debe_pasar',
        borrar: true
      })
    }),
    env,
    ctx1,
    { fetchImpl }
  );
  await ctx1.flush();
  assert.equal(rDec.status, 200);
  const pDec = sentPayloads.at(-1);
  assert.equal(pDec.pieza, 'pieza-77');
  assert.equal(pDec.sello, 'abc-1');
  assert.equal(pDec.decision, 'si');
  assert.equal(pDec.motivo, 'Cumple guion');
  assert.equal(pDec.nota, 'Publicar martes');
  assert.equal(pDec.quien, 'Direccion YOD', 'quien debe venir del Portero, jamás de body.quien');
  assert.equal(pDec.clave, 'tok_admin_vivo');
  assert.equal('extra_hack' in pDec, false);
  assert.equal('borrar' in pDec, false);

  // 2. produccion: valida URL segura y rechaza javascript:
  const rProdBad = await mod.handleRequest(
    new Request('https://edge.test/accion', {
      method: 'POST',
      headers: { Authorization: 'Bearer tok_a', 'Content-Type': 'application/json' },
      body: JSON.stringify({
        accion: 'produccion',
        pieza: 'pieza-77',
        url: 'javascript:alert(1)'
      })
    }),
    env,
    createMockCtx(),
    { fetchImpl }
  );
  assert.equal(rProdBad.status, 400);

  const ctx2 = createMockCtx();
  const rProdOk = await mod.handleRequest(
    new Request('https://edge.test/accion', {
      method: 'POST',
      headers: { Authorization: 'Bearer tok_a', 'Content-Type': 'application/json' },
      body: JSON.stringify({
        accion: 'produccion',
        pieza: 'pieza-77',
        fecha: '2026-12-16',
        estado: 'publicada',
        permalink: 'https://instagram.com/p/demo123',
        nota: 'OK',
        campo_inyectado: 999
      })
    }),
    env,
    ctx2,
    { fetchImpl }
  );
  await ctx2.flush();
  assert.equal(rProdOk.status, 200);
  const pProd = sentPayloads.at(-1);
  assert.equal(pProd.permalink, 'https://instagram.com/p/demo123');
  assert.equal('campo_inyectado' in pProd, false);
  assert.equal(pProd.quien, 'Direccion YOD');

  // 3. expediente: rechaza pieza !== 'salida:plan' con 400
  const rExpBad = await mod.handleRequest(
    new Request('https://edge.test/accion', {
      method: 'POST',
      headers: { Authorization: 'Bearer tok_a', 'Content-Type': 'application/json' },
      body: JSON.stringify({
        accion: 'expediente',
        pieza: 'v4:otro_expediente',
        plan: { orden: [] }
      })
    }),
    env,
    createMockCtx(),
    { fetchImpl }
  );
  assert.equal(rExpBad.status, 400);
  assert.equal((await rExpBad.json()).error, 'pieza_expediente_no_permitida');

  // 4. expediente con pieza === 'salida:plan' y campos permitidos -> 200 sin campos arbitrarios
  const ctx3 = createMockCtx();
  const rExpOk = await mod.handleRequest(
    new Request('https://edge.test/accion', {
      method: 'POST',
      headers: { Authorization: 'Bearer tok_a', 'Content-Type': 'application/json' },
      body: JSON.stringify({
        accion: 'expediente',
        pieza: 'salida:plan',
        estado: 'activo',
        plan: { orden: ['pieza-77'], por_semana: 3 },
        nota: 'Orden semana 51',
        datos: { origen: 'embudo' },
        otro_campo_extra: 'bloqueado'
      })
    }),
    env,
    ctx3,
    { fetchImpl }
  );
  await ctx3.flush();
  assert.equal(rExpOk.status, 200);
  const pExp = sentPayloads.at(-1);
  assert.equal(pExp.pieza, 'salida:plan');
  assert.equal(pExp.estado, 'activo');
  assert.deepEqual(pExp.plan, { orden: ['pieza-77'], por_semana: 3 });
  assert.equal(pExp.nota, 'Orden semana 51');
  assert.deepEqual(pExp.datos, { origen: 'embudo' });
  assert.equal('otro_campo_extra' in pExp, false);
  assert.equal(pExp.quien, 'Direccion YOD');
});

test('caché de sesión SHA-256 en KV acelera /snapshot entre aislados y revocación en POST /accion la purga al instante', async () => {
  const mod = await loadWorker();
  mod.clearSessionCache();

  const kv = createMemoryKV({
    [mod.SNAPSHOT_KEY]: {
      schema: 1,
      dia: { fecha: '2026-12-16', propuestas: [] },
      expedientes: { expedientes: {} },
      medios: {},
      embudo: {},
      marketing: null,
      auto_ppp: null,
      updated_at: '2026-12-16T18:00:00.000Z',
      source_status: {}
    }
  });
  const env = buildBaseEnv(kv);
  const rawToken = 'tok_kv_cross_isolate_999';
  let porteroCalls = 0;
  let revoked = false;

  const fetchImpl = async (url) => {
    if (String(url).startsWith(env.PORTERO_URL)) {
      porteroCalls++;
      if (revoked) return makeJsonResponse({ ok: false, error: 'revocado' }, 200);
      return makeJsonResponse({ ok: true, rol: 'admin', boards: '*', actor: 'Alejandro' }, 200);
    }
    return makeJsonResponse({ ok: true }, 200);
  };

  // 1. Primer GET /snapshot valida contra Portero y guarda sólo huella SHA-256 en KV
  const r1 = await mod.handleRequest(
    new Request('https://edge.test/snapshot', { headers: { Authorization: `Bearer ${rawToken}` } }),
    env,
    createMockCtx(),
    { fetchImpl }
  );
  assert.equal(r1.status, 200);
  assert.equal(porteroCalls, 1);

  const hash = await mod.sha256Hex(rawToken);
  const kvKey = `${mod.SESSION_KV_PREFIX}${hash}`;
  assert.ok(kv.store.has(kvKey));
  assert.ok(!kv.store.get(kvKey).includes(rawToken), 'KV no debe almacenar token en claro');
  assert.ok(!kv.store.get(kvKey).includes('upstreamToken'), 'KV no debe almacenar upstreamToken');

  // 2. Simular otro aislado frío (memoria limpia) -> sirve directo desde KV sin llamar Portero
  mod.clearSessionCache();
  const r2 = await mod.handleRequest(
    new Request('https://edge.test/snapshot', { headers: { Authorization: `Bearer ${rawToken}` } }),
    env,
    createMockCtx(),
    { fetchImpl }
  );
  assert.equal(r2.status, 200);
  assert.equal(porteroCalls, 1, 'Segundo aislado debe reutilizar sesión SHA-256 en KV sin volver a Portero');

  // 3. Si el token es revocado, POST /accion revalida en vivo (bypassCache) y purga KV + memoria
  revoked = true;
  const r3 = await mod.handleRequest(
    new Request('https://edge.test/accion', {
      method: 'POST',
      headers: { Authorization: `Bearer ${rawToken}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({ accion: 'decidir', pieza: 'p1', decision: 'va' })
    }),
    env,
    createMockCtx(),
    { fetchImpl }
  );
  assert.equal(r3.status, 401);
  assert.equal(porteroCalls, 2);
  assert.equal(kv.store.has(kvKey), false, 'Revocación debe purgar la entrada SHA-256 de KV');
});


