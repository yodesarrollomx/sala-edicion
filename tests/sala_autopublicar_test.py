#!/usr/bin/env python3
"""Pruebas unitarias exhaustivas del Autopublicador Programado IG/FB.

Todas las pruebas corren 100% con mocks locales: cero llamadas reales a Meta o SALA_GAS.
"""

from __future__ import annotations

import io
import json
import os
import pathlib
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

BASE_DIR = pathlib.Path(__file__).resolve().parent.parent
NUBE_DIR = BASE_DIR / "nube"
for _p in (str(NUBE_DIR), str(BASE_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import sala_autopublicar as auto  # noqa: E402

RELEASE_BASE = "https://github.com/yodesarrollomx/sala-edicion/releases/download/sala-media-abcdef1234567890-mesa/"
FAKE_TOKEN = "EAAGFakeTestTokenSecret9876543210XYZ"
FAKE_PAGE_TOKEN = "EAAGDerivedPageTokenSecret112233445566"
FAKE_CLAVE = "clave_agente_falsa_test_998877"
FAKE_GAS = "https://sala.test.local/macros/s/fake/exec"
FAKE_IG_ID = "17841400000123456"
FAKE_PAGE_ID = "102938475600112"


def _make_manifest() -> dict:
    return {
        "schema": 1,
        "repo": "yodesarrollomx/sala-edicion",
        "entries": {
            "laminas/terreno-norte/01.png": {
                "url": RELEASE_BASE + "aaa111.png",
                "mime": "image/png",
            },
            "laminas/terreno-norte/01.jpg": {
                "url": RELEASE_BASE + "aaa111.jpg",
                "mime": "image/jpeg",
            },
            "laminas/carrusel-ppp/01.jpg": {
                "url": RELEASE_BASE + "bbb111.jpg",
                "mime": "image/jpeg",
            },
            "laminas/carrusel-ppp/02.png": {
                "url": RELEASE_BASE + "bbb222.png",
                "mime": "image/png",
            },
            "laminas/carrusel-ppp/02.jpg": {
                "url": RELEASE_BASE + "bbb222.jpg",
                "mime": "image/jpeg",
            },
            "laminas/carrusel-ppp/03.png": {
                "url": RELEASE_BASE + "bbb333.png",
                "mime": "image/png",
            },
            "laminas/url-mala/01.jpg": {
                "url": "https://atacante.example.com/maliciosa.jpg",
                "mime": "image/jpeg",
            },
        },
    }


def _make_piece_exp(
    *,
    nombre: str,
    pid: str,
    slug: str,
    sello: str,
    orden: int = 1,
    imagenes: list[dict] | None = None,
    estado: str = "lista",
    post: str = "",
) -> dict:
    imgs = imagenes or [
        {"n": 1, "src": "laminas/terreno-norte/01.png", "dice": "Portada"},
    ]
    exp = {
        "pieza": nombre,
        "estado": estado,
        "paquete": {
            "id": pid,
            "slug": slug,
            "sello": sello,
            "orden": orden,
            "formato": "Carrusel" if len(imgs) > 1 else "Lámina",
            "imagenes": imgs,
        },
        "copy": {
            "texto": f"Texto base de {nombre}. Plan de Potencial Personalizado.",
            "instagram": f"Texto IG de {nombre}.\n(la liga te espera en el primer comentario)",
            "facebook": f"Texto FB de {nombre}.\nhttps://yodesarrollo.github.io/plan-potencial/?utm_source=facebook&utm_content={slug}",
            "comentario": f"https://yodesarrollo.github.io/plan-potencial/?utm_source=instagram&utm_medium=social&utm_content={slug}",
        },
    }
    if post:
        exp["post"] = post
    return exp


def _make_base_expedientes(plan: dict | None = None) -> dict:
    default_plan = {
        "v": 1,
        "orden": ["Pieza Una Imagen", "Pieza Carrusel 3"],
        "por_semana": 3,  # Lunes (1), Miércoles (3), Viernes (5)
        "arranque": "2026-12-14",
        "visto": {
            "Pieza Una Imagen": {"m": "va", "sello": "sello1111111", "por": "editor", "cuando": "2026-12-15T18:00:00Z"},
            "Pieza Carrusel 3": {"m": "va", "sello": "sello2222222", "por": "editor", "cuando": "2026-12-15T18:05:00Z"},
        },
    }
    return {
        "ok": True,
        "publicadas": [],
        "expedientes": {
            "salida:plan": plan if plan is not None else default_plan,
            "v4:historia-oculta": {"estado": "lista", "paquete": {"id": "v4-1", "sello": "v4sello", "imagenes": [{"n": 1, "src": "laminas/terreno-norte/01.png"}]}},
            "Pieza Una Imagen": _make_piece_exp(
                nombre="Pieza Una Imagen",
                pid="terreno-norte-01",
                slug="terreno-norte",
                sello="sello1111111",
                orden=1,
            ),
            "Pieza Carrusel 3": _make_piece_exp(
                nombre="Pieza Carrusel 3",
                pid="carrusel-ppp-02",
                slug="carrusel-ppp",
                sello="sello2222222",
                orden=2,
                imagenes=[
                    {"n": 1, "src": "laminas/carrusel-ppp/01.jpg", "dice": "L1"},
                    {"n": 2, "src": "laminas/carrusel-ppp/02.png", "dice": "L2"},
                    {"n": 3, "src": "laminas/carrusel-ppp/03.png", "dice": "L3"},
                ],
            ),
        },
    }


class TestScrubSecrets(unittest.TestCase):
    def test_scrub_query_json_headers_and_raw_tokens(self):
        raw = (
            f"GET https://graph.facebook.com/v21.0/me?access_token={FAKE_TOKEN}&fields=id "
            f"y https://sala.test/exec?recurso=dia&clave={FAKE_CLAVE} "
            f"con token=tok_extra_777 "
            f"Authorization: Bearer {FAKE_TOKEN} "
            f'{{"access_token": "{FAKE_TOKEN}", "clave": "{FAKE_CLAVE}", "Authorization": "Bearer secret_hdr"}}'
        )
        scrubbed = auto.scrub_secrets(raw, extra_secrets=[FAKE_TOKEN, FAKE_CLAVE])
        self.assertNotIn(FAKE_TOKEN, scrubbed)
        self.assertNotIn(FAKE_CLAVE, scrubbed)
        self.assertNotIn("tok_extra_777", scrubbed)
        self.assertNotIn("secret_hdr", scrubbed)
        self.assertIn("access_token=***", scrubbed)
        self.assertIn("clave=***", scrubbed)
        self.assertIn("token=***", scrubbed)
        self.assertIn("Authorization: ***", scrubbed)

    def test_scrub_url_encoded_and_none(self):
        self.assertEqual(auto.scrub_secrets(None), "")
        encoded_msg = "error en url?access_token%3DMiSecreto123&clave%3DOtraClave456"
        scrubbed = auto.scrub_secrets(encoded_msg)
        self.assertNotIn("MiSecreto123", scrubbed)
        self.assertNotIn("OtraClave456", scrubbed)
        self.assertIn("access_token=***", scrubbed)
        self.assertIn("clave=***", scrubbed)


class TestMetaPermissions(unittest.TestCase):
    def test_read_only_token_reports_missing_write_permissions(self):
        calls = []

        def fake_get(url, headers=None):
            calls.append((url, headers))
            return {
                "data": [
                    {"permission": "pages_show_list", "status": "granted"},
                    {"permission": "instagram_basic", "status": "granted"},
                    {"permission": "pages_read_engagement", "status": "granted"},
                    {"permission": "instagram_content_publish", "status": "declined"},
                ]
            }

        res = auto.check_meta_permissions(FAKE_TOKEN, http_get=fake_get)
        self.assertFalse(res["ok"])
        self.assertEqual(res["missing"], ["instagram_content_publish", "pages_manage_posts"])
        self.assertIn("instagram_basic", res["granted"])
        self.assertNotIn("instagram_content_publish", res["granted"])
        # Confirmar llamada exacta y que el token viaja por header, nunca en la URL
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], "https://graph.facebook.com/v21.0/me/permissions")
        self.assertNotIn(FAKE_TOKEN, calls[0][0])
        self.assertEqual(calls[0][1]["Authorization"], f"Bearer {FAKE_TOKEN}")
        self.assertNotIn(FAKE_TOKEN, json.dumps(res))

    def test_full_token_passes_permissions(self):
        def fake_get(url, headers=None):
            return {
                "data": [
                    {"permission": "instagram_basic", "status": "granted"},
                    {"permission": "instagram_content_publish", "status": "granted"},
                    {"permission": "pages_manage_posts", "status": "granted"},
                ]
            }

        res = auto.check_meta_permissions(FAKE_TOKEN, http_get=fake_get)
        self.assertTrue(res["ok"])
        self.assertEqual(res["missing"], [])
        self.assertIn("instagram_content_publish", res["granted"])
        self.assertIn("pages_manage_posts", res["granted"])

    def test_error_in_permissions_scrubs_secrets(self):
        def failing_get(url, headers=None):
            raise RuntimeError(
                f"HTTP 401 al consultar {url}?access_token={FAKE_TOKEN} con Authorization: Bearer {FAKE_TOKEN}"
            )

        res = auto.check_meta_permissions(FAKE_TOKEN, http_get=failing_get)
        self.assertFalse(res["ok"])
        self.assertEqual(res["missing"], ["instagram_content_publish", "pages_manage_posts"])
        self.assertIn("error", res)
        self.assertNotIn(FAKE_TOKEN, res["error"])
        self.assertIn("access_token=***", res["error"])
        self.assertIn("Authorization: ***", res["error"])


class TestSelectionAndCalendar(unittest.TestCase):
    def test_strict_selection_filters_unreviewed_vetoed_stale_cambio_published_and_prefixes(self):
        # 2026-12-16 es miércoles (js_weekday=3), permitido en por_semana=3 ([1,3,5])
        manifest = _make_manifest()
        exps = {
            "ok": True,
            "publicadas": ["Pieza En Lista Publicadas"],
            "expedientes": {
                "salida:plan": {
                    "orden": [
                        "Pieza No Revisada",
                        "Pieza Vetada",
                        "Pieza Sello Vencido",
                        "Pieza Sin Sello",
                        "Pieza Con Cambio Vivo",
                        "Pieza Estado Publicada",
                        "Pieza En Lista Publicadas",
                        "Pieza En Produccion Ayer",
                        "Pieza Elegible Final",
                    ],
                    "por_semana": 3,
                    "arranque": "2026-12-14",
                    "visto": {
                        "Pieza Vetada": {"m": "no", "sello": "sello-veto"},
                        "Pieza Sello Vencido": {"m": "va", "sello": "sello-viejo"},
                        "Pieza Sin Sello": {"m": "va", "sello": ""},
                        "Pieza Con Cambio Vivo": {"m": "va", "sello": "sello-cambio"},
                        "Pieza Estado Publicada": {"m": "va", "sello": "sello-pub1"},
                        "Pieza En Lista Publicadas": {"m": "va", "sello": "sello-pub2"},
                        "Pieza En Produccion Ayer": {"m": "va", "sello": "sello-pub3"},
                        "Pieza Elegible Final": {"m": "va", "sello": "sello-ok-99", "por": "editor"},
                    },
                },
                "v4:historia-1": _make_piece_exp(nombre="v4:historia-1", pid="v4-1", slug="v4", sello="s-v4"),
                "cambio:cambio-vivo": {
                    "v": 1,
                    "pieza": "Pieza Con Cambio Vivo",
                    "tira": "pid-cambio-vivo",
                    "ordenes": [{"n": 1, "nota": "Ajustar texto de lámina 1"}],
                },
                # Orden histórica de una tira vieja (NO debe bloquear a Pieza Elegible Final)
                "cambio:elegible-vieja": {
                    "v": 1,
                    "pieza": "Pieza Elegible Final",
                    "tira": "pid-elegible-v1-vieja",
                    "ordenes": [{"n": 1, "nota": "Ya fue atendida en v2"}],
                },
                "Pieza No Revisada": _make_piece_exp(nombre="Pieza No Revisada", pid="pid-nr", slug="nr", sello="sello-nr"),
                "Pieza Vetada": _make_piece_exp(nombre="Pieza Vetada", pid="pid-veto", slug="veto", sello="sello-veto"),
                "Pieza Sello Vencido": _make_piece_exp(nombre="Pieza Sello Vencido", pid="pid-sv", slug="sv", sello="sello-nuevo"),
                "Pieza Sin Sello": _make_piece_exp(nombre="Pieza Sin Sello", pid="pid-ss", slug="ss", sello=""),
                "Pieza Con Cambio Vivo": _make_piece_exp(nombre="Pieza Con Cambio Vivo", pid="pid-cambio-vivo", slug="cambio-vivo", sello="sello-cambio"),
                "Pieza Estado Publicada": _make_piece_exp(nombre="Pieza Estado Publicada", pid="pid-pub1", slug="pub1", sello="sello-pub1", estado="publicada"),
                "Pieza En Lista Publicadas": _make_piece_exp(nombre="Pieza En Lista Publicadas", pid="pid-pub2", slug="pub2", sello="sello-pub2"),
                "Pieza En Produccion Ayer": _make_piece_exp(nombre="Pieza En Produccion Ayer", pid="pid-pub3", slug="pub3", sello="sello-pub3"),
                "Pieza Elegible Final": _make_piece_exp(nombre="Pieza Elegible Final", pid="pid-elegible-v2", slug="terreno-norte", sello="sello-ok-99"),
            },
        }
        dia = {
            "fecha": "2026-12-16",
            "produccion": [
                {"fecha": "2026-12-15", "pieza": "Pieza En Produccion Ayer", "estado": "publicada"},
            ],
        }

        piece, reason = auto.select_piece_for_today(exps, dia, manifest, {}, "2026-12-16")
        self.assertEqual(reason, "ok")
        self.assertIsNotNone(piece)
        self.assertEqual(piece["nombre"], "Pieza Elegible Final")
        # Prefiere .jpg sobre .png en medios-publicos.json
        self.assertEqual(piece["image_urls"], [RELEASE_BASE + "aaa111.jpg"])

    def test_calendar_hermosillo_days_and_arranque(self):
        manifest = _make_manifest()
        exps = _make_base_expedientes()
        dia = {"fecha": "2026-12-16", "produccion": []}

        # Antes de arranque (arranque = 2026-12-14)
        piece, reason = auto.select_piece_for_today(exps, dia, manifest, {}, "2026-12-13")
        self.assertIsNone(piece)
        self.assertEqual(reason, "antes_de_arranque")

        # por_semana = 3 -> [1, 3, 5] = Lunes, Miércoles, Viernes
        # 2026-12-14 (lunes) -> sí toca
        piece_mon, reason_mon = auto.select_piece_for_today(exps, dia, manifest, {}, "2026-12-14")
        self.assertEqual(reason_mon, "ok")
        self.assertEqual(piece_mon["nombre"], "Pieza Una Imagen")

        # 2026-12-15 (martes) -> no toca
        piece_tue, reason_tue = auto.select_piece_for_today(exps, dia, manifest, {}, "2026-12-15")
        self.assertIsNone(piece_tue)
        self.assertEqual(reason_tue, "no_toca_hoy")

        # 2026-12-20 (domingo, js_weekday=0) -> no toca con por_semana=3, SÍ toca con por_semana=7
        piece_sun3, reason_sun3 = auto.select_piece_for_today(exps, dia, manifest, {}, "2026-12-20")
        self.assertIsNone(piece_sun3)
        self.assertEqual(reason_sun3, "no_toca_hoy")

        exps_daily = _make_base_expedientes()
        exps_daily["expedientes"]["salida:plan"]["por_semana"] = 7
        piece_sun7, reason_sun7 = auto.select_piece_for_today(exps_daily, dia, manifest, {}, "2026-12-20")
        self.assertEqual(reason_sun7, "ok")
        self.assertEqual(piece_sun7["nombre"], "Pieza Una Imagen")

    def test_strict_idempotency_ya_publico_hoy(self):
        manifest = _make_manifest()
        exps = _make_base_expedientes()
        dia = {
            "fecha": "2026-12-16",
            "produccion": [
                {
                    "fecha": "2026-12-16",
                    "pieza": "Otra Pieza Publicada Hoy",
                    "estado": "publicada",
                }
            ],
        }
        piece, reason = auto.select_piece_for_today(exps, dia, manifest, {}, "2026-12-16")
        self.assertIsNone(piece)
        self.assertEqual(reason, "ya_publico_hoy")

    def test_media_prefix_validation_rejects_untrusted_url(self):
        manifest = _make_manifest()
        exps = {
            "expedientes": {
                "salida:plan": {
                    "orden": ["Pieza Url Mala"],
                    "por_semana": 7,
                    "visto": {"Pieza Url Mala": {"m": "va", "sello": "sello-bad"}},
                },
                "Pieza Url Mala": _make_piece_exp(
                    nombre="Pieza Url Mala",
                    pid="pid-bad",
                    slug="url-mala",
                    sello="sello-bad",
                    imagenes=[{"n": 1, "src": "laminas/url-mala/01.jpg", "dice": "Mala"}],
                ),
            }
        }
        piece, reason = auto.select_piece_for_today(exps, {"produccion": []}, manifest, {}, "2026-12-16")
        self.assertIsNone(piece)
        self.assertEqual(reason, "imagenes_no_validas")

    def test_fallback_to_next_approved_candidate_when_first_has_missing_or_invalid_media(self):
        manifest = _make_manifest()
        exps = {
            "expedientes": {
                "salida:plan": {
                    "orden": ["Pieza Sin Imagen", "Pieza Url Mala", "Pieza Valida Tercera"],
                    "por_semana": 7,
                    "visto": {
                        "Pieza Sin Imagen": {"m": "va", "sello": "sello-m1"},
                        "Pieza Url Mala": {"m": "va", "sello": "sello-m2"},
                        "Pieza Valida Tercera": {"m": "va", "sello": "sello-m3"},
                    },
                },
                "Pieza Sin Imagen": _make_piece_exp(
                    nombre="Pieza Sin Imagen",
                    pid="pid-m1",
                    slug="sin-imagen",
                    sello="sello-m1",
                    imagenes=[{"n": 1, "src": "laminas/no-existe/01.png", "dice": "Falta"}],
                ),
                "Pieza Url Mala": _make_piece_exp(
                    nombre="Pieza Url Mala",
                    pid="pid-m2",
                    slug="url-mala",
                    sello="sello-m2",
                    imagenes=[{"n": 1, "src": "laminas/url-mala/01.jpg", "dice": "Externa"}],
                ),
                "Pieza Valida Tercera": _make_piece_exp(
                    nombre="Pieza Valida Tercera",
                    pid="pid-m3",
                    slug="terreno-norte",
                    sello="sello-m3",
                    imagenes=[{"n": 1, "src": "laminas/terreno-norte/01.png", "dice": "OK"}],
                ),
            }
        }
        piece, reason = auto.select_piece_for_today(
            exps, {"produccion": []}, manifest, {}, "2026-12-16", now_hmo_hour=10
        )
        self.assertEqual(reason, "ok")
        self.assertIsNotNone(piece)
        self.assertEqual(piece["nombre"], "Pieza Valida Tercera")
        self.assertEqual(piece["image_urls"], [RELEASE_BASE + "aaa111.jpg"])
        self.assertEqual(piece["omitidas_por_medios"], ["Pieza Sin Imagen", "Pieza Url Mala"])


class TestRuleGateAndDryRun(unittest.TestCase):
    def test_live_blocked_when_autopublicar_activo_is_zero(self):
        post_calls = []
        get_calls = []

        def fake_post(url, payload, headers=None):
            post_calls.append((url, payload))
            return {"ok": True}

        def fake_get(url, headers=None):
            get_calls.append(url)
            return {"data": []}

        for disabled_val in (0, "0", False, "false", "", None):
            receipt = auto.run_cycle(
                mode="live",
                today_hmo_iso="2026-12-16",
                expedientes_payload=_make_base_expedientes(),
                dia_payload={"fecha": "2026-12-16", "produccion": []},
                media_manifest=_make_manifest(),
                reglas={"reglas": {"autopublicar_activo": disabled_val}},
                meta_token=FAKE_TOKEN,
                ig_id=FAKE_IG_ID,
                page_id=FAKE_PAGE_ID,
                sala_gas=FAKE_GAS,
                sala_clave=FAKE_CLAVE,
                http_get=fake_get,
                http_post=fake_post,
            )
            self.assertEqual(receipt["estado"], "bloqueado_por_regla")
            self.assertFalse(receipt["publicado"])

        self.assertEqual(post_calls, [])
        self.assertEqual(get_calls, [])

    def test_live_blocked_when_meta_permissions_missing(self):
        post_calls = []

        def fake_get(url, headers=None):
            return {"data": [{"permission": "instagram_basic", "status": "granted"}]}

        def fake_post(url, payload, headers=None):
            post_calls.append((url, payload))
            return {"ok": True}

        receipt = auto.run_cycle(
            mode="live",
            today_hmo_iso="2026-12-16",
            expedientes_payload=_make_base_expedientes(),
            dia_payload={"fecha": "2026-12-16", "produccion": []},
            media_manifest=_make_manifest(),
            reglas={"reglas": {"autopublicar_activo": 1}},
            meta_token=FAKE_TOKEN,
            ig_id=FAKE_IG_ID,
            page_id=FAKE_PAGE_ID,
            sala_gas=FAKE_GAS,
            sala_clave=FAKE_CLAVE,
            http_get=fake_get,
            http_post=fake_post,
        )
        self.assertEqual(receipt["estado"], "faltan_permisos_meta")
        self.assertEqual(receipt["permisos_meta"]["missing"], ["instagram_content_publish", "pages_manage_posts"])
        self.assertFalse(receipt["publicado"])
        self.assertEqual(post_calls, [])

    def test_dry_run_makes_zero_post_calls_in_cycle_and_cli(self):
        post_calls = []

        def fake_get(url, headers=None):
            if url.endswith("/me/permissions"):
                return {
                    "data": [
                        {"permission": "instagram_content_publish", "status": "granted"},
                        {"permission": "pages_manage_posts", "status": "granted"},
                    ]
                }
            raise AssertionError(f"GET inesperado: {url}")

        def fake_post(url, payload, headers=None):
            post_calls.append((url, payload))
            raise AssertionError("No debe ejecutarse ningún POST en --dry-run")

        receipt = auto.run_cycle(
            mode="dry-run",
            today_hmo_iso="2026-12-16",
            now_hmo_hour=10,
            expedientes_payload=_make_base_expedientes(),
            dia_payload={"fecha": "2026-12-16", "produccion": []},
            media_manifest=_make_manifest(),
            reglas={"reglas": {"autopublicar_activo": 1}},
            meta_token=FAKE_TOKEN,
            ig_id=FAKE_IG_ID,
            page_id=FAKE_PAGE_ID,
            sala_gas=FAKE_GAS,
            sala_clave=FAKE_CLAVE,
            http_get=fake_get,
            http_post=fake_post,
        )
        self.assertEqual(receipt["estado"], "dry_run_listo")
        self.assertFalse(receipt["publicado"])
        self.assertEqual(receipt["seleccion"]["nombre"], "Pieza Una Imagen")
        self.assertEqual(receipt["seleccion"]["image_urls"], [RELEASE_BASE + "aaa111.jpg"])
        self.assertTrue(receipt["permisos_meta"]["ok"])
        self.assertEqual(post_calls, [])

        # Prueba CLI por defecto (sin bandera -> --dry-run) con --receipt-out y 0 POST
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = pathlib.Path(tmp)
            exp_f = tmp_path / "exp.json"
            dia_f = tmp_path / "dia.json"
            med_f = tmp_path / "med.json"
            reg_f = tmp_path / "reg.json"
            rec_f = tmp_path / "recibo.json"
            exp_f.write_text(json.dumps(_make_base_expedientes()), encoding="utf-8")
            dia_f.write_text(json.dumps({"fecha": "2026-12-16", "produccion": []}), encoding="utf-8")
            med_f.write_text(json.dumps(_make_manifest()), encoding="utf-8")
            reg_f.write_text(json.dumps({"reglas": {"autopublicar_activo": 0}}), encoding="utf-8")

            stdout_buf = io.StringIO()
            with mock.patch.object(auto, "default_http_post", side_effect=AssertionError("POST prohibido en dry-run")), \
                 mock.patch.object(auto, "default_http_get", side_effect=fake_get), \
                 mock.patch.dict(os.environ, {"YOD_META_TOKEN": FAKE_TOKEN, "SALA_CLAVE_AGENTE": FAKE_CLAVE}, clear=False), \
                 redirect_stdout(stdout_buf):
                rc = auto.main([
                    "--today", "2026-12-16",
                    "--now-hour", "10",
                    "--expedientes-file", str(exp_f),
                    "--dia-file", str(dia_f),
                    "--media-manifest-file", str(med_f),
                    "--reglas-file", str(reg_f),
                    "--receipt-out", str(rec_f),
                ])

            self.assertEqual(rc, 0)
            saved = json.loads(rec_f.read_text(encoding="utf-8"))
            self.assertEqual(saved["modo"], "dry-run")
            self.assertEqual(saved["estado"], "dry_run_listo")
            self.assertFalse(saved["publicado"])
            self.assertNotIn(FAKE_TOKEN, rec_f.read_text(encoding="utf-8"))
            self.assertNotIn(FAKE_CLAVE, rec_f.read_text(encoding="utf-8"))


class TestSimulatedPublishFlows(unittest.TestCase):
    def test_full_live_flow_single_image_ig_fb_and_sala(self):
        post_log = []
        get_log = []

        def fake_get(url, headers=None):
            get_log.append((url, headers))
            if url.endswith("/me/permissions"):
                return {
                    "data": [
                        {"permission": "instagram_content_publish", "status": "granted"},
                        {"permission": "pages_manage_posts", "status": "granted"},
                    ]
                }
            if url == f"{auto.GRAPH_API_BASE}/{FAKE_PAGE_ID}?fields=access_token":
                return {"id": FAKE_PAGE_ID, "access_token": FAKE_PAGE_TOKEN}
            if "/ig_cont_single?fields=status_code" in url:
                return {"status_code": "FINISHED", "status": "Finished"}
            if "/ig_media_single?fields=permalink" in url:
                return {"permalink": "https://www.instagram.com/p/SinglePost123/"}
            raise AssertionError(f"GET no esperado: {url}")

        def fake_post(url, payload, headers=None):
            post_log.append((url, payload, headers))
            if url == f"{auto.GRAPH_API_BASE}/{FAKE_IG_ID}/media":
                return {"id": "ig_cont_single"}
            if url == f"{auto.GRAPH_API_BASE}/{FAKE_IG_ID}/media_publish":
                return {"id": "ig_media_single"}
            if url == f"{auto.GRAPH_API_BASE}/ig_media_single/comments":
                return {"id": "ig_comment_1"}
            if url == f"{auto.GRAPH_API_BASE}/{FAKE_PAGE_ID}/photos":
                return {"id": "fb_photo_1", "post_id": f"{FAKE_PAGE_ID}_9001"}
            if url == FAKE_GAS:
                return {"ok": True, "fila": 42}
            raise AssertionError(f"POST no esperado: {url}")

        receipt = auto.run_cycle(
            mode="live",
            today_hmo_iso="2026-12-16",
            now_hmo_hour=9,
            expedientes_payload=_make_base_expedientes(),
            dia_payload={"fecha": "2026-12-16", "produccion": []},
            media_manifest=_make_manifest(),
            reglas={"reglas": {"autopublicar_activo": "1"}},
            meta_token=FAKE_TOKEN,
            ig_id=FAKE_IG_ID,
            page_id=FAKE_PAGE_ID,
            sala_gas=FAKE_GAS,
            sala_clave=FAKE_CLAVE,
            http_get=fake_get,
            http_post=fake_post,
            poll_interval_s=0,
        )

        self.assertEqual(receipt["estado"], "publicada")
        self.assertTrue(receipt["publicado"])
        self.assertEqual(receipt["instagram"]["tipo"], "IMAGE")
        self.assertEqual(receipt["instagram"]["media_id"], "ig_media_single")
        self.assertEqual(receipt["instagram"]["comment_id"], "ig_comment_1")
        self.assertEqual(receipt["instagram"]["permalink"], "https://www.instagram.com/p/SinglePost123/")
        self.assertEqual(receipt["facebook"]["tipo"], "PHOTO")
        self.assertEqual(receipt["facebook"]["post_id"], f"{FAKE_PAGE_ID}_9001")
        self.assertEqual(receipt["sala"]["estado"], "publicada")
        self.assertEqual(receipt["sala"]["enlace"], "https://www.instagram.com/p/SinglePost123/")

        # Secuencia exacta de 5 POST: IG media -> IG publish -> IG comment -> FB photo -> SALA_GAS produccion
        self.assertEqual(len(post_log), 5)
        self.assertEqual(post_log[0][1]["image_url"], RELEASE_BASE + "aaa111.jpg")
        self.assertNotIn("is_carousel_item", post_log[0][1])
        self.assertEqual(post_log[0][2]["Authorization"], f"Bearer {FAKE_TOKEN}")
        self.assertEqual(post_log[1][1], {"creation_id": "ig_cont_single"})
        self.assertIn("utm_source=instagram", post_log[2][1]["message"])
        # Facebook usa el Page Access Token derivado, NO el System User Token
        self.assertEqual(post_log[3][2]["Authorization"], f"Bearer {FAKE_PAGE_TOKEN}")
        self.assertTrue(post_log[3][1]["published"])
        self.assertIn("utm_source=facebook", post_log[3][1]["message"])
        self.assertEqual(post_log[4][0], FAKE_GAS)
        self.assertEqual(post_log[4][1]["accion"], "produccion")
        self.assertEqual(post_log[4][1]["estado"], "publicada")
        self.assertEqual(post_log[4][1]["pieza"], "Pieza Una Imagen")
        self.assertEqual(post_log[4][1]["fecha"], "2026-12-16")
        self.assertEqual(post_log[4][1]["enlace"], "https://www.instagram.com/p/SinglePost123/")

        # Ningún secreto (ni System User Token ni Page Access Token ni clave) en el recibo
        raw_receipt = json.dumps(receipt)
        self.assertNotIn(FAKE_TOKEN, raw_receipt)
        self.assertNotIn(FAKE_PAGE_TOKEN, raw_receipt)
        self.assertNotIn(FAKE_CLAVE, raw_receipt)

    def test_full_live_flow_carousel_3_images_polling_utm_fb_and_sala(self):
        exps = _make_base_expedientes()
        # Poner el carrusel de 3 imágenes primero en el orden
        exps["expedientes"]["salida:plan"]["orden"] = ["Pieza Carrusel 3", "Pieza Una Imagen"]

        post_log = []
        poll_statuses = ["IN_PROGRESS", "IN_PROGRESS", "FINISHED"]
        poll_idx = {"i": 0}
        sleep_calls = []

        def fake_get(url, headers=None):
            if url.endswith("/me/permissions"):
                return {
                    "data": [
                        {"permission": "instagram_content_publish", "status": "granted"},
                        {"permission": "pages_manage_posts", "status": "granted"},
                    ]
                }
            if url == f"{auto.GRAPH_API_BASE}/{FAKE_PAGE_ID}?fields=access_token":
                return {"id": FAKE_PAGE_ID, "access_token": FAKE_PAGE_TOKEN}
            if "/ig_carousel_parent?fields=status_code" in url:
                st = poll_statuses[min(poll_idx["i"], len(poll_statuses) - 1)]
                poll_idx["i"] += 1
                return {"status_code": st, "status": st}
            if "/ig_media_carousel?fields=permalink" in url:
                return {"permalink": "https://www.instagram.com/p/CarouselPost777/"}
            raise AssertionError(f"GET no esperado: {url}")

        child_seq = {"n": 0}
        fb_seq = {"n": 0}
        fb_auth_headers = []

        def fake_post(url, payload, headers=None):
            post_log.append((url, payload))
            if url == f"{auto.GRAPH_API_BASE}/{FAKE_IG_ID}/media":
                if payload.get("is_carousel_item") is True:
                    child_seq["n"] += 1
                    return {"id": f"ig_child_{child_seq['n']}"}
                if payload.get("media_type") == "CAROUSEL":
                    return {"id": "ig_carousel_parent"}
                raise AssertionError(f"Payload /media inesperado: {payload}")
            if url == f"{auto.GRAPH_API_BASE}/{FAKE_IG_ID}/media_publish":
                return {"id": "ig_media_carousel"}
            if url == f"{auto.GRAPH_API_BASE}/ig_media_carousel/comments":
                return {"id": "ig_comment_carousel"}
            if url == f"{auto.GRAPH_API_BASE}/{FAKE_PAGE_ID}/photos":
                fb_auth_headers.append((headers or {}).get("Authorization"))
                fb_seq["n"] += 1
                return {"id": f"fb_stage_{fb_seq['n']}"}
            if url == f"{auto.GRAPH_API_BASE}/{FAKE_PAGE_ID}/feed":
                fb_auth_headers.append((headers or {}).get("Authorization"))
                return {"id": f"{FAKE_PAGE_ID}_88888"}
            if url == FAKE_GAS:
                return {"ok": True}
            raise AssertionError(f"POST no esperado: {url}")

        receipt = auto.run_cycle(
            mode="live",
            today_hmo_iso="2026-12-16",
            now_hmo_hour=10,
            expedientes_payload=exps,
            dia_payload={"fecha": "2026-12-16", "produccion": []},
            media_manifest=_make_manifest(),
            reglas={"reglas": {"autopublicar_activo": True}},
            meta_token=FAKE_TOKEN,
            ig_id=FAKE_IG_ID,
            page_id=FAKE_PAGE_ID,
            sala_gas=FAKE_GAS,
            sala_clave=FAKE_CLAVE,
            http_get=fake_get,
            http_post=fake_post,
            max_poll_attempts=5,
            poll_interval_s=0.1,
            sleep_fn=lambda s: sleep_calls.append(s),
        )

        self.assertEqual(receipt["estado"], "publicada")
        self.assertTrue(receipt["publicado"])
        self.assertEqual(fb_auth_headers, [f"Bearer {FAKE_PAGE_TOKEN}"] * 4)
        self.assertNotIn(FAKE_PAGE_TOKEN, json.dumps(receipt))
        # Verificar selección resolvió .jpg sobre .png en lámina 2 y conservó .png en lámina 3
        self.assertEqual(
            receipt["seleccion"]["image_urls"],
            [
                RELEASE_BASE + "bbb111.jpg",
                RELEASE_BASE + "bbb222.jpg",
                RELEASE_BASE + "bbb333.png",
            ],
        )
        # Verificar IG carrusel
        ig = receipt["instagram"]
        self.assertEqual(ig["tipo"], "CAROUSEL")
        self.assertEqual(ig["children_ids"], ["ig_child_1", "ig_child_2", "ig_child_3"])
        self.assertEqual(ig["poll_attempts"], 3)
        self.assertEqual(len(sleep_calls), 2)
        self.assertEqual(ig["comment_id"], "ig_comment_carousel")

        # Verificar FB multi-foto (3 staging published=False + 1 /feed con attached_media)
        fb = receipt["facebook"]
        self.assertEqual(fb["tipo"], "MULTI_PHOTO")
        self.assertEqual(fb["photo_ids"], ["fb_stage_1", "fb_stage_2", "fb_stage_3"])
        self.assertEqual(fb["post_id"], f"{FAKE_PAGE_ID}_88888")

        # Validar payloads exactos de IG carrusel y FB feed
        carousel_post = [p for u, p in post_log if u.endswith("/media") and p.get("media_type") == "CAROUSEL"][0]
        self.assertEqual(carousel_post["children"], ["ig_child_1", "ig_child_2", "ig_child_3"])
        self.assertIn("Texto IG de Pieza Carrusel 3", carousel_post["caption"])

        fb_staging = [p for u, p in post_log if u.endswith("/photos")]
        self.assertEqual(len(fb_staging), 3)
        self.assertTrue(all(p["published"] is False for p in fb_staging))

        fb_feed = [p for u, p in post_log if u.endswith("/feed")][0]
        self.assertTrue(fb_feed["published"])
        self.assertEqual(
            fb_feed["attached_media"],
            [
                {"media_fbid": "fb_stage_1"},
                {"media_fbid": "fb_stage_2"},
                {"media_fbid": "fb_stage_3"},
            ],
        )
        self.assertIn("Texto FB de Pieza Carrusel 3", fb_feed["message"])

        # Validar reporte a SALA_GAS
        sala_post = [p for u, p in post_log if u == FAKE_GAS][0]
        self.assertEqual(sala_post["accion"], "produccion")
        self.assertEqual(sala_post["estado"], "publicada")
        self.assertEqual(sala_post["pieza"], "Pieza Carrusel 3")
        self.assertEqual(sala_post["enlace"], "https://www.instagram.com/p/CarouselPost777/")

    def test_ig_container_poll_timeout_stops_before_media_publish(self):
        piece, _ = auto.select_piece_for_today(
            _make_base_expedientes(),
            {"produccion": []},
            _make_manifest(),
            {},
            "2026-12-16",
        )
        post_urls = []

        def fake_post(url, payload, headers=None):
            post_urls.append(url)
            return {"id": "ig_cont_stuck"}

        def fake_get(url, headers=None):
            return {"status_code": "IN_PROGRESS", "status": "Processing"}

        with self.assertRaises(auto.AutopublicarError) as ctx:
            auto.publish_instagram(
                FAKE_IG_ID,
                FAKE_TOKEN,
                piece,
                http_post=fake_post,
                http_get=fake_get,
                max_poll_attempts=3,
                poll_interval_s=0,
            )
        self.assertIn("no alcanzó FINISHED tras 3 intentos", str(ctx.exception))
        self.assertNotIn(FAKE_TOKEN, str(ctx.exception))
        self.assertFalse(any(u.endswith("/media_publish") for u in post_urls))

    def test_report_published_to_sala_scrubs_clave_on_error(self):
        piece, _ = auto.select_piece_for_today(
            _make_base_expedientes(),
            {"produccion": []},
            _make_manifest(),
            {},
            "2026-12-16",
        )

        def failing_post(url, payload, headers=None):
            raise RuntimeError(f"Error en {url}?clave={FAKE_CLAVE} body={{'clave': '{FAKE_CLAVE}'}}")

        with self.assertRaises(auto.AutopublicarError) as ctx:
            auto.report_published_to_sala(
                FAKE_GAS,
                FAKE_CLAVE,
                piece,
                "https://www.instagram.com/p/Demo123/",
                "2026-12-16",
                http_post=failing_post,
            )
        msg = str(ctx.exception)
        self.assertNotIn(FAKE_CLAVE, msg)
        self.assertIn("clave=***", msg)

    def test_ig_rejects_over_10_images_and_untrusted_url_before_post(self):
        post_calls = []

        def fake_post(url, payload, headers=None):
            post_calls.append(url)
            return {"id": "1"}

        too_many = {
            "nombre": "Carrusel 11",
            "image_urls": [f"{RELEASE_BASE}img{i:02d}.jpg" for i in range(11)],
            "copy_instagram": "Texto",
        }
        with self.assertRaises(auto.AutopublicarError):
            auto.publish_instagram(FAKE_IG_ID, FAKE_TOKEN, too_many, http_post=fake_post)

        untrusted = {
            "nombre": "URL Externa",
            "image_urls": ["https://evil.example/x.jpg"],
            "copy_instagram": "Texto",
        }
        with self.assertRaises(auto.AutopublicarError):
            auto.publish_instagram(FAKE_IG_ID, FAKE_TOKEN, untrusted, http_post=fake_post)
        with self.assertRaises(auto.AutopublicarError):
            auto.publish_facebook(FAKE_PAGE_ID, FAKE_TOKEN, untrusted, http_post=fake_post)

        self.assertEqual(post_calls, [])

    def test_partial_fb_failure_still_reports_to_sala_for_idempotency(self):
        sala_reported = []

        def fake_get(url, headers=None):
            if url.endswith("/me/permissions"):
                return {
                    "data": [
                        {"permission": "instagram_content_publish", "status": "granted"},
                        {"permission": "pages_manage_posts", "status": "granted"},
                    ]
                }
            if url == f"{auto.GRAPH_API_BASE}/{FAKE_PAGE_ID}?fields=access_token":
                return {"id": FAKE_PAGE_ID, "access_token": FAKE_PAGE_TOKEN}
            if "fields=status_code" in url:
                return {"status_code": "FINISHED"}
            if "fields=permalink" in url:
                return {"permalink": "https://www.instagram.com/p/PartialOk/"}
            raise AssertionError(url)

        def fake_post(url, payload, headers=None):
            if url.endswith("/media"):
                return {"id": "ig_c1"}
            if url.endswith("/media_publish"):
                return {"id": "ig_m1"}
            if url.endswith("/comments"):
                raise RuntimeError(f"comment failed access_token={FAKE_TOKEN}")
            if url.endswith("/photos"):
                raise RuntimeError(
                    f"FB 500 error Authorization: Bearer {FAKE_PAGE_TOKEN} raw={FAKE_PAGE_TOKEN}"
                )
            if url == FAKE_GAS:
                sala_reported.append(payload)
                return {"ok": True}
            raise AssertionError(url)

        receipt = auto.run_cycle(
            mode="live",
            today_hmo_iso="2026-12-16",
            now_hmo_hour=10,
            expedientes_payload=_make_base_expedientes(),
            dia_payload={"fecha": "2026-12-16", "produccion": []},
            media_manifest=_make_manifest(),
            reglas={"reglas": {"autopublicar_activo": 1}},
            meta_token=FAKE_TOKEN,
            ig_id=FAKE_IG_ID,
            page_id=FAKE_PAGE_ID,
            sala_gas=FAKE_GAS,
            sala_clave=FAKE_CLAVE,
            http_get=fake_get,
            http_post=fake_post,
            poll_interval_s=0,
        )
        self.assertEqual(receipt["estado"], "publicada_parcial")
        self.assertTrue(receipt["publicado"])
        self.assertEqual(len(sala_reported), 1)
        self.assertEqual(sala_reported[0]["estado"], "publicada")
        self.assertIn("access_token=***", receipt["instagram"]["comment_error"])
        self.assertIn("Authorization: ***", receipt["fb_error"])
        self.assertNotIn(FAKE_TOKEN, json.dumps(receipt))
        self.assertNotIn(FAKE_PAGE_TOKEN, json.dumps(receipt))

    def test_cli_check_permissions_exit_codes_and_http_error_scrubbing(self):
        # 1) Token solo lectura -> exit code 2 y 0 POST
        def readonly_get(url, headers=None):
            return {"data": [{"permission": "pages_show_list", "status": "granted"}]}

        buf = io.StringIO()
        with mock.patch.object(auto, "default_http_post", side_effect=AssertionError("0 POST en check-permissions")), \
             mock.patch.object(auto, "default_http_get", side_effect=readonly_get), \
             mock.patch.dict(os.environ, {"YOD_META_TOKEN": FAKE_TOKEN}, clear=False), \
             redirect_stdout(buf):
            rc = auto.main(["--check-permissions", "--today", "2026-12-16"])
        self.assertEqual(rc, 2)
        out = json.loads(buf.getvalue())
        self.assertEqual(out["estado"], "faltan_permisos_meta")
        self.assertFalse(out["publicado"])
        self.assertNotIn(FAKE_TOKEN, buf.getvalue())

        # 2) Token completo -> exit code 0 y 0 POST
        def full_get(url, headers=None):
            return {
                "data": [
                    {"permission": "instagram_content_publish", "status": "granted"},
                    {"permission": "pages_manage_posts", "status": "granted"},
                ]
            }

        buf2 = io.StringIO()
        with mock.patch.object(auto, "default_http_post", side_effect=AssertionError("0 POST en check-permissions")), \
             mock.patch.object(auto, "default_http_get", side_effect=full_get), \
             mock.patch.dict(os.environ, {"YOD_META_TOKEN": FAKE_TOKEN}, clear=False), \
             redirect_stdout(buf2):
            rc2 = auto.main(["--check-permissions", "--today", "2026-12-16"])
        self.assertEqual(rc2, 0)
        out2 = json.loads(buf2.getvalue())
        self.assertEqual(out2["estado"], "permisos_ok")

        # 3) default_http_get redacta incluso un token no-EAA reflejado en cuerpo HTTPError
        import urllib.error
        custom_tok = "tok_personalizado_secreto_445566"
        http_err = urllib.error.HTTPError(
            url="https://graph.facebook.com/v21.0/me/permissions",
            code=401,
            msg="Unauthorized",
            hdrs={},
            fp=io.BytesIO(f'{{"error":"invalid {custom_tok}"}}'.encode("utf-8")),
        )
        with mock.patch("urllib.request.urlopen", side_effect=http_err):
            with self.assertRaises(auto.AutopublicarError) as ctx:
                auto.default_http_get(
                    "https://graph.facebook.com/v21.0/me/permissions",
                    headers={"Authorization": f"Bearer {custom_tok}"},
                )
        self.assertNotIn(custom_tok, str(ctx.exception))


class TestCambioEdgeCases(unittest.TestCase):
    def test_cambio_matched_by_paquete_blocks_and_empty_ordenes_does_not(self):
        manifest = _make_manifest()
        exps = _make_base_expedientes()
        # Pieza Una Imagen (paquete.id = terreno-norte-01) bloqueada por campo `paquete`
        exps["expedientes"]["cambio:terreno-norte"] = {
            "v": 1,
            "pieza": "Pieza Una Imagen",
            "tira": "otra-tira-en-mesa",
            "paquete": "terreno-norte-01",
            "ordenes": [{"n": 1, "nota": "Cambiar contraste"}],
        }
        # Pieza Carrusel 3 tiene registro cambio:* pero con ordenes vacías (petición retirada) -> NO bloquea
        exps["expedientes"]["cambio:carrusel-ppp"] = {
            "v": 1,
            "pieza": "Pieza Carrusel 3",
            "tira": "carrusel-ppp-02",
            "ordenes": [],
        }
        piece, reason = auto.select_piece_for_today(exps, {"produccion": []}, manifest, {}, "2026-12-16")
        self.assertEqual(reason, "ok")
        self.assertEqual(piece["nombre"], "Pieza Carrusel 3")


class TestPageAccessTokenResolution(unittest.TestCase):
    def test_resolve_page_access_token_success_masks_in_actions_and_scrubs(self):
        derived = "page_tok_custom_non_eaa_99887766"
        calls = []

        def fake_get(url, headers=None):
            calls.append((url, headers))
            return {"id": FAKE_PAGE_ID, "access_token": derived}

        extra: list[str] = [FAKE_TOKEN]
        buf = io.StringIO()
        with mock.patch.dict(os.environ, {"GITHUB_ACTIONS": "true"}, clear=False), redirect_stdout(buf):
            tok = auto.resolve_page_access_token(
                FAKE_PAGE_ID,
                FAKE_TOKEN,
                http_get=fake_get,
                extra_secrets=extra,
            )

        self.assertEqual(tok, derived)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], f"https://graph.facebook.com/v21.0/{FAKE_PAGE_ID}?fields=access_token")
        self.assertNotIn(FAKE_TOKEN, calls[0][0])
        self.assertEqual(calls[0][1]["Authorization"], f"Bearer {FAKE_TOKEN}")
        self.assertIn(derived, extra)
        self.assertIn(f"::add-mask::{derived}", buf.getvalue())
        # scrub_secrets redacta inmediatamente el Page Access Token derivado incluso sin pasar extra_secrets
        self.assertNotIn(derived, auto.scrub_secrets(f"fallo con {derived} en respuesta"))

    def test_resolve_page_access_token_failure_scrubs_system_token(self):
        def failing_get(url, headers=None):
            raise RuntimeError(f"403 en {url} Authorization: Bearer {FAKE_TOKEN}")

        with self.assertRaises(auto.AutopublicarError) as ctx:
            auto.resolve_page_access_token(FAKE_PAGE_ID, FAKE_TOKEN, http_get=failing_get)
        self.assertNotIn(FAKE_TOKEN, str(ctx.exception))
        self.assertIn("Authorization: ***", str(ctx.exception))

        def meta_err_get(url, headers=None):
            return {"error": {"message": f"Missing page access for {FAKE_TOKEN}"}}

        with self.assertRaises(auto.AutopublicarError) as ctx2:
            auto.resolve_page_access_token(FAKE_PAGE_ID, FAKE_TOKEN, http_get=meta_err_get)
        self.assertNotIn(FAKE_TOKEN, str(ctx2.exception))

        def empty_tok_get(url, headers=None):
            return {"id": FAKE_PAGE_ID}

        with self.assertRaises(auto.AutopublicarError):
            auto.resolve_page_access_token(FAKE_PAGE_ID, FAKE_TOKEN, http_get=empty_tok_get)

    def test_live_flow_handles_page_token_derivation_failure_with_idempotency(self):
        fb_posts = []
        sala_posts = []

        def fake_get(url, headers=None):
            if url.endswith("/me/permissions"):
                return {
                    "data": [
                        {"permission": "instagram_content_publish", "status": "granted"},
                        {"permission": "pages_manage_posts", "status": "granted"},
                    ]
                }
            if url == f"{auto.GRAPH_API_BASE}/{FAKE_PAGE_ID}?fields=access_token":
                return {"error": {"message": f"Cannot derive page token with access_token={FAKE_TOKEN}"}}
            if "fields=status_code" in url:
                return {"status_code": "FINISHED"}
            if "fields=permalink" in url:
                return {"permalink": "https://www.instagram.com/p/IgOnlyOk/"}
            raise AssertionError(url)

        def fake_post(url, payload, headers=None):
            if url.endswith("/media"):
                return {"id": "ig_c1"}
            if url.endswith("/media_publish"):
                return {"id": "ig_m1"}
            if url.endswith("/comments"):
                return {"id": "ig_cm1"}
            if FAKE_PAGE_ID in url:
                fb_posts.append(url)
                raise AssertionError("No debe publicar en FB si falló la derivación del Page Access Token")
            if url == FAKE_GAS:
                sala_posts.append(payload)
                return {"ok": True}
            raise AssertionError(url)

        receipt = auto.run_cycle(
            mode="live",
            today_hmo_iso="2026-12-16",
            now_hmo_hour=10,
            expedientes_payload=_make_base_expedientes(),
            dia_payload={"fecha": "2026-12-16", "produccion": []},
            media_manifest=_make_manifest(),
            reglas={"reglas": {"autopublicar_activo": 1}},
            meta_token=FAKE_TOKEN,
            ig_id=FAKE_IG_ID,
            page_id=FAKE_PAGE_ID,
            sala_gas=FAKE_GAS,
            sala_clave=FAKE_CLAVE,
            http_get=fake_get,
            http_post=fake_post,
            poll_interval_s=0,
        )
        self.assertEqual(receipt["estado"], "publicada_parcial")
        self.assertTrue(receipt["publicado"])
        self.assertIsNone(receipt["facebook"])
        self.assertEqual(fb_posts, [])
        self.assertEqual(len(sala_posts), 1)
        self.assertEqual(sala_posts[0]["estado"], "publicada")
        self.assertIn("access_token=***", receipt["fb_error"])
        self.assertNotIn(FAKE_TOKEN, json.dumps(receipt))


class TestHermosilloHourWindow(unittest.TestCase):
    def test_0025_hmo_blocks_and_0925_hmo_allows(self):
        manifest = _make_manifest()
        exps = _make_base_expedientes()
        dia = {"fecha": "2026-12-16", "produccion": []}

        # 00:25 HMO (hora 0) -> bloqueado por ventana horaria
        piece_early, reason_early = auto.select_piece_for_today(
            exps, dia, manifest, {}, "2026-12-16", now_hmo_hour=0
        )
        self.assertIsNone(piece_early)
        self.assertEqual(reason_early, "antes_de_hora_publicacion")

        # En run_cycle --live a las 00:25 HMO -> estado antes_de_hora_publicacion y 0 POST
        post_calls = []

        def fake_get(url, headers=None):
            if url.endswith("/me/permissions"):
                return {
                    "data": [
                        {"permission": "instagram_content_publish", "status": "granted"},
                        {"permission": "pages_manage_posts", "status": "granted"},
                    ]
                }
            raise AssertionError(url)

        def fake_post(url, payload, headers=None):
            post_calls.append(url)
            raise AssertionError("0 POST antes de la hora mínima HMO")

        receipt_early = auto.run_cycle(
            mode="live",
            today_hmo_iso="2026-12-16",
            now_hmo_hour=0,
            expedientes_payload=exps,
            dia_payload=dia,
            media_manifest=manifest,
            reglas={"reglas": {"autopublicar_activo": 1}},
            meta_token=FAKE_TOKEN,
            ig_id=FAKE_IG_ID,
            page_id=FAKE_PAGE_ID,
            sala_gas=FAKE_GAS,
            sala_clave=FAKE_CLAVE,
            http_get=fake_get,
            http_post=fake_post,
        )
        self.assertEqual(receipt_early["estado"], "antes_de_hora_publicacion")
        self.assertFalse(receipt_early["publicado"])
        self.assertEqual(receipt_early["hora_hmo"], 0)
        self.assertEqual(receipt_early["hora_min_hmo"], 9)
        self.assertEqual(post_calls, [])

        # 09:25 HMO (hora 9) -> permitido
        piece_ok, reason_ok = auto.select_piece_for_today(
            exps, dia, manifest, {}, "2026-12-16", now_hmo_hour=9
        )
        self.assertEqual(reason_ok, "ok")
        self.assertEqual(piece_ok["nombre"], "Pieza Una Imagen")

    def test_custom_regla_autopublicar_hora_min_hmo_11_is_respected(self):
        manifest = _make_manifest()
        exps = _make_base_expedientes()
        dia = {"fecha": "2026-12-16", "produccion": []}
        reglas_11 = {"reglas": {"autopublicar_activo": 1, "autopublicar_hora_min_hmo": 11}}

        for blocked_h in (0, 9, 10):
            p, r = auto.select_piece_for_today(exps, dia, manifest, reglas_11, "2026-12-16", now_hmo_hour=blocked_h)
            self.assertIsNone(p)
            self.assertEqual(r, "antes_de_hora_publicacion")

        p11, r11 = auto.select_piece_for_today(exps, dia, manifest, reglas_11, "2026-12-16", now_hmo_hour=11)
        self.assertEqual(r11, "ok")
        self.assertEqual(p11["nombre"], "Pieza Una Imagen")

    def test_dry_run_ignore_hour_works_and_live_forbids_hour_overrides(self):
        manifest = _make_manifest()
        exps = _make_base_expedientes()
        dia = {"fecha": "2026-12-16", "produccion": []}

        r_blocked = auto.run_cycle(
            mode="dry-run",
            today_hmo_iso="2026-12-16",
            now_hmo_hour=0,
            ignore_hour=False,
            expedientes_payload=exps,
            dia_payload=dia,
            media_manifest=manifest,
            reglas={"reglas": {"autopublicar_activo": 0}},
        )
        self.assertEqual(r_blocked["estado"], "dry_run_sin_salida")
        self.assertEqual(r_blocked["motivo_seleccion"], "antes_de_hora_publicacion")

        r_ignored = auto.run_cycle(
            mode="dry-run",
            today_hmo_iso="2026-12-16",
            now_hmo_hour=0,
            ignore_hour=True,
            expedientes_payload=exps,
            dia_payload=dia,
            media_manifest=manifest,
            reglas={"reglas": {"autopublicar_activo": 0}},
        )
        self.assertEqual(r_ignored["estado"], "dry_run_listo")
        self.assertTrue(r_ignored["ignoro_hora"])
        self.assertFalse(r_ignored["publicado"])

        with self.assertRaises(auto.AutopublicarError):
            auto.run_cycle(mode="live", ignore_hour=True)

        # CLI rechaza --ignore-hour y --now-hour en modo --live (0 POST, exit 2)
        for bad_args in (["--live", "--ignore-hour"], ["--live", "--now-hour", "10"]):
            buf = io.StringIO()
            with mock.patch.object(auto, "default_http_post", side_effect=AssertionError("0 POST")), \
                 redirect_stdout(buf):
                rc = auto.main(bad_args)
            self.assertEqual(rc, 2)
            out = json.loads(buf.getvalue())
            self.assertFalse(out["publicado"])
            self.assertIn("--dry-run", out["error"])


    def test_editorial_title_with_colon_is_not_filtered_as_technical_key(self):
        titulo_dos_puntos = "En cada familia con terreno hay dos bandos: el del corazón y el de los números"
        exps = {
            "expedientes": {
                "v4:mundo:1": {"ok": True},
                "salida:plan": {
                    "v": 1,
                    "por_semana": 7,
                    "orden": [titulo_dos_puntos],
                    "visto": {titulo_dos_puntos: {"m": "va", "sello": "sello-colon"}},
                },
                titulo_dos_puntos: _make_piece_exp(
                    nombre=titulo_dos_puntos,
                    pid="tira-colon",
                    slug="dos-bandos",
                    sello="sello-colon",
                    orden=1,
                    imagenes=[{"n": 1, "src": "laminas/terreno-norte/01.jpg"}],
                ),
            },
            "publicadas": [],
        }
        piece, reason = auto.select_piece_for_today(
            exps,
            {"produccion": []},
            _make_manifest(),
            {"autopublicar_activo": "0"},
            "2026-12-16",
            now_hmo_hour=10,
        )
        self.assertEqual(reason, "ok")
        self.assertIsNotNone(piece)
        self.assertEqual(piece["nombre"], titulo_dos_puntos)


class TestWorkflowSafety(unittest.TestCase):
    def test_workflow_never_triggers_on_push_and_defaults_to_dry_run(self):
        wf_path = BASE_DIR / ".github" / "workflows" / "sala-autopublicar.yml"
        self.assertTrue(wf_path.is_file(), "Falta .github/workflows/sala-autopublicar.yml")
        text = wf_path.read_text(encoding="utf-8")
        # Nunca disparar en push ni pull_request
        self.assertNotRegex(text, r"(?m)^\s+push:")
        self.assertNotRegex(text, r"(?m)^\s+pull_request:")
        # Ventana horaria Hermosillo 09:25-16:25 (UTC-7 -> 16-23 UTC), nunca 24h
        self.assertIn("cron: '25 16-23 * * *'", text)
        self.assertNotIn("cron: '25 * * * *'", text)
        # Tiene workflow_dispatch con default dry-run y los 3 modos
        self.assertIn("workflow_dispatch:", text)
        self.assertIn("default: dry-run", text)
        self.assertIn("check-permissions", text)
        self.assertIn("cancel-in-progress: false", text)
        self.assertIn("permissions:\n  contents: read", text)
        # No imprime secretos en shell
        self.assertNotRegex(text, r"echo\s+.*YOD_META_TOKEN")
        self.assertNotRegex(text, r"echo\s+.*SALA_CLAVE")


if __name__ == "__main__":
    unittest.main(verbosity=2)
