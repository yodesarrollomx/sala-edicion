"""Sala corta (9-nov-2026): pausas por regla y latidos declarados, sin red.

Lo que se prueba:
  · el generador de ideas calla con REGLAS semillero_activo = 0, lo lance quien lo lance, y
    sigue sembrando sin la regla (el interruptor es reversible y por omisión no cambia nada);
  · la tabla de rutinas que lee la Sala dice los mismos horarios que los workflows: un
    proceso «sólo a mano» no conserva horario escondido y uno con horario lo tiene escrito.
"""
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'nube'))
import revision_diaria as revision
import sala_arranque as arranque

WORKFLOWS = ROOT / '.github' / 'workflows'
PUERTAS = ('sala-cada-hora.yml', 'sala-diario.yml', 'sala-plan.yml')


def horarios(nombre):
    texto = (WORKFLOWS / nombre).read_text(encoding='utf-8')
    return re.findall(r'''^\s*-\s*cron:\s*['"]([^'"]+)['"]''', texto, flags=re.M)


def trabajo(nombre, proceso):
    """El bloque del job `proceso` dentro de una puerta."""
    texto = (WORKFLOWS / nombre).read_text(encoding='utf-8')
    m = re.search(r'^  %s:[^\n]*\n(.*?)(?=^  \S|\Z)' % re.escape(proceso), texto, flags=re.M | re.S)
    return m.group(1) if m else ''


class SemilleroEnPausaTests(unittest.TestCase):
    def test_con_la_regla_en_cero_no_lee_ni_escribe(self):
        prohibido = AssertionError('el semillero en pausa no debe leer hojas, pensar ni escribir')
        with patch.object(arranque, 'leer_hoja', side_effect=prohibido), \
                patch.object(arranque, 'pensar', side_effect=prohibido), \
                patch.object(arranque.sala, 'post', side_effect=prohibido), \
                patch.object(arranque.sala, 'avisar') as avisar:
            for valor in ('0', ' 0 ', 'no', 'pausa', 'False'):
                with self.subTest(valor=valor):
                    self.assertEqual(arranque.semillero(False, {'semillero_activo': valor}, []), 0)
        self.assertIn('pausa', avisar.call_args[0][0])

    def test_sin_la_regla_sigue_sembrando(self):
        # Cinco premisas vivas: así el semillero no busca además una premisa candidata.
        arbol = [{'nivel': 'tema', 'id': 'tema-%d' % n, 'titulo': 'Premisa sintética %d' % n, 'estado': 'viva'}
                 for n in range(1, 6)]
        pensado = {'ideas': [{'titulo': 'Idea sintética uno', 'bajada': 'x', 'formato': 'Lámina'}]}
        for reglas in ({}, {'semillero_activo': '1'}, {'semillero_activo': ''}):
            with self.subTest(reglas=reglas), \
                    patch.object(arranque, 'leer_hoja', side_effect=[(arbol, 'sheet'), ([], 'sheet')]), \
                    patch.object(arranque, 'pensar', return_value=pensado), \
                    patch.object(arranque.sala, 'hoy_hermosillo', return_value='2026-11-09'), \
                    patch.object(arranque.sala, 'avisar'), \
                    patch.object(arranque.sala, 'post') as post:
                self.assertEqual(arranque.semillero(False, reglas, []), 0)
                self.assertEqual([c.args[0] for c in post.call_args_list], ['ideas'])
                self.assertEqual(post.call_args.kwargs['filas'][0]['estado'], 'propuesta')

    def test_por_demanda_solo_siembra_si_el_monton_esta_bajo(self):
        # 28-nov-2026: 662 ideas, 630 sin usar; el semillero no miraba el montón.
        lista = {'paquete': {'id': 'x'}}
        publicada = {'paquete': {'id': 'y'}, 'estado': 'publicada'}
        monton = {'A': lista, 'B': lista, 'C': publicada, 'D': {'estado': 'en camino'}, 'cambio:a': {'v': 1}}
        self.assertEqual(arranque.listas_en_el_monton(monton), 2)
        leer = lambda: monton
        self.assertEqual(arranque.monton_suficiente({}, leer), (False, ''))
        self.assertEqual(arranque.monton_suficiente({'semillero_minimo_monton': '0'}, leer), (False, ''))
        self.assertEqual(arranque.monton_suficiente({'semillero_minimo_monton': 'muchas'}, leer), (False, ''))
        self.assertTrue(arranque.monton_suficiente({'semillero_minimo_monton': '2'}, leer)[0])
        sobra, motivo = arranque.monton_suficiente({'semillero_minimo_monton': '3'}, leer)
        self.assertFalse(sobra)
        self.assertIn('menos de 3', motivo)

        def caido():
            raise RuntimeError('el Sheet no contestó')
        sobra, motivo = arranque.monton_suficiente({'semillero_minimo_monton': '3'}, caido)
        self.assertTrue(sobra)                                  # «no contestó» nunca es «no hay nada»
        self.assertIn('a ciegas', motivo)

    def test_con_el_monton_lleno_el_semillero_no_lee_ni_escribe(self):
        prohibido = AssertionError('con el montón lleno no se piensa ni se escribe')
        with patch.object(arranque, 'monton_suficiente', return_value=(True, 'el montón tiene 9 piezas listas')), \
                patch.object(arranque, 'leer_hoja', side_effect=prohibido), \
                patch.object(arranque, 'pensar', side_effect=prohibido), \
                patch.object(arranque.sala, 'post', side_effect=prohibido), \
                patch.object(arranque.sala, 'avisar') as avisar:
            self.assertEqual(arranque.semillero(False, {'semillero_minimo_monton': '8'}, []), 0)
        self.assertIn('por demanda', avisar.call_args[0][0])

    def test_el_arranque_de_ideas_elegidas_no_depende_de_la_pausa(self):
        # La pausa calla al generador; las ideas ya elegidas siguen arrancando.
        self.assertTrue(arranque.semillero_en_pausa({'semillero_activo': '0'}))
        self.assertFalse(arranque.semillero_en_pausa({}))
        self.assertFalse(arranque.semillero_en_pausa(None))
        codigo = arranque.arranque.__code__
        self.assertNotIn('semillero_en_pausa', codigo.co_names)
        self.assertNotIn('semillero_activo', [c for c in codigo.co_consts if isinstance(c, str)])


class LatidosDeclaradosTests(unittest.TestCase):
    def test_cada_horario_de_la_tabla_existe_en_una_puerta(self):
        escritos = {c for puerta in PUERTAS for c in horarios(puerta)}
        for ident, _nombre, _frecuencia, veces, cron in revision.ROUTINES:
            with self.subTest(rutina=ident):
                if not cron:
                    self.assertEqual(veces, 0, 'una rutina sin horario declara 0 corridas diarias')
                    continue
                for expresion in [c.strip() for c in cron.split(';')]:
                    self.assertIn(expresion, escritos)

    def test_lo_que_quedo_a_mano_no_conserva_horario(self):
        for ident, _nombre, _frecuencia, veces, cron in revision.ROUTINES:
            if cron:
                continue
            with self.subTest(rutina=ident):
                bloque = trabajo('sala-cada-hora.yml', ident)
                self.assertTrue(bloque, 'el proceso conserva su botón en la puerta')
                condicion = re.search(r'^\s*if:\s*(.+)$', bloque, flags=re.M).group(1)
                self.assertNotIn('github.event.schedule', condicion)
                self.assertIn("inputs.proceso == '%s'" % ident, condicion)

    def test_cada_horario_de_una_puerta_tiene_quien_lo_atienda(self):
        # Un cron sin job que lo espere sólo despierta la puerta para nada.
        for puerta in ('sala-cada-hora.yml', 'sala-diario.yml'):
            texto = (WORKFLOWS / puerta).read_text(encoding='utf-8')
            for cron in horarios(puerta):
                with self.subTest(puerta=puerta, cron=cron):
                    self.assertIn(cron, texto.split('jobs:', 1)[1])

    def test_las_veces_al_dia_cuadran_con_el_horario(self):
        def veces_al_dia(expresion):
            minuto, hora = expresion.split()[:2]
            n_min = len(minuto.split(','))
            if hora == '*':
                n_hora = 24
            elif hora.startswith('*/'):
                n_hora = 24 // int(hora[2:])
            else:
                n_hora = len(hora.split(','))
            return n_min * n_hora
        for ident, _nombre, _frecuencia, veces, cron in revision.ROUTINES:
            if cron:
                with self.subTest(rutina=ident):
                    self.assertEqual(veces, sum(veces_al_dia(c.strip()) for c in cron.split(';')))



class Escalera(unittest.TestCase):
    """28-nov-2026 · Dirección: «todo sigue desde la misma semilla»."""

    def setUp(self):
        import sala_arranque
        self.a = sala_arranque
        self.tiras = [
            {'pieza': 'Mesa vacía', 'pieza_slug': 'mesa-vacia', 'formato': 'Lámina', 'promesa': 'p',
             'guion': [{'n': 1, 'dice': 'Tu terreno habla'}]},
            {'pieza': 'Mesa vacía', 'pieza_slug': 'mesa-vacia', 'formato': 'Lámina'},      # otra versión
            {'pieza': 'Sin aprobar', 'pieza_slug': 'sin-aprobar', 'formato': 'Lámina'},
            {'pieza': 'Ya es carrusel', 'pieza_slug': 'ya-es-carrusel', 'formato': 'Carrusel'},
            {'pieza': 'Vieja', 'formato': None}, 'roto']
        self.exp = {'Mesa vacía': {'paquete': {'carpeta': 'x'}}, 'Sin aprobar': {},
                    'Ya es carrusel': {'paquete': {}}, 'Vieja': {'paquete': {}}}
        self.ideas = [{'id': 'mesa-vacia', 'titulo': 'Mesa vacía', 'premisa': 'tema-1'}]

    def test_solo_sube_la_lamina_aprobada_y_una_vez(self):
        out = self.a.peldanos(self.tiras, self.exp, self.ideas, set(), '2026-11-28')
        self.assertEqual([o['id'] for o in out], ['mesa-vacia-carrusel'])
        o = out[0]
        self.assertEqual((o['formato'], o['estado'], o['premisa']), ('Carrusel', 'elegida', 'tema-1'))
        self.assertIn('Tu terreno habla', o['bajada'])
        self.assertEqual(self.a.slug(o['titulo']), o['id'])        # el arranque la reconoce por título o id
        self.assertEqual(self.a.peldanos(self.tiras, self.exp, self.ideas + out, set(), 'h'), [])
        self.assertEqual(self.a.peldanos(self.tiras, self.exp, self.ideas, {'mesa-vacia-carrusel'}, 'h'), [])

    def test_tope_y_slug_largo(self):
        tiras = [{'pieza': 'Pieza %d con un nombre larguísimo que no cabe en cuarenta' % k, 'formato': 'lamina'}
                 for k in range(5)]
        exp = {t['pieza']: {'paquete': {}} for t in tiras}
        out = self.a.peldanos(tiras, exp, [], set(), 'h')
        self.assertEqual(len(out), self.a.ESCALERA_POR_CORRIDA)
        for o in out:
            self.assertLessEqual(len(o['id']), 40)
            self.assertTrue(o['id'].endswith('-carrusel'))

    def test_apagada_por_defecto(self):
        self.assertFalse(self.a.escalera_activa({}))
        self.assertTrue(self.a.escalera_activa({'escalera_activa': '1'}))


class EscaleraVideo(unittest.TestCase):
    def test_el_carrusel_sube_a_reel_solo_con_el_video_encendido(self):
        import sala_arranque as a
        tiras = [{'pieza': 'Mesa vacía · carrusel', 'pieza_slug': 'mesa-vacia-carrusel', 'formato': 'Carrusel',
                  'guion': [{'dice': 'Tu terreno habla'}]}]
        exp = {'Mesa vacía · carrusel': {'paquete': {}}}
        self.assertEqual(a.peldanos(tiras, exp, [], set(), 'h'), [])
        out = a.peldanos(tiras, exp, [], set(), 'h', video=True)
        self.assertEqual([(o['id'], o['formato'], o['titulo']) for o in out],
                         [('mesa-vacia-reel', 'Reel', 'Mesa vacía · reel')])
        self.assertEqual(a.peldanos(tiras, exp, out, set(), 'h', video=True), [])


class EscaleraVeto(unittest.TestCase):
    def test_no_cita_lo_vetado_y_un_titulo_vetado_no_sube(self):
        import sala_arranque as a
        from contenido_reglas import revisar
        vetado = lambda fila: bool(revisar(fila, {}, 'ideas'))
        tiras = [{'pieza': 'Manos expertas', 'formato': 'Lámina', 'guion': [{'dice': 'Hecho en Hermosillo'}]},
                 {'pieza': 'Orgullo de Sonora', 'formato': 'Lámina', 'guion': [{'dice': 'Tu terreno'}]},
                 {'pieza': 'Limpia', 'formato': 'Lámina', 'guion': [{'dice': 'Tu terreno habla'}]}]
        exp = {t['pieza']: {'paquete': {}} for t in tiras}
        out = a.peldanos(tiras, exp, [], set(), 'h', tope=5, vetado=vetado)
        self.assertEqual([o['id'] for o in out], ['manos-expertas-carrusel', 'limpia-carrusel'])
        self.assertNotIn('Hermosillo', out[0]['bajada'])
        self.assertIn('Tu terreno habla', out[1]['bajada'])


class RelojSinChoques(unittest.TestCase):
    """28-nov-2026: el consejo lanzaba mesa y arranque como dos corridas; comparten candado y la
    segunda cancelaba a la primera cuando había otra en curso. Ahora es UNA corrida en fila."""

    def test_el_consejo_lanza_una_sola_corrida_con_los_dos_en_fila(self):
        consejo = (WORKFLOWS / 'sala-consejo.yml').read_text(encoding='utf-8')
        self.assertIn('proceso=mesa-arranque', consejo)
        self.assertNotIn('for proceso in mesa arranque', consejo)
        puerta = (WORKFLOWS / 'sala-cada-hora.yml').read_text(encoding='utf-8')
        self.assertIn('mesa-arranque]', puerta)
        bloque = re.search(r'^  arranque-tras-mesa:\n(.*?)(?=^  \S|\Z)', puerta, flags=re.M | re.S).group(1)
        self.assertIn('needs: mesa', bloque)
        self.assertIn("inputs.proceso == 'mesa-arranque'", bloque)

if __name__ == '__main__':
    unittest.main()
