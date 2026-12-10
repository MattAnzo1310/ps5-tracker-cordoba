# Tracker de ofertas PS5 · Córdoba

Busca cada hora consolas PS5 en tiendas que envían a Córdoba, guarda el historial
de precios y avisa por Telegram (y WhatsApp, opcional) cuando aparece una oferta.
La página en `docs/` muestra precios actuales, historial y avisos.

**Foco:** PS5 Slim Digital. La Pro solo avisa si está muy barata (15% bajo el
promedio o bajo tu tope). La Slim con lectora se muestra pero no avisa.

## Fuentes

| Fuente | Estado |
|---|---|
| Frávega, Cetrogar, Naldo, On City | ✅ Funcionando (API pública de VTEX) |
| Mercado Libre (Córdoba, nuevas y usadas) | ⏸️ Escrito, desactivado: necesita credenciales de la API oficial |
| Tiendas locales de Córdoba | 🔜 Pendiente: falta la lista de tiendas |
| Facebook Marketplace | 🔜 Fase 2 |

Musimundo está "en mantenimiento" y no tiene API, por eso no figura.

## Cuándo avisa (`config.json`)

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

### Mercado Libre (cuando lo activemos)

Mercado Libre bloquea el scraping desde servidores, así que hay que usar su API:
crear una app en <https://developers.mercadolibre.com.ar>, autorizarla con tu cuenta
para obtener un refresh token y guardar `ML_CLIENT_ID`, `ML_CLIENT_SECRET` y
`ML_REFRESH_TOKEN`. Después, `"enabled": true` en `config.json`.

## Uso local

```bash
python -m tracker.main --dry-run   # busca y muestra, sin guardar ni avisar
python -m tracker.main             # corrida real
python -m unittest discover -s tests -t .
cd docs && python -m http.server   # ver la página en http://localhost:8000
```

Solo usa la biblioteca estándar de Python 3.10+.
