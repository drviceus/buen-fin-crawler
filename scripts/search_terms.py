"""Deterministic query expansion and product identity evidence."""
import re
import unicodedata

# Each row supplies equivalent catalog vocabulary, ordered ES / EN / JA.
TERMS = (
    ("cartera", "wallet", "財布"), ("corbata", "tie", "ネクタイ"),
    ("punto", "knit", "ニット"), ("delgada", "skinny", "ナロー"),
    ("prenda", "clothing", "衣類"), ("japonesa", "Japanese", "和服"),
    ("usada", "used", "中古"), ("cierre completo", "full zip", "フルジップ"),
    ("sudadera", "hoodie", "パーカー"), ("lana merino", "merino wool", "メリノウール"),
    ("impresora", "printer", "プリンター"), ("kimono", "kimono", "着物"), ("masculino", "men", "男物"), ("tenis", "sneakers", "スニーカー"),
    ("reloj", "watch", "腕時計"), ("soporte de teléfono","phone mount","スマホホルダー"),
)
ALIASES = {"carteras":"cartera","billetera":"cartera","wallets":"wallet","corbatas":"corbata",
           "ties":"tie","tejida":"punto","tejidas":"punto","knitted":"knit","delgadas":"delgada",
           "estrecha":"delgada","slim":"delgada","prendas":"prenda","japonesas":"japonesa",
           "usadas":"usada","segunda mano":"usada","full zipper":"full zip","zip through":"full zip", "multifuncional":"impresora", "multifunction":"printer", "multifunctional":"printer", "masculina":"masculino"}
JP = {"amazon_jp","rakuten","yahoo_shopping","yahoo_auctions","yahoo_flea","mercari","rakuma","shinei","kakaku","seiko_jp"}
EN = {"otaa","tie_store","frederick_thomas","amazon_us","ebay","aliexpress","akeeni","nordstrom","shopify","independiente","buyee","zenmarket"}
FAMILIES = {"accesorio":r"phone mount|phone stand|soporte (?:de|para) (?:telefono|celular)|funda para|ケースのみ",
            "consumible":r"ink bottle|ink cartridge|botella de tinta|cartucho|tinta para|kit (?:de )?(?:[0-9]+ )?tintas?\b|\btintas? (?:gi[- ]?\d+|g\d+|(?:negra|magenta|cian|amarilla) (?:de )?\d+)|トナー|インクカートリッジ",
            "repuesto":r"replacement (?:for|part)|repuesto para|pieza de repuesto|交換用",
            "accesorio_textil":r"帯締め|帯留め|obijime|tie clip|alfiler de corbata",
            "compatible":r"compatible (?:con|with|para)"}


def fold(value):
    return "".join(c for c in unicodedata.normalize("NFKD",value.casefold()) if not unicodedata.combining(c))


def pattern(term):
    # A Latin reference cannot match the middle of a longer alphanumeric code.
    if term.isascii():
        return r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])"
    return re.escape(term)


def language(m):
    return "ja" if m in JP else "en" if m in EN else "es"


def translate(value, lang):
    index = {"es":0,"en":1,"ja":2}[lang]
    replacements = {fold(word): row[index] for row in TERMS for word in row}
    replacements.update({key:replacements[val] for key,val in ALIASES.items()})
    regex = "|".join(pattern(k) for k in sorted(replacements,key=len,reverse=True))
    translated = re.sub(regex,lambda m:replacements[m[0]],fold(value)).strip()
    if lang!="es":
        translated = re.sub(r"\b(?:de|para)\b"," ",translated)
        translated = re.sub(r"\btalla\b","size" if lang=="en" else "サイズ",translated)
    return " ".join(translated.split())


def queries(t, market=None):
    model, ref, brand = (t.get(k,"") for k in ("modelo","referencia","marca"))
    desc = " ".join(t[k] for k in ("descripcion","categoria","caracteristicas") if t.get(k))
    lang = language(market) if market else "es"
    if market == "independiente":
        lang = {"JP":"ja","MX":"es","US":"en"}.get(t.get("mercado"),lang)
    local = translate(desc,lang)
    primary = ref or model
    if market in {"akeeni","seiko_mx"} and not primary:
        # Manufacturers often index bare product names. Recover a distinctive
        # token in free text as well as in a structured model field.
        m = re.search(r"\b(XSTO|SRP[A-Z]?\d+[A-Z0-9]*)\b",desc,re.I)
        primary = m[1] if m else ""
    identity = " ".join(filter(None,(brand,model or ref)))
    leading = [primary,identity] if market in {"akeeni","seiko_mx"} else [identity,primary]
    phrases = [*leading, ref, local,
               " ".join(filter(None,(brand,local))), *t.get("alternativas",[])]
    if not market and desc:
        phrases += [desc, translate(desc,"en"), translate(desc,"ja")]
    # A brand alone is a useful last resort, never the first exploratory query.
    if not primary and local:
        phrases = [" ".join(filter(None,(brand,local))), local, *t.get("alternativas",[]), *phrases]
    if lang == "ja" and not primary:
        native = [q for q in t.get("alternativas",[]) if re.search(r"[\u3040-\u30ff\u3400-\u9fff]",q)]
        phrases = native + phrases
    if market == "independiente" and t.get("mercado") in {"MX","JP","US"}:
        country = {"MX":"México","JP":"日本","US":"USA"}[t["mercado"]]
        # Geographic context is only a search hint, not delivery evidence.
        phrases = [p+" "+country for p in phrases if p.strip()] + phrases
    return list(dict.fromkeys(s.strip() for s in phrases if s.strip()))



# Specialised storefronts cannot supply unrelated brands/categories. General
# marketplaces remain eligible; unknown intent is not silently excluded.
def market_relevant(target, market):
    rules = {
        "akeeni": (("akeeni",), r"\bxsto\b|\bwallet\b"),
        "seiko_mx": (("seiko",), r"\b(?:seiko|srp[a-z]?\d+|sbsa\d+|watch)\b"),
        "seiko_jp": (("seiko",), r"\b(?:seiko|srp[a-z]?\d+|sbsa\d+|watch)\b"),
        "canon_mx": (("canon",), r"\b(?:canon|printer|pixma|megatank|g\d{4})\b"),
        "otaa": (("otaa",), r"\b(?:tie|necktie|bow tie)\b"),
        "tie_store": (("the tie store","tie store"), r"\b(?:tie|necktie|bow tie)\b"),
        "frederick_thomas": (("frederick thomas",), r"\b(?:tie|necktie|bow tie)\b"),
    }
    if market not in rules:
        return True
    brands, regex = rules[market]
    brand = fold(target.get("marca", "")).strip()
    if brand:
        return brand in brands
    facts = translate(" ".join(target.get(k,"") for k in
                      ("modelo","referencia","descripcion","categoria","caracteristicas")), "en")
    return not facts or bool(re.search(regex, facts))


def classify(r,t):
    title = fold(r.get("titulo",""))
    facts = " ".join(str(r.get(k,"")) for k in ("titulo","marca","modelo","referencia","variante","categoria","caracteristicas","condicion"))
    evidence = translate(facts,"en")
    signals = []
    exact = False
    if re.search(r"\b(replica|imitacion|knockoff|counterfeit)\b|コピー品",title):
        signals.append("posible_imitacion")
    request = fold(" ".join(t.get(k,"") for k in ("modelo","referencia","descripcion","categoria","caracteristicas")))
    for kind,regex in FAMILIES.items():
        if re.search(regex,title) and not re.search(regex,request):
            signals += ["posible_accesorio", "tipo_"+kind]
            break
    if t.get("modelo"):
        wanted, actual = fold(t["modelo"]), fold(r.get("modelo",""))
        if actual and re.sub(r"[\s-]","",actual) == re.sub(r"[\s-]","",wanted):
            exact = True
        elif actual:
            signals.append("variante_por_confirmar" if actual.startswith((wanted+"_",wanted+"-")) else "modelo_distinto")
        elif re.search(pattern(wanted),title) or fold(r.get("referencia","")) == wanted:
            exact = True
        else:
            signals.append("modelo_pendiente")
    brand = fold(t.get("marca",""))
    actual = fold(r.get("marca",""))
    if brand and not (re.sub(r"\W","",actual) == re.sub(r"\W","",brand) or not actual and re.search(pattern(brand),title)):
        signals.append("marca_distinta" if actual else "marca_pendiente")
    for field in ("descripcion","categoria","caracteristicas","referencia"):
        if t.get(field):
            terms = translate(t[field],"en").split()
            if any(not re.search(pattern(w),evidence) for w in terms if w not in {"de","para","the","talla","size"}):
                # The first-party Seiko catalogue uses bare references as
                # titles. Infer only the known watch class, never a size,
                # material, suffix or other requested characteristic.
                trusted_watch = (field == "categoria" and terms == ["watch"]
                    and r.get("fuente") == "ficha_local" and r.get("comprobada") is True
                    and r.get("tienda") == "seiko_mx" and actual == brand == "seiko"
                    and exact and re.fullmatch(r"(?:srp[a-z]?\d+|sbsa\d+)[a-z0-9]*",fold(r.get("modelo","")))
                    and not any(x.startswith("tipo_") for x in signals))
                if not trusted_watch:
                    signals.append(field+"_pendiente")
    # For an accessory request a product with the same model can be relevant;
    # only an explicitly incompatible product class counts as a false positive.
    known_target = any(re.search(pattern(w),translate(request,"en")) for w in ("wallet","printer","watch","sneakers","tie","hoodie","clothing"))
    incompatible = known_target and any(s.startswith("tipo_") for s in signals) and not any(re.search(rx,request) for rx in FAMILIES.values())
    anchors = [translate(t.get(k,""),"en") for k in ("marca","modelo","referencia")]
    anchors = [w for w in anchors if w]
    if title and anchors and not any(re.search(pattern(w),evidence) for w in anchors):
        description = translate(" ".join(t.get(k,"") for k in ("categoria","descripcion")),"en").split()
        if not any(re.search(pattern(w),evidence) for w in description):
            signals.append("sin_indicios_de_identidad")
            incompatible = True
    return signals, exact, incompatible
