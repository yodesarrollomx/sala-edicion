#!/usr/bin/env python3
"""Arma los dos grafos de proceso de la Sala (actual y 4.0) en el formato de Graphify.

Cada grafo es una lista de nodos (id, nombre, grupo) y de flechas (de, a, relación).
`python3 docs/grafos/construir.py` escribe sala-actual.json y sala-4.json y, si Graphify
está instalado (`pip install graphifyy`), rehace también las dos páginas interactivas.
"""
import json
import pathlib
import shutil
import subprocess
import tempfile

AQUI = pathlib.Path(__file__).resolve().parent

ACTUAL = {
 # 28-nov-2026 · el sistema como corre hoy: la escalera (lámina → carrusel → video), el consejo
 # con «los candados frenan, los gustos no», el video reactivado y los puntos donde se ha roto.
 'grupos': ['Personas', 'Pantalla (GitHub Pages)', 'Sheet + Apps Script', 'Nube (GitHub Actions)',
            'Tareas programadas de Claude', 'Motores externos', 'Drive', 'Decisiones lógicas',
            'Puntos donde puede fallar (medidos el 28-nov)'],
 'nodos': [
  ('alejandro', 'Alejandro (editor)', 0), ('sayri', 'Sayri (editor2)', 0), ('lector', 'Cliente / socio (lector)', 0),
  ('sala', 'La Sala · index.html (Hoy · Publicaciones · Ajustes)', 1), ('te_toca', '«Te toca»: cartas por decidir y el montón', 1),
  ('ajustes_ui', 'Puerta Ajustes: reglas con un toque', 1), ('borrador', 'Borrador local y cola de envíos', 1),
  ('respaldo', 'Respaldo espejo datos/manifiesto.json', 1), ('pages', 'Sitio en Pages (código + láminas + tiras)', 1),
  ('gas', 'Apps Script /exec (v85)', 2), ('propuestas', 'PROPUESTAS (la mesa)', 2), ('decisiones', 'DECISIONES', 2),
  ('reglas', 'REGLAS (comportamiento)', 2), ('cola', 'COLA de trabajos de video', 2), ('candados', 'CANDADOS', 2),
  ('expedientes', 'EXPEDIENTES (paquetes, cambio:<slug>, salida:plan)', 2), ('ideas', 'IDEAS / ÁRBOL', 2),
  ('consejo_h', 'CONSEJO (votos y actas)', 2), ('bitacora', 'PRODUCCION + BITACORA', 2), ('correo', 'Correo de las 7:00', 2),
  ('semillero', 'Semillero (ideas nuevas: sólo láminas)', 3), ('arranque', 'Arranque (guion + lámina 1)', 3),
  ('escalera', 'Escalera (sube lo aprobado al siguiente formato)', 3), ('mesa', 'Montador de la mesa (hace y rehace láminas)', 3),
  ('recibos', 'Recibos de imagen (caducan a las 6 h)', 3), ('publicar', 'Publicar la Sala (verificar → Pages, reintenta 1 vez)', 3),
  ('consejo_wf', 'sala-consejo.yml: expediente · aplicar · paquete', 3), ('salida', 'Estación de salida (arma el paquete)', 3),
  ('espejo', 'Copia a Drive de láminas que sólo viven en Pages', 3),
  ('productor', 'Productor (abre compuertas, encola video)', 3), ('ejecutor', 'Ejecutor (voz, escena, corte)', 3),
  ('entrega', 'Entregar cortes a la mesa', 3), ('relevo', 'Relevo (respaldo del día)', 3),
  ('chinches', 'Puente de chinches', 3), ('semaforo', 'Semáforo de máquinas', 3),
  ('cron', 'Horarios de GitHub (llegan tarde)', 3), ('regla_wf', 'sala-regla.yml (cambia una regla)', 3),
  ('candado_grupo', 'Candado «sala-mesa»: una corriendo y UNA en espera', 3),
  ('consejo_t', 'Consejo de la Sala · 7 sesiones al día (el reloj puntual)', 4),
  ('jueces', '6 jueces + autor + relator (agentes separados)', 4), ('redactor', 'Redactor y 2 críticos (texto de la pieza)', 4),
  ('vigia', 'Vigía de la Sala · 10:43 y 18:43', 4),
  ('gemini', 'Gemini (guion, traductor de notas, voz)', 5), ('imagen', 'Motores de imagen (gratis primero)', 5),
  ('wan', 'Wan en HuggingFace / animación por código (escena)', 5), ('ffmpeg', 'ffmpeg (corte)', 5),
  ('drive_exp', 'Drive · _consejo (expediente, actas, salida/)', 6), ('listas', 'Drive · _LISTAS PARA PUBLICAR', 6),
  ('drive_prod', 'Drive · producidos (voces, escenas, cortes)', 6),
  ('d_rol', '¿Qué rol tiene la llave? Editor decide; agente no', 7),
  ('d_monton', '¿El montón tiene menos de 8 listas? Sólo entonces hay ideas nuevas', 7),
  ('d_peldano', '¿La pieza ya tiene paquete? Lámina → carrusel → video', 7),
  ('d_video', '¿nube_ejecuta_etapas trae escena y corte? (video encendido)', 7),
  ('d_sitio', '¿El sitio público trae el código actual? Si no, no se monta', 7),
  ('d_editor', '¿Un editor ya decidió la carta? Entonces el consejo no la juzga', 7),
  ('d_voto', '¿Defecto nombrado o gusto? Sólo el defecto regresa la lámina', 7),
  ('d_mayoria', '¿4 de 6 a favor y sin veto de candado?', 7),
  ('d_vueltas', '¿Ya lleva 2 vueltas? La deciden los editores', 7),
  ('d_no', '¿Algún editor dijo «no»? El «no» manda', 7),
  ('d_cambio', '¿Pidieron cambio a una pieza lista? Se queda en el montón «en espera»', 7),
  ('d_completa', '¿Todas las láminas aprobadas? Pasa a salida', 7),
  ('d_fuente', '¿La carta fuente del corte sigue en la mesa? Si no, se salta', 7),
  ('d_turno', '¿Hay menos de 2 carruseles en video a la vez? Lo demás espera su turno', 7),
  ('f_choque', 'FALLA · mesa y arranque lanzados aparte: el segundo cancela al primero (arreglado y comprobado: una sola corrida)', 8),
  ('f_veto', 'FALLA · una cita con ubicación vetada frenaba TODOS los reels (arreglado y comprobado)', 8),
  ('f_pages_jurado', 'FALLA · el jurado no alcanza Pages: de 3 piezas salía 1 (arreglado con copia a Drive: 8 de 8 comprobado)', 8),
  ('f_publicar', 'FALLA · Pages falla tras un merge y la mesa no monta (reintento puesto y comprobado)', 8),
  ('f_cortes', 'FALLA · cortes viejos tumbaban la entrega (arreglado y comprobado)', 8),
  ('f_recibo', 'FALLA · recibo de imagen sin caducidad paró la mesa 14 días (arreglado y comprobado)', 8),
  ('f_saldo', 'RIESGO · saldo de Gemini agotado: sin traductor ni guion', 8),
  ('f_cupo', 'RIESGO · cupo gratuito de imágenes: la escalera y el video piden muchas más', 8),
  ('f_reloj', 'RIESGO · los horarios de GitHub llegan ~4 veces al día', 8),
  ('f_vigia', 'RIESGO · el Vigía sólo mira la mesa, no el consejo ni el video', 8),
  ('f_main', 'FALLA · un cambio de código durante una corrida de la mesa la tumba («main avanzó»): 30 min perdidos', 8),
  ('f_turnos', 'FALLA · filas viejas de la COLA contaban como «empezadas»: entraron 5 carruseles a video en vez de 2 (arreglado y comprobado: entran de 2 en 2)', 8),
  ('f_veto_corte', 'FALLA · 4 carruseles viejos con una ubicación vetada en su guion: el corte los rechazó tras gastar 10 voces (arreglado y comprobado: ya no suben y lo pendiente se cerró)', 8),
  ('f_voces', 'LÍMITE · 12 voces al día (MOTORES gemini_tts): alcanza para 2 carruseles diarios', 8),
  ('f_pintarron', 'FALLA ABIERTA · el video de la escalera no enseña las imágenes: Wan sólo cubre voces de 5 s, Omni (de pago) está apagado y el zoom está vetado; sale el pintarrón de texto. Decide Dirección', 8),
  ('f_lento', 'FALLA · cupo de Cloudflare agotado: el motor lento alargó la mesa y se cortó a los 70 min sin montar (tope subido a 120)', 8),
  ('f_entrega', 'RIESGO · entregar cortes y el ejecutor comparten candado: la entrega se cancela si el ejecutor se relanza', 8),
  ('f_espejo_gas', 'RIESGO · el Apps Script vivo va delante de su copia en el repositorio', 8),
 ],
 'flechas': [
  ('correo', 'alejandro', 'avisa con la liga'), ('alejandro', 'sala', 'entra'), ('sayri', 'sala', 'entra'), ('lector', 'sala', 'sólo mira'),
  ('sala', 'te_toca', 'puerta Hoy'), ('sala', 'ajustes_ui', 'puerta Ajustes'), ('pages', 'sala', 'sirve la pantalla'),
  ('te_toca', 'borrador', 'guarda en el clic'), ('borrador', 'gas', 'envía decidir'), ('sala', 'gas', 'lee el día'),
  ('gas', 'respaldo', 'si no contesta, la Sala cae aquí'), ('gas', 'd_rol', 'valida'), ('d_rol', 'decisiones', 'editor: escribe'),
  ('d_rol', 'sala', 'agente o lector: sólo lee'), ('gas', 'propuestas', 'lee/escribe'), ('gas', 'correo', 'disparo diario'),
  ('ajustes_ui', 'gas', 'accion regla (lista cerrada)'), ('gas', 'reglas', 'escribe'), ('regla_wf', 'reglas', 'escribe'),
  ('gas', 'f_espejo_gas', 'padece'),
  # 1 · la semilla
  ('reglas', 'd_monton', 'semillero_minimo_monton'), ('expedientes', 'd_monton', 'cuenta lo listo'),
  ('d_monton', 'semillero', 'sí: propone'), ('semillero', 'gemini', 'pide ideas'), ('semillero', 'ideas', 'anota propuestas (Lámina)'),
  ('alejandro', 'ideas', 'elige la idea'), ('ideas', 'arranque', 'ideas elegidas'),
  # 2 · la escalera
  ('expedientes', 'd_peldano', 'paquetes'), ('d_peldano', 'escalera', 'sí: sube'), ('escalera', 'ideas', 'anota <slug>-carrusel como elegida'),
  ('reglas', 'd_video', 'nube_ejecuta_etapas'), ('d_peldano', 'd_turno', 'carrusel empacado y video encendido'),
  ('d_video', 'd_turno', 'sí'), ('d_turno', 'productor', 'sí: anima sus MISMAS imágenes'), ('cola', 'd_turno', 'cuenta lo que va en curso'), ('d_turno', 'f_turnos', 'contaba mal'), ('d_turno', 'f_veto_corte', 'subían sin revisar el veto'),
  ('ejecutor', 'f_voces', 'topa'), ('ejecutor', 'f_pintarron', 'cae al último recurso'), ('entrega', 'f_entrega', 'se cancela'),
  ('escalera', 'f_veto', 'se atoró aquí'), ('escalera', 'f_cupo', 'multiplica'), ('mesa', 'f_main', 'se cae si pasa'), ('f_cupo', 'f_lento', 'provoca'), ('mesa', 'f_lento', 'se cortó aquí'),
  # 3 · arranque y mesa
  ('arranque', 'gemini', 'pide guion'), ('arranque', 'imagen', 'lámina 1, dos tomas'), ('arranque', 'd_sitio', 'antes de montar'),
  ('mesa', 'imagen', 'hace las demás y rehace los «no»'), ('mesa', 'gemini', 'traduce la nota a instrucción'),
  ('mesa', 'recibos', 'marca cada envío'), ('recibos', 'f_recibo', 'se atoró aquí'), ('mesa', 'd_sitio', 'antes de montar'),
  ('publicar', 'pages', 'despliega'), ('pages', 'd_sitio', 'recibo público'), ('d_sitio', 'propuestas', 'sí: monta cartas'),
  ('publicar', 'f_publicar', 'falla a veces'), ('f_publicar', 'd_sitio', 'deja el sitio atrás'),
  ('gemini', 'f_saldo', 'depende de'), ('imagen', 'f_cupo', 'depende de'),
  ('arranque', 'candado_grupo', 'comparte'), ('mesa', 'candado_grupo', 'comparte'), ('candado_grupo', 'f_choque', 'provoca'),
  # 4 · el consejo
  ('consejo_t', 'consejo_wf', 'pide expediente'), ('consejo_wf', 'propuestas', 'lee cartas abiertas'),
  ('consejo_wf', 'd_editor', 'filtra'), ('decisiones', 'd_editor', 'marcas de los editores'), ('d_editor', 'd_vueltas', 'no: sigue'),
  ('d_vueltas', 'te_toca', 'sí: sube a los editores'), ('d_vueltas', 'drive_exp', 'no: entra al expediente'),
  ('candados', 'consejo_wf', 'candados'), ('expedientes', 'consejo_wf', 'criterio de los editores (órdenes de cambio)'),
  ('drive_exp', 'consejo_t', 'lee el expediente'), ('consejo_t', 'jueces', 'lanza 3 rondas'), ('jueces', 'd_voto', 'cada voto'),
  ('d_voto', 'd_mayoria', 'cuenta'), ('consejo_t', 'consejo_wf', 'manda votos (aplicar)'), ('d_mayoria', 'decisiones', 'firma sí o no'),
  ('consejo_wf', 'consejo_h', 'registra'), ('jueces', 'drive_exp', 'acta por carta'),
  ('consejo_wf', 'mesa', 'tras aplicar: lanza mesa y arranque'), ('consejo_wf', 'f_choque', 'se rompía aquí'),
  # 5 · los editores
  ('propuestas', 'te_toca', 'cartas'), ('decisiones', 'd_no', 'fusiona por pieza'), ('d_no', 'mesa', 'sí: se rehace con la nota'),
  ('d_no', 'd_completa', 'no: sigue'), ('te_toca', 'd_cambio', 'pedir cambio'), ('d_cambio', 'expedientes', 'orden cambio:<slug>'),
  ('expedientes', 'mesa', 'órdenes de cambio'),
  # 6 · salida
  ('d_completa', 'salida', 'sí'), ('salida', 'espejo', 'láminas en Pages'), ('espejo', 'drive_exp', 'copia'),
  ('espejo', 'f_pages_jurado', 'tapa'), ('consejo_t', 'redactor', 'escribe el texto'), ('redactor', 'consejo_wf', 'manda textos (paquete)'),
  ('consejo_wf', 'salida', 'valida el texto'), ('salida', 'listas', 'imágenes en orden + texto'), ('salida', 'expedientes', 'anota el paquete'),
  ('expedientes', 'te_toca', 'el montón'), ('te_toca', 'alejandro', 'publica él y marca «Ya la publiqué»'),
  # 7 · video
  ('d_completa', 'productor', 'pieza de video con láminas aprobadas'), ('productor', 'cola', 'encola voz, escena y corte'),
  ('cola', 'ejecutor', 'trabajos'), ('d_video', 'ejecutor', 'sí: ejecuta'), ('ejecutor', 'gemini', 'voz'), ('ejecutor', 'wan', 'escena'),
  ('ejecutor', 'ffmpeg', 'corte'), ('ejecutor', 'drive_prod', 'guarda'), ('ejecutor', 'entrega', 'al terminar'),
  ('entrega', 'd_fuente', 'por cada corte'), ('d_fuente', 'propuestas', 'sí: monta el corte para revisar'),
  ('d_fuente', 'f_cortes', 'no: antes tumbaba todo'), ('ejecutor', 'bitacora', 'reporta'),
  # 8 · relojes y vigilancia
  ('cron', 'mesa', 'lanza'), ('cron', 'arranque', 'lanza'), ('cron', 'productor', 'lanza'), ('cron', 'ejecutor', 'lanza'),
  ('cron', 'relevo', 'lanza'), ('cron', 'chinches', 'lanza'), ('cron', 'semaforo', 'lanza'), ('cron', 'f_reloj', 'padece'),
  ('relevo', 'respaldo', 'reescribe'), ('sala', 'bitacora', 'chinches y recados'), ('bitacora', 'chinches', 'cosecha'),
  ('semaforo', 'pages', 'publica estado'), ('vigia', 'mesa', 'mira su última corrida buena'),
  ('vigia', 'alejandro', 'aviso al teléfono si lleva 24 h parada'), ('vigia', 'f_vigia', 'punto ciego'),
  ('consejo_t', 'alejandro', 'aviso con el resumen de la sesión'),
 ],
}

V4 = {
 'grupos': ['Personas', 'Pantalla nueva: Historias', 'Sheet (sin tocar Apps Script)', 'Nube: un solo flujo',
            'Motores', 'Drive', 'Decisiones lógicas', 'Lo que se conserva'],
 'nodos': [
  ('alejandro', 'Alejandro (edita y decide)', 0), ('sayri', 'Sayri (decide en la mesa de siempre)', 0),
  ('historias', 'historias.html · Series · Episodios · Universo · Ajustes', 1),
  ('universo_ui', 'Universo = el canon: temporada, personajes, lugares, objetos, encuadres, reglas', 1),
  ('serie_ui', 'Serie: su mundo y sus episodios (texto, encuadre, objetos, video, sí / pedir cambio / no va)', 1),
  ('ajustes_ui', 'Ajustes: tomas e imágenes por día, semillero, piloto primero', 1),
  ('gas', 'Apps Script /exec (acciones que ya existen)', 2),
  ('exp_u', 'EXPEDIENTES v4:universo y v4:mundo:<clase> (el canon: lo escribe el editor)', 2),
  ('exp_s', 'EXPEDIENTES v4:serie:<id> (texto de la historia)', 2),
  ('exp_d', 'EXPEDIENTES v4:dec:<id> (decisiones: sólo el editor)', 2),
  ('exp_p', 'EXPEDIENTES v4:prod:<id> (producción: sólo la nube)', 2),
  ('exp_c', 'EXPEDIENTES v4:canon (imágenes de referencia y fallos: sólo la nube)', 2),
  ('ideas', 'IDEAS pasadas (se leen, no se tocan)', 2), ('candados', 'CANDADOS de Dirección (se leen)', 2),
  ('flujo', 'sala-v4.yml (horario + botón)', 3), ('semillero', '1 · Semillero limpio: propone series', 3),
  ('referencias', '2 · Referencias: una imagen por personaje, lugar y objeto', 3),
  ('productor', '3 · Productor: genera episodios', 3), ('paquete', '4 · Paquete: une y deja listo', 3),
  ('estado', '5 · Estado: qué hizo y qué falta', 3),
  ('gemini', 'Gemini texto (historias y copy)', 4), ('omni', 'Gemini Omni Flash (video 15 s con voz)', 4),
  ('imagen', 'Gemini imagen (pinta las imágenes de referencia)', 4),
  ('ffmpeg', 'ffmpeg (último cuadro, unión)', 4),
  ('drive_h', 'Drive · _HISTORIAS/<serie>/E01-v1.mp4', 5),
  ('listas', 'Drive · _LISTAS PARA PUBLICAR/Historia · <título>', 5),
  ('canon_drive', 'Drive · _HISTORIAS/_CANON (pintadas, retratos de piloto, las de Dirección y CANON.txt)', 5),
  ('d_semillero', '¿Semillero encendido y faltan propuestas?', 6),
  ('d_temporada', '¿Queda una historia de la temporada sin escribir?', 6),
  ('d_cara', '¿El piloto se produjo sin imagen del protagonista? Su cara sale de ese piloto', 6),
  ('d_ficha', '¿Ya tiene imagen (la de Dirección, o la hecha con la ficha de hoy)?', 6),
  ('d_fallo', '¿Esa imagen ya falló hoy con la misma ficha?', 6),
  ('d_tope_img', '¿Queda tope de imágenes de referencia hoy?', 6),
  ('d_escalon', '¿Google rechazó las imágenes? La toma baja un escalón', 6),
  ('d_serie', '¿La serie está aprobada?', 6),
  ('d_tope', '¿Queda tope de clips hoy? (el gasto máximo)', 6),
  ('d_espera', '¿Lo que sale en el episodio ya tiene su imagen al día?', 6),
  ('d_gratis', '¿Se pudo preparar lo que no cuesta? (imágenes leídas, cuadro de arranque, texto sin veto)', 6),
  ('d_orden', '¿Cuál es el siguiente episodio sin video o con «cambio»?', 6),
  ('d_piloto', '¿El piloto (primer episodio en pie) ya tiene «sí»?', 6),
  ('d_fuera', '¿El episodio tiene «no va»? Queda fuera: ni se produce ni se publica', 6),
  ('d_bloque', '¿Episodio de 15 s o bloque de 30 s (dos tomas)?', 6),
  ('d_continua', '¿Misma escena que el anterior? Arranca en su último cuadro', 6),
  ('d_retrato', '¿Qué imágenes viajan con la toma? Hasta 4: quién sale, objetos y lugar', 6),
  ('d_cruce', '¿Cómo se cruza con las otras historias? Guiños e invitados del plan, o un conocido al final', 6),
  ('d_veto', '¿Trae ubicación vetada? Se rechaza', 6),
  ('d_cambio', '¿El editor pidió cambio? Versión nueva con su nota', 6),
  ('d_completa', '¿Cada episodio en pie tiene «sí» sobre su última versión?', 6),
  ('k_mesa', 'La Sala de siempre (láminas y carruseles)', 7), ('k_inviolables', 'Reglas inviolables y candados', 7),
  ('k_pausa', 'Video viejo en pausa (COLA, Wan, Kokoro)', 7), ('k_publicar', 'Publicar: siempre el clic de Dirección', 7),
 ],
 'flechas': [
  ('alejandro', 'historias', 'entra con su llave'), ('historias', 'universo_ui', 'puerta'), ('historias', 'serie_ui', 'puerta'),
  ('historias', 'ajustes_ui', 'puerta'), ('universo_ui', 'gas', 'guarda (accion expediente)'), ('ajustes_ui', 'gas', 'guarda'),
  ('serie_ui', 'gas', 'guarda texto y decisión'), ('gas', 'exp_u', 'escribe'), ('gas', 'exp_s', 'escribe'),
  ('gas', 'exp_d', 'escribe'), ('gas', 'historias', 'lee expedientes al instante'),
  ('flujo', 'semillero', 'paso 1'), ('flujo', 'referencias', 'paso 2'), ('flujo', 'productor', 'paso 3'), ('flujo', 'paquete', 'paso 4'),
  ('flujo', 'estado', 'paso 5'),
  ('semillero', 'd_semillero', 'pregunta'), ('exp_u', 'd_semillero', 'define'), ('ideas', 'semillero', 'nutren'),
  ('exp_u', 'semillero', 'el canon: mundo, reglas y encuadres'), ('d_semillero', 'd_temporada', 'sí'),
  ('exp_u', 'd_temporada', 'trae la temporada'),
  ('d_temporada', 'gemini', 'sí: escribe la historia planeada · no: una libre con cliente nuevo'),
  ('d_semillero', 'estado', 'no: lo dice y no propone'),
  ('semillero', 'd_veto', 'pasa por'), ('d_veto', 'estado', 'sí: no se propone ni se produce, y se avisa'),
  ('semillero', 'exp_s', 'propone serie'),
  ('referencias', 'd_serie', 'pregunta'), ('d_serie', 'd_cara', 'sí: primero su protagonista'),
  ('exp_p', 'd_cara', 'trae el piloto vigente'), ('d_cara', 'ffmpeg', 'sí: saca un cuadro del piloto (no cuesta)'),
  ('ffmpeg', 'canon_drive', 'guarda el retrato'), ('d_cara', 'd_ficha', 'no: por cada cosa que la serie usa'),
  ('exp_u', 'd_ficha', 'trae la ficha y la imagen de Dirección'), ('exp_c', 'd_ficha', 'trae lo ya pintado'),
  ('d_ficha', 'estado', 'sí: al día, no gasta'), ('d_ficha', 'd_fallo', 'no: hay que pintarla'),
  ('exp_c', 'd_fallo', 'recuerda los fallos'), ('d_fallo', 'estado', 'sí: espera a mañana o a que cambie la ficha'),
  ('d_fallo', 'd_tope_img', 'no'), ('imagen', 'exp_c', 'si falla, anota el motivo'),
  ('exp_c', 'd_tope_img', 'cuenta las pintadas hoy'), ('d_tope_img', 'imagen', 'sí: reserva y pinta'),
  ('d_tope_img', 'estado', 'no: espera a mañana'), ('imagen', 'canon_drive', 'guarda la imagen'),
  ('referencias', 'exp_c', 'anota imagen e índice'), ('referencias', 'canon_drive', 'deja CANON.txt'),
  ('exp_c', 'serie_ui', 'se ve en «El mundo de esta serie»'), ('canon_drive', 'universo_ui', 'liga para abrir las imágenes'),
  ('serie_ui', 'universo_ui', '«Guardar en el universo»'),
  ('exp_d', 'd_serie', 'responde'), ('productor', 'd_serie', 'pregunta'), ('d_serie', 'd_fuera', 'sí'),
  ('d_serie', 'serie_ui', 'no: espera a Dirección'), ('exp_d', 'd_fuera', 'responde'), ('d_fuera', 'd_orden', 'los que siguen en pie'),
  ('d_orden', 'd_piloto', 'elige'), ('exp_d', 'd_piloto', 'responde'), ('d_piloto', 'd_tope', 'sí, o es el piloto mismo'),
  ('d_piloto', 'serie_ui', 'no: espera el «sí» del piloto'),
  ('exp_u', 'd_tope', 'define el tope'), ('exp_p', 'd_tope', 'cuenta lo gastado hoy'), ('d_tope', 'd_espera', 'sí'),
  ('exp_c', 'd_espera', 'responde'), ('d_espera', 'd_gratis', 'sí, o las imágenes están apagadas'),
  ('d_espera', 'estado', 'no: espera su imagen y no gasta'), ('canon_drive', 'd_gratis', 'baja las imágenes'),
  ('d_gratis', 'd_bloque', 'sí: reserva y produce'), ('d_gratis', 'serie_ui', 'no: avisa en la serie y no gasta'),
  ('d_tope', 'estado', 'no: espera a mañana'),
  ('exp_d', 'd_cambio', 'trae la nota'), ('d_cambio', 'd_orden', 'vuelve a la fila'),
  ('d_bloque', 'd_continua', 'por toma'), ('d_continua', 'ffmpeg', 'sí: saca el último cuadro'), ('d_continua', 'd_retrato', 'con o sin primer cuadro'),
  ('d_retrato', 'omni', 'pide el clip con sus imágenes'), ('exp_u', 'd_retrato', '1º la imagen que pegó Dirección'),
  ('canon_drive', 'd_retrato', '2º la del canon: pintada o salida del piloto'),
  ('omni', 'd_escalon', 'contesta'), ('d_escalon', 'd_retrato', 'sí: reintenta con menos imágenes, hasta sólo texto'),
  ('d_escalon', 'drive_h', 'no: guarda el video'),
  ('ffmpeg', 'omni', 'primer cuadro'), ('candados', 'semillero', 'obligan al guion'), ('candados', 'paquete', 'obligan al texto'),
  ('semillero', 'd_cruce', 'pregunta'), ('exp_u', 'd_cruce', 'guiños e invitados del plan'),
  ('exp_c', 'd_cruce', 'personajes que ya tienen imagen'), ('d_cruce', 'exp_s', 'quedan en sus episodios; lo olvidado se coloca'),
  ('productor', 'd_veto', 'pasa por'), ('productor', 'exp_p', 'anota versión, liga e imágenes usadas'),
  ('exp_p', 'serie_ui', 'aparece para revisar'), ('drive_h', 'serie_ui', 'se ve ahí mismo'),
  ('exp_d', 'd_completa', 'responde'), ('paquete', 'd_completa', 'pregunta'), ('d_completa', 'ffmpeg', 'sí: une los aprobados'),
  ('d_completa', 'serie_ui', 'no: faltan decisiones'),
  ('paquete', 'gemini', 'escribe el copy'), ('paquete', 'listas', 'deja el paquete'), ('listas', 'k_publicar', 'espera'),
  ('k_publicar', 'alejandro', 'su clic'), ('estado', 'exp_p', 'deja el resumen'), ('sayri', 'k_mesa', 'sigue igual'),
  ('k_mesa', 'historias', 'liga en el menú'), ('k_inviolables', 'productor', 'siguen mandando'),
  ('k_pausa', 'productor', 'no se reactiva: es otro camino'),
 ],
}


def grafo(d, nombre):
    nodos = [{'id': i, 'label': l, 'norm_label': l.lower(), 'community': g, 'community_name': d['grupos'][g],
              'file_type': 'doc', 'source_file': 'docs/grafos/construir.py', 'source_location': nombre}
             for i, l, g in d['nodos']]
    ids = {n['id'] for n in nodos}
    for a, b, _ in d['flechas']:
        assert a in ids and b in ids, (nombre, a, b)
    sueltos = ids - {x for a, b, _ in d['flechas'] for x in (a, b)}
    assert not sueltos, (nombre, sueltos)
    return {'directed': True, 'multigraph': False, 'graph': {'name': nombre}, 'nodes': nodos,
            'links': [{'source': a, 'target': b, 'relation': r, 'confidence': 'EXTRACTED',
                       'confidence_score': 1.0, 'weight': 1.0, 'source_file': 'docs/grafos/construir.py'}
                      for a, b, r in d['flechas']], 'hyperedges': []}


def pagina(nombre, g):
    """La página interactiva de Graphify (sala-actual.html, sala-4.html). Sin graphify
    instalado se quedan los JSON, que son la fuente; la página se rehace cuando lo haya."""
    if not shutil.which('graphify'):
        print('  (graphify no está instalado: no rehago %s.html)' % nombre)
        return
    with tempfile.TemporaryDirectory() as tmp:
        etiquetas = pathlib.Path(tmp) / 'etiquetas.json'
        etiquetas.write_text(json.dumps({str(n['community']): n['community_name'] for n in g['nodes']}, ensure_ascii=False),
                             encoding='utf-8')
        subprocess.run(['graphify', 'export', 'html', '--graph', str(AQUI / (nombre + '.json')), '--labels', str(etiquetas)],
                       check=True, capture_output=True)
    (AQUI / 'graph.html').replace(AQUI / (nombre + '.html'))


if __name__ == '__main__':
    for d, nombre in ((ACTUAL, 'sala-actual'), (V4, 'sala-4')):
        g = grafo(d, nombre)
        (AQUI / (nombre + '.json')).write_text(json.dumps(g, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
        print(nombre, len(g['nodes']), 'nodos', len(g['links']), 'flechas')
        pagina(nombre, g)
