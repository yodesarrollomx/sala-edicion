#!/usr/bin/env python3
"""Autopublicador programado IG/FB para Sala de Edición (Yo Desarrollo).

Reglas inviolables de seguridad y operación:
  1. Seguro por defecto: modo `--dry-run` sin envíos POST.
  2. Publicar en vivo (`--live`) exige DOBLE candado + verificación previa:
       a) `REGLAS.autopublicar_activo == 1` (o `true`) en la Sala;
       b) permisos Meta verificados (`instagram_content_publish` y `pages_manage_posts`);
       c) pieza con aprobación explícita `✓ Va` (`visto[nombre].m == 'va'`) con el MISMO `paquete.sello`;
       d) calendario Hermosillo (UTC-7) + `arranque` + idempotencia estricta (`ya_publico_hoy`).
  3. Redacción estricta: `scrub_secrets()` enmascara `access_token=***`, `clave=***`,
     `token=***`, `Authorization: ***` y tokens en logs, errores y recibos JSON.
  4. Cero dependencias externas: sólo librería estándar de Python 3.
"""

from __future__ import annotations

import argparse
import datetime
import inspect
import json
import os
import pathlib
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable

GRAPH_API_VERSION = "v21.0"
GRAPH_API_BASE = f"https://graph.facebook.com/{GRAPH_API_VERSION}"
DEFAULT_MEDIA_MANIFEST_URL = "https://yodesarrollomx.github.io/sala-edicion/datos/medios-publicos.json"
ALLOWED_MEDIA_PREFIX = "https://github.com/yodesarrollomx/sala-edicion/releases/download/"

REQUIRED_META_PERMISSIONS = (
    "instagram_content_publish",
    "pages_manage_posts",
)

# Mapa exacto de días de sala-salida.js (0 = domingo, 1 = lunes, ..., 6 = sábado)
DIAS: dict[int, list[int]] = {
    1: [3],
    2: [2, 4],
    3: [1, 3, 5],
    4: [1, 2, 4, 5],
    5: [1, 2, 3, 4, 5],
    6: [1, 2, 3, 4, 5, 6],
    7: [0, 1, 2, 3, 4, 5, 6],
}

PLAN_LLAVE = "salida:plan"
IGNORED_PREFIXES = ("v4:", "salida:")
_TECH_KEY_RE = re.compile(r"^[a-z0-9_-]+:[a-z0-9._:-]+$")

ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ID_TIRA_RE = re.compile(r"^[A-Za-z0-9_-][A-Za-z0-9._-]{0,199}$")
META_ID_RE = re.compile(r"^[0-9A-Za-z_-]{1,128}$")
HTTPS_URL_RE = re.compile(r"^https://[^\s\"'<>]{4,500}$")
HITO_PUBLICADA_RE = re.compile(r"publicad|IG \d{6,}", re.IGNORECASE)
ESTADO_PUBLICADA_RE = re.compile(r"^publicad", re.IGNORECASE)

SECRET_ENV_VARS = (
    "YOD_META_TOKEN",
    "META_PAGE_TOKEN",
    "META_ACCESS_TOKEN",
    "FB_PAGE_TOKEN",
    "IG_ACCESS_TOKEN",
    "SALA_CLAVE_AGENTE",
    "SALA_CLAVE",
)

_QUERY_SECRET_RE = re.compile(
    r"(?i)\b(access_token|clave|token|page_token|meta_token|api_key|secret|password)(\s*(?:=|%3D)\s*)([^&\s\"',;)}\]]+)"
)
_JSON_DBL_SECRET_RE = re.compile(
    r'(?i)("(?:access_token|clave|token|authorization|page_token|meta_token|api_key|secret|password)"\s*:\s*")([^"\\]*(?:\\.[^"\\]*)*)(")'
)
_JSON_SGL_SECRET_RE = re.compile(
    r"(?i)('(?:access_token|clave|token|authorization|page_token|meta_token|api_key|secret|password)'\s*:\s*')([^'\\]*(?:\\.[^'\\]*)*)(')"
)
_AUTH_HEADER_RE = re.compile(
    r"(?i)\b(Authorization)(\s*[:=]\s*)(?:(?:Bearer|Basic|Token)\s+)?([^\s\"',;)}\]]+)"
)
_BEARER_TOKEN_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{6,}")
_META_EAA_TOKEN_RE = re.compile(r"\bEAA[A-Za-z0-9_-]{12,}\b")

MAX_HTTP_BODY_BYTES = 10 * 1024 * 1024
MAX_ERROR_BODY_BYTES = 4096
MAX_IG_CAROUSEL_ITEMS = 10
DEFAULT_POLL_ATTEMPTS = 10
DEFAULT_POLL_INTERVAL_S = 2.0
DEFAULT_MIN_HOUR_HMO = 9

# Secretos derivados en memoria durante la ejecución (ej. Page Access Token) para redacción automática
_RUNTIME_SECRETS: set[str] = set()


class AutopublicarError(RuntimeError):
    """Error controlado del autopublicador; su mensaje siempre nace redactado."""

    def __init__(self, message: str, extra_secrets: list[str] | None = None):
        super().__init__(scrub_secrets(message, extra_secrets=extra_secrets))


# ── Utilidades de seguridad, tiempo y normalización ────────────────────────────────────────


def scrub_secrets(text: Any, extra_secrets: list[str] | tuple[str, ...] | None = None) -> str:
    """Enmascara cualquier secreto conocido (`access_token`, `clave`, `token`, `Authorization`)."""
    if text is None:
        return ""
    s = str(text)
    if not s:
        return ""

    # 1. Reemplazo literal de secretos explícitos, derivados en memoria y variables de entorno conocidas
    raw_values: list[str] = []
    if extra_secrets:
        for val in extra_secrets:
            if isinstance(val, str) and len(val.strip()) >= 6:
                raw_values.append(val.strip())
    for val in list(_RUNTIME_SECRETS):
        if isinstance(val, str) and len(val.strip()) >= 6:
            raw_values.append(val.strip())
    for var in SECRET_ENV_VARS:
        val = os.environ.get(var, "").strip()
        if len(val) >= 6:
            raw_values.append(val)

    # Más largos primero para evitar sustituciones parciales
    for secret in sorted(set(raw_values), key=len, reverse=True):
        s = s.replace(secret, "***")
        encoded = urllib.parse.quote(secret, safe="")
        if encoded and encoded != secret:
            s = s.replace(encoded, "***")

    # 2. Patrones estructurados (headers, JSON, repr Python, query strings, Bearer, EAA...)
    s = _AUTH_HEADER_RE.sub(r"\1\2***", s)
    s = _JSON_DBL_SECRET_RE.sub(r"\1***\3", s)
    s = _JSON_SGL_SECRET_RE.sub(r"\1***\3", s)
    s = _QUERY_SECRET_RE.sub(lambda m: f"{m.group(1)}=***", s)
    s = _BEARER_TOKEN_RE.sub("Bearer ***", s)
    s = _META_EAA_TOKEN_RE.sub("***", s)
    return s


def mask_secret_in_actions(secret: str, env: dict[str, str] | None = None) -> None:
    """Emite `::add-mask::` en GitHub Actions para un secreto puntual en memoria."""
    source = env if env is not None else os.environ
    val = str(secret or "").strip()
    if source.get("GITHUB_ACTIONS") and len(val) >= 6:
        print(f"::add-mask::{val}", flush=True)


def register_runtime_secret(
    secret: str,
    extra_secrets: list[str] | None = None,
    env: dict[str, str] | None = None,
) -> None:
    """Registra un secreto derivado en memoria para redacción en `scrub_secrets()` y GitHub Actions."""
    val = str(secret or "").strip()
    if len(val) < 6:
        return
    _RUNTIME_SECRETS.add(val)
    if isinstance(extra_secrets, list) and val not in extra_secrets:
        extra_secrets.append(val)
    mask_secret_in_actions(val, env=env)


def mask_github_actions_secrets(env: dict[str, str] | None = None) -> None:
    """Registra máscaras `::add-mask::` en GitHub Actions para defensa en profundidad."""
    source = env if env is not None else os.environ
    if not source.get("GITHUB_ACTIONS"):
        return
    for var in SECRET_ENV_VARS:
        val = str(source.get(var, "")).strip()
        if len(val) >= 6:
            mask_secret_in_actions(val, env=source)


def today_hermosillo_iso(now_utc: datetime.datetime | None = None) -> str:
    """Fecha actual en Hermosillo (UTC-7 fijo, sin horario de verano) como AAAA-MM-DD."""
    tz_hmo = datetime.timezone(datetime.timedelta(hours=-7))
    ref = now_utc if now_utc is not None else datetime.datetime.now(datetime.timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=datetime.timezone.utc)
    return ref.astimezone(tz_hmo).strftime("%Y-%m-%d")


def now_hermosillo_hour(now_utc: datetime.datetime | None = None) -> int:
    """Hora actual (0..23) en Hermosillo (UTC-7 fijo, sin horario de verano)."""
    tz_hmo = datetime.timezone(datetime.timedelta(hours=-7))
    ref = now_utc if now_utc is not None else datetime.datetime.now(datetime.timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=datetime.timezone.utc)
    return ref.astimezone(tz_hmo).hour


def _norm_name(value: Any) -> str:
    """Normaliza un nombre de pieza sin acentos y en minúsculas (igual que sala_salida.py)."""
    raw = str(value or "")
    folded = unicodedata.normalize("NFD", raw.casefold())
    return "".join(ch for ch in folded if not unicodedata.combining(ch)).strip()


def _unwrap_reglas(reglas: Any) -> dict[str, Any]:
    if not isinstance(reglas, dict):
        return {}
    inner = reglas.get("reglas")
    if isinstance(inner, dict):
        return inner
    return reglas


def get_regla(reglas: Any, nombre: str, defecto: Any = "") -> Any:
    """Lee una regla tolerando formato `{reglas:{k:v}}`, plano `{k:v}` o `{k:{valor:v}}`."""
    mapa = _unwrap_reglas(reglas)
    if nombre not in mapa:
        return defecto
    val = mapa[nombre]
    if isinstance(val, dict) and "valor" in val:
        val = val["valor"]
    return defecto if val is None else val


def is_autopublicar_activo(reglas: Any) -> bool:
    """True sólo si `REGLAS.autopublicar_activo` es explícitamente `1` o `true` (fail-closed)."""
    val = get_regla(reglas, "autopublicar_activo", 0)
    if isinstance(val, bool):
        return val is True
    if isinstance(val, (int, float)):
        return val == 1
    if isinstance(val, str):
        return val.strip().lower() in ("1", "true")
    return False


def get_min_publish_hour_hmo(reglas: Any) -> int:
    """Hora mínima en Hermosillo (`REGLAS.autopublicar_hora_min_hmo`, default 9)."""
    raw = get_regla(reglas, "autopublicar_hora_min_hmo", DEFAULT_MIN_HOUR_HMO)
    if isinstance(raw, bool):
        return DEFAULT_MIN_HOUR_HMO
    try:
        hour = int(float(str(raw).strip()))
    except (TypeError, ValueError):
        return DEFAULT_MIN_HOUR_HMO
    if 0 <= hour <= 23:
        return hour
    return DEFAULT_MIN_HOUR_HMO


def _validate_https_url(url: str, label: str = "URL") -> str:
    u = str(url or "").strip()
    if not HTTPS_URL_RE.match(u):
        raise AutopublicarError(f"{label} inválida: se requiere https://")
    return u


def _validate_meta_id(value: str, label: str) -> str:
    v = str(value or "").strip()
    if not META_ID_RE.match(v):
        raise AutopublicarError(f"{label} inválido o ausente")
    return v


def _validate_media_url(url: str) -> str:
    u = str(url or "").strip()
    if not u.startswith(ALLOWED_MEDIA_PREFIX):
        raise AutopublicarError(f"URL de medio fuera de prefijo autorizado: {scrub_secrets(u)}")
    if not HTTPS_URL_RE.match(u) or ".." in urllib.parse.urlparse(u).path.split("/"):
        raise AutopublicarError(f"URL de medio mal formada: {scrub_secrets(u)}")
    return u


# ── Capa HTTP (stdlib urllib.request, inyectable para pruebas con mocks) ───────────────────


def _parse_json_bytes(raw: bytes, context: str, extra_secrets: list[str] | None = None) -> dict[str, Any]:
    text = raw.decode("utf-8", errors="replace").strip()
    try:
        parsed = json.loads(text)
    except ValueError as exc:
        raise AutopublicarError(
            f"{context}: respuesta no es JSON válido ({text[:160]})",
            extra_secrets=extra_secrets,
        ) from exc
    if not isinstance(parsed, dict):
        raise AutopublicarError(
            f"{context}: respuesta JSON no es un objeto",
            extra_secrets=extra_secrets,
        )
    return parsed


def _extract_request_secrets(
    url: str,
    headers: dict[str, str] | None = None,
    payload: dict[str, Any] | None = None,
) -> list[str]:
    """Extrae valores sensibles de URL, cabeceras y payload para garantizar redacción en errores."""
    secrets: list[str] = []
    parsed = urllib.parse.urlparse(url)
    for key, values in urllib.parse.parse_qs(parsed.query, keep_blank_values=False).items():
        if key.lower() in ("access_token", "clave", "token", "page_token", "api_key", "secret"):
            secrets.extend(values)
    if isinstance(headers, dict):
        for k, v in headers.items():
            if k.lower() == "authorization" and isinstance(v, str):
                parts = v.strip().split(None, 1)
                secrets.append(parts[-1] if parts else v.strip())
    if isinstance(payload, dict):
        for key in ("access_token", "clave", "token", "page_token", "secret"):
            val = payload.get(key)
            if isinstance(val, str) and val.strip():
                secrets.append(val.strip())
    return secrets


def default_http_get(
    url: str,
    headers: dict[str, str] | None = None,
    timeout: int = 30,
) -> dict[str, Any]:
    """Ejecuta GET HTTPS con urllib.request y redacta secretos en cualquier error."""
    safe_url = _validate_https_url(url, "URL GET")
    req_secrets = _extract_request_secrets(safe_url, headers=headers)
    req_headers = {"User-Agent": "yod-sala-autopublicar/1.0", "Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(safe_url, headers=req_headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(MAX_HTTP_BODY_BYTES + 1)
            if len(raw) > MAX_HTTP_BODY_BYTES:
                raise AutopublicarError("GET excedió el tamaño máximo permitido", extra_secrets=req_secrets)
            return _parse_json_bytes(raw, "GET", extra_secrets=req_secrets)
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read(MAX_ERROR_BODY_BYTES).decode("utf-8", errors="replace")
        except Exception:
            body = ""
        raise AutopublicarError(
            f"GET HTTP {exc.code} en {safe_url}: {body[:300]}",
            extra_secrets=req_secrets,
        ) from None
    except urllib.error.URLError as exc:
        raise AutopublicarError(
            f"GET error de red en {safe_url}: {exc.reason}",
            extra_secrets=req_secrets,
        ) from None


def default_http_post(
    url: str,
    payload: dict[str, Any],
    headers: dict[str, str] | None = None,
    timeout: int = 60,
) -> dict[str, Any]:
    """Ejecuta POST HTTPS JSON con urllib.request y redacta secretos en cualquier error."""
    safe_url = _validate_https_url(url, "URL POST")
    req_secrets = _extract_request_secrets(safe_url, headers=headers, payload=payload)
    req_headers = {
        "User-Agent": "yod-sala-autopublicar/1.0",
        "Accept": "application/json",
        "Content-Type": "application/json; charset=utf-8",
    }
    if headers:
        req_headers.update(headers)
    body_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(safe_url, data=body_bytes, headers=req_headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(MAX_HTTP_BODY_BYTES + 1)
            if len(raw) > MAX_HTTP_BODY_BYTES:
                raise AutopublicarError("POST excedió el tamaño máximo permitido", extra_secrets=req_secrets)
            return _parse_json_bytes(raw, "POST", extra_secrets=req_secrets)
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read(MAX_ERROR_BODY_BYTES).decode("utf-8", errors="replace")
        except Exception:
            body = ""
        raise AutopublicarError(
            f"POST HTTP {exc.code} en {safe_url}: {body[:300]}",
            extra_secrets=req_secrets,
        ) from None
    except urllib.error.URLError as exc:
        raise AutopublicarError(
            f"POST error de red en {safe_url}: {exc.reason}",
            extra_secrets=req_secrets,
        ) from None


def _call_http_get(
    http_get: Callable[..., Any] | None,
    url: str,
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    fn = http_get or default_http_get
    sig = inspect.signature(fn)
    params = sig.parameters
    if "headers" in params or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return fn(url, headers=headers)
    positional = [
        p for p in params.values()
        if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
    ]
    has_varargs = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in params.values())
    if has_varargs or len(positional) >= 2:
        return fn(url, headers)
    return fn(url)


def _call_http_post(
    http_post: Callable[..., Any] | None,
    url: str,
    payload: dict[str, Any],
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    fn = http_post or default_http_post
    sig = inspect.signature(fn)
    params = sig.parameters
    if "headers" in params or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return fn(url, payload, headers=headers)
    positional = [
        p for p in params.values()
        if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
    ]
    has_varargs = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in params.values())
    if has_varargs or len(positional) >= 3:
        return fn(url, payload, headers)
    return fn(url, payload)


# ── 1. Verificación de permisos Meta ───────────────────────────────────────────────────────


def check_meta_permissions(
    token: str,
    http_get: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Consulta `GET https://graph.facebook.com/v21.0/me/permissions` sin exponer el token.

    Valida que `instagram_content_publish` y `pages_manage_posts` estén en `status == 'granted'`.
    Devuelve `{ "ok": bool, "granted": [...], "missing": [...] }` (más `"error"` redactado si falló).
    """
    tok = str(token or "").strip()
    if not tok:
        return {
            "ok": False,
            "granted": [],
            "missing": list(REQUIRED_META_PERMISSIONS),
            "error": "token_ausente",
        }

    url = f"{GRAPH_API_BASE}/me/permissions"
    headers = {"Authorization": f"Bearer {tok}"}
    try:
        resp = _call_http_get(http_get, url, headers=headers)
    except Exception as exc:
        return {
            "ok": False,
            "granted": [],
            "missing": list(REQUIRED_META_PERMISSIONS),
            "error": scrub_secrets(str(exc), extra_secrets=[tok]),
        }

    if not isinstance(resp, dict):
        return {
            "ok": False,
            "granted": [],
            "missing": list(REQUIRED_META_PERMISSIONS),
            "error": "respuesta_invalida",
        }

    if resp.get("error"):
        err_obj = resp["error"]
        err_msg = err_obj.get("message") if isinstance(err_obj, dict) else str(err_obj)
        return {
            "ok": False,
            "granted": [],
            "missing": list(REQUIRED_META_PERMISSIONS),
            "error": scrub_secrets(err_msg or "error_meta", extra_secrets=[tok]),
        }

    data = resp.get("data")
    if not isinstance(data, list):
        return {
            "ok": False,
            "granted": [],
            "missing": list(REQUIRED_META_PERMISSIONS),
            "error": "permisos_sin_lista_data",
        }

    granted_set: set[str] = set()
    for item in data:
        if not isinstance(item, dict):
            continue
        perm = str(item.get("permission") or "").strip()
        status = str(item.get("status") or "").strip().lower()
        if perm and status == "granted":
            granted_set.add(perm)

    missing = [p for p in REQUIRED_META_PERMISSIONS if p not in granted_set]
    return {
        "ok": len(missing) == 0,
        "granted": sorted(granted_set),
        "missing": missing,
    }


def resolve_page_access_token(
    page_id: str,
    system_user_token: str,
    http_get: Callable[..., Any] | None = None,
    *,
    extra_secrets: list[str] | None = None,
) -> str:
    """Intercambia un System User Token por el Page Access Token de `page_id`.

    Consulta `GET https://graph.facebook.com/v21.0/{page_id}?fields=access_token` enviando el
    System User Token por cabecera `Authorization: Bearer ...` (nunca en la URL). El Page Access
    Token derivado se registra de inmediato en memoria (`_RUNTIME_SECRETS` + `extra_secrets` +
    `::add-mask::` en GitHub Actions) para garantizar su redacción en logs, errores y recibos.
    """
    clean_page_id = _validate_meta_id(page_id, "page_id")
    sys_token = str(system_user_token or "").strip()
    if not sys_token:
        raise AutopublicarError("system_user_token ausente para derivar Page Access Token")

    url = f"{GRAPH_API_BASE}/{clean_page_id}?fields=access_token"
    headers = {"Authorization": f"Bearer {sys_token}"}
    try:
        resp = _call_http_get(http_get, url, headers=headers)
    except Exception as exc:
        raise AutopublicarError(
            f"Error derivando Page Access Token para página {clean_page_id}: {exc}",
            extra_secrets=[sys_token, *(extra_secrets or [])],
        ) from None

    if not isinstance(resp, dict):
        raise AutopublicarError(
            f"Respuesta inválida al derivar Page Access Token para página {clean_page_id}",
            extra_secrets=[sys_token, *(extra_secrets or [])],
        )
    if resp.get("error"):
        err_obj = resp["error"]
        err_msg = err_obj.get("message") if isinstance(err_obj, dict) else str(err_obj)
        raise AutopublicarError(
            f"Error Meta derivando Page Access Token para página {clean_page_id}: {err_msg or 'error_meta'}",
            extra_secrets=[sys_token, *(extra_secrets or [])],
        )

    page_token = str(resp.get("access_token") or "").strip()
    if not page_token:
        raise AutopublicarError(
            f"Meta no devolvió access_token para la página {clean_page_id}",
            extra_secrets=[sys_token, *(extra_secrets or [])],
        )

    register_runtime_secret(page_token, extra_secrets=extra_secrets)
    return page_token


# ── 2. Selección estricta de pieza para hoy (Hermosillo) ───────────────────────────────────


def _clean_plan(raw_plan: Any) -> dict[str, Any]:
    p = raw_plan if isinstance(raw_plan, dict) else {}
    orden: list[str] = []
    seen: set[str] = set()
    if isinstance(p.get("orden"), list):
        for item in p["orden"][:500]:
            if isinstance(item, str):
                name = item.strip()[:160]
                if name and name not in seen:
                    seen.add(name)
                    orden.append(name)

    por_semana = 3
    try:
        ps = round(float(p.get("por_semana")))
        if 1 <= ps <= 7:
            por_semana = int(ps)
    except (TypeError, ValueError):
        por_semana = 3

    arranque_raw = str(p.get("arranque") or "").strip()
    arranque = arranque_raw if ISO_DATE_RE.match(arranque_raw) else ""

    visto: dict[str, dict[str, str]] = {}
    raw_visto = p.get("visto")
    if isinstance(raw_visto, dict):
        for k, v in list(raw_visto.items())[:500]:
            if not isinstance(k, str) or not isinstance(v, dict):
                continue
            key = k.strip()[:160]
            mark = v.get("m")
            if not key or key == "__proto__" or mark not in ("va", "no"):
                continue
            visto[key] = {
                "m": mark,
                "sello": str(v.get("sello") or "").strip()[:80],
                "por": str(v.get("por") or "").strip()[:40],
                "cuando": str(v.get("cuando") or "").strip()[:40],
            }

    return {
        "orden": orden,
        "por_semana": por_semana,
        "arranque": arranque,
        "visto": visto,
    }


def _extract_live_cambio_ids(raw_exps: dict[str, Any]) -> set[str]:
    """Devuelve el conjunto de ids (`tira` o `paquete`) con orden `cambio:*` viva."""
    blocked_ids: set[str] = set()
    try:
        import sala_cambios  # type: ignore
        blocked_ids.update(sala_cambios.leer(raw_exps).keys())
    except ImportError:
        pass
    for key, reg in raw_exps.items():
        if not (isinstance(key, str) and _TECH_KEY_RE.fullmatch(key) and not key.startswith(IGNORED_PREFIXES) and isinstance(reg, dict)):
            continue
        ordenes = reg.get("ordenes")
        if not isinstance(ordenes, list) or not ordenes:
            continue
        has_valid_order = False
        for o in ordenes[:20]:
            if not isinstance(o, dict):
                continue
            n = o.get("n")
            nota = o.get("nota")
            if type(n) is int and 1 <= n <= 99 and isinstance(nota, str) and nota.strip():
                has_valid_order = True
                break
        if not has_valid_order:
            continue
        for id_field in ("tira", "paquete"):
            val = reg.get(id_field)
            if isinstance(val, str) and ID_TIRA_RE.match(val.strip()):
                blocked_ids.add(val.strip())
    return blocked_ids


def _extract_published_names(
    expedientes_payload: Any,
    dia_payload: Any,
) -> set[str]:
    """Conjunto normalizado de piezas ya publicadas en `publicadas` o `dia.produccion`."""
    published: set[str] = set()

    def _add_name(raw: Any) -> None:
        norm = _norm_name(raw)
        if norm:
            published.add(norm)

    def _consume_publicadas(val: Any) -> None:
        if isinstance(val, list):
            for item in val:
                if isinstance(item, str):
                    _add_name(item)
                elif isinstance(item, dict):
                    _add_name(item.get("pieza") or item.get("nombre"))
        elif isinstance(val, dict):
            for k in val.keys():
                _add_name(k)

    if isinstance(expedientes_payload, dict):
        _consume_publicadas(expedientes_payload.get("publicadas"))
    if isinstance(dia_payload, dict):
        _consume_publicadas(dia_payload.get("publicadas"))
        for row in dia_payload.get("produccion") or []:
            if not isinstance(row, dict):
                continue
            estado = str(row.get("estado") or "").strip()
            if ESTADO_PUBLICADA_RE.match(estado) and row.get("pieza"):
                _add_name(row.get("pieza"))
    return published


def _expediente_is_published(exp: dict[str, Any]) -> bool:
    if str(exp.get("estado") or "").strip().lower() == "publicada":
        return True
    if isinstance(exp.get("post"), str) and exp["post"].strip():
        return True
    for h in exp.get("hitos") or []:
        if isinstance(h, dict) and HITO_PUBLICADA_RE.search(str(h.get("que") or "")):
            return True
    return False


def _already_published_today(dia_payload: Any, today_hmo_iso: str) -> bool:
    if not isinstance(dia_payload, dict):
        return False
    for row in dia_payload.get("produccion") or []:
        if not isinstance(row, dict):
            continue
        estado = str(row.get("estado") or "").strip()
        fecha = str(row.get("fecha") or "").strip()[:10]
        if ESTADO_PUBLICADA_RE.match(estado) and fecha == today_hmo_iso:
            return True
    return False


def _resolve_media_entries(media_manifest: Any) -> dict[str, dict[str, Any]]:
    if not isinstance(media_manifest, dict):
        return {}
    entries = media_manifest.get("entries") if isinstance(media_manifest.get("entries"), dict) else media_manifest
    out: dict[str, dict[str, Any]] = {}
    for k, v in entries.items():
        if isinstance(k, str) and isinstance(v, dict) and isinstance(v.get("url"), str):
            out[k] = v
    return out


def _resolve_image_url(src: str, media_entries: dict[str, dict[str, Any]]) -> str | None:
    """Resuelve ruta lógica desde `medios-publicos.json` prefiriendo `.jpg` sobre `.png`."""
    clean_src = str(src or "").strip()
    if not clean_src:
        return None

    candidates: list[str] = []
    if re.search(r"\.png$", clean_src, re.IGNORECASE):
        candidates.append(re.sub(r"\.png$", ".jpg", clean_src, flags=re.IGNORECASE))
        candidates.append(re.sub(r"\.png$", ".jpeg", clean_src, flags=re.IGNORECASE))
        candidates.append(clean_src)
    else:
        candidates.append(clean_src)

    for key in candidates:
        if key not in media_entries:
            continue
        url = str(media_entries[key].get("url") or "").strip()
        if url.startswith(ALLOWED_MEDIA_PREFIX) and HTTPS_URL_RE.match(url):
            if ".." not in urllib.parse.urlparse(url).path.split("/"):
                return url
        return None
    return None


def select_piece_for_today(
    expedientes_payload: Any,
    dia_payload: Any,
    media_manifest: Any,
    reglas: Any,
    today_hmo_iso: str,
    now_hmo_hour: int | None = None,
) -> tuple[dict[str, Any] | None, str]:
    """Selecciona la pieza aprobada (`✓ Va`) que corresponde publicar en `today_hmo_iso`.

    Si `now_hmo_hour` (0..23) es menor que `REGLAS.autopublicar_hora_min_hmo` (default 9),
    devuelve `(None, 'antes_de_hora_publicacion')`.
    Si la primera candidata aprobada no tiene imágenes públicas válidas en `medios-publicos.json`,
    evalúa las siguientes candidatas aprobadas antes de devolver `(None, 'imagenes_no_validas')`.
    """
    # 1. Validar fecha Hermosillo AAAA-MM-DD
    date_str = str(today_hmo_iso or "").strip()
    if not ISO_DATE_RE.match(date_str):
        return None, "fecha_invalida"
    try:
        today_date = datetime.date.fromisoformat(date_str)
    except ValueError:
        return None, "fecha_invalida"

    # 2. Idempotencia estricta: máximo 1 publicación registrada por día en PRODUCCION
    if _already_published_today(dia_payload, date_str):
        return None, "ya_publico_hoy"

    # 3. Guarda de ventana horaria Hermosillo (`REGLAS.autopublicar_hora_min_hmo`, default 9)
    if now_hmo_hour is not None:
        if isinstance(now_hmo_hour, bool) or not isinstance(now_hmo_hour, int) or not (0 <= now_hmo_hour <= 23):
            return None, "hora_invalida"
        min_hour = get_min_publish_hour_hmo(reglas)
        if now_hmo_hour < min_hour:
            return None, "antes_de_hora_publicacion"

    # 4. Extraer expedientes y plan de salida (`salida:plan`)
    if isinstance(expedientes_payload, dict) and isinstance(expedientes_payload.get("expedientes"), dict):
        raw_exps = expedientes_payload["expedientes"]
    elif isinstance(expedientes_payload, dict):
        raw_exps = expedientes_payload
    else:
        raw_exps = {}

    plan = _clean_plan(raw_exps.get(PLAN_LLAVE))

    # 4. Respetar fecha de arranque
    if plan["arranque"] and date_str < plan["arranque"]:
        return None, "antes_de_arranque"

    # 5. Evaluar día de semana según mapa DIAS de sala-salida.js (0 = domingo)
    js_weekday = (today_date.weekday() + 1) % 7
    allowed_days = DIAS.get(plan["por_semana"], DIAS[3])
    if js_weekday not in allowed_days:
        return None, "no_toca_hoy"

    # 6. Filtrar candidatas elegibles
    published_names = _extract_published_names(expedientes_payload, dia_payload)
    live_cambio_ids = _extract_live_cambio_ids(raw_exps)
    orden_index = {name: idx for idx, name in enumerate(plan["orden"])}
    sin_orden = 10**9

    candidates: list[tuple[tuple[int, float, str], str, dict[str, Any], dict[str, Any], dict[str, str]]] = []
    for nombre, exp in raw_exps.items():
        if not isinstance(nombre, str) or not nombre.strip():
            continue
        if nombre.startswith(IGNORED_PREFIXES) or _TECH_KEY_RE.fullmatch(nombre):
            continue
        if not isinstance(exp, dict):
            continue

        paquete = exp.get("paquete")
        if not isinstance(paquete, dict):
            continue
        imagenes = paquete.get("imagenes")
        if not isinstance(imagenes, list) or not imagenes:
            continue

        # Excluir ya publicadas
        if _expediente_is_published(exp) or _norm_name(nombre) in published_names:
            continue

        # Excluir piezas con orden cambio:* viva para su paquete.id
        paquete_id = str(paquete.get("id") or "").strip()
        if paquete_id and paquete_id in live_cambio_ids:
            continue

        # Exigir aprobación explícita `✓ Va` con el MISMO paquete.sello (no vacío)
        paquete_sello = str(paquete.get("sello") or "").strip()
        if not paquete_sello:
            continue
        marca = plan["visto"].get(nombre)
        if not isinstance(marca, dict):
            continue
        if marca.get("m") != "va":
            continue
        if str(marca.get("sello") or "").strip() != paquete_sello:
            continue

        p_ord_raw = paquete.get("orden")
        if isinstance(p_ord_raw, (int, float)) and not isinstance(p_ord_raw, bool) and p_ord_raw > 0:
            p_ord = float(p_ord_raw)
        else:
            p_ord = float(sin_orden)

        sort_key = (orden_index.get(nombre, sin_orden), p_ord, nombre.casefold())
        candidates.append((sort_key, nombre, exp, paquete, marca))

    if not candidates:
        return None, "sin_piezas_aprobadas"

    candidates.sort(key=lambda item: item[0])

    # 7. Resolver imágenes desde medios-publicos.json (prefiriendo .jpg sobre .png y validando prefijo).
    #    Si la primera candidata carece de imágenes válidas, evalúa las siguientes candidatas aprobadas
    #    para que una sola pieza sin medio público no atore toda la cola del día.
    media_entries = _resolve_media_entries(media_manifest)
    selected: tuple[str, dict[str, Any], dict[str, Any], dict[str, str]] | None = None
    resolved_images: list[dict[str, Any]] = []
    skipped_media: list[str] = []

    for _, cand_nombre, cand_exp, cand_paquete, cand_marca in candidates:
        cand_images: list[dict[str, Any]] = []
        all_valid = True
        for idx, img in enumerate(cand_paquete["imagenes"], start=1):
            if not isinstance(img, dict):
                all_valid = False
                break
            src = str(img.get("src") or "").strip()
            url = _resolve_image_url(src, media_entries)
            if not url:
                all_valid = False
                break
            cand_images.append(
                {
                    "n": img.get("n") if isinstance(img.get("n"), int) else idx,
                    "src": src,
                    "url": url,
                    "dice": str(img.get("dice") or ""),
                }
            )
        if all_valid and cand_images:
            selected = (cand_nombre, cand_exp, cand_paquete, cand_marca)
            resolved_images = cand_images
            break
        skipped_media.append(cand_nombre)

    if selected is None:
        return None, "imagenes_no_validas"

    nombre, exp, paquete, marca = selected

    copy_obj = exp.get("copy") if isinstance(exp.get("copy"), dict) else {}
    copy_texto = str(copy_obj.get("texto") or "").strip()
    copy_instagram = str(copy_obj.get("instagram") or copy_texto).strip()
    copy_facebook = str(copy_obj.get("facebook") or copy_texto).strip()
    copy_comentario = str(copy_obj.get("comentario") or "").strip()

    piece: dict[str, Any] = {
        "nombre": nombre,
        "pieza": nombre,
        "id": str(paquete.get("id") or "").strip(),
        "slug": str(paquete.get("slug") or "").strip(),
        "sello": str(paquete.get("sello") or "").strip(),
        "formato": str(paquete.get("formato") or ("Carrusel" if len(resolved_images) > 1 else "Lámina")),
        "imagenes": resolved_images,
        "image_urls": [im["url"] for im in resolved_images],
        "copy_texto": copy_texto,
        "copy_instagram": copy_instagram,
        "copy_facebook": copy_facebook,
        "copy_comentario": copy_comentario,
        "aprobacion": {
            "m": "va",
            "sello": str(paquete.get("sello") or "").strip(),
            "por": str(marca.get("por") or ""),
            "cuando": str(marca.get("cuando") or ""),
        },
        "fecha_programada": date_str,
    }
    if skipped_media:
        piece["omitidas_por_medios"] = skipped_media
    return piece, "ok"


# ── Helpers de extracción de pieza ─────────────────────────────────────────────────────────


def _piece_name(piece: dict[str, Any]) -> str:
    return str(piece.get("nombre") or piece.get("pieza") or "").strip()


def _piece_image_urls(piece: dict[str, Any]) -> list[str]:
    if isinstance(piece.get("image_urls"), list) and piece["image_urls"]:
        urls = [str(u).strip() for u in piece["image_urls"] if str(u).strip()]
    else:
        urls = []
        for item in piece.get("imagenes") or []:
            if isinstance(item, str) and item.strip():
                urls.append(item.strip())
            elif isinstance(item, dict) and str(item.get("url") or "").strip():
                urls.append(str(item["url"]).strip())
    return [_validate_media_url(u) for u in urls]


def _piece_copy_field(piece: dict[str, Any], flat_key: str, nested_key: str) -> str:
    if isinstance(piece.get(flat_key), str) and piece[flat_key].strip():
        return piece[flat_key].strip()
    copy_obj = piece.get("copy")
    if isinstance(copy_obj, dict) and isinstance(copy_obj.get(nested_key), str) and copy_obj[nested_key].strip():
        return copy_obj[nested_key].strip()
    if isinstance(piece.get("copy_texto"), str):
        return piece["copy_texto"].strip()
    if isinstance(copy_obj, dict) and isinstance(copy_obj.get("texto"), str):
        return copy_obj["texto"].strip()
    return ""


def _require_graph_id(resp: Any, step: str, secret: str) -> str:
    if not isinstance(resp, dict):
        raise AutopublicarError(f"{step}: respuesta inválida de Meta", extra_secrets=[secret])
    if resp.get("error"):
        err = resp["error"]
        msg = err.get("message") if isinstance(err, dict) else str(err)
        raise AutopublicarError(f"{step}: error Meta: {msg}", extra_secrets=[secret])
    obj_id = str(resp.get("id") or "").strip()
    if not obj_id or not META_ID_RE.match(obj_id):
        raise AutopublicarError(f"{step}: Meta devolvió un id ausente o inválido", extra_secrets=[secret])
    return obj_id


# ── 3. Publicación en Instagram (1 imagen o carrusel 2–10 + comentario UTM) ────────────────


def _wait_ig_container_finished(
    container_id: str,
    page_token: str,
    http_get: Callable[..., Any] | None,
    max_attempts: int,
    poll_interval_s: float,
    sleep_fn: Callable[[float], None] | None,
) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer {page_token}"}
    status_url = f"{GRAPH_API_BASE}/{container_id}?fields=status_code,status"
    sleeper = sleep_fn or time.sleep
    attempts = max(1, int(max_attempts))
    last_status = "UNKNOWN"

    for attempt in range(1, attempts + 1):
        try:
            resp = _call_http_get(http_get, status_url, headers=headers)
        except Exception as exc:
            raise AutopublicarError(
                f"Error consultando estado de contenedor IG {container_id}: {exc}",
                extra_secrets=[page_token],
            ) from None

        if isinstance(resp, dict) and resp.get("error"):
            err = resp["error"]
            msg = err.get("message") if isinstance(err, dict) else str(err)
            raise AutopublicarError(
                f"Error Meta en estado de contenedor IG {container_id}: {msg}",
                extra_secrets=[page_token],
            )

        status_code = str((resp or {}).get("status_code") or "").strip().upper()
        last_status = status_code or last_status
        if status_code in ("FINISHED", "PUBLISHED"):
            return {"status_code": status_code, "attempts": attempt}
        if status_code in ("ERROR", "EXPIRED"):
            detail = str((resp or {}).get("status") or status_code)
            raise AutopublicarError(
                f"Contenedor IG {container_id} falló ({status_code}): {detail}",
                extra_secrets=[page_token],
            )
        if attempt < attempts and poll_interval_s > 0:
            sleeper(poll_interval_s)

    raise AutopublicarError(
        f"Contenedor IG {container_id} no alcanzó FINISHED tras {attempts} intentos (último estado: {last_status})",
        extra_secrets=[page_token],
    )


def publish_instagram(
    ig_id: str,
    page_token: str,
    piece: dict[str, Any],
    http_post: Callable[..., Any] | None = None,
    http_get: Callable[..., Any] | None = None,
    *,
    max_poll_attempts: int = DEFAULT_POLL_ATTEMPTS,
    poll_interval_s: float = DEFAULT_POLL_INTERVAL_S,
    sleep_fn: Callable[[float], None] | None = None,
) -> dict[str, Any]:
    """Publica 1 imagen o carrusel (2–10 imágenes) en Instagram + primer comentario UTM."""
    clean_ig_id = _validate_meta_id(ig_id, "ig_id")
    token = str(page_token or "").strip()
    if not token:
        raise AutopublicarError("page_token ausente para publicar en Instagram")

    urls = _piece_image_urls(piece)
    if not urls:
        raise AutopublicarError("La pieza no tiene imágenes válidas para Instagram")
    if len(urls) > MAX_IG_CAROUSEL_ITEMS:
        raise AutopublicarError(
            f"Instagram admite máximo {MAX_IG_CAROUSEL_ITEMS} imágenes por carrusel (recibidas: {len(urls)})"
        )

    caption = _piece_copy_field(piece, "copy_instagram", "instagram")
    comment = (
        str(piece.get("copy_comentario") or "").strip()
        or str((piece.get("copy") or {}).get("comentario") or "").strip()
    )

    headers = {"Authorization": f"Bearer {token}"}
    media_url = f"{GRAPH_API_BASE}/{clean_ig_id}/media"
    publish_url = f"{GRAPH_API_BASE}/{clean_ig_id}/media_publish"

    children_ids: list[str] = []
    try:
        if len(urls) == 1:
            container_payload: dict[str, Any] = {"image_url": urls[0]}
            if caption:
                container_payload["caption"] = caption
            resp = _call_http_post(http_post, media_url, container_payload, headers=headers)
            creation_id = _require_graph_id(resp, "IG contenedor imagen", token)
        else:
            for idx, img_url in enumerate(urls, start=1):
                child_resp = _call_http_post(
                    http_post,
                    media_url,
                    {"image_url": img_url, "is_carousel_item": True},
                    headers=headers,
                )
                children_ids.append(_require_graph_id(child_resp, f"IG hijo carrusel #{idx}", token))

            carousel_payload: dict[str, Any] = {
                "media_type": "CAROUSEL",
                "children": children_ids,
            }
            if caption:
                carousel_payload["caption"] = caption
            parent_resp = _call_http_post(http_post, media_url, carousel_payload, headers=headers)
            creation_id = _require_graph_id(parent_resp, "IG contenedor carrusel", token)

        poll_info = _wait_ig_container_finished(
            creation_id,
            token,
            http_get=http_get,
            max_attempts=max_poll_attempts,
            poll_interval_s=poll_interval_s,
            sleep_fn=sleep_fn,
        )

        pub_resp = _call_http_post(
            http_post,
            publish_url,
            {"creation_id": creation_id},
            headers=headers,
        )
        media_id = _require_graph_id(pub_resp, "IG media_publish", token)
    except AutopublicarError:
        raise
    except Exception as exc:
        raise AutopublicarError(f"Error publicando en Instagram: {exc}", extra_secrets=[token]) from None

    # Primer comentario UTM (no invalida la publicación si ya quedó live, pero reporta error redactado)
    comment_id: str | None = None
    comment_error: str | None = None
    if comment:
        comment_url = f"{GRAPH_API_BASE}/{media_id}/comments"
        try:
            com_resp = _call_http_post(
                http_post,
                comment_url,
                {"message": comment},
                headers=headers,
            )
            comment_id = _require_graph_id(com_resp, "IG primer comentario", token)
        except Exception as exc:
            comment_error = scrub_secrets(str(exc), extra_secrets=[token])

    # Permalink (mejor esfuerzo)
    permalink = ""
    try:
        link_resp = _call_http_get(
            http_get,
            f"{GRAPH_API_BASE}/{media_id}?fields=permalink",
            headers=headers,
        )
        if isinstance(link_resp, dict):
            cand = str(link_resp.get("permalink") or "").strip()
            if HTTPS_URL_RE.match(cand):
                permalink = cand
    except Exception:
        permalink = ""

    return {
        "ok": True,
        "tipo": "CAROUSEL" if len(urls) > 1 else "IMAGE",
        "imagenes": len(urls),
        "children_ids": children_ids,
        "creation_id": creation_id,
        "poll_attempts": poll_info["attempts"],
        "media_id": media_id,
        "permalink": permalink,
        "comment_id": comment_id,
        "comment_error": comment_error,
    }


# ── 4. Publicación en Facebook Page (1 foto o múltiples fotos con attached_media) ──────────


def publish_facebook(
    page_id: str,
    page_token: str,
    piece: dict[str, Any],
    http_post: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Publica 1 foto o múltiples fotos (`published=false` + `/feed` con `attached_media`)."""
    clean_page_id = _validate_meta_id(page_id, "page_id")
    token = str(page_token or "").strip()
    if not token:
        raise AutopublicarError("page_token ausente para publicar en Facebook")

    urls = _piece_image_urls(piece)
    if not urls:
        raise AutopublicarError("La pieza no tiene imágenes válidas para Facebook")

    message = _piece_copy_field(piece, "copy_facebook", "facebook")
    headers = {"Authorization": f"Bearer {token}"}
    photos_url = f"{GRAPH_API_BASE}/{clean_page_id}/photos"
    feed_url = f"{GRAPH_API_BASE}/{clean_page_id}/feed"

    try:
        if len(urls) == 1:
            photo_payload: dict[str, Any] = {
                "url": urls[0],
                "published": True,
            }
            if message:
                photo_payload["message"] = message
            resp = _call_http_post(http_post, photos_url, photo_payload, headers=headers)
            photo_id = _require_graph_id(resp, "FB foto única", token)
            post_id = str(resp.get("post_id") or photo_id).strip()
            return {
                "ok": True,
                "tipo": "PHOTO",
                "imagenes": 1,
                "photo_ids": [photo_id],
                "post_id": post_id,
                "permalink": f"https://www.facebook.com/{post_id}",
            }

        photo_ids: list[str] = []
        for idx, img_url in enumerate(urls, start=1):
            resp = _call_http_post(
                http_post,
                photos_url,
                {"url": img_url, "published": False},
                headers=headers,
            )
            photo_ids.append(_require_graph_id(resp, f"FB foto staging #{idx}", token))

        feed_payload: dict[str, Any] = {
            "published": True,
            "attached_media": [{"media_fbid": pid} for pid in photo_ids],
        }
        if message:
            feed_payload["message"] = message
        feed_resp = _call_http_post(http_post, feed_url, feed_payload, headers=headers)
        post_id = _require_graph_id(feed_resp, "FB feed multi-foto", token)
        return {
            "ok": True,
            "tipo": "MULTI_PHOTO",
            "imagenes": len(urls),
            "photo_ids": photo_ids,
            "post_id": post_id,
            "permalink": f"https://www.facebook.com/{post_id}",
        }
    except AutopublicarError:
        raise
    except Exception as exc:
        raise AutopublicarError(f"Error publicando en Facebook: {exc}", extra_secrets=[token]) from None


# ── 5. Reporte a SALA_GAS (`accion: 'produccion', estado: 'publicada'`) ────────────────────


def report_published_to_sala(
    sala_gas: str,
    clave: str,
    piece: dict[str, Any],
    permalink: str,
    today_iso: str,
    http_post: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Registra la publicación en `SALA_GAS` con `accion: 'produccion', estado: 'publicada'`."""
    safe_gas = _validate_https_url(sala_gas, "SALA_GAS")
    secret_clave = str(clave or "").strip()
    if not secret_clave:
        raise AutopublicarError("clave ausente para reportar a SALA_GAS")
    pieza_nombre = _piece_name(piece)
    if not pieza_nombre:
        raise AutopublicarError("pieza sin nombre para reportar a SALA_GAS")
    date_str = str(today_iso or "").strip()
    if not ISO_DATE_RE.match(date_str):
        raise AutopublicarError("fecha inválida para reportar a SALA_GAS")

    clean_link = str(permalink or "").strip()
    if clean_link and not HTTPS_URL_RE.match(clean_link):
        clean_link = ""

    detalle = {
        "texto": "Publicada automáticamente (Autopublicador Meta)",
        "id": str(piece.get("id") or ""),
        "slug": str(piece.get("slug") or ""),
        "sello": str(piece.get("sello") or ""),
    }
    payload = {
        "accion": "produccion",
        "clave": secret_clave,
        "fecha": date_str,
        "pieza": pieza_nombre,
        "estado": "publicada",
        "detalle": json.dumps(detalle, ensure_ascii=False),
        "enlace": clean_link,
        "quien": "autopublicador",
    }

    try:
        resp = _call_http_post(
            http_post,
            safe_gas,
            payload,
            headers={"Content-Type": "text/plain;charset=utf-8"},
        )
    except Exception as exc:
        raise AutopublicarError(
            f"Error reportando publicación a SALA_GAS: {exc}",
            extra_secrets=[secret_clave],
        ) from None

    if not isinstance(resp, dict):
        raise AutopublicarError("SALA_GAS devolvió respuesta inválida", extra_secrets=[secret_clave])
    if resp.get("error") or resp.get("ok") is False:
        err = resp.get("error") or "ok:false"
        raise AutopublicarError(
            f"SALA_GAS rechazó el registro de producción: {err}",
            extra_secrets=[secret_clave],
        )

    return {
        "ok": True,
        "fecha": date_str,
        "pieza": pieza_nombre,
        "estado": "publicada",
        "enlace": clean_link,
        "respuesta_ok": bool(resp.get("ok", True)),
    }


# ── 6. Orquestación del ciclo (`run_cycle`) ────────────────────────────────────────────────


def _sala_get(
    sala_gas: str,
    clave: str,
    recurso: str,
    http_get: Callable[..., Any] | None = None,
    extra_params: dict[str, str] | None = None,
) -> dict[str, Any]:
    safe_gas = _validate_https_url(sala_gas, "SALA_GAS")
    secret_clave = str(clave or "").strip()
    if not secret_clave:
        raise AutopublicarError(f"clave ausente para leer recurso={recurso}")
    params = {"recurso": recurso, "clave": secret_clave}
    if extra_params:
        params.update(extra_params)
    url = safe_gas + ("&" if "?" in safe_gas else "?") + urllib.parse.urlencode(params)
    try:
        resp = _call_http_get(http_get, url, headers=None)
    except Exception as exc:
        raise AutopublicarError(
            f"Error leyendo SALA_GAS recurso={recurso}: {exc}",
            extra_secrets=[secret_clave],
        ) from None
    if not isinstance(resp, dict) or resp.get("error") or resp.get("ok") is False:
        err = resp.get("error") if isinstance(resp, dict) else "respuesta_invalida"
        raise AutopublicarError(
            f"SALA_GAS error en recurso={recurso}: {err}",
            extra_secrets=[secret_clave],
        )
    return resp


def _summarize_piece(piece: dict[str, Any] | None) -> dict[str, Any] | None:
    if not piece:
        return None
    summary: dict[str, Any] = {
        "nombre": piece["nombre"],
        "id": piece["id"],
        "slug": piece["slug"],
        "sello": piece["sello"],
        "formato": piece["formato"],
        "imagenes_count": len(piece["image_urls"]),
        "image_urls": list(piece["image_urls"]),
        "tiene_copy_instagram": bool(piece.get("copy_instagram")),
        "tiene_copy_facebook": bool(piece.get("copy_facebook")),
        "tiene_copy_comentario": bool(piece.get("copy_comentario")),
    }
    if piece.get("omitidas_por_medios"):
        summary["omitidas_por_medios"] = list(piece["omitidas_por_medios"])
    return summary


def run_cycle(
    *,
    mode: str = "dry-run",
    today_hmo_iso: str | None = None,
    now_hmo_hour: int | None = None,
    ignore_hour: bool = False,
    expedientes_payload: Any = None,
    dia_payload: Any = None,
    media_manifest: Any = None,
    reglas: Any = None,
    meta_token: str = "",
    ig_id: str = "",
    page_id: str = "",
    sala_gas: str = "",
    sala_clave: str = "",
    media_manifest_url: str = DEFAULT_MEDIA_MANIFEST_URL,
    http_get: Callable[..., Any] | None = None,
    http_post: Callable[..., Any] | None = None,
    max_poll_attempts: int = DEFAULT_POLL_ATTEMPTS,
    poll_interval_s: float = DEFAULT_POLL_INTERVAL_S,
    sleep_fn: Callable[[float], None] | None = None,
) -> dict[str, Any]:
    """Ejecuta un ciclo completo en modo `dry-run`, `check-permissions` o `live`."""
    if mode not in ("dry-run", "live", "check-permissions"):
        raise AutopublicarError(f"Modo inválido: {mode}")
    if mode == "live" and ignore_hour:
        raise AutopublicarError("ignore_hour sólo está permitido en modo dry-run")

    fecha_hmo = today_hmo_iso or today_hermosillo_iso()
    extra_secrets = [s for s in (meta_token, sala_clave) if s]

    # Modo sólo verificación de permisos Meta (0 POST, no requiere SALA_GAS)
    if mode == "check-permissions":
        perms = check_meta_permissions(meta_token, http_get=http_get)
        return {
            "esquema": 1,
            "modo": mode,
            "fecha_hmo": fecha_hmo,
            "estado": "permisos_ok" if perms["ok"] else "faltan_permisos_meta",
            "permisos_meta": perms,
            "publicado": False,
        }

    # Cargar insumos faltantes vía GET (si no fueron provistos como fixtures)
    try:
        if reglas is None:
            reglas = _sala_get(sala_gas, sala_clave, "reglas", http_get=http_get)
    except Exception as exc:
        return {
            "esquema": 1,
            "modo": mode,
            "fecha_hmo": fecha_hmo,
            "estado": "error_lectura_sala",
            "publicado": False,
            "error": scrub_secrets(str(exc), extra_secrets=extra_secrets),
        }

    activo = is_autopublicar_activo(reglas)

    # Candado 1 en modo live: REGLAS.autopublicar_activo debe ser 1 / true
    if mode == "live" and not activo:
        return {
            "esquema": 1,
            "modo": mode,
            "fecha_hmo": fecha_hmo,
            "estado": "bloqueado_por_regla",
            "autopublicar_activo": False,
            "publicado": False,
            "motivo": "REGLAS.autopublicar_activo no está activo (requiere 1 o true)",
        }

    # Candado 2 en modo live: permisos Meta verificados antes de cualquier POST
    perms: dict[str, Any]
    if mode == "live":
        perms = check_meta_permissions(meta_token, http_get=http_get)
        if not perms.get("ok") or perms.get("missing"):
            return {
                "esquema": 1,
                "modo": mode,
                "fecha_hmo": fecha_hmo,
                "estado": "faltan_permisos_meta",
                "autopublicar_activo": True,
                "permisos_meta": perms,
                "publicado": False,
            }
        if not (str(ig_id or "").strip() and str(page_id or "").strip() and str(sala_gas or "").strip() and str(sala_clave or "").strip()):
            return {
                "esquema": 1,
                "modo": mode,
                "fecha_hmo": fecha_hmo,
                "estado": "configuracion_incompleta",
                "autopublicar_activo": True,
                "permisos_meta": perms,
                "publicado": False,
                "motivo": "Faltan YOD_IG_USER_ID, YOD_FB_PAGE_ID, SALA_GAS_EXEC o SALA_CLAVE_AGENTE",
            }
    else:
        if str(meta_token or "").strip():
            perms = check_meta_permissions(meta_token, http_get=http_get)
        else:
            perms = {
                "ok": False,
                "granted": [],
                "missing": list(REQUIRED_META_PERMISSIONS),
                "nota": "sin_token_en_dry_run",
            }

    # Lecturas restantes de la Sala y manifiesto de medios públicos
    try:
        if dia_payload is None:
            dia_payload = _sala_get(sala_gas, sala_clave, "dia", http_get=http_get, extra_params={"fresco": "1"})
        if expedientes_payload is None:
            expedientes_payload = _sala_get(sala_gas, sala_clave, "expedientes", http_get=http_get)
        if media_manifest is None:
            media_manifest = _call_http_get(http_get, _validate_https_url(media_manifest_url, "MEDIOS_PUBLICOS_URL"))
    except Exception as exc:
        return {
            "esquema": 1,
            "modo": mode,
            "fecha_hmo": fecha_hmo,
            "estado": "error_lectura_insumos",
            "autopublicar_activo": activo,
            "permisos_meta": perms,
            "publicado": False,
            "error": scrub_secrets(str(exc), extra_secrets=extra_secrets),
        }

    hora_min_hmo = get_min_publish_hour_hmo(reglas)
    effective_hour_hmo: int | None
    if mode == "dry-run" and ignore_hour:
        effective_hour_hmo = None
    else:
        effective_hour_hmo = now_hermosillo_hour() if now_hmo_hour is None else now_hmo_hour

    piece, reason = select_piece_for_today(
        expedientes_payload,
        dia_payload,
        media_manifest,
        reglas,
        fecha_hmo,
        now_hmo_hour=effective_hour_hmo,
    )

    # Modo dry-run: JAMÁS ejecuta POST (ni a Meta ni a SALA_GAS)
    if mode == "dry-run":
        return {
            "esquema": 1,
            "modo": mode,
            "fecha_hmo": fecha_hmo,
            "hora_hmo": effective_hour_hmo,
            "hora_min_hmo": hora_min_hmo,
            "ignoro_hora": bool(ignore_hour),
            "estado": "dry_run_listo" if piece is not None else "dry_run_sin_salida",
            "motivo_seleccion": reason,
            "autopublicar_activo": activo,
            "permisos_meta": perms,
            "seleccion": _summarize_piece(piece),
            "publicado": False,
        }

    # Modo live sin pieza seleccionable hoy
    if piece is None:
        return {
            "esquema": 1,
            "modo": mode,
            "fecha_hmo": fecha_hmo,
            "hora_hmo": effective_hour_hmo,
            "hora_min_hmo": hora_min_hmo,
            "estado": reason,
            "autopublicar_activo": True,
            "permisos_meta": perms,
            "seleccion": None,
            "publicado": False,
        }

    # Ejecución live: 1) Instagram (System User Token) -> 2) Derivar Page Token + Facebook -> 3) Recibo SALA_GAS
    try:
        ig_res = publish_instagram(
            ig_id,
            meta_token,
            piece,
            http_post=http_post,
            http_get=http_get,
            max_poll_attempts=max_poll_attempts,
            poll_interval_s=poll_interval_s,
            sleep_fn=sleep_fn,
        )
    except Exception as exc:
        return {
            "esquema": 1,
            "modo": mode,
            "fecha_hmo": fecha_hmo,
            "hora_hmo": effective_hour_hmo,
            "hora_min_hmo": hora_min_hmo,
            "estado": "error_publicacion_ig",
            "autopublicar_activo": True,
            "permisos_meta": perms,
            "seleccion": _summarize_piece(piece),
            "publicado": False,
            "error": scrub_secrets(str(exc), extra_secrets=extra_secrets),
        }

    fb_res: dict[str, Any] | None = None
    fb_error: str | None = None
    try:
        fb_page_token = resolve_page_access_token(
            page_id,
            meta_token,
            http_get=http_get,
            extra_secrets=extra_secrets,
        )
        fb_res = publish_facebook(page_id, fb_page_token, piece, http_post=http_post)
    except Exception as exc:
        fb_error = scrub_secrets(str(exc), extra_secrets=extra_secrets)

    primary_permalink = (
        (ig_res or {}).get("permalink")
        or (fb_res or {}).get("permalink")
        or ""
    )

    sala_res: dict[str, Any] | None = None
    sala_error: str | None = None
    try:
        sala_res = report_published_to_sala(
            sala_gas,
            sala_clave,
            piece,
            primary_permalink,
            fecha_hmo,
            http_post=http_post,
        )
    except Exception as exc:
        sala_error = scrub_secrets(str(exc), extra_secrets=extra_secrets)

    if sala_error:
        estado_final = "publicada_sin_recibo_sala"
    elif fb_error:
        estado_final = "publicada_parcial"
    else:
        estado_final = "publicada"

    receipt: dict[str, Any] = {
        "esquema": 1,
        "modo": mode,
        "fecha_hmo": fecha_hmo,
        "hora_hmo": effective_hour_hmo,
        "hora_min_hmo": hora_min_hmo,
        "estado": estado_final,
        "autopublicar_activo": True,
        "permisos_meta": perms,
        "seleccion": _summarize_piece(piece),
        "instagram": ig_res,
        "facebook": fb_res,
        "sala": sala_res,
        "publicado": True,
    }
    if fb_error:
        receipt["fb_error"] = fb_error
    if sala_error:
        receipt["sala_error"] = sala_error
    return receipt


# ── 7. Interfaz CLI ────────────────────────────────────────────────────────────────────────


def _read_json_file(path_str: str | None) -> Any:
    if not path_str:
        return None
    return json.loads(pathlib.Path(path_str).read_text(encoding="utf-8"))


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sala_autopublicar.py",
        description="Autopublicador programado IG/FB de Sala de Edición (seguro: --dry-run por defecto).",
    )
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--dry-run",
        action="store_true",
        help="Modo ensayo seguro (por defecto): valida selección, medios y permisos sin enviar ningún POST.",
    )
    mode_group.add_argument(
        "--live",
        action="store_true",
        help="Publica en vivo únicamente si REGLAS.autopublicar_activo == 1 y existen permisos Meta.",
    )
    mode_group.add_argument(
        "--check-permissions",
        action="store_true",
        help="Sólo verifica permisos de YOD_META_TOKEN en Meta Graph API (sin POST).",
    )
    parser.add_argument(
        "--receipt-out",
        default="",
        help="Ruta opcional para guardar el recibo JSON redactado.",
    )
    parser.add_argument(
        "--today",
        default="",
        help="Fecha Hermosillo opcional (AAAA-MM-DD); por defecto calcula hoy en UTC-7.",
    )
    parser.add_argument(
        "--now-hour",
        type=int,
        default=None,
        help="Sólo para ensayos (--dry-run): hora Hermosillo simulada (0..23). Prohibido en --live.",
    )
    parser.add_argument(
        "--ignore-hour",
        action="store_true",
        help="Sólo para ensayos (--dry-run): omite la ventana horaria Hermosillo. Prohibido en --live.",
    )
    parser.add_argument("--expedientes-file", default="", help="Archivo JSON local de expedientes (offline).")
    parser.add_argument("--dia-file", default="", help="Archivo JSON local de día/producción (offline).")
    parser.add_argument("--media-manifest-file", default="", help="Archivo JSON local de medios-publicos.json.")
    parser.add_argument("--reglas-file", default="", help="Archivo JSON local de reglas.")
    return parser


def _exit_code_for_receipt(receipt: dict[str, Any]) -> int:
    estado = str(receipt.get("estado") or "")
    modo = str(receipt.get("modo") or "")
    if estado in (
        "dry_run_listo",
        "dry_run_sin_salida",
        "permisos_ok",
        "publicada",
        "bloqueado_por_regla",
        "ya_publico_hoy",
        "antes_de_hora_publicacion",
        "no_toca_hoy",
        "antes_de_arranque",
        "sin_piezas_aprobadas",
    ):
        return 0
    if modo == "dry-run" and estado.startswith("dry_run_"):
        return 0
    return 2


def main(argv: list[str] | None = None) -> int:
    mask_github_actions_secrets()
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.live:
        mode = "live"
    elif args.check_permissions:
        mode = "check-permissions"
    else:
        mode = "dry-run"

    meta_token = (
        os.environ.get("YOD_META_TOKEN")
        or os.environ.get("META_PAGE_TOKEN")
        or os.environ.get("META_ACCESS_TOKEN")
        or ""
    ).strip()
    ig_id = (
        os.environ.get("YOD_IG_USER_ID")
        or os.environ.get("META_IG_USER_ID")
        or os.environ.get("IG_USER_ID")
        or ""
    ).strip()
    page_id = (
        os.environ.get("YOD_FB_PAGE_ID")
        or os.environ.get("META_FB_PAGE_ID")
        or os.environ.get("FB_PAGE_ID")
        or ""
    ).strip()
    sala_gas = os.environ.get("SALA_GAS_EXEC", "").strip()
    sala_clave = (os.environ.get("SALA_CLAVE_AGENTE") or os.environ.get("SALA_CLAVE") or "").strip()
    media_manifest_url = os.environ.get("MEDIOS_PUBLICOS_URL", DEFAULT_MEDIA_MANIFEST_URL).strip()

    extra_secrets = [s for s in (meta_token, sala_clave) if s]

    try:
        if mode == "live" and (args.ignore_hour or args.now_hour is not None):
            raise AutopublicarError("--ignore-hour y --now-hour sólo están permitidos en modo --dry-run")
        receipt = run_cycle(
            mode=mode,
            today_hmo_iso=args.today.strip() or None,
            now_hmo_hour=args.now_hour,
            ignore_hour=bool(args.ignore_hour),
            expedientes_payload=_read_json_file(args.expedientes_file),
            dia_payload=_read_json_file(args.dia_file),
            media_manifest=_read_json_file(args.media_manifest_file),
            reglas=_read_json_file(args.reglas_file),
            meta_token=meta_token,
            ig_id=ig_id,
            page_id=page_id,
            sala_gas=sala_gas,
            sala_clave=sala_clave,
            media_manifest_url=media_manifest_url,
        )
    except Exception as exc:
        receipt = {
            "esquema": 1,
            "modo": mode,
            "fecha_hmo": args.today.strip() or today_hermosillo_iso(),
            "estado": "error_inesperado",
            "publicado": False,
            "error": scrub_secrets(str(exc), extra_secrets=extra_secrets),
        }

    # Redacción final defensiva sobre el JSON serializado
    serialized = scrub_secrets(
        json.dumps(receipt, ensure_ascii=False, indent=2, sort_keys=True),
        extra_secrets=extra_secrets,
    )

    if args.receipt_out:
        out_path = pathlib.Path(args.receipt_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(serialized + "\n", encoding="utf-8")

    print(serialized, flush=True)
    return _exit_code_for_receipt(receipt)


if __name__ == "__main__":
    sys.exit(main())
