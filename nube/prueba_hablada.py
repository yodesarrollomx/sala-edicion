#!/usr/bin/env python3
"""Prueba a mano de UNA lámina hablada con Gemini Omni Flash, en una o varias formas de darle la
imagen (`escena_omni.MODOS`). Corre sólo a mano (`sala-prueba-hablada.yml`).

Para qué: la primera toma real (29-nov-2026) dijo bien la frase pero salió como imagen fija con voz
en off. Antes de gastar el tope del día en una forma que no sirve, se prueban las formas sobre UNA
lámina y se miran: los videos quedan como artefacto de la corrida y el oído (Gemini) dice de cada
uno qué se oyó, si quien habla sale en cuadro y si los labios van con la voz.

No toca la COLA ni la mesa: usa exactamente la misma función que producción
(`escena_omni.producir_hablada`) y nada más. ES DE PAGO (~0.07 USD por segundo, de 4 a 15 s por
forma): exige `omni_flash_tope_dia` > 0 (el permiso de Dirección) y a lo más tres formas por
corrida. `--simular` sólo imprime lo que pediría.
"""
import argparse
import json
import pathlib
import sys

import contenido_reglas
import sala_adaptativa
import sala_catalogo as catalogo
import sala_cliente as sala
from motores import escena_omni
from motores._comun import MotorError, lamina_de

RAIZ = pathlib.Path(__file__).resolve().parent.parent
MAX_FORMAS = 3


def formas(texto):
    """Las formas pedidas, válidas, sin repetir y a lo más MAX_FORMAS."""
    pedidas = []
    for m in str(texto or '').split(','):
        m = m.strip().lower()
        if m in escena_omni.MODOS and m not in pedidas:
            pedidas.append(m)
    return pedidas[:MAX_FORMAS]


def trabajo_de(cola, tid):
    """La fila de COLA con ese id, con la evidencia ya como diccionario (el Sheet la da en texto)."""
    for t in cola or []:
        if isinstance(t, dict) and str(t.get('id')) == tid:
            ev = t.get('evidencia')
            if isinstance(ev, str):
                try:
                    ev = json.loads(ev or '{}')
                except ValueError:
                    ev = {}
            return dict(t, evidencia=ev if isinstance(ev, dict) else {})
    return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('trabajo', help='id de una escena en la COLA (pieza:escena:N:huella)')
    ap.add_argument('--formas', default=','.join(escena_omni.MODOS[:2]))
    ap.add_argument('--simular', action='store_true')
    ap.add_argument('--salida', default=str(RAIZ / 'nube' / 'salida' / 'prueba'))
    a = ap.parse_args(argv)
    sala.enmascarar_en_actions()
    lista = formas(a.formas)
    if not lista:
        sala.avisar('✗ ninguna forma válida; hay: %s' % ', '.join(escena_omni.MODOS))
        return 2
    try:
        reglas = (sala.get('reglas') or {}).get('reglas') or {}
        trabajo = trabajo_de((sala.get('cola') or {}).get('cola') or [], a.trabajo)
    except sala.SalaError as e:
        sala.avisar('✗ no pude leer REGLAS o la COLA: %s' % e)
        return 2
    if not trabajo or trabajo.get('etapa') != 'escena':
        sala.avisar('✗ no existe esa escena en la COLA')
        return 2
    lam = lamina_de(trabajo)
    try:
        contenido_reglas.exigir({'dice': lam.get('dice')}, reglas, 'escena')
        segundos = escena_omni.segundos_de_frase(lam.get('dice'))
    except (contenido_reglas.ContenidoVetado, MotorError) as e:
        sala.avisar('✗ %s' % e)
        return 4
    sala.avisar('lámina %s de %s · «%s» · %d s por forma · unos %.2f USD cada una'
                % (trabajo.get('item'), trabajo.get('pieza'), lam.get('dice'), segundos,
                   segundos * escena_omni.USD_POR_SEGUNDO))
    if a.simular:
        for modo in lista:
            sala.avisar('— %s —\n%s' % (modo, escena_omni.prompt_hablado(lam, reglas, modo)))
        return 0
    if sala_adaptativa.tope_pago(reglas, 'omni_flash') <= 0:
        sala.avisar('✗ omni_flash_tope_dia está en 0: sin el permiso de gasto de Dirección no se prueba')
        return 5
    try:
        cat = catalogo.cargar()
    except sala.SalaError as e:
        sala.avisar('✗ sin catálogo no hay de dónde traer la lámina: %s' % e)
        return 2
    salida = pathlib.Path(a.salida)
    hechas = 0
    for modo in lista:
        nombre = '%s-L%s-%s' % (sala.slug_seguro(str(trabajo.get('pieza'))), sala.slug_seguro(str(trabajo.get('item'))), modo)
        base = salida / ('%s-L%s-hablada.mp4' % (sala.slug_seguro(str(trabajo.get('pieza'))),
                                                 sala.slug_seguro(str(trabajo.get('item')))))
        try:
            ruta, datos = escena_omni.producir_hablada(trabajo, reglas, cat, salida, modo)
            final = ruta.rename(salida / (nombre + '.mp4'))
            hechas += 1
            sala.avisar('✓ %s · %s' % (final.name, json.dumps(datos, ensure_ascii=False)))
        except MotorError as e:
            if base.is_file():           # se generó pero no pasó la compuerta: se guarda para verla
                base.rename(salida / (nombre + '-no-paso.mp4'))
            sala.avisar('✗ %s · %s' % (modo, e))
    sala.avisar('resumen: %d de %d forma(s) con video' % (hechas, len(lista)))
    return 0 if hechas else 3


if __name__ == '__main__':
    sys.exit(main())
