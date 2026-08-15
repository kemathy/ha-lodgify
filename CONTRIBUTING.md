# Contribuer

Merci de vouloir améliorer cette intégration. Le projet est francophone :
issues, PR et commentaires de code en français ; identifiants de code en
anglais.

> **Origine du code** — la version initiale (code, tests, documentation et
> visuels) a été développée par **Claude** (Anthropic), modèle `claude-opus-5`,
> au cours d'une session Cowork. Elle est validée par 28 tests contre une
> instance Home Assistant réelle, et **testée avec succès sur un vrai compte
> Lodgify le 15 août 2026**.
>
> Les comptes Lodgify ne renvoient pas tous exactement les mêmes champs : si le
> tien diffère, c'est la contribution la plus simple et la plus utile à faire —
> voir [Ajouter un mapping de champ Lodgify](#ajouter-un-mapping-de-champ-lodgify).

Les évolutions envisagées sont listées dans
[docs/roadmap.md](docs/roadmap.md) — le prochain chantier est l'envoi WhatsApp
au personnel de ménage.

## Signaler un bug

Ouvre une [issue](https://github.com/kemathy/ha-lodgify/issues) avec :

- la version de Home Assistant et celle de l'intégration ;
- le [fichier de diagnostic](docs/troubleshooting.md#récupérer-un-diagnostic)
  (il est anonymisé automatiquement) ;
- les logs en `debug` de `custom_components.lodgify` ;
- ce que tu attendais, ce que tu as obtenu.

**Ne joins jamais ta clé API** ni de données de voyageurs.

## Proposer une évolution

Ouvre d'abord une issue pour en discuter — surtout si elle touche au moteur de
planification ou à la forme des entités : un changement d'identifiant d'entité
casse les automatisations de tout le monde.

## Soumettre une pull request

1. Fork, puis branche : `git checkout -b fix/nom-court`.
2. Environnement de développement :
   [docs/development.md](docs/development.md).
3. Ajoute au moins un test. Le moteur de planification est du Python pur : un
   test y coûte trois lignes, il n'y a aucune raison de s'en priver.
4. Vérifie localement :

   ```bash
   python -m compileall -q custom_components
   pytest -q
   ```

5. Mets à jour la documentation concernée dans `docs/`.
6. Ouvre la PR en décrivant le comportement avant / après.

## Règles à respecter

- `models.py` et `scheduling.py` **n'importent jamais** `homeassistant.*`.
- `manifest.json` reste avec `"requirements": []` — aucune dépendance Python.
- L'intégration est **en lecture seule** vis-à-vis de Lodgify. Toute écriture
  vers l'API doit faire l'objet d'une discussion préalable.
- Toute nouvelle chaîne visible doit exister en français **et** en anglais,
  dans `translations/` puis recopiée dans `strings.json`.
- Les identifiants d'entité existants ne changent pas sans version majeure.

## Ajouter un mapping de champ Lodgify

C'est la contribution la plus utile et la plus simple : si ton compte Lodgify
nomme un champ autrement, ajoute son orthographe dans l'appel `pick(...)`
correspondant de `models.py`, et complète le tableau de
[docs/lodgify-api.md](docs/lodgify-api.md#mapping-des-champs).

## Code de conduite

Sois correct et concret. Les désaccords techniques se règlent avec un cas de
test.
