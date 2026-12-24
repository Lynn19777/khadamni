"""Reference data shared by the whole application."""
from django.utils.translation import gettext_lazy as _

# The 24 governorates of Tunisia
GOVERNORATES = [
    "Ariana", "Béja", "Ben Arous", "Bizerte", "Gabès", "Gafsa", "Jendouba",
    "Kairouan", "Kasserine", "Kébili", "Le Kef", "Mahdia", "La Manouba",
    "Médenine", "Monastir", "Nabeul", "Sfax", "Sidi Bouzid", "Siliana",
    "Sousse", "Tataouine", "Tozeur", "Tunis", "Zaghouan",
]
GOVERNORATE_CHOICES = [(g, g) for g in GOVERNORATES]

# A few cities per governorate, offered as suggestions in the forms
CITIES = {
    "Ariana": ["Ariana", "La Soukra", "Raoued", "Ettadhamen", "Mnihla"],
    "Ben Arous": ["Ben Arous", "Ezzahra", "Hammam Lif", "Radès", "Mégrine", "El Mourouj"],
    "Tunis": ["Tunis", "La Marsa", "Le Bardo", "Carthage", "La Goulette", "El Menzah", "Lac 2"],
    "La Manouba": ["Manouba", "Den Den", "Douar Hicher", "Oued Ellil"],
    "Nabeul": ["Nabeul", "Hammamet", "Kélibia", "Korba", "Dar Chaabane"],
    "Sousse": ["Sousse", "Hammam Sousse", "Msaken", "Akouda", "Kalâa Kebira"],
    "Monastir": ["Monastir", "Ksar Hellal", "Moknine", "Jemmal", "Sahline"],
    "Mahdia": ["Mahdia", "El Jem", "Ksour Essef", "Chebba"],
    "Sfax": ["Sfax", "Sakiet Ezzit", "Sakiet Eddaier", "El Ain", "Thyna"],
    "Kairouan": ["Kairouan", "Haffouz", "Sbikha"],
    "Bizerte": ["Bizerte", "Menzel Bourguiba", "Mateur", "Ras Jebel"],
    "Gabès": ["Gabès", "El Hamma", "Mareth"],
    "Médenine": ["Médenine", "Djerba Houmt Souk", "Zarzis"],
}
ALL_CITIES = sorted({c for cities in CITIES.values() for c in cities})

# Line icons drawn for each trade (static/img/trades/<key>.svg)
TRADE_ICON_CHOICES = [
    ("carpenter", _("Carpentry")),
    ("electrician", _("Electricity")),
    ("mechanic", _("Mechanics")),
    ("welder", _("Welding")),
    ("ironworker", _("Ironwork")),
    ("decorator", _("Decoration")),
    ("plumber", _("Plumbing")),
    ("painter", _("Painting")),
    ("glazier", _("Glazing")),
    ("tiler", _("Tiling")),
    ("builder", _("Masonry")),
    ("hvac", _("Air conditioning")),
    ("locksmith", _("Locks")),
    ("generic", _("Other")),
]
