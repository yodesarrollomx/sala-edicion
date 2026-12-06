# Sala de Edición — *el portal diario donde Alejandro decide qué se produce*

Contexto para Claude Code. **Lee este archivo completo antes de tocar nada.**

**Continuidad 15-oct-2026:** el proceso y su reparación vigente están documentados
en `docs/SALA-AUDITORIA-NUBE-20261015.md`. Las menciones a Mac/launchd de este
documento son antecedentes. No introducir dependencias de una computadora local.

**Sala corta · 9-nov-2026 (manda sobre lo anterior):** `docs/SALA-CORTA-20261109.md`.
Una sola línea: idea elegida → guion → láminas → paquete listo (imágenes + copy en Drive,
`YOD Editorial/_LISTAS PARA PUBLICAR`) → clic de Dirección para publicar. El **video está en
pausa** (REGLAS `nube_ejecuta_etapas`; productor y ejecutor sólo a mano) y el **generador de
ideas** también (REGLAS `semillero_activo` = 0). No agregar automatizaciones ni reactivar
video o ideas sin que Dirección lo pida. Los horarios de GitHub llegan unas cuatro veces al
día y con horas de retraso (medido): no prometer «cada hora» por un cron.

**Sala 4.0 · 9-nov-2026 (camino aparte, pedido por Dirección; en vivo desde ese día):**
`docs/SALA-4.md`. Historias en series de 10 episodios de 15 s con Gemini Omni Flash (de pago).
Pantalla `historias.html`, nube `nube/sala_v4.py` + `sala-v4.yml`, datos en EXPEDIENTES con llaves
`v4:` (un dueño por llave; la nube nunca escribe `v4:dec`). No toca la mesa, la COLA ni el Apps
Script. **El canon de producción** (`docs/SALA-CANON.md`) es dato, no código: temporada,
personajes, lugares, objetos, encuadres y reglas del mundo viven en `v4:universo` y
`v4:mundo:<clase>` (el mundo se guarda partido para caber en la hoja) y los edita Dirección; cada
elemento lleva su imagen de referencia en Drive (`_HISTORIAS/_CANON`, anotada en `v4:canon`).
Antes de cambiar cómo se ve o habla alguien, se cambia su ficha, no el código. Con las imágenes
encendidas un episodio no se produce hasta que lo que sale en él tenga la suya, y lo que no cuesta
(bajar imágenes, veto) va antes de reservar. El gasto lo limitan «tomas por día» e «imágenes de
referencia por día». «No va» en un episodio lo deja fuera de la serie. Mapas de proceso en
`docs/grafos/`.

**Estación de salida:** `docs/SALA-SALIDA.md`. Una pieza con todas sus láminas aprobadas sale así: el
jurado escribe el texto, `sala-consejo.yml` · `paquete` (`nube/sala_salida.py`, entra como agente y
sin la llave del consejo) arma `YOD Editorial/_LISTAS PARA PUBLICAR/<N · Título>` y lo anota en
EXPEDIENTES; «Te toca» lo enseña con «Ya la publiqué». La tira vigente es la que publica la mesa
(`datos/mesa-estado.json`), no «la más reciente». Publicar nunca se automatiza.
«Te toca» abre con **el montón** (lo listo, en orden de salida) y el plan de salida de los editores
vive en EXPEDIENTES con la llave `salida:plan` (la nube no la escribe). Lo listo se pide al abrir,
sin esperar al día; el día tiene tope de 30 s porque en frío tarda 14 s (medido el 9-nov).
Pedir cambio a una imagen ya aprobada es una orden (llave `cambio:<slug>`, la escriben los editores y la nube sólo la lee):
ver «Pedir cambio a una pieza lista» en `docs/SALA-SALIDA.md`.

**Consejo de nube (Roast Room):** `docs/SALA-CONSEJO-NUBE.md`. Una tarea programada de Claude
juzga; `sala-consejo.yml` hace las dos mitades con llaves (`expediente` y `aplicar`) y ninguna
llave pasa por un modelo. Toda aprobación de una lámina con tomas lleva `[toma elegida: k]`: sin
eso `sala_produccion.resolver_tira` la rechaza y se cae el montador. Las tiras nuevas no están en
`main`: viajan en el snapshot y se leen de Pages.

**Ajustes con un toque · 28-nov-2026:** los editores cambian el comportamiento de la línea desde la
puerta Ajustes, sin hoja ni código (`docs/SALA-CORTA-20261109.md`, al final). El backend sólo acepta de un
editor la lista cerrada `AJUSTES_EDITOR_` de `gas/Code.gs`. Reglas nuevas de ese día:
`imagen_recibo_caduca_horas`, `consejo_tope_vueltas`, `cambio_en_monton`, `semillero_minimo_monton`.
Un comportamiento nuevo que Dirección pueda querer encender o apagar nace como REGLA y con su renglón ahí.

**La escalera · 28-nov-2026 (pedida por Dirección):** toda semilla nace como lámina; la lámina aprobada
sube a carrusel (la misma idea en cinco) y el carrusel aprobado se anima con sus MISMAS imágenes
(lo abre el productor; `escalera_video_a_la_vez` limita cuántos a la vez). REGLA `escalera_activa`;
detalle en `docs/SALA-CORTA-20261109.md`, al final. No reintroducir formatos sorteados por idea.
**Ojo (medido el 29-nov):** que el video ENSEÑE esas imágenes depende del motor de escena. Wan (gratis)
sólo cubre voces de hasta 5 s, Omni (de pago) está apagado y cámara/parallax están vetados por Dirección
(«son movimientos de zoom»); lo demás cae al pintarrón de texto, que no enseña la imagen. Los dos primeros
cortes de la escalera salieron así. No reintroducir zoom sobre la foto; encender Omni lo decide Dirección.
**Video con voz integrada · 29-nov-2026 (pedido por Dirección: «un modelo donde se vea que se mueven los
labios en sincronía, que ya venga el video y la voz integrado»):** con REGLAS `escalera_video_hablado` = 1 y
`omni_flash_tope_dia` > 0, cada lámina del carrusel es UNA toma de Omni que parte de esa imagen y en la que
quien sale dice la frase aprobada; el audio del modelo se conserva y el corte sólo une las tomas
(`escena_omni.producir_hablada`, `sala_adaptativa.escena_hablada`, `sala_montador.ensamblar_hablado`). No se
abre voz aparte. Sin el permiso de gasto sigue el camino de voz aparte. El gasto lo acota el tope diario (cada
intento cuenta) y una lámina que falla tres veces deja de reintentarse. Si Google rechaza por saldo
(`payment_required`: el prepago del proyecto se agotó el 29-nov) no es falla de la toma: espera sin contar
intento ni toma del día, Ajustes lo avisa y recargar es de Dirección. Cómo viaja la lámina a Omni lo dice
REGLAS `escalera_video_cuadro` (`referencia`, `primer_cuadro` o `bandas`); antes de cambiarla se prueba UNA lámina
con `sala-prueba-hablada.yml` (de pago, a mano, no toca la COLA). Detalle y límites en
`docs/SALA-CORTA-20261109.md`, «Video con voz integrada».
**Ese mismo día Dirección reactivó todo** («reactiva todo»): el video ya NO está en pausa
(`nube_ejecuta_etapas` = `voz,escena,corte,prospecto`; productor y ejecutor con horario otra vez) y el
generador de ideas corre por demanda. Lo que arriba dice «video en pausa» es historia del 9-nov.

## Qué es esto

El portal diario de producción de contenido de **Yo Desarrollo**. Cada mañana llega un correo con la
liga; el editor entra, palomea o tacha lo que se le propone, escribe su nota al margen y manda su
revisión. De ahí sale lo que la Mac produce ese día, y todo queda registrado día por día.

- **Quién lo usa:** Alejandro (`editor`) y **Sayri** (`editor2`) — los dos deciden por igual desde
  el 3-sep-2026 ([[sala-dos-editores]]). Clientes/socios entran como `lector` (solo miran). La Mac
  entra como `agente`: propone y reporta, **no decide**.
- **Dirección en vivo:** `https://yodesarrollomx.github.io/sala-edicion/` — **HTTP 200,
  comprobado con curl el 2026-09-04.**
- **Dirección vieja:** `https://alexpueblag.github.io/sala-edicion/` — **HTTP 200 (4-sep)**, pero
  ya NO es la Sala: es un cascarón que reenvía al dominio nuevo **y hace el puente de sesión**.
- **`tableros.yodesarrollo.mx/sala-edicion/` NO existe todavía** (curl 4-sep: código `000`, sin
  DNS). Si una memoria vieja usa esa liga, no la "arregles": el corte no ha pasado.
- El ciclo se gira con la frase **«corre la sala»** / `/sala` ([[sala-corre-la-sala]]).

## Reglas INVIOLABLES

1. **El repo es ESPEJO del Apps Script: lo que corre es lo pegado en el editor.** `gas/Code.gs` es
   una copia pública sin claves; cambiarlo aquí no cambia nada en vivo. (Puede ir atrás del editor:
   ver «Por confirmar».)
2. **Nunca subir claves al repo:** es público. Las 4 claves viven en `~/.sala_gas_claves.json` y la
   liga /exec en `~/.sala_gas` (ambos 600, 4-sep); el .gs público trae `'…'` (`gas/Code.gs:47`).
3. **Decidir es de los editores; el `agente` no marca.** El GAS contesta *«tu rol solo lee»* a un
   `accion:"decidir"` con `clave_agente` ([[sala-decisiones-viajan]]). Cualquier arrastre de marcas
   se hace del lado del cliente, en lectura.
4. **«No contestó» nunca es «no hay nada».** El 2-sep la Sala amaneció vacía por un
   `except: continue`; hoy `sala_relevo_diario.py` avisa y sale con código 2.
5. **Una carta re-presentada lleva id NUEVO + `origen: "rehecha-de <id viejo>"`.** Si reusa el id,
   la marca vieja cierra la carta nueva sin que el editor la vea (`normalizarDia`, en `index.html`).
6. **Nunca montar una rehecha sin su tira.** La lámina 4 sola confunde; van las 9 con su guía
   (`datos/tiras/<pid>.json`, `cargarTira` en `index.html`).
7. **Un eje se cierra con un solo sí.** Un eje es «elige una»: exigir marca en todas las opciones
   hacía reaparecer lo ya decidido. Las tiras de láminas sí exigen todas.
8. **Cada compuerta se decide en su propio formato** — guion se lee, láminas se ven, voces se oyen,
   video se ve; `medio(src)` juega según extensión ([[sala-formatos-y-tarjetas]]).
9. **El correo de las 7:00 sale del GAS y va sólo a `CORREO` de CONFIG** (la constante `CORREO`
   en la cabecera de `gas/Code.gs` = `direccion@aurumarquitectos.com`). No cablear otro destinatario.
10. **Nada avanza sobre una pieza con petición abierta** (PASO 0 del ciclo: revisar
    `manifiesto.peticiones` antes de producir).
11. **Ningún botón depende de un temporizador** (7-sep): el estado cambia en el clic; `vigilante()` suelta
    candados y capas huérfanas. Dentro del OS los `setTimeout` se congelan.
12. **El Sheet fusiona por PIEZA** (GAS v44) y **montar es idempotente + `retirar`** (v43). Una rehecha
    retira a su base. El relevo solo llena una mesa vacía.
13. **Cada versión, su carpeta, con fecha y md5** (`versiones[]` en la tira). Idéntica = no se monta.
14. **Antes de decir «hecho»:** `python3 ~/yod_audit/sala_verificar.py` + recorrido de botones. Manual completo:
    `docs/SALA-SISTEMA.md`.

## Archivos

| Archivo | Qué hace |
|---|---|
| `index.html` | La Sala completa, un solo archivo sin build (se commitea varias veces al día: no cites conteos ni números de línea). **Sala 3.0 «tres puertas»**: Hoy · Publicaciones · Ajustes (commit `c09b2c6`, 3-sep-2026). |
| `gas/Code.gs` | Copia pública del backend. **Espejo, no fuente.** Instrucciones de instalación adentro. |
| `gas/appsscript.json` | Lleva `webapp: {executeAs: USER_DEPLOYING, access: ANYONE_ANONYMOUS}` — sin eso, cada versión nueva nacía cerrada y el /exec daba 404 ([[sala-dos-editores]]). |
| `datos/manifiesto.json` | **Respaldo espejo**: el relevo lo reescribe en cada corrida con sólo lo pendiente y las marcas horneadas. La Sala cae aquí si el Sheet no contesta. |
| `datos/tiras/<pid>.json` | La tira completa de una pieza (dice/ve/entiende, estado y nota por lámina). |
| `datos/piezas.json` · `progreso.json` · `maquinas.json` · `metricas.json` · `expedientes/*.json` | Estado vivo que publica la Mac: etapa de cada pieza, avance con «vuelve en ~X», semáforo de centinelas, números de las publicaciones, un expediente por pieza. |
| `laminas/<slug>/L*.png` + `.jpg` · `muestras/` · `video/` | Las láminas (el `.jpg` ligero es para la carta, el `.png` para zoom y publicación) y las escenas/voces de «Ver lo que ya salió». |
| ~~`index-v1.html`, `index-v2.html`, `nueva.html`~~ | **Retiradas del sitio el 8-sep-2026.** Seguían publicadas con su propia URL, en el mismo origen y compartiendo `localStorage` con la Sala buena: si un editor ya autenticado abría una por error, ese código viejo mandaba POSTs reales al backend de producción. Viven en el historial de git, que es donde deben vivir (`git show <commit>^:index-v1.html`). |

## El ciclo en la nube (21-sep-2026, ampliado el mismo día)

**23-sep · YA NO HAY MAC.** Alejandro ya no cuenta con la Mac: todo corre en la nube. Donde este
documento (o `docs/`) mencione `~/yod_audit/`, `~/.sala_gas*` o `launchd`, es historia; su
equivalente vivo está en esta tabla y en `nube/README.md` («Rotar la clave del agente sin Mac»).
Nada nuevo puede depender de la Mac.

| Lo que hacía la Mac | Dónde vive ahora |
|---|---|
| cosechar chinches de la Sala (`encargos.py` + `/sala`) | `sala-chinches.yml` → issues 📌 (cada hora) |
| guion y lámina 1 de las ideas elegidas, semillero de ideas | `sala-arranque.yml` (5:50 Hmo) |
| montar la mesa del día | `sala-mesa.yml` |
| escena/voz/corte y subir a Drive | `sala-ejecutor.yml` + despertador (Productor y puente) · Drive en **unidad compartida** |
| guardar la clave del agente (`~/.sala_gas_claves.json`) | secret `SALA_CLAVE_AGENTE` + fila `clave_agente` de la hoja CONFIG |
| `sala_verificar.py` (recorrido de botones) | pendiente de portar: hoy `nube/verificar.py` + Playwright a mano |

`~/yod_audit/` ya no es la única casa del ciclo. La orquestación diaria —cosechar el día,
rehacer el respaldo espejo, abrir compuertas, encolar, y ahora también EJECUTAR lo que no
necesita GPU— corre en **GitHub Actions**, contra el mismo `/exec` y el mismo Drive de
siempre. Manual de arranque y de prueba: `nube/README.md`.

| Antes (Mac + launchd) | Ahora (Actions) |
|---|---|
| `sala_relevo_diario.py`, 6/9/12/15/18 h | `.github/workflows/sala-relevo.yml` |
| `sala_productor.py --planear`, cada 1 200 s | `.github/workflows/sala-productor.yml`, cada hora |
| escena/voz/corte, siempre en la Mac | `.github/workflows/sala-ejecutor.yml`, cada 2 h (seguro: `nube_ejecuta_etapas` vacía) |
| subir a Drive, siempre desde la Mac | `nube/sala_drive.py` (cuenta de servicio) — la Mac lo sigue haciendo también |
| semáforo de centinelas de `launchd` | `.github/workflows/sala-maquinas.yml` (lee la API de Actions) |
| hook `pre-push` del sello | `nube/verificar.py`, exigido en cada push y cada PR |
| (no existía) | `.github/workflows/publicar.yml`: push a `main` → verificar → Pages |

**Pages que no termina (10-nov-2026, desde las 04:08Z):** GitHub se queda en «syncing_files» y corta el
despliegue a los 10 minutos; `deploy-pages` no acepta esperar más (el tope de 10 minutos es suyo). Pasó
con dos commits distintos (98c6df1 y ce19f40) y con paquetes iguales al último que sí salió (2 258
archivos, 856 MiB), así que no es el contenido; antes un commit nuevo tardaba de 73 a 96 s. Después de
un corte, relanzar ese mismo commit se queda sin estado: no sirve. Las publicaciones de los robots lo
reintentan solas. El sitio pesa 856 MiB y GitHub recomienda no pasar de 1 GB: si no se compone, la
salida es achicar el sitio (sacar videos e imágenes pesadas de Pages) o pedir ayuda a GitHub; lo decide
Dirección. **13-nov-2026:** las publicaciones vuelven a salir bien (todas las de ese día en verde); si
regresa el atasco, esta nota sigue valiendo.

Cinco cosas que no cambian y que conviene tener presentes al tocar esto:

- **La nube entra como `agente` y punto.** `nube/sala_cliente.py` se niega a mandar
  `accion:'decidir'` **antes de la red**, y `verificar.py` lo comprueba con un `ast` en cada
  push. Decidir es de los editores (INVIOLABLE 3).
- **Las llaves viven en secrets de Actions**, nunca en el repo, y ningún workflow que se
  dispare en `pull_request` las recibe. Eso también es una prueba, no una costumbre.
- **La identidad de una lámina es su catálogo, no su nombre de archivo**
  (`nube/sala_catalogo.py`, invariante 29). Un candado en `verificar.py` exige que toda
  función `huella_*`/`identidad_*` de `nube/` pase por el catálogo antes de caer a un hash de
  archivo — es el defecto real que tenía la primera versión de esto, ya corregido.
- **La nube SÍ ejecuta escena (wan_hf), voz (Kokoro/Gemini) y corte (ffmpeg)** — son API o
  CPU, no GPU. Lo que sigue siendo sólo de la Mac es lo que de verdad necesita GPU local:
  `mflux` (imagen) y `ltx_local` (respaldo de escena). El seguro de la invariante 54 sigue
  intacto: `nube_ejecuta_etapas` nace vacía; sin encenderla a mano, nada se ejecuta.
- **Los crons de Actions se retrasan y se apagan solos** a los 60 días sin actividad en el
  repo. Los commits del ciclo lo mantienen despierto; el semáforo lo delata si no.

Lo que sigue siendo sólo de la Mac: `mflux`/`ltx_local` (necesitan GPU local de verdad), el
publicador de láminas, y `progreso.json` / `piezas.json` / `metricas.json`, que se arman de
archivos locales y de las métricas de Instagram.

**Fuera del repo (`~/yod_audit/`):** `sala_publicar.py` (sube láminas/video, monta propuestas),
`sala_relevo_diario.py` (el relevo), `maquinas.py`, `progreso.py`, `encargos.py`. Centinelas
launchd verificados el 4-sep: `mx.yodesarrollo.relevo` (6, 9, 12, 15 y 18 h),
`mx.yodesarrollo.maquinas` (cada 1,800 s con `RunAtLoad`), `mx.yodesarrollo.sala`.

## Arquitectura de datos

El **Sheet manda**. El repo es superficie y respaldo.

```
Mac (~/yod_audit)                    Apps Script /exec (el Sheet)      La Sala (GitHub Pages)
sala_publicar.py ─ láminas/video ───────────────────────────────────▶ repo (imágenes, tiras)
                 ─ accion:proponer ────▶ pestaña PROPUESTAS
                 ─ accion:produccion ──▶ PRODUCCION + BITACORA
sala_relevo_diario.py ─ pendientes ───▶ PROPUESTAS (día vivo)
                      └─ respaldo espejo ──────────────────────────▶ datos/manifiesto.json

                        GET ?recurso=dia&clave=… ─────────────────▶ index.html (traer(): 3 intentos / 12 s)
                        (si no contesta) ─────────────────────────▶ datos/manifiesto.json (el respaldo espejo)

editor (Alejandro / Sayri) ─ accion:decidir ─▶ DECISIONES ── el GAS fusiona POR PIEZA: por editor manda el sobre
                                                             más reciente que mencione esa pieza (fusionDia_, v44).
                                                             **El «no» manda.**
GAS ─ trigger diario 7:00 (TZ America/Hermosillo) ─ correo con la liga ─▶ direccion@aurumarquitectos.com
```

- **/exec en vivo:** `https://script.google.com/macros/s/AKfycbx61UWsEYCL_dHzi0JrUv3GuAUFSDWW4iCmlNmbDDvWBIYY4Hhqkf6sYmt4d8UGIlk7MA/exec`
  (`GAS_DEF`, en `index.html`). **La dirección no es secreta; sin clave no entrega nada** —
  comprobado con curl el 4-sep: HTTP 200 con cuerpo `{"error":"clave incorrecta"}`.
- **Pestañas que crea `instalar()`** (el mapa `PESTANAS` de `gas/Code.gs`): CONFIG · PROPUESTAS · DECISIONES ·
  PARRILLA · CONTROL · PRODUCCION · BITACORA.
- **Acciones que acepta la copia del repo** (`grep "d.accion === " gas/Code.gs`, 4-sep): `sembrar_editores`,
  `entrada`, `decidir`, `parrilla_decision`, `proponer`, `parrilla`, `produccion`. Los botones
  «Mandar retro» y «Pedir /sala» reusan `produccion`
  **a propósito**, para no republicar el Apps Script ([[sala-maquinas-franja]]).
- **⚠️ EL REPO ES ESPEJO.** Para subir código: `clasp push` → *Manage deployments* → lápiz → **New
  version** → Deploy (la URL no cambia). `clasp create-deployment`/`update-deployment` rompen la
  entrada web. Hay ~40 s de propagación con 404: verificar con varios curl antes de cantar
  victoria. Y para POST al GAS desde la Mac, **`curl -L`**: `urllib` dio 404 una vez.

### El puente ORIGEN_VIEJO (la mudanza de dominio)

El navegador guarda la sesión **por dominio**. Al mudarse de `alexpueblag.github.io` a
`yodesarrollomx.github.io` el editor llegaba SIN llave y la Sala se quedaba en «buscando el
Sheet…». Arreglado por dos lados: (1) el **cascarón viejo** (verificado con curl 4-sep) lee su
propio `sala_gas`/`sala_clave`/`sala_rol` de localStorage y los manda en el `#hash` al dominio
nuevo antes de redirigir; (2) la Sala nueva declara `ORIGEN_VIEJO` (constante en `index.html`) y pinta
**«Recuperar mi entrada»** → `<ORIGEN_VIEJO>#puente=1`, que fuerza ese viaje.

**Una sola llave (3-sep):** si no hay `sala_clave` propia, vale la credencial del YOD OS
(`pyod_clave_v1`, mismo origen). **No se copia: se lee viva**, para que siga valiendo cuando el
Portero la renueve (commit `a026510`). Llaves en localStorage: `sala_gas`, `sala_clave`, `sala_rol`,
`sala_cola` (envíos pendientes), `sala2-<fecha>` (borrador del día).

## Decisiones

- **2026-08-01 · Alejandro + panel (Duolingo/Lingokids/Editor/Ingeniero)** — el ritual: UMBRAL →
  TURNO (una decisión por pantalla) → FIRMA → CIERRE → LA MESA. Porqué: tenía que caber en pocos
  taps; medido en 12 (límite 25).
- **2026-08-04 · conectada al Sheet** («Sala de Edición · YOD», Gmail personal). Porqué: ese día
  Alejandro revisó, su revisión quedó atrapada en el navegador y el día amaneció como si no hubiera
  decidido.
- **2026-08-05 · Alejandro (reclamo justo)** — nace el **registro de peticiones**: toda nota suya
  que pida un cambio al sistema se rastrea y no se cierra sin evidencia verificable.
- **2026-08-28 · Alejandro** — franja «Las máquinas» dentro de la misma Sala: «así puedo editar
  desde ahí o mandar retro y hacer /sala directamente».
- **2026-08-29 · respaldo espejo** — la Sala servía tarjetas viejas porque caía al manifiesto
  congelado; ahora el relevo lo reescribe cada corrida. Porqué: los arreglos «no llegaban».
- **2026-09-02 · Alejandro (desde el iPhone)** — un **borrador más nuevo que el Sheet manda**: no
  se filtra, no se canda, se restaura y sube solo. Porqué: sus 4 respuestas de las 14:00 casi se
  pierden contra un envío del Sheet de las 08:04 del mismo día.
- **2026-09-03 · Alejandro** — *«los dos somos editores… contempla ambas y cumple los criterios de
  ambos»*: GAS **v16** fusiona el último envío de cada uno, **el «no» manda**, notas firmadas. La
  marca del OTRO editor **no canda** tu carta (llega con franja azul).
- **2026-09-03 · Sala 3.0 «tres puertas»** (commit `c09b2c6`) tras la auditoría UX de la demo a
  Sayri: un solo orden, retorno consistente, solo-lectura honesta, textos en llano.
- **2026-09-04 · una sola llave** (commits `891215b` → `a026510`, los dos del 4-sep según `git log`):
  la credencial del YOD OS vale en la Sala.
- ~~El repo se migra a la cuenta de usuario `yodesarrollo`.~~ **OBSOLETO desde 2026-08-27:**
  `sala-edicion` se transfiere a la organización **`yodesarrollomx`**. Ya está hecho (remote:
  `github.com/yodesarrollomx/sala-edicion.git`).
- ~~`tableros.yodesarrollo.mx/sala-edicion/` es la casa canónica.~~ **NO todavía (4-sep-2026):**
  el DNS no existe. La casa que responde es `yodesarrollomx.github.io/sala-edicion/`.

## Por confirmar (no afirmar sin preguntar)

- **¿Qué tanto va atrás la copia del repo?** Lo comprobado el 4-sep: `entrada` **sí está** en
  `gas/Code.gs`, y `canje_os` **no falta**: se retiró a propósito el 4-sep porque entregaba una llave
  permanente a cualquier sesión (lo dice el comentario que quedó en su lugar). Lo que sí se ve viejo
  es la cabecera («v3, espec de la mesa 1-ago») frente al `version:` que la respuesta manda hoy,
  `una-sola-llave-2026-09-03`. **Pregunta: ¿bajamos la copia pública del editor para comparar función
  por función, o basta con corregir la cabecera?**
- **El id del Sheet «Sala de Edición · YOD»** no está en el repo (correcto: es privado); vive en el
  Gmail personal según memoria, no verificable desde aquí. Y **la rama local `dominio-propio`**
  existe sin remoto: ¿sigue viva o se borra?

## Pendientes

| Tema | Dueño | Evidencia para darlo por cerrado |
|---|---|---|
| DNS de `tableros.yodesarrollo.mx` | Alejandro (con Miguel Reina / cPanel) | `curl -I https://tableros.yodesarrollo.mx/sala-edicion/` → 200 (hoy `000`). Al cortar: cambiar la constante `PORTAL` de `gas/Code.gs` **a mano en el editor** y la liga de `sala_publicar.py`. |
| Bajar la copia pública del .gs desplegado al repo | Claude / agente | `diff` del contenido del editor contra `gas/Code.gs` sin diferencias de funciones. (No se sabe qué falta: al 4-sep el repo ya trae `entrada`, y `canje_os` está retirado a propósito.) |
| `~/yod_audit/sala_publicar.py.nuevo` está **desactualizado**, no adelantado | Claude / agente | Le faltan `origen`, `tira` y el .jpg ligero que sí trae el vivo (`diff` 4-sep). O se regenera o se borra. |
| `gas/appsscript.json` declara `timeZone: America/New_York` mientras la constante `TZ` de `Code.gs` usa `America/Hermosillo` | Alejandro decide (tocarlo obliga a redesplegar) | Ver si algún cálculo de fecha se corre; si no, dejarlo documentado y no moverlo. |
