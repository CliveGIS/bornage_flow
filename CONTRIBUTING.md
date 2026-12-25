# Guide développeur

BornageFlow est fait pour grandir. Ce guide vous permet d'ajouter un outil sans relire tout le code.

- [Démarrer](#démarrer)
- [Architecture](#architecture)
- [Les règles du projet](#les-règles-du-projet)
- [Ajouter une étape : exemple complet](#ajouter-une-étape--exemple-complet)
- [Petites modifications courantes](#petites-modifications-courantes)
- [Tester](#tester)
- [Publier](#publier)
- [Outils à construire](#outils-à-construire)

## Démarrer

```bash
git clone https://github.com/CliveGIS/bornage_flow
```

Liez (ou copiez) le dossier `bornage_flow/` dans le dossier d'extensions de votre profil QGIS : *Préférences → Profils utilisateur → Ouvrir le dossier du profil actif*, puis `python/plugins/`. L'extension « Plugin Reloader » évite de redémarrer QGIS à chaque modification.

Il n'y a rien d'autre à installer. Le plugin utilise seulement QGIS, GDAL et Python.

## Architecture

Deux parties : **`core/` fait le travail, `ui/` pose les questions et affiche le résultat.**

```
ui/main_dialog.py          onglets, boutons, messages
        │ appelle
        ▼
core/  monthly  qfield  dxf  details  basemaps      une fonction = une étape
        │
        ▼
core/  joiner  tracking  styles                     jointures, dates, symbologie
        │
        ▼
core/  layers  apple_maps                           couches, formulaire, projet
        │
        ▼
core/  dat_parser  tables  constants  compat  log   lecture des fichiers, bases communes
```

Un module appelle ceux de son niveau ou des niveaux inférieurs. Une seule exception : `layers.setup_form` importe `tracking` au dernier moment.

| Module | Rôle | Fonctions utiles |
|---|---|---|
| `constants.py` | Noms des champs, groupes, statuts, EPSG | |
| `compat.py` | Différences entre QGIS 3 et 4 | `enum`, `STRING`, `NULL` |
| `dat_parser.py` | Lecture du DAT, sans QGIS | `parse_dat`, `scan_prefixes` |
| `tables.py` | Lecture Excel, ODS, CSV | `read_table`, `norm_id`, `unique_values` |
| `layers.py` | Création des couches, formulaire | `find_parcelles`, `write_gpkg`, `add_to_project`, `setup_form` |
| `joiner.py` | Jointures par titref | `join_legible`, `join_etat_juridique`, `_ensure_fields`, `_write` |
| `tracking.py` | Date automatique des statuts | `date_expression`, `ensure_date_field` |
| `styles.py`, `qml_adapt.py` | Application des QML, étiquettes | `apply_parcelles_style` |
| `monthly.py` | Livraisons successives, avancement | `make_plan`, `update`, `backup`, `progress` |
| `dxf.py` | Plan DXF et chevauchements | `import_lines`, `compute_consistance` |
| `details.py` | Groupe DETAILS_BORNAGE | `setup` |
| `basemaps.py` | Fonds de carte | `BASEMAPS`, `add_basemaps` |
| `qfield.py` | Projet et ZIP pour QField | `build` |
| `apple_maps.py` | Bouton du formulaire | `button_element` |
| `guide.py` | Menu Aide | `copy_example` |

**Une clé partout : `titref`.** Comparez toujours les numéros avec `tables.norm_id()`, qui accepte `772`, `"772 "` et `772.0`.

## Les règles du projet

1. **Ne jamais perdre une saisie.** `Statut_Bornage`, `Observation_Bornage` et `Date_Bornage` appartiennent à l'utilisateur. Avant de modifier un fichier qui contient du travail, appelez `monthly.backup()`.
2. **`core/` n'ouvre jamais de fenêtre.** Il renvoie un objet résultat ou lève une exception avec un message clair en français (`LayerError`, `JoinError`). L'interface l'affiche dans une carte verte, orange ou rouge.
3. **Rejouable.** Relancer une étape ne crée ni doublon ni champ en trop. Créez les champs avec `_ensure_fields()`.
4. **Un nom de champ s'écrit une seule fois**, dans `constants.py`. S'il est géré par le plugin, ajoutez-le aussi à `RESERVED` dans `joiner.py` : une colonne Excel du même nom ne pourra pas l'écraser.
5. **QGIS 3.10 à 4.x.** Syntaxe Python 3.6 (pas de `:=` ni de `match`). Énumérations Qt par `compat.enum()`. Pas de `QVariant.String` : utilisez `compat.STRING`.
6. **Aucune bibliothèque externe.**
7. **Simple à l'écran.** Une phrase d'aide, un bouton principal, une carte de résultat. Couleurs de la palette QGIS pour le mode sombre.

Piège à connaître : écrire par `dataProvider()`, comme `_write()`, ne déclenche pas les valeurs par défaut. C'est voulu : une jointure ne modifie pas `Date_Bornage`.

## Ajouter une étape : exemple complet

Ajoutons une étape 9 qui exporte un rapport CSV. Trois modifications suffisent. Cet exemple est vérifié : copiez-le, il fonctionne.

**1. Le métier**, dans un nouveau fichier `core/rapport.py` :

```python
# -*- coding: utf-8 -*-
"""Étape 9 : rapport CSV des parcelles livrées."""
import csv
import os

from .compat import NULL
from .constants import F_DATE, F_LEGIBLE, F_OBS, F_STATUT, F_TITREF, F_TRANCHE
from .layers import LayerError
from .qfield import layer_file

COLUMNS = (F_TITREF, F_TRANCHE, F_STATUT, F_DATE, F_OBS)


class RapportResult(object):
    def __init__(self, path, n_rows):
        self.path = path
        self.n_rows = n_rows


def export(layer):
    """Écrit <parcelles>_rapport.csv à côté du GeoPackage."""
    path = layer_file(layer)
    if not path:
        raise LayerError("La couche Parcelles n'est pas enregistrée dans un fichier.")
    if layer.fields().indexOf(F_LEGIBLE) < 0:
        raise LayerError("Faites d'abord l'étape 2.")
    names = [n for n in COLUMNS if layer.fields().indexOf(n) >= 0]
    rows = [["" if f[n] in (None, NULL) else f[n] for n in names]
            for f in layer.getFeatures() if f[F_LEGIBLE] == "OUI"]
    target = os.path.splitext(path)[0] + "_rapport.csv"
    with open(target, "w", newline="", encoding="utf-8-sig") as fh:     # utf-8-sig : accents corrects dans Excel
        writer = csv.writer(fh, delimiter=";")
        writer.writerow(names)
        writer.writerows(rows)
    return RapportResult(target, len(rows))
```

**2. L'onglet**, dans `ui/main_dialog.py`. Ajoutez `rapport` à la ligne `from ..core import joiner, layers, …`, puis ces méthodes à la fin de la classe `BornageFlowDialog` :

```python
    # ------------------------------------------------------------ onglet 9
    def _tab_rapport(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(12, 12, 12, 12)
        v.setSpacing(8)
        v.addWidget(_hint("Exporte les parcelles livrées et leurs résultats dans un fichier CSV."))
        go = QPushButton("Exporter le rapport")
        go.setObjectName("primary")
        go.clicked.connect(self._run_rapport)
        v.addWidget(go)
        self.card9 = _new_card()
        v.addWidget(self.card9)
        v.addStretch(1)
        return w

    def _run_rapport(self):
        lyr = self._work_layer()
        if lyr is None:
            _card(self.card9, "warn", self.NO_LAYER)
            return
        try:
            res = rapport.export(lyr)
        except Exception as e:
            _card(self.card9, "err", f"<b>Échec du rapport</b><br>{e}")
            return
        _card(self.card9, "ok", f"<b>{res.n_rows}</b> parcelle(s) exportée(s)<br><small>{res.path}</small>")
```

**3. Le branchement**, dans `__init__`, après l'onglet 8 :

```python
        self.tabs.addTab(_scroll(self._tab_rapport()), "9 · Rapport")
```

Ajoutez ensuite un test dans `tests/test_workflow.py`, une section dans `aide/guide.html` et une ligne dans `CHANGELOG.md`.

## Petites modifications courantes

| Je veux… | Où |
|---|---|
| Changer une couleur, un trait, une police | Le QML dans `styles/`. Enregistrez-le depuis QGIS en gardant les noms de champs du fichier d'origine : `qml_adapt.py` les remplace par ceux du plugin. |
| Ajouter un fond de carte | Une ligne dans `BASEMAPS` (`core/basemaps.py`). Vérifiez que le fournisseur autorise cet usage. |
| Ajouter un statut | Une ligne dans `STATUTS` (`constants.py`), une règle dans `styles.py` sur le modèle de `ensure_retour_rule` |
| Changer l'ordre du formulaire | `form_order` (`core/layers.py`) |
| Reconnaître un autre nom de colonne téléphone | `_TEL_RE` (`core/layers.py`) |
| Modifier la recherche sur téléphone | `qfield/recherche_parcelle.qml`. `@CONFIG@` est remplacé à l'étape 8. |

## Tester

Les tests rejouent tout le parcours sur l'exemple : import, jointures, DXF, ZIP, puis deuxième livraison.

```bash
QT_QPA_PLATFORM=offscreen python3 -m unittest discover -s tests -v   # Linux, avec le Python de QGIS
python-qgis -m unittest discover -s tests -v                         # Windows, dans OSGeo4W Shell
python3 -m flake8 --max-line-length 120 bornage_flow tests scripts
```

Avant de proposer une modification, testez aussi dans QGIS, en mode clair et sombre, et si possible dans QGIS 3 **et** QGIS 4. Pour tout ce qui touche au formulaire ou au ZIP, ouvrez le résultat dans QField.

`python3 scripts/generer_exemple.py` régénère les données d'exemple (nécessite `openpyxl`). N'ajoutez jamais de vraies données : noms, téléphones et parcelles doivent rester fictifs.

## Publier

1. Changez `version=` et `changelog=` dans `bornage_flow/metadata.txt`, puis `CHANGELOG.md`.
2. Lancez les tests.
3. `bash scripts/package.sh` crée `bornage_flow-<version>.zip`, à envoyer sur [plugins.qgis.org](https://plugins.qgis.org).

## Outils à construire

Classés par utilité pour les équipes de terrain. Ouvrez une *issue* avant de commencer un gros morceau, pour éviter le travail en double.

### Priorité

- **Réunir les saisies de plusieurs téléphones.** C'est le chaînon manquant : chaque QField renvoie sa propre copie. L'outil lirait plusieurs GeoPackage et, pour chaque parcelle, garderait la saisie la plus récente. `Date_Bornage` fournit déjà la date de chaque statut. À résoudre : une observation modifiée sans changement de statut n'est pas datée, donc les vrais conflits doivent être montrés à l'utilisateur.
- **Rapport d'avancement** en Excel ou PDF, par tranche et par statut. `monthly.progress()` donne déjà les chiffres.

### Ensuite

- **Vue du secteur** : réunir les parcelles de plusieurs sous-zones en lecture seule, sans dupliquer les données.
- **Contrôle du DAT avant import** : polygones croisés, parcelles qui se chevauchent, vides entre voisines.
- **Autres zones Lambert** (EPSG:26192, 26194, 26195). Le code EPSG est centralisé dans `constants.CRS`. Il faut un choix à l'étape 1 et le mémoriser dans le projet.
- **Fiches de parcelles** en PDF avec le moteur de mise en page de QGIS.

### Pour une première contribution

- Lancer les tests automatiquement avec GitHub Actions.
- Traduire l'interface en arabe ou en anglais (`tr()` et fichiers `.ts`).
- Séparer `ui/main_dialog.py` en un fichier par onglet. À faire en une seule fois, sans changer le comportement.
