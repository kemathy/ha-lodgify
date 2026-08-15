# Changelog

Format inspiré de [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/).
Versionnage [SemVer](https://semver.org/lang/fr/).

## [Non publié]

### Validé

- **Test réussi sur un vrai compte Lodgify** (15 août 2026) : clé API acceptée,
  logements et réservations correctement récupérés, ménages planifiés. La
  documentation ne porte plus la réserve « jamais confrontée à un compte réel ».

### Ajouté

- [`docs/roadmap.md`](docs/roadmap.md) — feuille de route, avec en premier
  chantier l'**envoi WhatsApp au personnel de ménage** : pistes techniques
  comparées, contrainte de la fenêtre de 24 h et des modèles pré-approuvés,
  boucle de retour « fait » → `lodgify.mark_cleaning`, décisions à trancher.

## [1.1.0] — 2026-08-14

### Ajouté

- **Moteur de planification paramétrable** (`scheduling.py`) :
  - délai après le check-out ;
  - durée du ménage ;
  - marge avant le check-in suivant ;
  - plage horaire de travail ;
  - jours travaillés, avec report automatique ;
  - report à la veille de l'arrivée quand le logement reste vide plus de
    N jours.
- **Réglages par logement** : toutes les options ci-dessus peuvent être
  surchargées logement par logement, avec héritage des réglages globaux.
- Écran d'options réorganisé en **menu à trois entrées** : Général,
  Planification, Réglages d'un logement.
- Nouveaux champs exposés sur chaque ménage : `departure_date`,
  `duration_minutes`, `deadline`, `tight`, `schedule_reason`.
- Priorité `urgent` étendue aux créneaux trop courts (`tight`).
- Documentation complète dans `docs/` (installation, configuration,
  planification, entités, services, automatisations, dépannage, architecture,
  API Lodgify, développement).
- 17 tests supplémentaires (28 au total).

### Corrigé

- Le départ **du jour** est désormais interrogé explicitement via le filtre
  `DepartureDate` : selon les comptes, une réservation qui part aujourd'hui
  n'est renvoyée ni par `Current` ni par `Upcoming`, et le ménage du jour
  restait alors invisible.
- L'appareil « compte Lodgify » est enregistré avant les appareils logement,
  qui le référencent en `via_device` — supprime un avertissement de dépréciation
  et fiabilise la hiérarchie des appareils.

### Modifié

- `build_cleanings` déplacé de `models.py` vers `scheduling.py` et prend
  désormais un résolveur de règles par logement.
- Les descriptions du calendrier des ménages et de la liste de tâches
  affichent le créneau, la raison de planification et l'alerte de créneau
  serré.
- Logo, bannière et captures d'écran (`assets/`), produites contre une vraie
  instance Home Assistant.

## [1.0.0] — 2026-08-14

### Ajouté

- Première version.
- Connexion à l'API publique Lodgify (v2) par clé API, avec flux de
  configuration et ré-authentification.
- Récupération des logements et des réservations (en cours, à venir, et
  départs récents).
- Déduction automatique des ménages à partir des départs, avec détection des
  enchaînements le jour même.
- Entités :
  - `calendar.lodgify_menages` et un calendrier de réservations par logement ;
  - `todo.lodgify_menages_a_faire`, liste cochable persistée localement ;
  - capteurs globaux : ménages aujourd'hui, ménages demain, prochain ménage,
    réservations à venir ;
  - par logement : prochaine arrivée, prochain départ, prochain ménage,
    voyageur actuel, occupé, ménage aujourd'hui.
- Services `lodgify.get_cleanings`, `lodgify.get_bookings`,
  `lodgify.mark_cleaning`, `lodgify.refresh`.
- Évènements `lodgify_booking_new`, `lodgify_booking_changed`,
  `lodgify_booking_cancelled`, `lodgify_cleaning_new`,
  `lodgify_cleaning_removed`.
- Diagnostics anonymisés.
- Traductions française et anglaise.
- Script autonome `tools/test_lodgify_api.py` pour valider une clé API.

[Non publié]: https://github.com/kemathy/ha-lodgify/compare/v1.1.0...main
[1.1.0]: https://github.com/kemathy/ha-lodgify/releases/tag/v1.1.0
[1.0.0]: https://github.com/kemathy/ha-lodgify/releases/tag/v1.0.0
