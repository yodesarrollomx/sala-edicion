/**
 * YOD Embudo Edge — Cloudflare Worker (ESM)
 *
 * Capa rápida en edge (< 150 ms desde KV) para `#/embudo` (YOD OS):
 *  - GET  /health    -> estado del servicio
 *  - GET  /snapshot  -> foto unificada en KV (validación Portero fail-closed)
 *  - POST /accion    -> proxy validado a SALA_GAS_EXEC + refresco KV async
 *  - scheduled()     -> Cron Trigger cada 5 min con regla «No contestó nunca es no hay nada»
 *
 * Reglas de seguridad:
 *  - CORS estricto: sólo https://yodesarrollomx.github.io, https://tableros.yodesarrollo.mx y https://yod-portal.pages.dev.
 *  - Fail-closed contra Portero (?recurso=canje&t=...).
 *  - Nunca guarda tokens en claro en KV ni en caché de memoria (sólo huella SHA-256).
 *  - Nunca sobrescribe datos buenos previos con [], 0 o null si una fuente falla.
 */

export const SERVICE_NAME = 'yod-embudo-edge';
export const SERVICE_VERSION = '1.1.0';
// Tres ciclos del cron de cinco minutos sin una lectura válida en la fuente.
const SOURCE_MAX_AGE_MS = 15 * 60 * 1000;
export const SNAPSHOT_KEY = 'snapshot:embudo:v1';

export const ALLOWED_ORIGINS = Object.freeze([
  'https://yodesarrollomx.github.io',
  'https://tableros.yodesarrollo.mx',
  'https://yod-portal.pages.dev'
]);

export const ALLOWED_ACTIONS = Object.freeze([
  'decidir',
  'produccion',
  'expediente'
]);

export const WRITE_ROLES = Object.freeze([
  'admin',
  'editor'
]);

export const ALL_SOURCES = Object.freeze([
  'medios',
  'embudo',
  'dia',
  'expedientes',
  'marketing'
]);

export const DEFAULT_MEDIOS_URL = 'https://yodesarrollomx.github.io/sala-edicion/datos/medios-publicos.json';
export const DEFAULT_EMBUDO_JSON_URL = 'https://yodesarrollomx.github.io/sala-edicion/datos/embudo.json';

export const SESSION_CACHE_TTL_MS = 15 * 60 * 1000;
export const SESSION_KV_PREFIX = 'session:sha256:';
export const SESSION_CACHE_MAX_ENTRIES = 256;
export const PORTERO_TIMEOUT_MS = 12 * 1000;
export const SOURCE_TIMEOUT_MS = 20 * 1000;
export const ACTION_TIMEOUT_MS = 25 * 1000;
export const MAX_ACTION_BODY_BYTES = 131072; // 128 KiB

// Caché en memoria de sesiones validadas, indexada ÚNICAMENTE por huella SHA-256 del token.
// Nunca se almacena el token en claro ni aquí ni en KV.
const sessionCache = new Map();

export function clearSessionCache() {
  sessionCache.clear();
}

export function getSessionCacheSnapshot() {
  return {
    size: sessionCache.size,
    keys: Array.from(sessionCache.keys())
  };
}

// ── Utilidades puras ────────────────────────────────────────────────────────

export function normalizeOrigin(origin) {
  return typeof origin === 'string' ? origin.trim() : '';
}

export function isAllowedOrigin(origin) {
  const clean = normalizeOrigin(origin);
  return Boolean(clean) && ALLOWED_ORIGINS.includes(clean);
}

export function buildCorsHeaders(origin) {
  const headers = {
    Vary: 'Origin'
  };
  const clean = normalizeOrigin(origin);
  if (clean && isAllowedOrigin(clean)) {
    headers['Access-Control-Allow-Origin'] = clean;
    headers['Access-Control-Allow-Methods'] = 'GET, POST, OPTIONS';
    headers['Access-Control-Allow-Headers'] = 'Authorization, Content-Type';
    headers['Access-Control-Max-Age'] = '86400';
  }
  return headers;
}

export function jsonResponse(body, status = 200, origin = '', extraHeaders = {}) {
  const headers = {
    'Content-Type': 'application/json; charset=utf-8',
    'Cache-Control': 'no-store',
    ...buildCorsHeaders(origin),
    ...extraHeaders
  };
  return new Response(JSON.stringify(body), { status, headers });
}

export function extractToken(request) {
  const authHeader = request.headers.get('Authorization') || request.headers.get('authorization') || '';
  const bearerMatch = /^Bearer\s+([^\s]+)$/i.exec(authHeader.trim());
  const raw = bearerMatch ? bearerMatch[1] : '';
  const token = String(raw || '').trim();
  if (!token || token.length > 2048 || /[\r\n\0]/.test(token)) {
    return '';
  }
  return token;
}

export async function sha256Hex(value) {
  const data = new TextEncoder().encode(String(value));
  const digest = await crypto.subtle.digest('SHA-256', data);
  const bytes = new Uint8Array(digest);
  let hex = '';
  for (let i = 0; i < bytes.length; i++) {
    hex += bytes[i].toString(16).padStart(2, '0');
  }
  return hex;
}

export function parseBoards(raw) {
  if (Array.isArray(raw)) {
    return raw
      .map((item) => String(item || '').trim().toUpperCase())
      .filter(Boolean);
  }
  const text = String(raw || '').trim();
  if (!text) return [];
  if (text === '*') return ['*'];
  return text
    .toUpperCase()
    .split(/[,|;\s]+/)
    .filter(Boolean);
}

export function hasCommercialPermission(session) {
  if (!session || typeof session !== 'object') return false;
  const rol = String(session.rol || '').trim().toLowerCase();
  if (rol === 'admin') return true;
  const boards = parseBoards(session.boards);
  return boards.includes('*') || boards.includes('MK');
}

export function canWriteActions(session) {
  if (!hasCommercialPermission(session)) return false;
  const rol = String(session.rol || '').trim().toLowerCase();
  return WRITE_ROLES.includes(rol);
}

export function sanitizeErrorMessage(err, env = {}) {
  let msg = '';
  if (typeof err === 'string') {
    msg = err;
  } else if (err && typeof err.message === 'string') {
    msg = err.message;
  } else {
    msg = 'error_desconocido';
  }
  // Quitar posibles query strings con secretos antes de guardar en status.
  msg = msg.replace(/https?:\/\/[^\s"'<>]+/gi, '[url]');

  const secretKeys = [
    'SALA_CLAVE_AGENTE',
    'SALA_GAS_EXEC',
    'AURUM_BOARD_KEY',
    'AURUM_BOARD_GAS',
    'PORTERO_URL',
    'PORTERO_BACKUP_URL'
  ];
  for (const key of secretKeys) {
    const val = env && typeof env[key] === 'string' ? env[key].trim() : '';
    if (val.length >= 6) {
      msg = msg.split(val).join('[redacted]');
      msg = msg.split(encodeURIComponent(val)).join('[redacted]');
    }
  }
  msg = msg.replace(/[\r\n\t]+/g, ' ').trim();
  return (msg || 'error_desconocido').slice(0, 120);
}

export function createEmptySnapshot() {
  return {
    schema: 1,
    dia: null,
    expedientes: null,
    medios: null,
    embudo: null,
    marketing: null,
    auto_ppp: null,
    updated_at: null,
    source_status: {}
  };
}

function isPlainObject(val) {
  return Boolean(val) && typeof val === 'object' && !Array.isArray(val);
}

function hasGoodData(val) {
  return isPlainObject(val) && Object.keys(val).length > 0;
}

export function validateSourcePayload(sourceName, data) {
  if (!isPlainObject(data)) {
    return { ok: false, error: 'respuesta_no_objeto' };
  }
  if (data.error || data.ok === false) {
    return { ok: false, error: String(data.error || 'fuente_rechazada') };
  }
  switch (sourceName) {
    case 'medios':
      if (!isPlainObject(data.entries)) {
        return { ok: false, error: 'medios_entries_invalido' };
      }
      return { ok: true };
    case 'embudo':
      if (!Array.isArray(data.catalogo) && !Array.isArray(data.aprendizaje) &&
          !Number.isFinite(data.piezas_publicadas)) {
        return { ok: false, error: 'embudo_incompleto' };
      }
      return { ok: true };
    case 'dia':
      if (!Array.isArray(data.propuestas)) {
        return { ok: false, error: 'dia_sin_propuestas' };
      }
      return { ok: true };
    case 'expedientes':
      if ('expedientes' in data && !isPlainObject(data.expedientes)) {
        return { ok: false, error: 'expedientes_formato_invalido' };
      }
      if (!('expedientes' in data)) {
        return { ok: false, error: 'expedientes_incompleto' };
      }
      return { ok: true };
    case 'marketing':
      if (!hasGoodData(data.kpis)) {
        return { ok: false, error: 'marketing_sin_kpis' };
      }
      return { ok: true };
    default:
      return { ok: false, error: 'fuente_desconocida' };
  }
}

/**
 * Fusiona resultados de refresco sobre el snapshot anterior aplicando la regla:
 * «No contestó nunca es no hay nada».
 * Si una fuente falla, conserva su último valor válido sin sobrescribirlo con [] ni 0.
 */
export function mergeSnapshotPreservingGood(prevSnapshot, resultsMap, nowIso) {
  const prev = isPlainObject(prevSnapshot) ? prevSnapshot : createEmptySnapshot();
  const prevStatuses = isPlainObject(prev.source_status) ? prev.source_status : {};

  const next = {
    schema: 1,
    dia: prev.dia !== undefined ? prev.dia : null,
    expedientes: prev.expedientes !== undefined ? prev.expedientes : null,
    medios: prev.medios !== undefined ? prev.medios : null,
    embudo: prev.embudo !== undefined ? prev.embudo : null,
    marketing: prev.marketing !== undefined ? prev.marketing : null,
    auto_ppp: prev.auto_ppp !== undefined ? prev.auto_ppp : null,
    updated_at: prev.updated_at || null,
    source_status: { ...prevStatuses }
  };

  let anyFreshSuccess = false;

  for (const source of ALL_SOURCES) {
    const res = resultsMap && Object.prototype.hasOwnProperty.call(resultsMap, source)
      ? resultsMap[source]
      : { skipped: true };

    if (!res || res.skipped) {
      continue;
    }

    const prevStatus = isPlainObject(prevStatuses[source]) ? prevStatuses[source] : {};
    const prevGood = hasGoodData(prev[source]);
    // El éxito de otra fuente no acredita cuándo se leyó ésta.
    const prevUpdatedAt = prevGood ? (prevStatus.updated_at || null) : null;

    if (res.ok) {
      next[source] = res.data;
      next.source_status[source] = {
        status: 'ok',
        updated_at: nowIso,
        checked_at: nowIso,
        error: null
      };
      if (source === 'marketing') {
        if (isPlainObject(res.data.auto_ppp)) {
          next.auto_ppp = res.data.auto_ppp;
        }
        // Si board respondió sin auto_ppp pero existía un auto_ppp previo válido, se conserva.
      }
      anyFreshSuccess = true;
    } else if (res.unconfigured) {
      next[source] = prevGood ? prev[source] : null;
      next.source_status[source] = {
        status: prevGood ? 'stale' : 'unconfigured',
        updated_at: prevUpdatedAt,
        checked_at: nowIso,
        error: res.error || 'fuente_no_configurada'
      };
    } else {
      // Regla de oro: nunca pisar datos buenos con [] ni 0 ni null.
      next[source] = prevGood ? prev[source] : null;
      next.source_status[source] = {
        status: prevGood ? 'stale' : 'error',
        updated_at: prevUpdatedAt,
        checked_at: nowIso,
        error: res.error || 'fuente_sin_respuesta'
      };
    }
  }

  if (anyFreshSuccess) {
    next.updated_at = nowIso;
  }

  return sinRotacion(next);
}

// ── Red con timeout ─────────────────────────────────────────────────────────

async function fetchJsonWithTimeout(url, options = {}, timeoutMs = SOURCE_TIMEOUT_MS, fetchImpl = fetch) {
  const controller = typeof AbortController !== 'undefined' ? new AbortController() : null;
  const timer = controller ? setTimeout(() => controller.abort(), timeoutMs) : null;
  try {
    const response = await fetchImpl(url, {
      ...options,
      signal: controller ? controller.signal : undefined
    });
    const text = await response.text();
    let json = null;
    let parseError = null;
    try {
      json = text ? JSON.parse(text) : null;
    } catch (e) {
      parseError = e;
    }
    return {
      ok: response.ok,
      status: response.status,
      json,
      text,
      parseError
    };
  } finally {
    if (timer) clearTimeout(timer);
  }
}

// ── Validación Portero (fail-closed + caché SHA-256 en memoria) ─────────────

function pruneSessionCache(nowMs) {
  for (const [k, entry] of sessionCache.entries()) {
    if (!entry || nowMs >= entry.expiresAt) {
      sessionCache.delete(k);
    }
  }
  while (sessionCache.size >= SESSION_CACHE_MAX_ENTRIES) {
    const oldestKey = sessionCache.keys().next().value;
    if (oldestKey === undefined) break;
    sessionCache.delete(oldestKey);
  }
}

async function queryPorteroOnce(baseUrl, token, timeoutMs, fetchImpl) {
  const sep = baseUrl.includes('?') ? '&' : '?';
  const target = `${baseUrl}${sep}recurso=canje&t=${encodeURIComponent(token)}`;
  return fetchJsonWithTimeout(
    target,
    { method: 'GET', headers: { Accept: 'application/json' } },
    timeoutMs,
    fetchImpl
  );
}

function pickFirstString(candidates, maxLen = 40) {
  for (const val of candidates) {
    if (typeof val === 'string' && val.trim()) {
      return val.replace(/[\r\n\t]+/g, ' ').trim().slice(0, maxLen);
    }
  }
  return '';
}

export async function validatePorteroSession(token, env, opts = {}) {
  const fetchImpl = opts.fetchImpl || fetch;
  const nowMs = typeof opts.nowMs === 'number' ? opts.nowMs : Date.now();
  const ttlMs = typeof opts.ttlMs === 'number' ? opts.ttlMs : SESSION_CACHE_TTL_MS;
  const timeoutMs = typeof opts.timeoutMs === 'number' ? opts.timeoutMs : PORTERO_TIMEOUT_MS;

  if (!token) {
    return { valid: false, status: 401, error: 'token_requerido' };
  }

  const tokenHash = await sha256Hex(token);
  const kv = env && env.EMBUDO_KV;
  const sessionKvKey = `${SESSION_KV_PREFIX}${tokenHash}`;

  if (!opts.bypassCache) {
    const cached = sessionCache.get(tokenHash);
    if (cached && nowMs < cached.expiresAt) {
      return {
        valid: true,
        cached: true,
        tokenHash,
        session: cached,
        actor: cached.actor || cached.rol,
        user: cached.user || cached.rol,
        rol: cached.rol,
        upstreamToken: null
      };
    }
    if (cached) {
      sessionCache.delete(tokenHash);
    }
    if (kv && typeof kv.get === 'function') {
      try {
        const kvCached = await kv.get(sessionKvKey, 'json');
        if (isPlainObject(kvCached) && kvCached.ok === true && typeof kvCached.expiresAt === 'number' && nowMs < kvCached.expiresAt) {
          pruneSessionCache(nowMs);
          sessionCache.set(tokenHash, kvCached);
          return {
            valid: true,
            cached: true,
            tokenHash,
            session: kvCached,
            actor: kvCached.actor || kvCached.rol,
            user: kvCached.user || kvCached.rol,
            rol: kvCached.rol,
            upstreamToken: null
          };
        }
      } catch (_ekv) {}
    }
  }

  const primaryUrl = env && typeof env.PORTERO_URL === 'string' ? env.PORTERO_URL.trim() : '';
  const backupUrl = env && typeof env.PORTERO_BACKUP_URL === 'string' ? env.PORTERO_BACKUP_URL.trim() : '';

  if (!primaryUrl) {
    return { valid: false, status: 503, error: 'portero_no_configurado' };
  }

  let resp = null;
  let lastError = null;
  const urls = backupUrl ? [primaryUrl, backupUrl] : [primaryUrl];

  for (const url of urls) {
    try {
      const candidate = await queryPorteroOnce(url, token, timeoutMs, fetchImpl);
      if (candidate.ok && !candidate.parseError && isPlainObject(candidate.json)) {
        resp = candidate;
        break;
      }
      lastError = new Error(`portero_http_${candidate.status}`);
    } catch (err) {
      lastError = err;
    }
  }

  if (!resp) {
    return {
      valid: false,
      status: 503,
      error: lastError && lastError.name === 'AbortError' ? 'portero_timeout' : 'portero_no_disponible'
    };
  }

  const payload = resp.json;
  if (!isPlainObject(payload) || payload.ok !== true) {
    // Si el token fue revocado/rechazado en vivo, purgar cualquier entrada previa en memoria y KV.
    sessionCache.delete(tokenHash);
    if (kv && typeof kv.delete === 'function') {
      try { await kv.delete(sessionKvKey); } catch (_ed) {}
    }
    return { valid: false, status: 401, error: 'sesion_invalida' };
  }

  const rol = String(payload.rol || '').trim().toLowerCase();
  const boards = parseBoards(payload.boards);
  const verifiedActor = pickFirstString(
    [payload.actor, payload.user, payload.usuario, payload.nombre, payload.correo, rol],
    40
  ) || rol;
  const session = {
    ok: true,
    rol,
    actor: verifiedActor,
    user: verifiedActor,
    boards,
    hasCommercial: hasCommercialPermission({ rol, boards }),
    canWrite: canWriteActions({ rol, boards }),
    cachedAt: nowMs,
    expiresAt: nowMs + ttlMs
  };

  pruneSessionCache(nowMs);
  sessionCache.set(tokenHash, session);
  if (kv && typeof kv.put === 'function') {
    const ttlSec = Math.max(60, Math.ceil(ttlMs / 1000));
    try {
      await kv.put(sessionKvKey, JSON.stringify(session), { expirationTtl: ttlSec });
    } catch (_ep) {}
  }

  return {
    valid: true,
    cached: false,
    tokenHash,
    session,
    actor: verifiedActor,
    user: verifiedActor,
    rol,
    upstreamToken: typeof payload.token === 'string' && payload.token.trim() ? payload.token.trim() : null
  };
}

// ── Lectura/escritura de KV ─────────────────────────────────────────────────

async function readSnapshotFromKV(kv) {
  if (!kv || typeof kv.get !== 'function') return null;
  const raw = await kv.get(SNAPSHOT_KEY, 'json');
  if (isPlainObject(raw)) return raw;
  if (typeof raw === 'string' && raw.trim()) {
    try {
      const parsed = JSON.parse(raw);
      return isPlainObject(parsed) ? parsed : null;
    } catch (_e) {
      return null;
    }
  }
  return null;
}

async function writeSnapshotToKV(kv, snapshot) {
  if (!kv || typeof kv.put !== 'function') return false;
  await kv.put(SNAPSHOT_KEY, JSON.stringify(snapshot));
  return true;
}

// ── Refresco de fuentes (Cron + Bajo demanda + Post-acción) ────────────────

function appendQuery(baseUrl, params) {
  const u = new URL(baseUrl);
  for (const [key, val] of Object.entries(params)) {
    u.searchParams.set(key, String(val));
  }
  return u.toString();
}

// El día editorial cambia a medianoche de Hermosillo, incluso con KV aún caliente.
function fechaSala(ms) {
  return new Intl.DateTimeFormat('sv-SE', { timeZone: 'America/Hermosillo' }).format(new Date(ms));
}

// La respuesta de día de GAS puede traer una renovación para el llamante original.
// Es privada de esa sesión, incluso al usar fotos previas al cambio.
function sinRotacion(snapshot) {
  if (!isPlainObject(snapshot.dia)) return snapshot;
  const dia = { ...snapshot.dia };
  delete dia.clave_nueva;
  delete dia.aviso_llave;
  delete dia.clave;
  delete dia.token;
  return { ...snapshot, dia };
}

function snapshotParaLectura(snapshot, nowMs) {
  const status = { ...snapshot.source_status };
  for (const name of ALL_SOURCES) {
    const state = status[name];
    if (state && state.status !== 'ok') continue;
    if (!state && !snapshot[name]) continue;
    const stamp = state && state.updated_at;
    const readMs = typeof stamp === 'string' ? Date.parse(stamp) : NaN;
    const invalid = !Number.isFinite(readMs) || readMs > nowMs;
    const validation = validateSourcePayload(name, snapshot[name]);
    const error = invalid ? 'lectura_sin_fecha_valida'
      : !validation.ok ? 'datos_incompletos'
      : name === 'dia' && snapshot.dia.fecha !== fechaSala(nowMs) ? 'dia_no_vigente'
      : nowMs - readMs > SOURCE_MAX_AGE_MS ? 'lectura_vencida'
      : null;
    if (error) {
      status[name] = { ...state, updated_at: invalid ? null : stamp, status: 'stale', error };
    }
  }
  // La lectura de KV no altera las horas de consulta, ni embudo.generado.
  return sinRotacion({ ...snapshot, source_status: status });
}

async function fetchOneSource(sourceName, env, opts = {}) {
  const fetchImpl = opts.fetchImpl || fetch;
  const timeoutMs = typeof opts.timeoutMs === 'number' ? opts.timeoutMs : SOURCE_TIMEOUT_MS;
  const cacheBust = String(opts.nowMs || Date.now());

  let targetUrl = '';
  try {
    if (sourceName === 'medios') {
      const base = (env && env.MEDIOS_URL) || DEFAULT_MEDIOS_URL;
      targetUrl = appendQuery(base, { v: cacheBust });
    } else if (sourceName === 'embudo') {
      const base = (env && env.EMBUDO_JSON_URL) || DEFAULT_EMBUDO_JSON_URL;
      targetUrl = appendQuery(base, { v: cacheBust });
    } else if (sourceName === 'dia' || sourceName === 'expedientes') {
      const salaUrl = env && typeof env.SALA_GAS_EXEC === 'string' ? env.SALA_GAS_EXEC.trim() : '';
      const salaKey = env && typeof env.SALA_CLAVE_AGENTE === 'string' ? env.SALA_CLAVE_AGENTE.trim() : '';
      if (!salaUrl || !salaKey) {
        return { ok: false, unconfigured: true, error: 'sala_no_configurada' };
      }
      targetUrl = appendQuery(salaUrl, { recurso: sourceName, clave: salaKey, cb: cacheBust });
    } else if (sourceName === 'marketing') {
      const boardUrl = env && typeof env.AURUM_BOARD_GAS === 'string' ? env.AURUM_BOARD_GAS.trim() : '';
      const boardKey = env && typeof env.AURUM_BOARD_KEY === 'string' ? env.AURUM_BOARD_KEY.trim() : '';
      if (!boardUrl || !boardKey) {
        return { ok: false, unconfigured: true, error: 'aurum_board_no_configurado' };
      }
      targetUrl = appendQuery(boardUrl, { recurso: 'board', k: boardKey, cb: cacheBust });
    } else {
      return { ok: false, error: 'fuente_desconocida' };
    }

    const resp = await fetchJsonWithTimeout(
      targetUrl,
      { method: 'GET', headers: { Accept: 'application/json' } },
      timeoutMs,
      fetchImpl
    );

    if (!resp.ok) {
      return { ok: false, error: `http_${resp.status}` };
    }
    if (resp.parseError) {
      return { ok: false, error: 'json_invalido' };
    }

    const validation = validateSourcePayload(sourceName, resp.json);
    if (!validation.ok) {
      return { ok: false, error: sanitizeErrorMessage(validation.error, env) };
    }
    if (sourceName === 'dia' && resp.json.fecha !== fechaSala(opts.nowMs ?? Date.now())) {
      return { ok: false, error: 'dia_no_vigente' };
    }
    return { ok: true, data: resp.json };
  } catch (err) {
    const code = err && err.name === 'AbortError'
      ? 'timeout'
      : sanitizeErrorMessage(err, env);
    return { ok: false, error: code };
  }
}

export async function refreshSnapshot(env, opts = {}) {
  const nowDate = opts.nowIso ? new Date(opts.nowIso) : new Date();
  const nowIso = opts.nowIso || nowDate.toISOString();
  const nowMs = nowDate.getTime();
  const targetSources = Array.isArray(opts.onlySources) && opts.onlySources.length
    ? opts.onlySources.filter((s) => ALL_SOURCES.includes(s))
    : ALL_SOURCES;

  const prevSnapshot = await readSnapshotFromKV(env && env.EMBUDO_KV);

  const settled = await Promise.all(
    targetSources.map(async (source) => {
      const result = await fetchOneSource(source, env, { ...opts, nowMs });
      return [source, result];
    })
  );

  const resultsMap = {};
  for (const source of ALL_SOURCES) {
    resultsMap[source] = { skipped: true };
  }
  for (const [source, result] of settled) {
    resultsMap[source] = result;
  }

  const merged = mergeSnapshotPreservingGood(prevSnapshot, resultsMap, nowIso);
  await writeSnapshotToKV(env && env.EMBUDO_KV, merged);
  return merged;
}

// ── Validación explícita de payload por acción (sin reenviar ...body) ───────

function readOptionalString(obj, key, maxLen) {
  if (!Object.prototype.hasOwnProperty.call(obj, key) || obj[key] === undefined || obj[key] === null) {
    return { present: false, ok: true, value: undefined };
  }
  if (typeof obj[key] !== 'string') {
    return { present: true, ok: false, error: `campo_${key}_invalido` };
  }
  return { present: true, ok: true, value: obj[key].trim().slice(0, maxLen) };
}

function readOptionalSafeUrl(obj, key, maxLen = 500) {
  const res = readOptionalString(obj, key, maxLen);
  if (!res.present || !res.ok) return res;
  if (res.value === '') return res;
  if (!/^https?:\/\/[^\s"'<>]{4,500}$/i.test(res.value)) {
    return { present: true, ok: false, error: `campo_${key}_url_invalida` };
  }
  return res;
}

export function buildValidatedActionPayload(accion, body, auth, token) {
  const quien = pickFirstString([auth && auth.actor, auth && auth.user, auth && auth.rol, auth && auth.session && auth.session.rol], 40);
  const out = {
    accion,
    clave: (auth && auth.upstreamToken) || token,
    quien
  };

  if (accion === 'decidir') {
    // Una clave de deduplicación truncada o normalizada podría identificar otro envío.
    if ('envio_id' in body && (typeof body.envio_id !== 'string' || !body.envio_id ||
        body.envio_id.length > 80 || body.envio_id.trim() !== body.envio_id)) {
      return { ok: false, error: 'campo_envio_id_invalido' };
    }
    const strFields = [
      ['pieza', 200],
      ['sello', 120],
      ['decision', 40],
      ['motivo', 1000],
      ['nota', 1000],
      ['fecha', 20],
      ['envio_id', 80],
      ['nota_general', 1000],
      ['nota_estrategia', 1000]
    ];
    for (const [field, maxLen] of strFields) {
      const r = readOptionalString(body, field, maxLen);
      if (!r.ok) return { ok: false, error: r.error };
      if (r.present) out[field] = r.value;
    }
    if (Object.prototype.hasOwnProperty.call(body, 'ts') && body.ts !== undefined && body.ts !== null) {
      if (typeof body.ts !== 'number' || !Number.isFinite(body.ts)) {
        return { ok: false, error: 'campo_ts_invalido' };
      }
      out.ts = body.ts;
    }
    if (Object.prototype.hasOwnProperty.call(body, 'propuestas') && body.propuestas !== undefined && body.propuestas !== null) {
      if (!isPlainObject(body.propuestas)) {
        return { ok: false, error: 'campo_propuestas_invalido' };
      }
      out.propuestas = body.propuestas;
    }
    const hasPieza = typeof out.pieza === 'string' && out.pieza.length > 0;
    const hasPropuestas = isPlainObject(out.propuestas);
    if (!hasPieza && !hasPropuestas) {
      return { ok: false, error: 'decidir_sin_objetivo' };
    }
    return { ok: true, payload: out };
  }

  if (accion === 'produccion') {
    const pieza = readOptionalString(body, 'pieza', 200);
    if (!pieza.ok || !pieza.present || !pieza.value) {
      return { ok: false, error: 'campo_pieza_requerido' };
    }
    out.pieza = pieza.value;

    for (const [field, maxLen] of [['fecha', 20], ['estado', 60], ['nota', 1500], ['detalle', 3000]]) {
      const r = readOptionalString(body, field, maxLen);
      if (!r.ok) return { ok: false, error: r.error };
      if (r.present) out[field] = r.value;
    }
    for (const urlField of ['url', 'permalink', 'enlace']) {
      const r = readOptionalSafeUrl(body, urlField, 500);
      if (!r.ok) return { ok: false, error: r.error };
      if (r.present) out[urlField] = r.value;
    }
    return { ok: true, payload: out };
  }

  if (accion === 'expediente') {
    const pieza = readOptionalString(body, 'pieza', 80);
    if (!pieza.ok || !pieza.present || pieza.value !== 'salida:plan') {
      return { ok: false, error: 'pieza_expediente_no_permitida' };
    }
    out.pieza = 'salida:plan';

    for (const [field, maxLen] of [['estado', 60], ['nota', 1500]]) {
      const r = readOptionalString(body, field, maxLen);
      if (!r.ok) return { ok: false, error: r.error };
      if (r.present) out[field] = r.value;
    }
    for (const objField of ['plan', 'datos', 'expediente']) {
      if (Object.prototype.hasOwnProperty.call(body, objField) && body[objField] !== undefined && body[objField] !== null) {
        if (!isPlainObject(body[objField])) {
          return { ok: false, error: `campo_${objField}_invalido` };
        }
        out[objField] = body[objField];
      }
    }
    if (!('estado' in out) && !('plan' in out) && !('nota' in out) && !('datos' in out) && !('expediente' in out)) {
      return { ok: false, error: 'expediente_sin_datos' };
    }
    return { ok: true, payload: out };
  }

  return { ok: false, error: 'accion_no_permitida' };
}

// ── Rutas HTTP ──────────────────────────────────────────────────────────────

async function handleGetSnapshot(request, env, origin, opts = {}) {
  const token = extractToken(request);
  const auth = await validatePorteroSession(token, env, opts);
  if (!auth.valid) {
    return jsonResponse({ ok: false, error: auth.error }, auth.status, origin);
  }
  if (!auth.session.hasCommercial) {
    return jsonResponse({ ok: false, error: 'sin_permiso_comercial' }, 403, origin);
  }
  if (!env || !env.EMBUDO_KV) {
    return jsonResponse({ ok: false, error: 'kv_no_configurado' }, 503, origin);
  }

  const existing = await readSnapshotFromKV(env.EMBUDO_KV);
  const snapshot = existing || await refreshSnapshot(env, { ...opts, reason: 'on_demand' });
  const nowMs = opts.nowIso ? Date.parse(opts.nowIso) : Date.now();
  return jsonResponse(snapshotParaLectura(snapshot, nowMs), 200, origin, {
    'X-Embudo-Source': existing ? 'kv' : 'on-demand'
  });
}

// Un POST ya enviado puede haber escrito aunque se pierda el acuse.
function sinAcuse(accion, error, origin) {
  return jsonResponse({ ok: false, accion, error, incierto: true }, 502, origin);
}

function leerAcuse(response, enviado) {
  const data = response.json;
  if (!response.ok || response.status === 202 || response.status === 206 ||
      response.parseError || !isPlainObject(data)) return null;
  if (data.ok !== true || data.error || ('accion' in data && data.accion !== enviado.accion)) return null;
  if ('envio_id' in data && (!enviado.envio_id || data.envio_id !== enviado.envio_id)) return null;
  // GAS devuelve una fecha local al decidir y puede devolver String(Date) al deduplicar.
  if (enviado.accion === 'decidir' &&
      (typeof data.guardado !== 'string' || !/\d\d:\d\d:\d\d/.test(data.guardado) ||
       !Number.isFinite(Date.parse(data.guardado)))) {
    return null;
  }
  // Sólo comprobantes del servidor. No reenviar credenciales de rotación u otros campos.
  const acuse = { ok: data.ok };
  if (enviado.accion === 'decidir') acuse.guardado = data.guardado;
  if (data.repetido === true) acuse.repetido = true;
  if ('envio_id' in data) acuse.envio_id = data.envio_id;
  return acuse;
}

async function handlePostAccion(request, env, ctx, origin, opts = {}) {
  const fetchImpl = opts.fetchImpl || fetch;
  const token = extractToken(request);
  // Escrituras validan siempre en vivo contra Portero (bypassCache: true) para evitar
  // ventanas de revocación y recibir siempre el upstreamToken actualizado.
  const auth = await validatePorteroSession(token, env, { ...opts, bypassCache: true });
  if (!auth.valid) {
    return jsonResponse({ ok: false, error: auth.error }, auth.status, origin);
  }
  if (!auth.session.hasCommercial) {
    return jsonResponse({ ok: false, error: 'sin_permiso_comercial' }, 403, origin);
  }
  if (!auth.session.canWrite) {
    return jsonResponse({ ok: false, error: 'rol_solo_lectura' }, 403, origin);
  }

  let rawText = '';
  try {
    rawText = await request.text();
  } catch (_e) {
    return jsonResponse({ ok: false, error: 'cuerpo_ilegible' }, 400, origin);
  }

  if (new TextEncoder().encode(rawText).length > MAX_ACTION_BODY_BYTES) {
    return jsonResponse({ ok: false, error: 'cuerpo_demasiado_grande' }, 413, origin);
  }

  let body = null;
  try {
    body = rawText ? JSON.parse(rawText) : null;
  } catch (_e) {
    return jsonResponse({ ok: false, error: 'json_invalido' }, 400, origin);
  }

  if (!isPlainObject(body)) {
    return jsonResponse({ ok: false, error: 'cuerpo_invalido' }, 400, origin);
  }

  const accion = typeof body.accion === 'string' ? body.accion.trim() : '';
  if (!ALLOWED_ACTIONS.includes(accion)) {
    return jsonResponse({ ok: false, error: 'accion_no_permitida' }, 400, origin);
  }

  const validated = buildValidatedActionPayload(accion, body, auth, token);
  if (!validated.ok) {
    return jsonResponse({ ok: false, error: validated.error, accion }, 400, origin);
  }

  const salaUrl = env && typeof env.SALA_GAS_EXEC === 'string' ? env.SALA_GAS_EXEC.trim() : '';
  if (!salaUrl) {
    return jsonResponse({ ok: false, error: 'sala_no_configurada' }, 503, origin);
  }

  // Nunca usar SALA_CLAVE_AGENTE para acciones humanas; se reenvía el esquema validado + token de sesión.
  const forwardPayload = validated.payload;

  let upstreamResp;
  try {
    upstreamResp = await fetchJsonWithTimeout(
      salaUrl,
      {
        method: 'POST',
        headers: { 'Content-Type': 'text/plain; charset=utf-8' },
        body: JSON.stringify(forwardPayload)
      },
      typeof opts.actionTimeoutMs === 'number' ? opts.actionTimeoutMs : ACTION_TIMEOUT_MS,
      fetchImpl
    );
  } catch (err) {
    const code = err && err.name === 'AbortError' ? 'sala_timeout' : 'sala_no_disponible';
    return sinAcuse(accion, code, origin);
  }

  const upstreamData = leerAcuse(upstreamResp, forwardPayload);
  if (!upstreamData) {
    const error = !upstreamResp.ok ? `sala_http_${upstreamResp.status}`
      : (upstreamResp.json?.error || upstreamResp.json?.ok === false) ? 'sala_accion_rechazada'
      : 'sala_sin_acuse';
    return sinAcuse(accion, error, origin);
  }

  let refreshedAsync = false;
  if (env && env.EMBUDO_KV) {
    const refreshPromise = refreshSnapshot(env, {
      ...opts,
      reason: `accion:${accion}`,
      onlySources: ['dia', 'expedientes']
    }).catch(() => null);

    if (ctx && typeof ctx.waitUntil === 'function') {
      ctx.waitUntil(refreshPromise);
      refreshedAsync = true;
    } else {
      await refreshPromise;
      refreshedAsync = true;
    }
  }

  return jsonResponse(
    {
      ok: true,
      accion,
      upstream: upstreamData,
      refreshed_async: refreshedAsync
    },
    200,
    origin
  );
}

export async function handleRequest(request, env, ctx, opts = {}) {
  const origin = normalizeOrigin(request.headers.get('Origin'));

  // CORS estricto: cualquier origen fuera de la lista blanca es rechazado sin reflejarse.
  if (origin && !isAllowedOrigin(origin)) {
    return jsonResponse({ ok: false, error: 'origen_no_permitido' }, 403, '');
  }

  if (request.method === 'OPTIONS') {
    return new Response(null, {
      status: 204,
      headers: buildCorsHeaders(origin)
    });
  }

  const url = new URL(request.url);
  const path = url.pathname.replace(/\/+$/, '') || '/';

  if (path === '/health') {
    if (request.method !== 'GET') {
      return jsonResponse({ ok: false, error: 'metodo_no_permitido' }, 405, origin);
    }
    return jsonResponse(
      { ok: true, service: SERVICE_NAME, version: SERVICE_VERSION },
      200,
      origin
    );
  }

  if (path === '/snapshot') {
    if (request.method !== 'GET') {
      return jsonResponse({ ok: false, error: 'metodo_no_permitido' }, 405, origin);
    }
    return handleGetSnapshot(request, env, origin, opts);
  }

  if (path === '/accion') {
    if (request.method !== 'POST') {
      return jsonResponse({ ok: false, error: 'metodo_no_permitido' }, 405, origin);
    }
    return handlePostAccion(request, env, ctx, origin, opts);
  }

  return jsonResponse({ ok: false, error: 'ruta_no_encontrada' }, 404, origin);
}

export async function handleScheduled(event, env, ctx, opts = {}) {
  const promise = refreshSnapshot(env, {
    ...opts,
    reason: 'cron',
    cron: event && event.cron ? event.cron : '*/5 * * * *'
  });
  if (ctx && typeof ctx.waitUntil === 'function') {
    ctx.waitUntil(promise);
  }
  return promise;
}

export default {
  async fetch(request, env, ctx) {
    return handleRequest(request, env, ctx);
  },
  async scheduled(event, env, ctx) {
    return handleScheduled(event, env, ctx);
  }
};
