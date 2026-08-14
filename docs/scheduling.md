# Planification des ménages

[← Retour au sommaire](../README.md)

Ce document explique **comment un départ de réservation devient un créneau de
ménage**. C'est le cœur de l'intégration : tout le reste (calendrier, liste de
tâches, capteurs, évènements) n'est qu'une présentation de ce calcul.

Code correspondant : [`custom_components/lodgify/scheduling.py`](../custom_components/lodgify/scheduling.py)

---

## Principe

Lodgify ne fournit pas de tâches de ménage par API. En revanche, il fournit les
réservations — et un ménage, c'est simplement **ce qu'il faut faire entre un
départ et l'arrivée suivante**. L'intégration construit donc, pour chaque
réservation confirmée ayant une date de départ, exactement un ménage.

Deux informations pilotent tout :

- **le départ** — au plus tôt, le ménage ne peut pas commencer avant ;
- **l'arrivée suivante dans le même logement** — au plus tard, le ménage doit
  être terminé avant.

Entre ces deux bornes, les réglages décident du jour et de l'heure exacte.

---

## Vue d'ensemble

```mermaid
flowchart TD
    A[Départ d'une réservation confirmée] --> B{Une arrivée<br/>le même jour ?}
    B -- oui --> C[Enchaînement<br/>jour = jour du départ]
    B -- non --> D{Prochaine arrivée<br/>dans plus de N jours ?}
    D -- oui --> E[Jour = veille de l'arrivée]
    D -- non --> F[Jour = jour du départ]
    E --> G{Jour travaillé ?}
    F --> G
    G -- oui --> H[Jour retenu]
    G -- non --> I[Décalage en avant,<br/>sans dépasser la veille de l'arrivée]
    I -- échec --> J[Décalage en arrière,<br/>jamais avant le départ]
    J -- échec --> K[On garde le jour<br/>et on le signale]
    I --> H
    J --> H
    K --> H
    C --> H
    H --> L[Début = heure de départ + délai<br/>jamais avant l'ouverture]
    L --> M[Fin = début + durée]
    M --> N{Fin trop tard ?<br/>fermeture ou check-in − marge}
    N -- non --> O[Créneau retenu]
    N -- oui --> P{Peut-on avancer<br/>le créneau ?}
    P -- oui --> Q[Créneau avancé] --> O
    P -- non --> R[tight = true<br/>priorité urgente] --> O
```

---

## Étape 1 — choisir le jour

### Cas A : enchaînement le jour même

Un autre client arrive **le jour du départ**. Aucun choix possible : le ménage
est ce jour-là. `turnover: true`, priorité **urgente**,
`schedule_reason: "enchaînement le jour même"`.

### Cas B : report à la veille de l'arrivée

Si l'option **Report si arrivée lointaine** vaut `N > 0` et que le prochain
client arrive dans **plus de N jours**, le ménage est placé la **veille de son
arrivée** plutôt que le jour du départ.

L'intérêt : un logement qui reste vide dix jours n'a pas besoin d'être nettoyé
le premier jour. Le faire la veille de l'arrivée, c'est un logement frais pour
le client — et une charge de travail répartie plus utilement.

`schedule_reason: "planifié la veille de l'arrivée"`.

### Cas C : jour du départ

Le cas par défaut. `schedule_reason: "jour du départ"`.

### Puis : décalage vers un jour travaillé

Si le jour retenu n'est pas coché dans **Jours travaillés**, l'intégration
cherche un remplaçant, dans cet ordre :

1. **en avant**, jour par jour (jusqu'à 14 jours), sans jamais dépasser la
   veille de l'arrivée suivante → `"reporté au jour travaillé suivant"` ;
2. **en arrière**, jour par jour, sans jamais passer avant le jour du départ →
   `"avancé au jour travaillé précédent"` ;
3. si aucun jour ne convient, le jour initial est conservé et signalé →
   `"aucun jour travaillé disponible"`.

> **Deux règles ne sont jamais violées** : le ménage n'est jamais placé avant le
> départ du client (le logement est encore occupé), ni après l'arrivée du
> suivant (il serait trop tard). Elles priment sur les jours chômés.

---

## Étape 2 — calculer les heures

### Début au plus tôt

| Situation | Début au plus tôt |
|---|---|
| Le ménage a lieu **le jour du départ** | `heure de check-out + délai après le départ` |
| Le ménage a été **reporté à un autre jour** | ouverture de la plage de travail |

Dans les deux cas, le début est ramené à l'**ouverture de la plage de travail**
s'il est plus tôt. Un départ à 7 h avec une plage démarrant à 9 h donne un
ménage à 9 h.

**D'où vient l'heure de check-out ?** Par ordre de priorité :

1. l'heure portée par la **réservation** (si Lodgify la fournit) ;
2. l'heure configurée sur le **logement** dans Lodgify ;
3. l'option **Heure de départ par défaut**.

Même logique pour le check-in, avec la réservation **entrante**.

### Fin au plus tard

C'est le plus contraignant des deux :

- la **fermeture de la plage de travail** ;
- en cas d'enchaînement, `heure de check-in − marge avant l'arrivée`. Cette
  valeur est exposée telle quelle dans le champ `deadline`.

### Ajustement

Le créneau vaut `début → début + durée`. S'il dépasse la limite haute :

- **si on peut l'avancer** sans passer avant le début au plus tôt, on le recale
  pour qu'il se termine pile à la limite ;
- **sinon**, la durée demandée ne tient pas : le ménage est marqué
  `tight: true`, sa priorité passe à **urgente**, et le créneau est réduit à ce
  qui reste. Rien n'est masqué — c'est une information à exploiter.

---

## Exemples chiffrés

Sauf mention contraire : plage 09:00–19:00, tous les jours travaillés,
durée 180 min, marge 60 min, délai 0.

### 1. Départ simple avec délai

> Départ lundi 10:00, aucune arrivée ensuite, **délai 45 min**

```text
09:00 ─────────────────────────────────────────────────── 19:00
            10:45 ████████████████ 13:45
```

`start 10:45 · end 13:45 · reason "jour du départ" · tight false`

### 2. Enchaînement le jour même

> Départ 10:00, arrivée 16:00, marge 60 → limite à 15:00

```text
09:00 ─────────────────────────────────────────────────── 19:00
      10:00 ████████████████ 13:00        ┊ 15:00 = deadline
                                          ┊        ▼ 16:00 check-in
```

`start 10:00 · end 13:00 · deadline 15:00 · turnover true · priorité urgente`

### 3. Enchaînement impossible à tenir

> Départ 11:00, délai 30, arrivée 15:00, marge 90 → limite à 13:30, durée 300

Il reste 2 h pour un ménage de 5 h.

`start 11:30 · end 13:30 · **tight true** · priorité urgente`

C'est le cas à faire remonter en notification — voir la recette
[« créneau intenable »](automations.md#12-alerte-créneau-intenable).

### 4. Départ matinal

> Départ 07:00, plage 09:00–19:00

`start 09:00 · end 12:00` — la plage de travail l'emporte.

### 5. Départ tardif

> Départ 16:00, fermeture 18:00, durée 180

Impossible d'avancer : le client part à 16:00.
`start 16:00 · end 18:00 · **tight true**`

### 6. Dimanche chômé

> Départ dimanche, aucune arrivée ensuite, jours travaillés lun–sam

`day = lundi · reason "jour du départ (reporté au jour travaillé suivant)"`
Le créneau démarre à l'ouverture de la plage, 09:00.

### 7. Week-end chômé, arrivée mardi

> Départ samedi, jours travaillés lun–ven, arrivée mardi

La veille de l'arrivée est lundi : le ménage y est placé.
`day = lundi · "reporté au jour travaillé suivant"`

### 8. Aucun jour possible

> Départ dimanche, arrivée lundi, dimanche chômé

Reporter → dépasserait l'arrivée. Avancer → passerait avant le départ.
`day = dimanche · "jour du départ (aucun jour travaillé disponible)"`

Le ménage reste visible : à toi de décider quoi en faire.

### 9. Report à la veille de l'arrivée

> Départ lundi 17, arrivée jeudi 27, **report = 3 jours**

10 jours de vide > 3 → le ménage passe au **mercredi 26**, à l'ouverture.
`day = 26 · reason "planifié la veille de l'arrivée" · start 09:00`

---

## Priorités

| Priorité | Condition |
|---|---|
| `urgent` | Enchaînement le jour même **ou** créneau trop court (`tight`) |
| `haute` | Prochaine arrivée le lendemain (`nights_free <= 1`) |
| `normale` | Tous les autres cas |

Ce champ est fait pour être utilisé tel quel dans un `if` d'automatisation ou
pour colorer une carte Lovelace.

---

## Champs produits

Chaque ménage expose :

| Champ | Type | Description |
|---|---|---|
| `uid` | texte | Identifiant stable : `clean-<logement>-<date de départ>-<réservation>` |
| `property_id` / `property_name` | texte | Logement concerné |
| `date` | date | Jour où le ménage est **planifié** |
| `departure_date` | date | Jour du **départ réel** (diffère si report) |
| `start` / `end` | datetime ISO | Créneau, avec fuseau horaire |
| `duration_minutes` | entier | Durée effective du créneau |
| `deadline` | datetime ou `null` | `check-in − marge`, en cas d'enchaînement |
| `turnover` | booléen | Arrivée le jour même |
| `tight` | booléen | La durée configurée ne tient pas |
| `priority` | texte | `urgent` / `haute` / `normale` |
| `schedule_reason` | texte | Explication du placement |
| `departing_guest` / `arriving_guest` | texte | Noms des voyageurs |
| `guest_count_out` / `guest_count_in` | entier | Nombre de personnes |
| `next_arrival` | date ou `null` | Prochaine arrivée dans ce logement |
| `nights_free` | entier ou `null` | Nuits vides entre départ et arrivée |
| `notes` | texte | Notes de la réservation sortante |
| `summary` | texte | Libellé lisible |

---

## Ce que la planification ne fait pas

- **Pas d'affectation de personnel.** L'intégration produit des créneaux, pas
  un planning d'équipe. Répartir entre plusieurs personnes se fait dans tes
  automatisations, à partir de `property_id`.
- **Pas de temps de trajet.** Deux ménages simultanés dans deux logements sont
  produits sans conflit détecté. Le champ `start` permet de les repérer.
- **Pas d'écriture vers Lodgify.** L'état « fait » reste dans Home Assistant.
- **Pas de ménage récurrent** (ménage hebdomadaire d'un logement vide, par
  exemple) : seuls les départs génèrent des ménages.
