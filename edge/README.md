# YOD Embudo Edge (Cloudflare Worker)

Capa rápida en Cloudflare Workers para `#/embudo` de YOD OS:

- **Lectura rápida (`GET /snapshot`):** entrega en milisegundos desde Cloudflare KV la foto unificada (`dia`, `expedientes`, `medios`, `embudo`, `marketing`, `auto_ppp`, `updated_at`, `source_status`).
- **Seguridad fail-closed:** exige token por cabecera `Authorization: Bearer`, valida sesión en el Portero (`rol = admin` o tablero `*` / `MK`) y aplica CORS estricto sólo para `https://yodesarrollomx.github.io`, `https://tableros.yodesarrollo.mx` y `https://yod-portal.pages.dev`. Nunca guarda tokens en claro en KV.
- **Acciones protegidas (`POST /accion`):** revalida siempre en vivo contra el Portero, aplica esquema explícito de campos por acción (`decidir`, `produccion`, `expediente` limitado a `pieza = 'salida:plan'`), fija `quien` desde la identidad del Portero, rechaza `vista`/`lector` con HTTP 403 y actualiza KV en segundo plano al terminar.
- **Refresco automático cada 5 minutos (`scheduled`):** aplica la regla **«No contestó nunca es no hay nada»** — si Google falla o tarda, conserva el último dato bueno sin pisarlo con ceros ni listas vacías.

---

## Despliegue en 3 pasos (para Alejandro)

### Paso 1 — Crear el almacén KV y pegar su ID
1. Entra a tu panel de Cloudflare → **Storage & Databases** → **KV** → **Create a namespace**.
2. Ponle de nombre `EMBUDO_KV` y copia el **Namespace ID** que aparece en la lista.
3. Abre `wrangler.toml` y sustituye `REEMPLAZAR_CON_ID_KV_EMBUDO` por ese ID.
4. En el mismo `wrangler.toml`, sustituye `REEMPLAZAR_CON_URL_PORTERO` por la URL `/exec` pública del Portero (o cárgala como secret en el Paso 2).

### Paso 2 — Cargar los secrets (sin guardarlos en el código)
**En Cloudflare** (panel del Worker `yod-embudo-edge` → **Settings → Variables and Secrets → Add Secret**, o con `npx wrangler secret put <NOMBRE>`):
- `SALA_GAS_EXEC`: URL `/exec` de la Sala de Edición.
- `SALA_CLAVE_AGENTE`: clave de lectura del agente para `dia` y `expedientes`.
- `AURUM_BOARD_GAS`: URL `/exec` del CRM (`aurum-board`).
- `AURUM_BOARD_KEY`: llave de lectura para `recurso=board` (opcional; si falta, el resto sigue funcionando).
- `PORTERO_URL` (opcional si ya la pusiste en `wrangler.toml`) y `PORTERO_BACKUP_URL` (opcional, respaldo del Portero).

**En GitHub** (repositorio → **Settings → Secrets and variables → Actions → New repository secret**):
- `CLOUDFLARE_API_TOKEN`: token de Cloudflare con permisos de **Workers Scripts: Edit** y **Workers KV Storage: Edit**.
- `CLOUDFLARE_ACCOUNT_ID`: ID de tu cuenta de Cloudflare.

### Paso 3 — Desplegar en 1 clic
1. Copia `deploy-worker.yml` a `.github/workflows/deploy-worker.yml` en el repositorio.
2. Entra a la pestaña **Actions** en GitHub → selecciona **Deploy YOD Embudo Edge** → clic en **Run workflow**.
3. El flujo verifica automáticamente que el token de Cloudflare esté activo y tenga acceso efectivo a Workers y KV, corre todas las pruebas unitarias y despliega el Worker.
4. Al terminar, abre `https://yod-embudo-edge.<tu-subdominio>.workers.dev/health` y confirma que responda:
   ```json
   {"ok":true,"service":"yod-embudo-edge","version":"1.0.0"}
   ```

---

## Pruebas locales

```bash
nice -n 19 ionice -c3 node --test tests/worker.test.cjs
```
