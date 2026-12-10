"""Decide si una publicación es una consola PS5 y de qué modelo.

Las búsquedas devuelven muchos accesorios (covers, soportes, lectoras, Portal...).
Miramos solo la parte del título antes del primer "+", porque lo que viene
después suele ser lo que trae el bundle ("Consola PS5 Slim + Joystick").
"""
import re
import unicodedata

# Palabras que, en la parte principal del título, indican un accesorio.
EXCLUDE = [
    "cubierta", "cover", "carcasa", "tapa", "unidad", "lectora", "disc drive",
    "soporte", "base vertical", "base ", "portal", "reproductor", "mochila", "funda",
    "filtro", "red de", "antipolvo", "ventilador", "cooler", "hub", "cable",
    "cargador", "skin", "vinilo", "auricular", "headset", "razer", "volante",
    "compatible", "p/ consola", "para consola", "para ps5", "para playstation",
    "nintendo", "switch", "xbox", "ps4", "repuesto", "caja vacia",
]
# Accesorios que se reconocen por cómo empieza el título (en un bundle aparecen después).
EXCLUDE_START = ("joystick", "control", "mando", "dualsense", "juego", "game", "estacion")
CONSOLE_HINT = re.compile(r"\b(consola|playstation 5|playstation5|ps5)\b")
VARIANT_HINT = re.compile(r"\b(slim|pro|digital|dig|standard|estandar|estandard|hw|825 ?gb|1 ?tb|2 ?tb|cfi[- ]?\d+)\b")
BUNDLE_HINT = re.compile(r"\+|\bbundle\b|\bcon \d+ juegos?\b|\bastro\b|\bgt7\b|\bgran turismo\b|\bfc ?2\d\b|\bgta\b")

MODELS = ("slim_digital", "pro", "slim_standard", "standard")


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", text.lower()).strip()


def classify(title: str, category: str = "") -> str | None:
    """Devuelve el modelo (uno de MODELS) o None si no es una consola PS5."""
    n = normalize(title)
    main = n.split("+")[0] + " "
    cat = normalize(category)
    # Si la tienda nos da la categoría, tiene que ser de consolas (no juegos ni accesorios).
    if cat and ("consola" not in cat or "accesorio" in cat):
        return None
    if not CONSOLE_HINT.search(main) or not VARIANT_HINT.search(main):
        return None
    if main.startswith(EXCLUDE_START) or any(word in main for word in EXCLUDE):
        return None
    if re.search(r"\bpro\b", main):
        return "pro"
    if re.search(r"\b(digital|dig)\b", main):
        return "slim_digital"
    if "slim" in main or re.search(r"\b1 ?tb\b", main):
        return "slim_standard"
    return "standard"


def is_bundle(title: str) -> bool:
    return bool(BUNDLE_HINT.search(normalize(title)))


_NUM = {"un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5,
        "seis": 6, "siete": 7, "ocho": 8, "nueve": 9, "diez": 10, "once": 11, "doce": 12}


def months_of_use(text: str) -> int | None:
    """Intenta sacar los meses de uso de un título/descripción de una usada."""
    n = normalize(text)
    if re.search(r"\b(sin uso|sin usar|nueva sin abrir|cerrada|sellada)\b", n):
        return 0
    if "medio ano" in n:
        return 6
    num = r"(\d+|" + "|".join(_NUM) + r")"
    m = re.search(num + r"\s*mes(es)?", n)
    if m:
        return _to_int(m.group(1))
    m = re.search(num + r"\s*anos?\b", n)
    if m:
        return _to_int(m.group(1)) * 12
    return None


def _to_int(word: str) -> int:
    return int(word) if word.isdigit() else _NUM[word]
