"""Linge : calcul des lots de blanchisserie à partir des départs.

Pour chaque départ de réservation, on calcule :

- le **linge sale** à récupérer (selon les voyageurs sortants) ;
- le **linge propre** à livrer pour la prochaine arrivée ;
- la **date de ramassage** possible (premier jour ouvré de la blanchisserie à
  partir du départ) ;
- la date **limite de notification** (N jours ouvrés avant le départ).

Module en Python pur, sans dépendance à Home Assistant : il se teste seul.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Callable

from .models import Booking

WEEKDAY_KEYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
WEEKDAY_INDEX = {key: index for index, key in enumerate(WEEKDAY_KEYS)}
MAX_SHIFT_DAYS = 31

JOURS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
MOIS = (
    "janvier", "février", "mars", "avril", "mai", "juin", "juillet",
    "août", "septembre", "octobre", "novembre", "décembre",
)


# --- Jours fériés -----------------------------------------------------------


def _easter(year: int) -> date:
    """Dimanche de Pâques (algorithme de Meeus / Butcher, calendrier grégorien)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7  # noqa: E741
    m = (a + 11 * h + 22 * l) // 451
    month, day = divmod(h + l - 7 * m + 114, 31)
    return date(year, month, day + 1)


def french_public_holidays(year: int) -> set[date]:
    """Les 11 jours fériés de France métropolitaine (hors Alsace-Moselle)."""
    easter = _easter(year)
    return {
        date(year, 1, 1),
        easter + timedelta(days=1),   # lundi de Pâques
        date(year, 5, 1),
        date(year, 5, 8),
        easter + timedelta(days=39),  # Ascension
        easter + timedelta(days=50),  # lundi de Pentecôte
        date(year, 7, 14),
        date(year, 8, 15),
        date(year, 11, 1),
        date(year, 11, 11),
        date(year, 12, 25),
    }


# --- Règles -----------------------------------------------------------------


@dataclass(slots=True)
class LinenRules:
    """Réglages du linge (globaux ou propres à un logement)."""

    enabled: bool = False
    workdays: frozenset[int] = field(default_factory=lambda: frozenset(range(5)))
    public_holidays: bool = True
    notice_days: int = 2
    beds_double: int = 2
    beds_single: int = 4
    bath_mats: int = 1
    signature: str = ""

    @property
    def capacity(self) -> int:
        return 2 * self.beds_double + self.beds_single

    @classmethod
    def from_options(
        cls, options: dict[str, Any], base: "LinenRules | None" = None
    ) -> "LinenRules":
        ref = base or cls()

        def _int(key: str, default: int, minimum: int = 0) -> int:
            try:
                return max(int(float(options.get(key, default))), minimum)
            except (TypeError, ValueError):
                return default

        raw_days = options.get("laundry_workdays")
        if raw_days:
            days = frozenset(
                WEEKDAY_INDEX[d] for d in raw_days if d in WEEKDAY_INDEX
            ) or ref.workdays
        else:
            days = ref.workdays

        signature = options.get("laundry_signature", ref.signature)
        return cls(
            enabled=bool(options.get("laundry_enabled", ref.enabled)),
            workdays=days,
            public_holidays=bool(
                options.get("laundry_public_holidays", ref.public_holidays)
            ),
            notice_days=_int("laundry_notice_days", ref.notice_days),
            beds_double=_int("laundry_beds_double", ref.beds_double),
            beds_single=_int("laundry_beds_single", ref.beds_single),
            bath_mats=_int("laundry_bath_mats", ref.bath_mats),
            signature=str(signature or ""),
        )

    # -- Calendrier de la blanchisserie --------------------------------------

    def is_laundry_day(self, day: date) -> bool:
        if day.weekday() not in self.workdays:
            return False
        if self.public_holidays and day in french_public_holidays(day.year):
            return False
        return True

    def next_laundry_day(self, day: date) -> date:
        """Le jour lui-même s'il est ouvré, sinon le suivant."""
        candidate = day
        for _ in range(MAX_SHIFT_DAYS):
            if self.is_laundry_day(candidate):
                return candidate
            candidate += timedelta(days=1)
        return day

    def laundry_days_before(self, day: date, count: int) -> date:
        """Recule de `count` jours ouvrés (le jour de départ n'est pas compté)."""
        candidate = day
        remaining = max(count, 0)
        guard = 0
        while remaining > 0 and guard < MAX_SHIFT_DAYS * 2:
            candidate -= timedelta(days=1)
            guard += 1
            if self.is_laundry_day(candidate):
                remaining -= 1
        return candidate


# --- Kits -------------------------------------------------------------------


@dataclass(slots=True)
class LinenKits:
    """Linge correspondant à un groupe de voyageurs."""

    guests: int
    adults: int
    children: int
    infants: int
    assumed: bool
    double: int
    single: int
    sofa: int
    towels_large: int
    towels_small: int
    bath_mats: int

    def as_dict(self) -> dict[str, Any]:
        return {
            "guests": self.guests,
            "adults": self.adults,
            "children": self.children,
            "infants": self.infants,
            "assumed": self.assumed,
            "beds_double": self.double,
            "beds_single": self.single,
            "sofa_bed": self.sofa,
            "towels_large": self.towels_large,
            "towels_small": self.towels_small,
            "bath_mats": self.bath_mats,
            "summary": self.summary,
        }

    @property
    def lines(self) -> list[str]:
        out: list[str] = []
        if self.double:
            out.append(f"{self.double} kit(s) lit double (parure + drap housse + taie de traversin)")
        if self.single:
            out.append(f"{self.single} kit(s) lit simple (parure + drap housse)")
        if self.sofa:
            out.append("1 parure pour le canapé convertible")
        if self.towels_large or self.towels_small:
            out.append(
                f"{self.towels_large} grande(s) et {self.towels_small} petite(s) serviette(s)"
            )
        if self.bath_mats:
            out.append(f"{self.bath_mats} tapis de bain")
        return out

    @property
    def summary(self) -> str:
        parts = [f"{self.double} double", f"{self.single} simple"]
        if self.sofa:
            parts.append("canapé")
        parts.append(f"{self.towels_large}+{self.towels_small} serv.")
        if self.bath_mats:
            parts.append(f"{self.bath_mats} tapis")
        return ", ".join(parts)


def bed_allocation(
    adults: int, children: int, beds_double: int, beds_single: int
) -> tuple[int, int, int]:
    """Répartit les voyageurs dans les lits : (doubles, simples, canapé).

    Règle retenue : les adultes vont par deux dans les lits doubles ; les
    enfants et l'adulte resté seul vont dans les lits simples ; le surplus
    déborde vers les lits doubles encore libres, puis vers le canapé.
    Une ou deux personnes : un seul lit double. Les bébés ne comptent pas
    (lit parapluie).
    """
    people = max(adults, 0) + max(children, 0)
    if people == 0:
        return 0, 0, 0
    if people <= 2 and beds_double:
        return 1, 0, 0
    doubles = min(beds_double, max(adults, 0) // 2)
    rest = people - 2 * doubles
    singles = min(beds_single, rest)
    rest -= singles
    extra = min(beds_double - doubles, (rest + 1) // 2)
    doubles += extra
    rest = max(0, rest - 2 * extra)
    return doubles, singles, 1 if rest > 0 else 0


def compute_kits(booking: Booking | None, rules: LinenRules) -> LinenKits | None:
    """Kits de linge pour une réservation (None si pas de réservation)."""
    if booking is None:
        return None
    adults = booking.adults or 0
    children = booking.children or 0
    infants = booking.infants or 0
    assumed = False
    if adults + children == 0:
        # Nombre de voyageurs inconnu : on prévoit la capacité maximale.
        adults, children, infants, assumed = rules.capacity, 0, 0, True
        doubles, singles, sofa = rules.beds_double, rules.beds_single, 0
    else:
        doubles, singles, sofa = bed_allocation(
            adults, children, rules.beds_double, rules.beds_single
        )
    guests = adults + children
    return LinenKits(
        guests=guests,
        adults=adults,
        children=children,
        infants=infants,
        assumed=assumed,
        double=doubles,
        single=singles,
        sofa=sofa,
        towels_large=guests,
        towels_small=guests,
        bath_mats=rules.bath_mats,
    )


# --- Lots -------------------------------------------------------------------


@dataclass(slots=True)
class LaundryRun:
    """Lot de blanchisserie déduit d'un départ."""

    uid: str
    property_id: str
    property_name: str
    booking_id: str
    departure: date
    pickup: date
    notify_by: date
    dirty: LinenKits
    next_booking_id: str | None
    next_arrival: date | None
    clean: LinenKits | None
    turnover: bool
    warnings: list[str] = field(default_factory=list)

    @property
    def fingerprint(self) -> str:
        """Empreinte des éléments utiles à la blanchisserie (détection des changements)."""
        clean = self.clean.summary if self.clean else "-"
        return "|".join(
            [
                self.departure.isoformat(),
                self.pickup.isoformat(),
                self.dirty.summary,
                self.next_arrival.isoformat() if self.next_arrival else "-",
                clean,
            ]
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "uid": self.uid,
            "property_id": self.property_id,
            "property_name": self.property_name,
            "booking_id": self.booking_id,
            "departure_date": self.departure.isoformat(),
            "pickup_date": self.pickup.isoformat(),
            "notify_by": self.notify_by.isoformat(),
            "dirty": self.dirty.as_dict(),
            "next_booking_id": self.next_booking_id,
            "next_arrival": self.next_arrival.isoformat() if self.next_arrival else None,
            "clean": self.clean.as_dict() if self.clean else None,
            "turnover": self.turnover,
            "warnings": list(self.warnings),
            "fingerprint": self.fingerprint,
        }


def build_laundry_runs(
    bookings: list[Booking],
    properties: dict[str, dict[str, Any]],
    rules_for: Callable[[str], LinenRules],
    *,
    include_tentative: bool,
) -> list[LaundryRun]:
    """Un lot par départ de réservation active, pour les logements activés."""
    statuses = {"booked"} | ({"tentative"} if include_tentative else set())
    active = [b for b in bookings if b.status in statuses and b.arrival and b.departure]

    by_property: dict[str, list[Booking]] = {}
    for booking in active:
        by_property.setdefault(booking.property_id, []).append(booking)
    for items in by_property.values():
        items.sort(key=lambda b: b.arrival or date.min)

    runs: list[LaundryRun] = []
    for booking in active:
        rules = rules_for(booking.property_id)
        if not rules.enabled:
            continue
        departure = booking.departure
        assert departure is not None
        nxt = next(
            (
                b
                for b in by_property.get(booking.property_id, [])
                if b.id != booking.id and b.arrival and b.arrival >= departure
            ),
            None,
        )
        dirty = compute_kits(booking, rules)
        assert dirty is not None
        clean = compute_kits(nxt, rules)
        turnover = bool(nxt and nxt.arrival == departure)

        warnings: list[str] = []
        if dirty.assumed:
            warnings.append(
                f"nombre de voyageurs inconnu pour la réservation {booking.id} "
                f"(capacité maximale retenue)"
            )
        if clean is not None and clean.assumed and nxt is not None:
            warnings.append(
                f"nombre de voyageurs inconnu pour la réservation {nxt.id} "
                f"(capacité maximale retenue)"
            )
        if turnover:
            warnings.append("arrivée le jour même du départ : linge propre à prévoir en stock")
        pickup = rules.next_laundry_day(departure)
        if nxt is not None and nxt.arrival and pickup >= nxt.arrival and not turnover:
            warnings.append("ramassage possible seulement le jour de l'arrivée suivante ou après")

        prop_name = (
            booking.property_name
            or properties.get(booking.property_id, {}).get("name")
            or f"Logement {booking.property_id}"
        )
        runs.append(
            LaundryRun(
                uid=f"linen-{booking.property_id}-{departure.isoformat()}-{booking.id}",
                property_id=booking.property_id,
                property_name=str(prop_name),
                booking_id=booking.id,
                departure=departure,
                pickup=pickup,
                notify_by=rules.laundry_days_before(departure, rules.notice_days),
                dirty=dirty,
                next_booking_id=nxt.id if nxt else None,
                next_arrival=nxt.arrival if nxt else None,
                clean=clean,
                turnover=turnover,
                warnings=warnings,
            )
        )

    runs.sort(key=lambda r: (r.departure, r.property_name))
    return runs


# --- Messages ---------------------------------------------------------------


def format_day(day: date) -> str:
    """« samedi 5 décembre »."""
    return f"{JOURS[day.weekday()]} {day.day} {MOIS[day.month - 1]}"


def render_messages(
    runs: list[LaundryRun], signature: str = "", *, correction: bool = False
) -> dict[str, str]:
    """Textes prêts à envoyer (mail texte, mail HTML, SMS)."""
    if not runs:
        return {"mail_subject": "", "mail_text": "", "mail_html": "", "sms_text": ""}

    multi_property = len({r.property_id for r in runs}) > 1
    text: list[str] = []
    html: list[str] = []
    sms: list[str] = []
    for run in runs:
        where = f" – {run.property_name}" if multi_property else ""
        head = f"DÉPART le {format_day(run.departure)}{where} – {run.dirty.guests} pers."
        pickup = format_day(run.pickup)
        if run.pickup != run.departure:
            pickup += " (départ hors jour ouvré)"
        text += [
            head,
            "Linge sale à récupérer : " + " ; ".join(run.dirty.lines) + ".",
            f"Ramassage possible : {pickup}.",
        ]
        html += [
            f"<h3>{head}</h3>",
            "<p><b>Linge sale :</b><br>" + "<br>".join(run.dirty.lines) + "</p>",
            f"<p><b>Ramassage possible :</b> {pickup}</p>",
        ]
        if run.clean is not None and run.next_arrival is not None:
            arrival = format_day(run.next_arrival)
            text.append(
                f"PROCHAINE ARRIVÉE le {arrival} – {run.clean.guests} pers. "
                "Linge propre à livrer avant : " + " ; ".join(run.clean.lines) + "."
            )
            html.append(
                f"<p><b>Prochaine arrivée :</b> {arrival} – {run.clean.guests} pers.<br>"
                "<b>Linge propre à livrer :</b><br>" + "<br>".join(run.clean.lines) + "</p>"
            )
            sms.append(
                f"Départ {format_day(run.departure)}, ramassage dès {format_day(run.pickup)}. "
                f"Arrivée {arrival} ({run.clean.guests} pers.) : {run.clean.summary}."
            )
        else:
            text.append("Pas de prochaine arrivée connue à ce jour.")
            html.append("<p>Pas de prochaine arrivée connue à ce jour.</p>")
            sms.append(
                f"Départ {format_day(run.departure)}, ramassage dès {format_day(run.pickup)}. "
                "Pas d'arrivée prévue."
            )
        text.append("")

    prefix = "CORRECTIF – " if correction else ""
    names = sorted({r.property_name for r in runs})
    subject = (
        f"{prefix}{', '.join(names)} – linge : départ du {format_day(runs[0].departure)}"
    )
    intro = (
        "Bonjour,\n\nCe message annule et remplace le précédent.\n\n"
        if correction
        else "Bonjour,\n\n"
    )
    closing = "Merci et bonne journée," + (f"\n{signature}" if signature else "")
    html_intro = "<p>Bonjour,</p>" + (
        "<p><b>Ce message annule et remplace le précédent.</b></p>" if correction else ""
    )
    html_closing = "<p>Merci et bonne journée," + (
        f"<br>{signature}" if signature else ""
    ) + "</p>"
    sms_prefix = "CORRECTIF " if correction else ""
    sms_sign = f" {signature}" if signature else ""
    return {
        "mail_subject": subject,
        "mail_text": intro + "\n".join(text) + closing,
        "mail_html": html_intro + "".join(html) + html_closing,
        "sms_text": f"{sms_prefix}{' / '.join(names)} : " + " ".join(sms) + " Détail par mail." + sms_sign,
    }


def render_cancellation(runs: list[dict[str, Any]], signature: str = "") -> dict[str, str]:
    """Textes d'annulation pour des lots déjà notifiés puis disparus."""
    if not runs:
        return {"mail_subject": "", "mail_text": "", "mail_html": "", "sms_text": ""}
    lines = []
    for run in runs:
        day = date.fromisoformat(run["departure_date"])
        lines.append(f"Départ du {format_day(day)} ({run['property_name']}) : annulé, pas de ramassage.")
    closing = "Merci," + (f"\n{signature}" if signature else "")
    return {
        "mail_subject": "ANNULATION – linge : " + ", ".join(sorted({r["property_name"] for r in runs})),
        "mail_text": "Bonjour,\n\n" + "\n".join(lines) + "\n\n" + closing,
        "mail_html": "<p>Bonjour,</p><p>" + "<br>".join(lines) + "</p><p>" + closing.replace("\n", "<br>") + "</p>",
        "sms_text": "ANNULATION " + " ".join(lines) + (f" {signature}" if signature else ""),
    }
