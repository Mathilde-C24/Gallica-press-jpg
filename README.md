# gallica_download

Script Python pour le téléchargement en masse des pages JPEG d'un périodique numérisé sur [Gallica](https://gallica.bnf.fr), la bibliothèque numérique de la Bibliothèque nationale de France (BnF).

Développé dans le cadre d'un projet de reconnaissance de texte manuscrit et imprimé ancien (HTR/OCR) sur des sources coloniales du XVIIIe siècle.

---

## Fonctionnement

Le script interroge successivement trois services de la BnF :

1. **Gallica Issues API** — liste les années et fascicules disponibles pour un périodique identifié par son [ARK pérenne](https://www.bnf.fr/fr/les-identifiants-ark-de-la-bnf).
2. **IIIF Presentation API** (manifest) — récupère la liste ordonnée des pages de chaque fascicule.
3. **IIIF Image API** — télécharge chaque page en JPEG à la résolution souhaitée.

Les images sont organisées sur le disque par année puis par fascicule :

```
gallica_output/
├── 1766/
│   ├── 01_janvier_1766_bd6t515xxxxx/
│   │   ├── p0001.jpg
│   │   ├── p0002.jpg
│   │   └── ...
│   └── ...
├── 1767/
│   └── ...
└── errors.log   ← généré uniquement en cas d'erreurs
```

---

## Prérequis

- Python 3.10 ou supérieur
- Bibliothèque `requests`

```bash
pip install requests
```

---

## Installation

```bash
git clone https://github.com/<votre-nom>/gallica_download.git
cd gallica_download
pip install requests
```

---

## Usage

### Utilisation de base

```bash
python gallica_download.py --ark "ark:/12148/cb32683014r"
```

### Filtrer par période

```bash
python gallica_download.py --ark "ark:/12148/cb32683014r" --start 1780 --end 1789
```

### Choisir le dossier de sortie et la résolution

```bash
python gallica_download.py --ark "ark:/12148/cb32683014r" --output ./images --dpi 150
```

### Reprendre un téléchargement interrompu

L'option `--resume` est activée par défaut : les fichiers déjà présents sont automatiquement ignorés. Il suffit de relancer le script avec les mêmes paramètres.

```bash
python gallica_download.py --ark "ark:/12148/cb32683014r"
```

---

## Options

| Option | Type | Défaut | Description |
|--------|------|--------|-------------|
| `--ark` | str | *(voir code)* | ARK pérenne du périodique cible |
| `--output` | str | `./gallica_output` | Dossier de destination des images |
| `--start` | int | *(aucun)* | Année de début (incluse) |
| `--end` | int | *(aucun)* | Année de fin (incluse) |
| `--dpi` | int | `300` | Résolution cible : 72 / 150 / 300 / 400 / 600 |
| `--pause` | float | `3.0` | Délai en secondes entre chaque requête HTTP |
| `--resume` | flag | `True` | Ignore les images déjà téléchargées |

---

## Personnalisation

Pour éviter de saisir les arguments à chaque lancement, les valeurs par défaut peuvent être modifiées directement dans la fonction `main()` du script :

```python
# ARK du périodique cible (ligne ~186)
group.add_argument("--ark", default="ark:/12148/cb32683014r", ...)

# Années souhaitées (lignes ~188-189)
parser.add_argument("--start", type=int, default=1766, ...)
parser.add_argument("--end",   type=int, default=1768, ...)

# Pause entre requêtes (ligne ~192) — augmenter si erreurs 429
parser.add_argument("--pause", type=float, default=3.0, ...)
```

**Trouver l'ARK d'un périodique** : l'ARK se lit dans l'URL Gallica du périodique :

```
https://gallica.bnf.fr/ark:/12148/cb32683014r/date
                       ^^^^^^^^^^^^^^^^^^^^^^^^^^^^
                       ARK à copier
```

---

## Résolution et usage HTR

La valeur `--dpi 300` (environ 2 500 px de large) est recommandée pour la reconnaissance de texte (HTR/OCR). Le tableau ci-dessous donne les largeurs correspondantes :

| DPI | Largeur (px) | Usage typique |
|-----|-------------|---------------|
| 72  | 600         | Aperçu rapide |
| 150 | 1 270       | Lecture écran |
| 300 | 2 500       | **HTR / OCR** |
| 400 | 3 300       | Haute qualité |
| 600 | 5 000       | Archivage |

---

## Gestion des erreurs

- Les erreurs de téléchargement (timeout, rate limiting) sont consignées dans `errors.log` à la racine du dossier de sortie.
- En cas de coupure réseau ou d'interruption (`Ctrl+C`), relancer le script : les fichiers déjà téléchargés sont automatiquement ignorés.
- Si Gallica renvoie des erreurs **429 (Too Many Requests)**, augmenter la pause : `--pause 5.0`.

---

## Respect des conditions d'utilisation

Ce script est conçu pour un **usage académique et de recherche non commercial**, dans le respect des [conditions d'utilisation de Gallica](https://gallica.bnf.fr/html/und/conditions-dutilisation-des-contenus-de-gallica).

Bonnes pratiques intégrées :
- Pause configurable entre les requêtes (défaut : 3 secondes)
- Retry automatique avec délai exponentiel
- User-Agent identifiant l'usage recherche du script
- Option `--resume` pour éviter les téléchargements redondants

Pour des téléchargements de très grande ampleur, il est recommandé de contacter directement la BnF via [Gallica pro](https://www.bnf.fr/fr/gallica-pro) afin d'obtenir un accès adapté.

---

## APIs utilisées

- [Gallica Issues API](https://api.bnf.fr/api-gallica-de-recherche)
- [IIIF Image API 2.1](https://iiif.io/api/image/2.1/)
- [IIIF Presentation API 2.1](https://iiif.io/api/presentation/2.1/)

---

## Licence

[MIT](LICENSE)

---

## Citation

Si vous utilisez ce script dans le cadre d'une publication, merci de le citer :

```
gallica_download — Script de téléchargement de périodiques Gallica via l'API IIIF.
https://github.com/<votre-nom>/gallica_download
```

---

## Principes FAIR

Ce dépôt s'efforce de respecter les principes FAIR (Findable, Accessible, Interoperable, Reusable) :

**Findable** — Le dépôt est public, indexable, et identifiable via son URL GitHub. Un DOI peut être obtenu via [Zenodo](https://zenodo.org) en liant ce dépôt.

**Accessible** — Le code est librement téléchargeable sans authentification. La seule dépendance externe (`requests`) est déclarée dans `requirements.txt`.

**Interoperable** — Le script produit des fichiers JPEG organisés selon une arborescence documentée, directement exploitables par les outils HTR courants (Transkribus, eScriptorium, Kraken). Il s'appuie sur le standard ouvert IIIF.

**Reusable** — Le code est publié sous licence MIT. Les choix techniques et les paramètres sont documentés. Le script est générique : tout périodique disponible sur Gallica peut être traité en modifiant uniquement l'ARK.

---

## Provenance et transparence

Ce script a été développé avec l'assistance de **Claude** (Anthropic, modèle Claude Sonnet 4.6), dans le cadre d'un dialogue itératif de débogage et de mise au point. Le code a été testé et validé par l'auteure du projet.

La démarche a consisté à :
1. Identifier les APIs pertinentes (Gallica Issues, IIIF)
2. Déboguer les problèmes de structure XML et d'ARK incomplets
3. Ajuster la gestion du rate limiting (erreurs 429)
4. Documenter et commenter le code final

L'usage d'un assistant IA dans le développement de scripts de recherche est ici déclaré explicitement, conformément aux bonnes pratiques émergentes en humanités numériques.
