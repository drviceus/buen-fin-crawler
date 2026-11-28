"""Quotes use a single settlement currency and explicit per-unit costs."""
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


def number(value):
    if isinstance(value, bool):
        raise ValueError("Importe inválido.")
    try:
        n = Decimal(str(value))
    except InvalidOperation:
        raise ValueError("Importe inválido.") from None
    if not n.is_finite() or not 0 <= n <= 10**12 or n.as_tuple().exponent < -8:
        raise ValueError("Importe fuera de rango.")
    return n


def money(n):
    return str(n.quantize(Decimal(".01"), rounding=ROUND_HALF_UP))


def quote(offer, costs, rates):
    currency = offer.get("moneda")
    fields = ("precio", "envio", "impuestos", "comision", "consolidacion")
    parts = {k: offer.get(k) for k in fields}
    parts.update({k: v for k, v in costs.items() if k in fields[1:]})
    if "paquete" in costs:
        if "consolidacion" in costs:
            raise ValueError("Indica paquete o consolidación por unidad.")
        package = costs["paquete"]
        share, total = number(package["peso_unidad"]), number(package["peso_total"])
        if total <= 0 or not 0 < share <= total:
            raise ValueError("Peso de consolidación inválido.")
        parts["consolidacion"] = number(package["importe"]) * share / total
    missing = [k for k, v in parts.items() if v is None]
    fx = None
    fx_date = None
    if currency == "MXN":
        fx = Decimal(1)
    elif currency in rates:
        entry = rates[currency]
        fx = number(entry["mxn_por_unidad"])
        fx_date = date.fromisoformat(entry["fecha"])
        if fx <= 0 or fx_date > date.today():
            raise ValueError("Tipo de cambio inválido.")
    if fx is None:
        missing.append("tipo_de_cambio")
    out = {"moneda": currency, "faltantes": missing, "total_mxn": None, "condicional_mxn": None,
           "tipo_de_cambio": str(fx) if fx is not None else None, "fecha_cambio": str(fx_date) if fx_date else None}
    if missing:
        return out
    base = sum(Decimal(str(x)) for x in parts.values())
    discount = number(costs.get("descuento", 0))
    coupon = number(costs.get("cupon_condicional", 0))
    if discount + coupon > number(parts["precio"]):
        raise ValueError("Los descuentos exceden el precio.")
    out["total_mxn"] = money((base - discount) * fx)
    if coupon:
        if not costs.get("condicion"):
            raise ValueError("Falta la condición de la promoción.")
        out.update(condicional_mxn=money((base - discount - coupon) * fx), condicion=costs["condicion"])
    return out

