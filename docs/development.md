# Développement

[← Retour au sommaire](../README.md)

> **Origine du code** — la version initiale de cette intégration (modules
> Python, suite de tests, documentation `docs/` et visuels `assets/`) a été
> écrite par **Claude** (Anthropic), modèle `claude-opus-5`, dans une session
> Cowork, à partir du besoin exprimé par [@kemathy](https://github.com/kemathy).
> Les conventions décrites ci-dessous sont celles suivies à la création : les
> respecter garde le code homogène.
>
> **Validation** : 28 tests automatisés contre une instance Home Assistant
> réelle, plus un test manuel réussi sur un **vrai compte Lodgify** le
> 15 août 2026. La suite de tests, elle, continue de s'appuyer sur un serveur
> simulé : c'est volontaire, elle doit rester rapide et hors-ligne.

## Environnement

Home Assistant exige **Python 3.13** (2026.x). Le plus simple :

```bash
git clone https://github.com/kemathy/ha-lodgify.git
cd ha-lodgify

python3.13 -m venv .venv
source .venv/bin/activate
pip install -r requirements-test.txt
```

`requirements-test.txt` installe `pytest-homeassistant-custom-component`, qui
tire Home Assistant et tout le harnais de test officiel.

## Lancer les tests

```bash
pytest              # toute la suite
pytest -q           # sortie compacte
pytest tests/test_scheduling.py -v   # le moteur de planification seul
pytest -k turnover  # par mot-clé
```

La suite tourne en **moins d'une seconde** : aucun appel réseau, l'API est
simulée par `unittest.mock.patch` sur `LodgifyClient`.

### Organisation des tests

| Fichier | Portée |
|---|---|
| `tests/test_scheduling.py` | Moteur de planification, Python pur, sans Home Assistant |
| `tests/test_stay.py` | Cycle de séjour et préchauffage, Python pur |
| `tests/test_heating_plan.py` | Choix du planning de chauffe, Python pur |
| `tests/test_netatmo.py` | Chauffage Netatmo face à un faux serveur |
| `tests/test_lodgify.py` | Intégration complète dans une instance HA : entités, services, todo, calendrier, déchargement |
| `tests/test_config_flow.py` | Flux de configuration et d'options |
| `tests/conftest.py` | Active le chargement des `custom_components` |

### Écrire un test de planification

C'est la partie la moins coûteuse à couvrir — profites-en.

```python
def test_ma_regle() -> None:
    rules = _rules(delay_after_checkout=45, duration=120)
    slot = plan_slot(
        date(2026, 8, 17),   # jour du départ
        time(10, 0),         # heure de check-out
        None,                # prochaine arrivée (None = aucune)
        time(16, 0),         # heure de check-in
        rules,
        ZoneInfo("Europe/Paris"),
    )
    assert slot.start.strftime("%H:%M") == "10:45"
    assert not slot.tight
```

### Tester une entité

```python
async def test_mon_capteur(hass, mock_api):
    await _setup(hass, {"cleaning_duration_minutes": 90})
    state = hass.states.get("sensor.lodgify_menages_aujourd_hui")
    assert state.state == "1"
```

La fixture `mock_api` remplace `async_get_properties` et `async_get_bookings`
par des jeux de données déterministes, calés sur la date du jour via `_iso()`.

## Tester contre un vrai compte Lodgify

Sans dépendre de Home Assistant :

```bash
python3 tools/test_lodgify_api.py TA_CLE_API
```

Pour un test grandeur nature, copie le dossier dans une instance de
développement :

```bash
cp -r custom_components/lodgify ~/ha-dev/config/custom_components/
```

et active les logs détaillés dans `configuration.yaml` :

```yaml
logger:
  default: warning
  logs:
    custom_components.lodgify: debug
```

## Style de code

- Python 3.13, annotations avec `from __future__ import annotations`.
- Conventions Home Assistant : `async_*` pour les coroutines publiques,
  `_async_*` pour les privées, dataclasses avec `slots=True`.
- Docstrings et commentaires **en français** (le projet est francophone),
  identifiants de code en anglais.
- Aucune dépendance externe ajoutée sans discussion : `manifest.json` doit
  rester avec `"requirements": []`.
- `models.py` et `scheduling.py` **n'importent jamais** `homeassistant.*`.

Formatage recommandé : `ruff format` / `ruff check` (config par défaut, ligne
à 88 caractères).

## Validation locale avant une PR

```bash
python -m compileall -q custom_components
python -c "import json,glob;[json.load(open(f)) for f in glob.glob('custom_components/lodgify/**/*.json',recursive=True)]"
pytest -q
```

Les workflows GitHub rejouent ces vérifications, plus `hassfest` (validation
officielle du `manifest.json`) et la validation HACS.

## Ajouter une option de planification

Le chemin complet, dans l'ordre :

1. `const.py` — la clé `CONF_*` et son défaut `DEFAULT_*` ;
2. `scheduling.py` — le champ dans `CleaningRules`, sa lecture dans
   `from_options`, son effet dans `plan_slot` ;
3. `config_flow.py` — le champ dans `_schedule_schema` et la valeur dans
   `SCHEDULE_DEFAULTS` (il apparaît alors **à la fois** dans les réglages
   globaux et dans les surcharges par logement) ;
4. `coordinator.py` — la clé dans `global_rules` ;
5. `translations/fr.json` et `en.json` — les libellés, dans `schedule` **et**
   `property_rules` ; puis recopier `en.json` vers `strings.json` ;
6. `tests/test_scheduling.py` — au moins un test ;
7. `docs/configuration.md` et `docs/scheduling.md` — la documentation.

## Ajouter une option de cycle de séjour

Même logique que pour la planification :

1. `const.py` — clé `CONF_*` et défaut `DEFAULT_*` ;
2. `stay.py` — champ dans `StayRules`, lecture dans `from_options`, effet dans
   `compute_stay` ou `compute_preheat_hours` ;
3. `config_flow.py` — champ dans `_stay_schema` et valeur dans `STAY_DEFAULTS`
   (il apparaît alors à la fois en global et en surcharge par logement) ;
4. `coordinator.py` — clé dans `global_stay_rules` ;
5. `translations/` — libellés dans `stay` **et** `property_stay` ;
6. `tests/test_stay.py` — au moins un test ;
7. `docs/stay-automation.md` et `docs/configuration.md`.

## Ajouter un champ exposé

1. `models.py` — extraction dans `normalize_booking` (ou `Cleaning`), puis
   ajout dans `as_dict()`.
2. C'est tout : le champ apparaît automatiquement dans les attributs d'entité,
   les réponses de service et les évènements.
3. Documenter dans `docs/entities.md` ou `docs/scheduling.md`.

## Publier une version

1. Mettre à jour `version` dans `custom_components/lodgify/manifest.json`.
2. Ajouter une entrée dans [`CHANGELOG.md`](../CHANGELOG.md).
3. Commit, puis étiquette :

   ```bash
   git tag -a v1.2.0 -m "v1.2.0"
   git push origin main --tags
   ```

4. Créer la release GitHub à partir de l'étiquette. HACS propose la mise à jour
   aux utilisateurs dans l'heure.

Le numéro de version suit [SemVer](https://semver.org/lang/fr/) : une rupture de
compatibilité des options ou des entités demande un incrément majeur.

## Refaire les captures d'écran

Les visuels de `assets/` sont produits contre une **vraie instance Home
Assistant** alimentée par un faux serveur Lodgify, jamais par un montage. La
recette :

1. instance Home Assistant jetable avec `custom_components/lodgify` copié
   dedans, et `API_BASE_URL` pointé sur `http://127.0.0.1:8099` ;
2. petit serveur HTTP local qui répond à `/v2/properties` et
   `/v2/reservations/bookings` avec des dates **relatives au jour courant**,
   pour que les captures montrent toujours un enchaînement le jour même ;
3. pilotage du navigateur avec Playwright — connexion, ajout de l'intégration
   par le flux de configuration, puis captures.

Deux pièges rencontrés, à ne pas réintroduire :

- le navigateur headless est en **UTC** par défaut ; sans
  `timezone_id="Europe/Paris"`, les créneaux affichés sont décalés de deux
  heures par rapport à la documentation ;
- l'environnement de développement doit avoir les dépendances des composants de
  base (`ha-ffmpeg`, `PyTurboJPEG`, `hassil`…), sinon la commande websocket
  `get_services` échoue et le frontend reste bloqué sur « Loading data ».

## Structure d'un diagnostic

`diagnostics.py` produit un export anonymisé (noms, e-mails et téléphones
retirés) avec les options, la liste des logements, et les 20 premières
réservations et ménages. C'est le premier élément à demander sur une issue.
