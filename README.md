# Tracker de ofertas PS5 · Córdoba

Busca cada hora consolas PS5 en tiendas que envían a Córdoba, guarda el historial
de precios y avisa por Telegram (y WhatsApp, opcional) cuando aparece una oferta.
La página en `docs/` muestra precios actuales, historial y avisos.

**Foco:** PS5 Slim Digital. La Pro solo avisa si está muy barata (15% bajo el
promedio o bajo tu tope). La Slim con lectora se muestra pero no avisa.

## Fuentes

| Fuente | Estado |
|---|---|
| Cetrogar, Naldo, On City, Sony Store, Carrefour, Jumbo, Vstore | ✅ Funcionando (API pública de VTEX, con envío/retiro verificado para el CP) |
| Locales de Córdoba: Córdoba Digital, Gorila Games, Space Gamer | ✅ Funcionando (datos de producto schema.org de la página; retiro en el local) |
| Tiendas gamer online: Soy Gamer, Game Center | ✅ Funcionando (schema.org; envío a todo el país según la tienda, sin verificar el CP) |
| CBaFederal (Nueva Córdoba y Carlos Paz), Notebooks Cba | ✅ Funcionando (API pública de WooCommerce; retiro en el local) |
| Megatone | ✅ Funcionando (listado de consolas; envío según el vendedor del marketplace) |
| Frávega | ❌ Rechaza las conexiones desde GitHub Actions (403): se revisa a mano |
| Mercado Libre (Córdoba, nuevas y usadas) | ⏸️ Listo, falta crear la app y cargar las credenciales (ver abajo) |
| Tienda BNA, Tienda Bancor, Hendel | ❌ Bloquean bots o lo prohíben en robots.txt: no se usan |
| iClub (Villa Allende) | ❌ No respondió en las pruebas |
| Garbarino | ❌ Su tienda online no existe más (el dominio no resuelve) |
| GameTech (Carlos Paz) | ⚠️ Tiene tienda online, pero sin consolas publicadas |
| Warrecord (Alta Gracia, usadas), Airport | ⚠️ Tienen PS5 pero sin precio publicado ("consultar") |
| Facebook Marketplace | 🔜 Fase 2 |

Musimundo está "en mantenimiento" y no tiene API, por eso no figura.

Para sumar otra tienda, alcanza con agregarla en `sources.tiendas.stores` de
`config.json`: las hechas con Tiendanube y similares, con la URL de su categoría o
búsqueda de PS5; las de WordPress/WooCommerce, con `"tipo": "woocommerce"` y la URL
base de la tienda. Las reacondicionadas y outlet se toman como usadas.

**Frávega rechaza (403) las conexiones desde los servidores de GitHub Actions.**
Cuando una tienda no responde, sus ofertas quedan con los últimos datos (no se dan
de baja) y la página y el resumen lo indican.

### Solo lo que se puede comprar desde Córdoba

El stock que muestra el catálogo no es confiable (en Frávega muchas publicaciones
dicen tener stock pero no se pueden comprar). Por eso cada oferta se verifica
**simulando el checkout con el código postal de `config.json`** (`5000` por defecto):

- Si la tienda responde "sin inventario" o no hay forma de recibirla, se descarta.
- Se guardan las opciones reales: **retiro** en sucursales o puntos de la provincia
  de Córdoba (On City, Naldo, Frávega) y **envío a domicilio** con su costo y demora.
- Si la tienda falla al verificar, la oferta aparece como "Sin verificar para
  Córdoba", no cuenta para el promedio y no genera avisos.

Si vivís en el interior, cambiá `postal_code` por el tuyo.

## Cuándo te escribe el bot (`config.json` → `avisos`)

El bot solo escribe por lo que vale la pena:

| Nivel | Reglas | Cómo llega |
|---|---|---|
| 🚨 Urgente | `presupuesto`, `tope` | Telegram **con sonido** (y WhatsApp si está configurado) |
| 🔕 Silencioso | `cerca` (hasta `cerca_pct`% arriba del presupuesto) | Telegram **sin sonido** |
| 📋 Solo página | `promedio`, `baja`, `cuotas`, `usada` | No se manda; queda en "Últimos avisos" |

Cada oferta avisa una sola vez por precio: si vuelve a bajar, avisa de nuevo.

## Resumen

Cada `resumen.cada_dias` días (3), en la primera corrida después de las `resumen.hora`
(10 h), llega un resumen **sin sonido**: dólar, la más barata de cada modelo, cuánto le
falta para el presupuesto, tiendas que no respondieron y cantidad de avisos.
Para mandarlo ya: Actions → Run workflow → acción **resumen ahora**.

## Reglas (`config.json`)

- **presupuesto** — el precio, pasado a dólares con el **blue venta** de
  [DolarApi](https://dolarapi.com), es de `presupuesto.usd_max` (US$ 900) o menos.
  Si además es de `usd_disponible` (US$ 800) o menos, el aviso lo dice.
  La cotización se actualiza en cada corrida; si la API falla, se usa la última.

- **tope** — el precio baja de `max_price` del modelo (todavía sin definir).
- **promedio** — está `below_avg_pct`% por debajo del promedio de las medianas
  diarias de los últimos `avg_window_days` días.
- **baja** — una publicación que ya seguíamos bajó al menos `price_drop_pct`%.
- **cuotas** — tiene `csi_min_cuotas` o más cuotas sin interés y no está por encima del promedio.
- **usada** — usada con hasta `used.max_months` meses de uso (o sin dato, para revisar
  a mano) y al menos `used.min_discount_pct`% más barata que una nueva.

Avisa una sola vez por oferta, regla y precio. En la primera corrida no manda nada:
solo arma la base.

## Puesta en marcha

1. Crear un repo en GitHub y subir este proyecto.
2. **Pages:** Settings → Pages → Source: *Deploy from a branch*, branch `main`, carpeta `/docs`.
3. **Telegram:**
   - Hablarle a [@BotFather](https://t.me/BotFather) → `/newbot` → copiar el token.
   - Mandarle cualquier mensaje a tu bot y abrir
     `https://api.telegram.org/bot<TOKEN>/getUpdates` para ver tu `chat.id`.
   - Guardar `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID` en
     Settings → Secrets and variables → Actions.
4. **WhatsApp (opcional, gratis):** seguir los pasos de [CallMeBot](https://www.callmebot.com/blog/free-api-whatsapp-messages/)
   para obtener tu apikey y guardar `CALLMEBOT_PHONE` (ej. `+5493511234567`) y `CALLMEBOT_APIKEY`.
5. Actions → *Buscar ofertas PS5* → **Run workflow** para la primera corrida.

### Mercado Libre

Mercado Libre bloquea el scraping, así que se usa su API oficial con una app propia.

1. Crear la app en <https://developers.mercadolibre.com.ar/devcenter> → *Crear aplicación*.
   - URI de redirect: `https://mattanzo1310.github.io/ps5-tracker-cordoba/`
   - Permisos: lectura y *offline access*. Sin tópicos ni notificaciones.
2. Guardar en los secrets del repo `ML_CLIENT_ID` (App ID) y `ML_CLIENT_SECRET` (Secret Key).
3. Actions → Run workflow → **mercado libre: probar**. Si termina en verde, listo.
4. Si la prueba dice que la búsqueda necesita autorización de tu cuenta:
   1. Crear un token de GitHub *fine-grained* solo para este repo, con permiso
      **Secrets: Read and write**, y guardarlo como secret `ML_SECRETS_PAT`
      (lo usa el workflow para guardar el token de ML, que cambia en cada uso).
   2. Abrir (con tu App ID):
      `https://auth.mercadolibre.com.ar/authorization?response_type=code&client_id=APP_ID&redirect_uri=https://mattanzo1310.github.io/ps5-tracker-cordoba/`
      y aceptar. Te lleva a la página con `?code=TG-...` en la dirección.
   3. En menos de 10 minutos: Run workflow → **mercado libre: canjear codigo**, pegando el `TG-...`.
   4. Volver a correr **mercado libre: probar**.

Sin credenciales, Mercado Libre se saltea sin romper nada.

## Uso local

```bash
python -m tracker.main --dry-run   # busca y muestra, sin guardar ni avisar
python -m tracker.main             # corrida real
python -m unittest discover -s tests -t .
cd docs && python -m http.server   # ver la página en http://localhost:8000
```

Solo usa la biblioteca estándar de Python 3.10+.
