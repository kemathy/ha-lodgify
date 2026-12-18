# Configuration

[← Retour au sommaire](../README.md)

Toute la configuration se fait dans l'interface : **Paramètres → Appareils et
services → Lodgify → Configurer**. Rien ne se règle dans `configuration.yaml`.

L'écran de configuration présente un **menu**.

```text
Configurer
├── Général ................... rafraîchissement, horizon, statuts
├── Planification des ménages . règles appliquées à tous les logements
├── Cycle de séjour ........... préchauffage, consignes, code d'accès
├── Linge (blanchisserie) ..... lots, préavis, lits
├── Chauffage Netatmo ......... compte, domicile, plannings (voir netatmo.md)
└── Réglages d'un logement .... surcharges, au choix planification ou séjour
```

![Menu des options](../assets/screenshot-options.png)

> Chaque validation recharge l'intégration : les entités sont recréées et les
> ménages recalculés immédiatement.

---

## 1. Général

| Option | Clé interne | Défaut | Rôle |
|---|---|---|---|
| Intervalle de rafraîchissement | `scan_interval_minutes` | `15` | Fréquence d'appel de l'API Lodgify (min. 5, max. 240) |
| Horizon futur | `days_ahead` | `90` | Les réservations qui **commencent** au-delà sont ignorées |
| Historique conservé | `days_back` | `2` | Nombre de jours passés interrogés, pour garder le ménage d'hier |
| Inclure les réservations provisoires | `include_tentative` | `non` | Prend aussi en compte le statut `tentative` |

**Intervalle** — 15 minutes convient dans presque tous les cas. Descendre à 5
minutes multiplie les appels API par 3 sans réel gain : les réservations ne
changent pas si vite. Si tu vois des erreurs 429 dans les logs, augmente-le.

**Historique** — chaque jour d'historique = **un appel API supplémentaire** par
rafraîchissement (filtre `DepartureDate`, un appel par jour). Le **jour même**
est de toute façon toujours interrogé, car les filtres `Current` et `Upcoming`
de Lodgify peuvent tous deux exclure une réservation qui part aujourd'hui.
`2` est un bon compromis ; `0` ne garde que le jour même.

**Réservations provisoires** — utile si tu prends des options non confirmées et
veux voir le ménage correspondant. Attention : un ménage planifié pour une
réservation `tentative` peut disparaître si elle n'est pas confirmée
(l'évènement `lodgify_cleaning_removed` est alors déclenché).

---

## 2. Planification des ménages

Ces réglages s'appliquent à **tous les logements**, sauf surcharge (section 3).

| Option | Clé interne | Défaut | Rôle |
|---|---|---|---|
| Heure de départ par défaut | `checkout_time` | `10:00` | Utilisée si ni la réservation ni le logement ne donnent l'heure de check-out |
| Heure d'arrivée par défaut | `checkin_time` | `16:00` | Idem pour le check-in |
| Délai après le départ | `delay_after_checkout_minutes` | `0` | Temps tampon entre le check-out et le début du ménage |
| Durée d'un ménage | `cleaning_duration_minutes` | `180` | Longueur du créneau |
| Marge avant l'arrivée suivante | `margin_before_checkin_minutes` | `60` | Le ménage doit être terminé N minutes avant le check-in |
| Début de la plage de travail | `work_start` | `09:00` | Aucun ménage ne commence avant |
| Fin de la plage de travail | `work_end` | `19:00` | Aucun ménage ne se termine après |
| Jours travaillés | `workdays` | tous | Les jours décochés sont chômés |
| Report si arrivée lointaine | `defer_if_no_arrival_within_days` | `0` | Si le prochain client arrive dans **plus** de N jours, le ménage est placé **la veille de son arrivée**. `0` = jamais |

![Formulaire de planification](../assets/screenshot-planification.png)

### Comment ces réglages interagissent

Le détail complet, avec chronogrammes et cas limites, est dans
[Planification des ménages](scheduling.md). En résumé :

1. On choisit le **jour** (départ, ou veille de l'arrivée, puis décalage vers un
   jour travaillé).
2. On calcule le **début au plus tôt** : `heure de départ + délai`, jamais avant
   l'ouverture de la plage.
3. On calcule la **fin au plus tard** : fermeture de la plage, et
   `check-in − marge` s'il y a une arrivée le même jour.
4. Le créneau est avancé si nécessaire pour tenir ; s'il ne tient pas, il est
   marqué `tight` et passe en priorité **urgente**.

### Trois profils courants

**Conciergerie flexible** — le ménage se fait quand il se fait, tant que c'est
prêt pour le client suivant :

```text
délai 0 · durée 180 · marge 60 · plage 08:00–20:00 · tous les jours · report 0
```

**Équipe salariée** — horaires fixes, week-end chômé, on regroupe les ménages
juste avant les arrivées :

```text
délai 30 · durée 150 · marge 90 · plage 09:00–17:00 · lun–ven · report 2
```

**Petit logement en enchaînement fréquent** — la contrainte, c'est le client qui
arrive :

```text
délai 0 · durée 90 · marge 30 · plage 10:00–18:00 · tous les jours · report 0
```

---

## 3. Cycle de séjour

Chauffage avant l'arrivée et code d'accès. Toutes ces options sont détaillées,
avec la formule de préchauffage et des exemples chiffrés, dans
[Cycle de séjour](stay-automation.md).

| Option | Clé interne | Défaut |
|---|---|---|
| Durée de préchauffage (heures) | `preheat_hours` | `4` |
| Adapter à la température extérieure | `preheat_adaptive` | `non` |
| Capteur de température extérieure | `preheat_outdoor_entity` | — |
| Température de référence | `preheat_reference_temp` | `15` |
| Heures par degré sous la référence | `preheat_hours_per_degree` | `0.5` |
| Durée minimale / maximale | `preheat_hours_min` / `_max` | `1` / `24` |
| Piloter directement le thermostat | `climate_control` | `non` |
| Thermostat à piloter | `climate_entity` | — |
| Consigne confort | `temp_comfort` | `20` |
| Consigne pendant le ménage | `temp_cleaning` | `18` |
| Consigne hors-gel | `temp_vacant` | `12` |
| Demander un code N jours avant | `access_code_lead_days` | `2` |

Tout est désactivé par défaut : sans capteur extérieur ni pilotage direct
coché, l'intégration se contente d'exposer les phases.

## 4. Réglages d'un logement

Les mêmes formulaires, appliqués à un seul logement.

1. Menu → **Réglages d'un logement**
2. Choisis le logement dans la liste déroulante
3. Choisis **Planification des ménages** ou **Cycle de séjour**
4. Décoche **« Utiliser les réglages globaux »**
5. Ajuste les valeurs → **Valider**

Les valeurs pré-remplies sont celles des réglages **globaux** : tu ne modifies
que ce qui diffère. Pour supprimer une surcharge, reviens sur l'écran et
**recoche** « Utiliser les réglages globaux ».

Toutes les options des sections 2 et 3 sont surchargeables, y compris les jours
travaillés, le report, le thermostat et les consignes.

> **Exemple** — la grande maison demande 4 h de ménage et n'est jamais faite le
> dimanche ; le studio se fait en 1 h 30, tous les jours. Deux surcharges, et
> les réglages globaux restent la référence pour les futurs logements.

### Stockage

Les surcharges sont enregistrées dans les options de l'entrée de configuration,
sous les clés `property_rules` (planification) et `stay_rules` (cycle de
séjour), indexées par identifiant Lodgify du logement :

```json
{
  "property_rules": {
    "10": { "cleaning_duration_minutes": 240, "workdays": ["mon","tue","wed","thu","fri","sat"] },
    "11": { "cleaning_duration_minutes": 90 }
  },
  "stay_rules": {
    "10": { "preheat_hours": 10, "climate_entity": "climate.gite_du_lac" },
    "11": { "preheat_hours": 2 }
  }
}
```

Si un logement est supprimé de Lodgify, sa surcharge devient inerte — sans
effet ni erreur.

---

## Ajouter un logement dans Lodgify

Les entités par logement sont créées **au chargement de l'intégration**. Après
avoir ajouté un logement dans Lodgify :

**Paramètres → Appareils et services → Lodgify → menu ⋮ → Recharger**

Les nouvelles entités apparaissent immédiatement.

---

## Où voir l'effet des réglages

- `calendar.lodgify_menages` — les créneaux, avec la raison de planification
  dans la description de chaque évènement.
- `todo.lodgify_menages_a_faire` — l'horaire et la raison dans chaque tâche.
- Service `lodgify.get_cleanings` — les champs `schedule_reason`, `start`,
  `end`, `duration_minutes`, `deadline`, `tight` en clair.

Voir [Services & évènements](services.md).
