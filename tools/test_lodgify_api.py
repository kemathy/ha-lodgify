#!/usr/bin/env python3
"""Test autonome de la clé API Lodgify (hors Home Assistant).

Usage :
    pip install requests
    python3 test_lodgify_api.py VOTRE_CLE_API

Affiche les logements, un échantillon de réservations et les clés JSON
réellement renvoyées par Lodgify — utile pour vérifier que l'intégration
lit les bons champs sur ton compte.
"""

from __future__ import annotations

import json
import sys
from datetime import date, timedelta

try:
    import requests
except ImportError:  # pragma: no cover
    sys.exit("Installe d'abord : pip install requests")

BASE = "https://api.lodgify.com"


def get(path: str, key: str, **params):
    resp = requests.get(
        f"{BASE}{path}",
        headers={"X-ApiKey": key, "accept": "application/json"},
        params=params,
        timeout=30,
    )
    print(f"→ GET {path} [{resp.status_code}]")
    if resp.status_code >= 400:
        print(resp.text[:500])
        return None
    return resp.json()


def items(data):
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for k in ("items", "Items", "data"):
            if isinstance(data.get(k), list):
                return data[k]
    return []


def main() -> int:
    if len(sys.argv) < 2:
        return int(bool(sys.exit("Usage : python3 test_lodgify_api.py CLE_API")))
    key = sys.argv[1].strip()

    print("\n=== LOGEMENTS ===")
    props = items(get("/v2/properties", key, includeCount=True, page=1, size=50))
    for p in props:
        print(f"  id={p.get('id')}  name={p.get('name')}")
    if props:
        print("\nClés disponibles sur un logement :")
        print("  " + ", ".join(sorted(props[0].keys())))

    print("\n=== RÉSERVATIONS (Upcoming) ===")
    bookings = items(
        get(
            "/v2/reservations/bookings",
            key,
            page=1,
            size=10,
            includeCount=True,
            includeExternal=True,
            stayFilter="Upcoming",
        )
    )
    for b in bookings[:10]:
        guest = (b.get("guest") or {}).get("name")
        print(
            f"  id={b.get('id')} {b.get('arrival')} → {b.get('departure')} "
            f"| {b.get('property_name') or b.get('property_id')} | {guest} | {b.get('status')}"
        )
    if bookings:
        print("\nClés disponibles sur une réservation :")
        print("  " + ", ".join(sorted(bookings[0].keys())))
        print("\nExemple brut (1re réservation) :")
        print(json.dumps(bookings[0], indent=2, ensure_ascii=False)[:3000])

    print("\n=== DÉPARTS D'HIER (test du filtre DepartureDate) ===")
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    past = items(
        get(
            "/v2/reservations/bookings",
            key,
            page=1,
            size=10,
            stayFilter="DepartureDate",
            stayFilterDate=yesterday,
        )
    )
    print(f"  {len(past)} réservation(s) au départ le {yesterday}")

    print("\nOK.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
