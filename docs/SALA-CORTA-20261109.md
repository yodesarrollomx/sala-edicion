# Sala corta · 9-nov-2026

Decisión de Dirección (Alejandro, 9-nov-2026, por chat) tras revisar por qué la Sala no estaba
dando publicaciones. Propuesta en el atlas: `CHG-SALA-CORTA-20261109` (yod-portal #347).
Este documento manda sobre las menciones anteriores a horarios y a la línea de video.

## Lo que se encontró (medido, no supuesto)

| Qué | Dato del 9-nov-2026 |
|---|---|
| Publicaciones salidas de la Sala | 3 en total: 29-ago, 2-sep y 14-sep. Ninguna después. |
| Últimas decisiones humanas | 31-oct. La hoja CONSEJO sólo tenía encabezado. |
| Video | Todos los cortes de nube rechazados el 20, 21 y 31-oct («son movimientos de zoom», «la voz está muy fea»). |
| Salida | No había etapa de copy ni publicador desde que se fue la Mac. |
| Láminas | 432 juzgadas: 244 sí y 188 no (44 % de rechazo). Motivo más repetido: «La imagen no cuadra con el texto». |
| Ideas | 641 guardadas, unas 26 elegidas, unas 11 nuevas al día. |
| Maquinaria | 46 workflows, unas 100 PR automáticas abiertas, 126 ramas de trabajo. |
| Aprobado sin publicar | 4 carruseles completos y unas 6 láminas sueltas. **Corregido ese mismo día con lo que publica la mesa: las 27 piezas vivas tenían todas sus láminas aprobadas (94 imágenes).** |

El cuello no era la aprobación. Era que el video gratuito no alcanza el estándar y que no había
salida, mientras la maquinaria seguía creciendo.

### Los horarios de GitHub no son un reloj

Sobre las 68 corridas programadas de «Sala · Cada hora» entre el 7 y el 9-nov (UTC):

| Proceso | Declarado al día | Corrió al día | Hueco medio | Hueco máximo |
|---|---|---|---|---|
| productor | 72 | 4.6 | 5.6 h | 10.2 h |
| mesa | 24 | 3.9 | 6.3 h | 10.7 h |
| arranque | 24 | 3.9 | 5.7 h | 8.6 h |
| chinches | 24 | 3.9 | 5.7 h | 9.2 h |
| ejecutor | 12 | 3.9 | 6.7 h | 10.9 h |
| semáforo | 12 | 3.9 | 6.7 h | 10.9 h |

GitHub entrega cada horario de esa puerta unas cuatro veces al día, diga lo que diga el cron.
La puerta «Sala · Diario» llega con 5 a 7 horas de retraso: la mesa «de las 5:40» sale pasadas
las 11. Declarar más frecuencia no la consigue y declarar menos no ordena nada. Lo que falta es
un reloj confiable que oprima los botones (`workflow_dispatch`), y ese reloj es la tarea
programada del consejo (parte 2).

## Lo que se decidió

1. **Publicar:** paquete ya, botón después. Publicar es siempre el clic de Dirección.
2. **Video:** en pausa. Primero láminas y carruseles; el video vuelve con un piloto de una pieza
   cuando un motor alcance el estándar.
3. **Roast Room:** al frente y en la nube. Aprueba guion y láminas con los candados y regresa a
   rehacer; Dirección sólo ve paquetes terminados. Un solo motor (Claude, con la suscripción de
   Dirección, como tarea programada). Sol contra Opus vuelve cuando Hermes tenga servidor 24/7.
4. **Pausas:** generador de ideas y video gratuito en pausa; las automatizaciones sobrantes se
   archivan. Nada se borra.

La línea única: **idea elegida → guion → láminas → paquete listo (imágenes + copy) → clic de
Dirección → métricas**. Se mide en publicaciones por semana.

## Lo que cambió

### En el Sheet (inmediato, reversible)

| Regla | Antes | Ahora | Efecto |
|---|---|---|---|
| `nube_ejecuta_etapas` | `voz,escena,corte,prospecto` | `prospecto` | El ejecutor no hace escena, voz ni corte. |
| `consejo_motores` | `sol,opus` | `sol` | Un solo motor mientras llega el consejo de nube. |
| `semillero_activo` | (no existía) | `0` | El generador de ideas calla. Se pone al fusionar este cambio. |

### En el repositorio (este cambio)

- `nube/sala_arranque.py`: el semillero respeta `semillero_activo`. Con `0`, `no`, `false` o
  `pausa` no lee hojas, no gasta motor y no escribe ideas ni premisas, lo lance quien lo lance
  (horario, botón o recuperación del día). Sin la regla, o con `1`, siembra como siempre. El
  arranque de ideas **ya elegidas** no depende de esa regla.
- `.github/workflows/sala-cada-hora.yml`: el productor y el ejecutor ya no tienen horario.
  Conservan su archivo y su botón (`proceso: productor` / `ejecutor`). Sirven a escena, voz y
  corte; las láminas rechazadas las rehace el montador de la mesa (`sala_mesa.py`). Los
  prospectos que abre el productor se guardan en Drive y ningún proceso de la nube los monta.
- `.github/workflows/sala-revision.yml`: se retiró la revisión de cada 15 minutos. Queda la
  diaria de las 07:05 y el botón. Alimenta sólo el panel Ajustes → Revisión diaria.
- `nube/revision_diaria.py` y `nube/sala_maquinas.py`: dicen los horarios que de verdad están
  escritos. Un proceso sin horario se anuncia «Sólo a mano».
- Mesa, arranque, chinches, relevo y semáforo **no se tocaron**.
- Aviso: `sala-cierre-online.yml` (comprobación manual del 15-oct) exige las cuatro etapas
  encendidas. Con el video en pausa contestará `etapas_no_habilitadas`; es lo esperado.

### En Drive

`YOD Editorial/_LISTAS PARA PUBLICAR`: una carpeta por pieza con `01.png`…`05.png` (las tomas
elegidas, en orden) y un documento `COPY · <título>` con el texto de Instagram, el primer
comentario con la liga, el texto de Facebook y la revisión contra candados. Nada se publica solo.

## Cómo se regresa

- Video: REGLAS `nube_ejecuta_etapas` = `voz,escena,corte,prospecto` y devolver sus dos horarios
  a `sala-cada-hora.yml` (revertir este cambio).
- Ideas: REGLAS `semillero_activo` = `1`, o borrar la fila.
- Consejo: REGLAS `consejo_motores` = `sol,opus`.
- Se conservan DECISIONES, CANDADOS, CONSEJO, IDEAS, medios y paquetes de Drive.

## Lo que sigue (cada uno con su propio cambio y su evidencia)

1. **Consejo de nube, que además es el reloj** (`docs/SALA-CONSEJO-NUBE.md`). Tarea programada
   de Claude: pide el expediente, juzga con los candados y manda sus votos a `sala-consejo.yml`;
   la Action los valida y decide con la llave del consejo, que sigue viviendo sólo en los
   secretos de Actions. Al terminar lanza la mesa y el arranque para que la siguiente ronda salga
   enseguida. El código entra con la parte 2; falta encenderlo (REGLAS `consejo_motores` =
   `claude`) y crear la tarea, tras su primera sesión comprobada.
2. **Estación de salida** (`docs/SALA-SALIDA.md`, parte 3): al quedar completa una pieza el
   jurado escribe su texto y `sala-consejo.yml` · `paquete` arma el paquete y lo anota en la Sala.
   «Te toca» enseña lo listo para publicar y «Ya la publiqué»; «Cómo va» dice en qué paso va cada
   pieza. Tres piezas quedan guardadas por regla (`salida_excluir`) hasta que Dirección decida:
   Las 48 Horas (su imagen promete un plazo), El Apodo del Terreno y Así Se Ve Saber («No va» al
   video el 20-oct).
3. **Botón «Publicar»** en la Sala, accionado por Dirección.
4. **Archivo** de los workflows sobrantes y cierre de las PR automáticas viejas.

## Lo que este documento no acredita

Ninguna publicación nueva, ninguna corrida del consejo de nube y ninguna semana de latidos en
verde. Las cifras son lecturas del 9-nov-2026 y conservan esa fecha.

## 28-nov-2026 · un envío de imagen sin resultado caduca

La mesa no produjo una sola imagen del 14 al 28 de noviembre. Antes de pedir una imagen, la nube deja
una marca de «enviado» (`nube/sala_recibos.py`); si la corrida se corta o todos los motores fallan
antes de guardar el resultado, la marca se queda y la toma sólo podía «conciliarse», nunca volver a
pedirse. Cada corrida terminaba con `RECIBO_NO_CONFIRMADO` en las 8 láminas del tope.

Desde este cambio: si el proveedor no tiene recibo y el envío lleva más de
`imagen_recibo_caduca_horas` (REGLAS; 6 por omisión, `0` = nunca caduca), el envío se cierra como
«envio_caducado» y la imagen se pide de nuevo en esa misma corrida, con el orden de `imagen_motores`.
El aviso `RECIBO_CADUCADO` queda en la bitácora de la corrida. Un recibo que sí aparece gana siempre.

## 28-nov-2026 · Ajustes con un toque

Dirección: «que la misma Sala nos permita muchos ajustes, que lo divida por cosas… que todo lo podamos
modificar y cambiar el comportamiento», y que cualquiera lo sepa usar.

- **Dónde:** puerta Ajustes → «Cómo está puesta la Sala». Cuatro grupos: qué se produce, el consejo, tu
  montón y la salida, textos y candados. Cada ajuste dice en llano qué hace hoy.
- **Cómo se cambia:** el que trae botones se cambia ahí mismo (elegir una opción, o − / + para un número).
  Queda guardado al momento en la hoja REGLAS y en la bitácora («Reglas editadas… desde Ajustes · nombre»).
  El que no trae botones dice en qué pestaña de la hoja se cambia.
- **Quién:** Alejandro y Sayri. Un lector sólo lee.
- **Qué se puede cambiar desde la Sala:** la lista cerrada `AJUSTES_EDITOR_` de `gas/Code.gs`, con su rango:
  `semillero_activo`, `semillero_minimo_monton` (0–30), `consejo_activo`, `consejo_tope_vueltas` (0–5),
  `consejo_nube_cartas` (1–20), `imagen_recibo_caduca_horas` (0–72), `cambio_en_monton`
  (fuera, espera, publicable), `salida_activa`, `salida_piezas_por_sesion` (1–10) y, desde el 28-nov por la
  noche (Dirección: «reactiva todo»), `escalera_activa`, `escalera_video_a_la_vez` (1–5) y `nube_ejecuta_etapas`
  sólo con dos valores: `voz,escena,corte,prospecto` (video encendido) o `prospecto` (en pausa). Lo que
  cambia motores o gasta por pieza (historias, `imagen_motores`) **no** entra: sigue en la hoja.
- **Para agregar un ajuste:** una entrada en `AJUSTES_EDITOR_` (y publicar el Apps Script) y su renglón en
  `pintarReglasSala` de `index.html`. Sin las dos cosas, el botón contesta «todavía no se puede cambiar
  desde aquí» y no cambia nada.

**Semillero por demanda.** `semillero_minimo_monton` = N: la nube sólo propone ideas nuevas si el montón
tiene menos de N piezas listas (con paquete y sin publicar). `0` quita la condición. Si no puede leer el
montón, no siembra a ciegas y lo dice en la corrida.

## La escalera · 28-nov-2026

Dirección: «todo sigue desde la misma semilla». Antes cada idea nacía con un formato sorteado
(lámina, carrusel o reel) y los tres caminos no se tocaban. Con REGLAS `escalera_activa` = 1:

1. **Toda semilla nace como lámina** (el semillero ya no propone carruseles ni reels).
2. **La lámina aprobada sube a carrusel.** Cuando una pieza de una lámina ya tiene su paquete, el
   arranque anota en IDEAS la misma idea como carrusel (`<slug>-carrusel`, estado `elegida`,
   nota «sube por la escalera…») y la arranca: guion de cinco y lámina 1. A lo más 2 por corrida.
3. **El carrusel aprobado sube a video con sus mismas imágenes** cuando el video está encendido
   (REGLAS `nube_ejecuta_etapas` con `escena` y `corte`): el productor abre la escena y la voz de
   cada lámina ya aprobada y, al final, el corte, que llega a la mesa como carta para revisar. No
   se escribe otro guion ni se generan imágenes nuevas (`sala_productor.sube_a_video`). Sube el
   carrusel que ya tiene paquete y guion en lista; a lo más `escalera_video_a_la_vez` (2) carruseles
   con video sin terminar a la vez: lo que tiene trabajos abiertos termina y lo demás espera su turno.
   No sube el carrusel cuyo guion trae una ubicación vetada (el ejecutor valida la tira entera antes
   de cortar y lo rechazaría): se dice en la bitácora del productor, hay que reescribir su guion, y
   lo que ya tuviera pendiente en la COLA se cierra para no gastar voces. El tope real es el de voces:
   MOTORES `gemini_tts` trae 12 al día, que alcanza para dos carruseles diarios. Antes
   (unas horas del 28-nov) este peldaño creaba una idea `<slug>-reel` con imágenes nuevas; se quitó.

**Lo que de verdad se ve en ese video (medido el 29-nov-2026).** «Con sus mismas imágenes» quiere decir
que no se escribe otro guion ni se generan imágenes; que la imagen SALGA en pantalla depende del motor de
escena que le toque a cada lámina (`nube/sala_adaptativa.py`):

- `wan_hf` (gratis) anima la imagen, pero sólo si la voz dura 5 s o menos. Las voces de un carrusel duran
  de 5 a 7 s, así que casi nunca entra.
- `omni_flash` (de pago, hasta 15 s) anima la imagen. Está apagado: se enciende con REGLAS
  `omni_flash_tope_dia` y es gasto, lo decide Dirección (`docs/SALA-CLOUD-ADAPTATIVA.md`).
- `codigo` (el pintarrón) es el último recurso: texto animado sobre fondo verde con la voz. NO enseña la imagen.

Los dos primeros cortes de la escalera («El Norte del Coeficiente» y «La autopsia del coeficiente», 29-nov)
salieron con las cinco escenas en pintarrón. Cámara y parallax (zoom sobre la foto) siguen vetados por
Dirección (`motores_vetados`, `escena_video_real` = 1; cortes rechazados el 20, 21 y 31-oct: «son movimientos
de zoom»): no son la salida. Mientras Omni siga apagado, el video de la escalera es en su mayoría pintarrón.

### Video con voz integrada (29-nov-2026, pedido por Dirección)

Dirección, al ver los dos cortes en pintarrón: «omni flash adelante, usa de pago, y que de preferencia sea
un modelo de video donde se vea que se mueven los labios en sincronía, o sea un modelo que ya venga el
video y la voz integrado… se te está haciendo complicado hacer la mezcla de voz e imagen».

**Qué se revisó.** Gemini Omni 1.2 Flash genera imagen y sonido en la misma pasada, con diálogo; es el mismo
modelo del piloto de Historias que Dirección vio el 9-nov. La guía oficial (leída el 29-nov) dice que el
inglés está «totalmente soportado» y los demás idiomas «no se han evaluado», que no hay referencia de voz
(puede cambiar de una toma a otra) y que sólo entrega 9:16 o 16:9, de 3 a 15 s. Precio publicado: unos
0.07 USD por segundo en 720p.

**Cómo corre.** Dos REGLAS, las dos necesarias:

- `omni_flash_tope_dia` (tomas de pago por día; 0 apaga). Es gasto: sólo la cambia la hoja o el agente.
- `escalera_video_hablado` (1 = voz integrada; 0 = voz aparte). Está en Ajustes como «Voz del video».

Con las dos encendidas, el productor abre por cada lámina del carrusel UNA escena con `voz: integrada`
(sin trabajo de voz) y un corte. La escena la hace sólo Omni: la lámina entera, centrada sobre ella misma
desenfocada para llenar el 9:16, es el primer cuadro; quien sale en la imagen dice la frase (`dice`) en
español; la duración sale del número de palabras (2.3 por segundo más aire, de 4 a 15 s; hasta 31
palabras). El audio se conserva. El corte une las tomas en orden, sin silencios añadidos ni fondo.

**Compuertas.**

- Sin cupo o sin permiso, la escena espera sin gastar: nunca se sustituye por una muda.
- Cada intento se anota ANTES de llamar y cuenta para el tope del día.
- Una toma sin audio, muda, o en la que el oído (Gemini, gratis) no reconoce la frase aprobada no pasa; a la
  tercera falla la lámina queda en «fallo», a la vista, y ya no se reintenta sola.
- Un rechazo de Google (HTTP 400) no se reintenta.
- El veto de ubicaciones y las fuentes retiradas se revisan igual que antes, en la escena y en el corte.
- Al cambiar de una forma a la otra, lo PENDIENTE de la forma anterior se cierra (`trabajos_sustituidos`);
  lo hecho no se toca. El corte vigente es el que el plan de hoy pediría.

**Lo que queda en la evidencia de cada toma** (hoja COLA): segundos pedidos, costo aproximado, volumen y,
si el oído contestó, lo que se oyó, qué tanto se parece a la frase, si quien habla sale en cuadro, si los
labios van con la voz y si el texto impreso se lee.

**Límites conocidos.** La voz puede cambiar de una lámina a otra (cada imagen trae a su gente). El texto
impreso en la lámina puede deformarse al animar. Con tope de 10, salen dos carruseles al día.

**La primera toma real (29-nov, 10:59 h) y por qué hay tres formas.** «El Norte del Coeficiente», lámina 1,
6 s, unos 0.42 USD: Omni dijo la frase exacta en español y el letrero se leyó, pero el oído la describió como
«una imagen estática con voz en off sintetizada y música de fondo tenue»: nadie hablaba en cuadro. El modelo
trató la lámina con su letrero y sus bandas como un cartel. Desde entonces la lámina puede viajar de tres
formas (REGLAS `escalera_video_cuadro`):

- `referencia` (la de fábrica): la lámina sólo dice quién sale y dónde; Omni filma ese mismo momento a cuadro
  completo, sin letreros, y la persona habla a cámara. Es como se hizo el piloto que Dirección aprobó.
- `primer_cuadro`: la lámina tal cual es el primer cuadro y cobra vida, con su letrero.
- `bandas`: la primera que se probó (lámina centrada sobre ella misma desenfocada).

`sala-prueba-hablada.yml` prueba a mano UNA lámina en hasta tres formas sin tocar la COLA (los videos quedan
de artefacto y el oído dice de cada uno si hay movimiento real, si quien habla sale en cuadro y si los labios
van con la voz). Es de pago y exige `omni_flash_tope_dia` > 0. Úsese antes de cambiar la forma.

La forma viaja anotada en cada trabajo (`cuadro`) y en su identidad: cambiar `escalera_video_cuadro` abre
trabajos nuevos, cierra lo pendiente de la forma anterior y una pieza nunca mezcla dos formas. La escena se
hace con la forma con la que se planeó, no con la regla del momento.

**Lo que dio la prueba (29-nov, 11:44 h) y el primer video completo (12:08 h).** Sobre la misma lámina:
de `referencia`, la persona sale hablando, con movimiento real y sin música; de `primer_cuadro`, «voz en off
sobre una imagen fija con zoom lento» y el letrero cortado; de `bandas`, imagen fija con voz en off. Quedó
`escalera_video_cuadro` = `referencia`. «El Norte del Coeficiente» salió entero así: 5 tomas, 37 s, unos
2.59 USD; las cinco dijeron la frase exacta; en cuatro alguien habla a cámara con la escena de su lámina, y
la quinta copió el letrero de la lámina, cortado en los márgenes.

**Revisión de cada toma.** Por eso el oído también dice si hay movimiento real y si se ve texto impreso. Una
toma que salió como imagen fija, o que de `referencia` copió el letrero, se repite (`pegas`): hasta dos
veces; a la tercera se acepta con sus pegas anotadas en la evidencia, para que la pieza no se quede sin
video y decida el editor. Los labios se anotan pero no se exigen: el oído no es fino para eso. Una toma por
repetir se anota como `revision`, no como `fallo`: cuenta para el tope de intentos de la lámina y para el
tope de gasto del día, pero no saca a Omni de la selección como lo haría un motor que falla.

**La entrega ya no se cancela.** El ejecutor pedía la entrega de cortes y enseguida se encadenaba a sí mismo;
comparten turno y el encadenado le quitaba el lugar, así que un corte terminado no llegaba a la mesa mientras
quedara trabajo (el primer video con voz integrada hubo que entregarlo a mano). Ahora la entrega se pide sólo
cuando esa vuelta terminó un corte, y entonces el ejecutor no se encadena.

**Sin saldo en Google (29-nov, 20:16Z, medido).** El proyecto de Google paga por adelantado (prepago). Ese día
se agotó y Omni contestó `payment_required` («Your prepayment credits are depleted») con un HTTP que no era
429. Se trató como falla de la toma: tres láminas de «La estafeta del proyecto» quedaron en `fallo` (que
nadie reintenta), cada una con un intento y una toma del tope gastados sin que se produjera ni se cobrara
nada. Desde entonces: un rechazo por saldo se anota como `cuota` (pausa a Omni una hora, el trabajo sigue
`pendiente`), no cuenta como intento de la lámina y devuelve su reserva del tope del día, porque Google
rechazó antes de producir (`generar` marca `sin_consumo` sólo si el rechazo llega al pedir la toma; una vez
pedida, cualquier tropiezo sí cuenta). Lo que ya había quedado en `fallo` sólo por saldo lo reabre el
ejecutor al empezar (`sala_adaptativa.reabrir_sin_saldo`). Ajustes lo dice en «Motor de video de pago»:
«Encendido, pero sin saldo» hasta que haya otra toma buena. **Recargar el prepago es de Dirección** (Google
AI Studio, facturación del proyecto): con saldo, el video sigue solo en la siguiente vuelta del ejecutor.

**Reactivación · 28-nov-2026 (Dirección: «reactiva todo»):** `nube_ejecuta_etapas` volvió a
`voz,escena,corte,prospecto` y el productor y el ejecutor recuperaron su horario en
`sala-cada-hora.yml`. `semillero_activo` ya estaba en 1 (lo frena sólo `semillero_minimo_monton`).
Para volver a pausar el video: `nube_ejecuta_etapas` = `prospecto`.

No sube dos veces (si el peldaño ya existe en IDEAS o ya tiene tira, se salta) y sin lectura del
montón no sube nada. Apagarla: `escalera_activa` = 0 (lo ya subido se queda). Código:
`peldanos` y `subir_escalera` en `nube/sala_arranque.py`. Desde el 28-nov por la noche la escalera
(`escalera_activa`), el video (`nube_ejecuta_etapas`: encendido o en pausa) y cuántos carruseles
se animan a la vez (`escalera_video_a_la_vez`, 1–5) se cambian con un toque en la puerta Ajustes. Desde el 29-nov también «Voz del video» (`escalera_video_hablado`).
