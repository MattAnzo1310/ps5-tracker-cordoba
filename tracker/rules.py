"""Reglas que deciden si una oferta merece un aviso."""


def money(v: int | float) -> str:
    return "$" + f"{v:,.0f}".replace(",", ".")


def evaluate(offer: dict, prev_price: int | None, ref: int | None,
             new_ref: int | None, cfg: dict) -> list[tuple[str, str]]:
    """Devuelve una lista de (regla, motivo) que la oferta cumple.

    ref     = precio de referencia del modelo (promedio de medianas recientes).
    new_ref = lo mismo pero de consolas nuevas, para comparar usadas.
    """
    if offer.get("verified") is False:  # no sabemos si llega a Córdoba: no avisamos
        return []
    mcfg = cfg["models"].get(offer["model"], {})
    price = offer["price"]
    hits: list[tuple[str, str]] = []

    if offer["condition"] == "used":
        ucfg = cfg["used"]
        months = offer.get("months_used")
        if months is not None and months > ucfg["max_months"]:
            return []
        if new_ref and price <= new_ref * (1 - ucfg["min_discount_pct"] / 100):
            pct = round(100 * (1 - price / new_ref))
            uso = f"{months} meses de uso" if months is not None else "uso sin especificar"
            hits.append(("usada", f"Usada ({uso}), {pct}% más barata que una nueva"))
        return hits

    if not mcfg.get("alert"):
        return []

    if mcfg.get("max_price") and price <= mcfg["max_price"]:
        hits.append(("tope", f"Por debajo de tu tope de {money(mcfg['max_price'])}"))

    if ref and price <= ref * (1 - mcfg.get("below_avg_pct", 10) / 100):
        pct = round(100 * (1 - price / ref))
        hits.append(("promedio", f"{pct}% bajo el promedio del mercado ({money(ref)})"))

    if prev_price and price <= prev_price * (1 - cfg["price_drop_pct"] / 100):
        hits.append(("baja", f"Bajó de {money(prev_price)} a {money(price)}"))

    if offer.get("csi", 1) >= cfg["csi_min_cuotas"] and ref and price <= ref:
        cuota = price / offer["csi"]
        hits.append(("cuotas", f"{offer['csi']} cuotas sin interés de {money(cuota)}"))

    return hits
