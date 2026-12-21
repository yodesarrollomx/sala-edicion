"""Correcciones exactas de guion pedidas por Dirección (21-dic-2026): quitar la ciudad.

Cada cambio dice la tira, la ruta, el texto que hay y el que queda. Si el texto ya no es el de
antes no se toca. Nunca cambia imágenes, el texto de la lámina, tomas elegidas ni estados: por eso
las aprobaciones siguen valiendo. La mesa lo aplica y lo publica con su snapshot de siempre.
"""
import json
import pathlib

RAIZ = pathlib.Path(__file__).resolve().parents[1]
ARCHIVO = pathlib.Path(__file__).with_name('correcciones_guion.json')


def permitida(ruta):
    return (ruta == ['promesa'] or len(ruta) == 3 and ruta[0] == 'guion' and ruta[2] in ('dice', 've')
            or len(ruta) == 3 and ruta[0] == 'laminas' and ruta[2] == 've'
            or len(ruta) == 5 and ruta[0] == 'laminas' and ruta[2] == 'candidatas' and ruta[4] == 'texto')


def corregir(tira, cambios):
    """Cuántos textos cambió, sobre la misma tira."""
    n = 0
    for ruta, antes, despues in cambios:
        if not permitida(ruta):
            raise ValueError('ruta fuera de alcance: %s' % ruta)
        try:
            nodo = tira
            for paso in ruta[:-1]:
                nodo = nodo[paso]
            if nodo[ruta[-1]] == antes:
                nodo[ruta[-1]] = despues
                n += 1
        except (KeyError, IndexError, TypeError):
            continue
    return n


def aplicar(carpeta=None, archivo=ARCHIVO):
    """{tira: textos corregidos} de lo que cambió en esta corrida."""
    carpeta, out = pathlib.Path(carpeta or RAIZ / 'datos' / 'tiras'), {}
    for pid, cambios in json.loads(archivo.read_text(encoding='utf-8')).items():
        ruta = carpeta / (pid + '.json')
        if not ruta.is_file():
            continue
        tira = json.loads(ruta.read_text(encoding='utf-8'))
        n = corregir(tira, cambios)
        if n:
            ruta.write_text(json.dumps(tira, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
            out[pid] = n
    return out
