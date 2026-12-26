# Changelog

Format inspiré de [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/).
Versionnage [SemVer](https://semver.org/lang/fr/).

## [1.6.1] — 2026-12-26

### Corrigé

- Consigne manuelle refusée par la gamme Netatmo Original (« The device is not a
  ThermRelay ») : elle passe désormais par `/api/setstate`, avec repli sur
  `/api/setroomthermpoint` pour l'ancien Thermostat Intelligent.

## [1.6.0] — 2026-12-22

### Ajouté

- `number` « Plafond de la consigne manuelle » : une consigne réglée plus haut,
  sur le thermostat ou dans l'app Netatmo, est ramenée au plafond à la lecture
  suivante (5 minutes environ), sans changer son heure de fin. Désactivé par
  défaut (30 °C). Les plannings ne sont pas concernés.
- Évènement `lodgify_setpoint_capped`.

## [1.5.0] — 2026-12-18

### Ajouté

- **Thermostat Netatmo** (`climate`) : consigne manuelle à durée limitée. L'heure
  de fin est transmise à Netatmo, qui revient seul au planning, même si Home
  Assistant est arrêté. Le mode Auto annule la consigne manuelle.
- `number` « Durée de la consigne manuelle » : reprend par défaut la durée réglée
  dans l'app Netatmo (3 h en général).

## [1.4.0] — 2026-12-18

### Ajouté

- **Planning de chauffe Netatmo** : bascule automatique selon la saison (hiver /
  été) et la présence de voyageurs, avec domiciles et plannings découverts
  automatiquement. En cas d'arrivée le jour d'un départ, le planning « occupé »
  reste en place. Compatible avec la gamme Original (Thermo Hub), absente de
  l'intégration Netatmo native. Voir [Chauffage Netatmo](docs/netatmo.md).
- Entités par logement : planning (`select`), température, consigne, chaudière ;
  entité globale de connexion à Netatmo.
- Évènements `lodgify_heating_plan_changed` et `lodgify_heating_plan_failed`,
  et alertes dans **Réparations**.

## [1.3.0] — 2026-11-30

### Ajouté

- **Linge et blanchisserie** (`linen.py`) : pour chaque départ, un lot avec le
  linge sale à récupérer, le linge propre à livrer pour l'arrivée suivante, la
  date de ramassage (premier jour ouvré de la blanchisserie) et la date limite
  de notification (préavis en jours ouvrés, jours fériés français exclus).
  Répartition des voyageurs dans les lits configurable (lits doubles /
  simples), bébés exclus, capacité maximale retenue si le nombre de voyageurs
  est inconnu.
- Service `lodgify.get_laundry` : lots filtrables (`due_only`,
  `pending_only`) et textes prêts à envoyer (mail texte, mail HTML, SMS).
- Registre des envois : service `lodgify.mark_laundry_notified`, persistant ;
  évènement `lodgify_laundry_changed` (une fois par changement) quand un lot
  déjà notifié change ou est annulé, avec un texte de correctif.
- Capteur `sensor.lodgify_linge_a_notifier`.
- **Santé de la connexion** : `binary_sensor.lodgify_connexion_api`
  (toujours disponible), `sensor.lodgify_derniere_synchronisation`, et une
  alerte dans **Réparations** après 4 échecs consécutifs.
- Options : entrée **Linge (blanchisserie)**, globale et par logement.
- Champs `adults`, `children`, `infants` sur les réservations.
- Diagnostics : lots de linge et santé de l'API.
- Documentation [Linge et blanchisserie](docs/laundry.md), avec une recette
  d'automatisation et un filet de sécurité externe (healthchecks.io).

### Corrigé

- **Nombre de voyageurs sous-estimé** : le champ `people` de Lodgify
  (déprécié, adultes seuls) était lu avant `guest_breakdown` ; les enfants
  n'étaient donc jamais comptés. `guest_breakdown` est désormais prioritaire.
- **Réglages d'un logement** : le menu qui suit le choix du logement levait
  `UnknownStep` sur les versions récentes de Home Assistant (étape
  `property_menu` sans méthode associée).

## [1.2.0] — 2026-08-15

### Validé

- **Test réussi sur un vrai compte Lodgify** (15 août 2026) : clé API acceptée,
  logements et réservations correctement récupérés, ménages planifiés. La
  documentation ne porte plus la réserve « jamais confrontée à un compte réel ».

### Ajouté

- **Cycle de séjour** (`stay.py`, `stay_manager.py`) : chaque logement expose
  une phase — `vacant`, `preparation`, `occupe`, `menage` — recalculée toutes
  les minutes en local, sans appel API.
- **Préchauffage avant l'arrivée**, à durée fixe ou **adaptée à la température
  extérieure** (`heures = base + max(0, référence − extérieure) × pente`,
  bornée). Le chauffage n'est jamais coupé : la phase vacante applique une
  consigne hors-gel, et la transition a lieu **après le ménage**, pas au départ.
- **Deux modes de pilotage** : capteurs + blueprint, ou pilotage direct d'une
  entité `climate` choisie dans les options (appel uniquement aux changements
  de phase).
- **Codes d'accès génériques** : services `lodgify.set_access_code` et
  `lodgify.clear_access_code`, capteur `sensor.<logement>_code_acces`, et
  évènement `lodgify_access_code_needed` déclenché N jours avant une arrivée
  sans code. Le code est un attribut **non enregistré** — absent de
  l'historique et du logbook.
- Nouvelles entités par logement : `sensor.<logement>_cycle_de_sejour`,
  `binary_sensor.<logement>_preparation`, `sensor.<logement>_code_acces`.
- Nouvel évènement `lodgify_stay_phase_changed`.
- Écran d'options : entrée **Cycle de séjour**, et menu à deux entrées après
  le choix d'un logement (planification / cycle de séjour).
- Deux **blueprints** prêts à importer : `chauffage_sejour.yaml` et
  `code_acces.yaml`.
- [`docs/stay-automation.md`](docs/stay-automation.md) — chauffage, codes
  d'accès, formule de préchauffage et recettes.
- 19 tests supplémentaires (47 au total).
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

[1.2.0]: https://github.com/kemathy/ha-lodgify/releases/tag/v1.2.0
[1.1.0]: https://github.com/kemathy/ha-lodgify/releases/tag/v1.1.0
[1.0.0]: https://github.com/kemathy/ha-lodgify/releases/tag/v1.0.0
