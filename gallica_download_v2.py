#!/usr/bin/env python3
"""
gallica_download.py
===================
Téléchargement en masse des pages JPEG d'un périodique numérisé sur Gallica
(Bibliothèque nationale de France).

Provenance
----------
Ce script a été développé avec l'assistance de Claude (Anthropic),
modèle Claude Sonnet 4.6, dans le cadre d'un dialogue itératif de débogage
et de mise au point. Le code a été testé et validé par l'auteure du projet.
Voir : https://claude.ai

Le script interroge successivement :
  1. Le service ``Issues`` de Gallica pour lister les années et fascicules
     disponibles pour un périodique identifié par son ARK.
  2. L'API IIIF (International Image Interoperability Framework) pour obtenir
     le manifest de chaque fascicule et en extraire les URLs d'images.
  3. Le serveur d'images IIIF pour télécharger chaque page en JPEG à la
     résolution souhaitée.

Les fichiers sont organisés par année puis par fascicule :
    <output>/
        <année>/
            <date>_<ark_court>/
                p0001.jpg
                p0002.jpg
                ...

Usage en ligne de commande
--------------------------
    python gallica_download.py --ark "ark:/12148/cb32683014r"
    python gallica_download.py --ark "ark:/12148/cb32683014r" --start 1780 --end 1789
    python gallica_download.py --ark "ark:/12148/cb32683014r" --output ./images --dpi 150

Pour reprendre un téléchargement interrompu (les fichiers déjà présents sont
automatiquement ignorés grâce à l'option ``--resume``, activée par défaut) :
    python gallica_download.py --ark "ark:/12148/cb32683014r"

Arguments
---------
    --ark       ARK pérenne du périodique (ex : ark:/12148/cb32683014r).
                Valeur par défaut codée en dur — à modifier selon le périodique
                cible (voir section « Personnalisation » ci-dessous).
    --output    Chemin du dossier de destination (défaut : ./gallica_output).
    --start     Année de début du téléchargement (optionnel).
    --end       Année de fin du téléchargement (optionnel).
    --dpi       Résolution cible parmi 72 / 150 / 300 / 400 / 600 dpi
                (défaut : 300, soit ~2 500 px de large).
    --pause     Délai en secondes entre chaque requête HTTP (défaut : 3.0).
                Augmenter cette valeur si Gallica renvoie des erreurs 429
                (« Too Many Requests »).
    --resume    Ignore les images déjà téléchargées (activé par défaut).

Personnalisation
----------------
Les seuls paramètres à modifier selon votre projet sont regroupés dans la
fonction ``main()`` :

    * Ligne ~186 : ``--ark``   → remplacer la valeur ``default`` par l'ARK
                                  de votre périodique.
    * Ligne ~188 : ``--start`` → remplacer la valeur ``help`` (qui sert ici
                                  d'aide-mémoire) par l'année de début souhaitée,
                                  ou passer la valeur en argument lors de l'appel.
    * Ligne ~189 : ``--end``   → idem pour l'année de fin.
    * Ligne ~192 : ``--pause`` → ajuster si vous observez des erreurs 429.

L'ARK d'un périodique se trouve dans son URL Gallica :
    https://gallica.bnf.fr/ark:/12148/cb32683014r/date
                           ^^^^^^^^^^^^^^^^^^^^^^^^^^^
                           ARK à copier

Dépendances
-----------
    pip install requests

Compatibilité : Python 3.10+

Licence
-------
    MIT — voir fichier LICENSE.

Référence des APIs utilisées
-----------------------------
    * Gallica Issues API :
      https://api.bnf.fr/api-gallica-de-recherche#/
    * IIIF Image API 2.1 :
      https://iiif.io/api/image/2.1/
    * IIIF Presentation API 2.1 (manifest) :
      https://iiif.io/api/presentation/2.1/
"""

import argparse
import re
import sys
import time
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


# ── Constantes ────────────────────────────────────────────────────────────────

# Point d'entrée du service IIIF de Gallica
IIIF_BASE = "https://gallica.bnf.fr/iiif"

# Correspondance DPI → largeur en pixels pour une page A4 numérisée standard.
# Ces valeurs sont des approximations raisonnables ; la résolution réelle
# dépend des conditions de numérisation de chaque document.
DPI_TO_WIDTH = {
    72:  600,
    150: 1270,
    300: 2500,   # recommandé pour le HTR (Handwritten Text Recognition)
    400: 3300,
    600: 5000,
}


# ── Session HTTP avec retry automatique ──────────────────────────────────────

def make_session() -> requests.Session:
    """
    Crée et retourne une session ``requests`` configurée avec :
      - 5 tentatives automatiques en cas d'erreur serveur ou de rate limiting
      - un délai exponentiel entre les tentatives (backoff)
      - un User-Agent identifiant l'usage recherche du script

    Returns
    -------
    requests.Session
    """
    session = requests.Session()
    retry = Retry(
        total=5,                              # nombre maximum de tentatives
        backoff_factor=2,                     # délai : 2s, 4s, 8s, 16s, 32s
        status_forcelist=[429, 500, 502, 503, 504],  # codes HTTP déclenchant un retry
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    # Identification transparente du script auprès du serveur Gallica
    session.headers.update({
        "User-Agent": "gallica-downloader/1.0 (research use; HTR project)"
    })
    return session


# ── Extraction et normalisation de l'ARK ─────────────────────────────────────

def extract_ark(ark_or_url: str) -> str:
    """
    Extrait et normalise un identifiant ARK depuis une chaîne quelconque
    (URL Gallica complète, ARK nu, ARK avec suffixe de fascicule, etc.).

    Exemples d'entrées acceptées :
        "ark:/12148/cb32683014r"
        "https://gallica.bnf.fr/ark:/12148/cb32683014r/date"
        "https://gallica.bnf.fr/ark:/12148/cb32683014r/f3.image"

    Parameters
    ----------
    ark_or_url : str
        Chaîne contenant un ARK Gallica.

    Returns
    -------
    str
        ARK normalisé sous la forme ``ark:/12148/xxxxxxx``.

    Raises
    ------
    SystemExit
        Si aucun ARK valide n'est trouvé dans la chaîne.
    """
    match = re.search(r"(ark:/12148/[a-zA-Z0-9]+)", ark_or_url)
    if not match:
        sys.exit(f"[ERREUR] ARK non reconnu dans : {ark_or_url}")
    return match.group(1)


# ── Récupération de la liste des fascicules ───────────────────────────────────

def fetch_issues(
    ark: str,
    session: requests.Session,
    year_start: int | None = None,
    year_end: int | None = None,
) -> list[dict]:
    """
    Liste tous les fascicules d'un périodique Gallica via le service ``Issues``.

    Fonctionnement en deux étapes :
      1. Appel à ``/services/Issues?ark=.../date`` pour obtenir la liste des
         années disponibles.
      2. Pour chaque année retenue, appel à ``/services/Issues?ark=.../date&date=<année>``
         pour obtenir les ARK individuels de chaque fascicule.

    Parameters
    ----------
    ark : str
        ARK du périodique (ex : ``ark:/12148/cb32683014r``).
    session : requests.Session
        Session HTTP partagée.
    year_start : int, optional
        Année de début du filtrage (incluse).
    year_end : int, optional
        Année de fin du filtrage (incluse).

    Returns
    -------
    list[dict]
        Liste de dictionnaires triés chronologiquement, chacun contenant :
        ``ark``, ``date``, ``year``, ``title``.
    """
    issues = []

    # ── Étape 1 : liste des années disponibles ────────────────────────────────
    url_years = f"https://gallica.bnf.fr/services/Issues?ark={ark}/date"
    resp = session.get(url_years, timeout=30)
    resp.raise_for_status()

    # Le service retourne un XML de la forme : <year>1766</year><year>1767</year>...
    years = re.findall(r"<year>(\d{4})</year>", resp.text)

    # Application du filtre temporel
    years = [
        y for y in years
        if (not year_start or int(y) >= year_start)
        and (not year_end or int(y) <= year_end)
    ]

    if not years:
        return []

    print(
        f"[INFO] {len(years)} année(s) retenue(s) : "
        f"{years[0]} → {years[-1]}"
    )

    # ── Étape 2 : fascicules pour chaque année ────────────────────────────────
    for year in years:
        url_issues = (
            f"https://gallica.bnf.fr/services/Issues?ark={ark}/date&date={year}"
        )
        resp = session.get(url_issues, timeout=30)
        resp.raise_for_status()

        # Chaque fascicule est encodé sous la forme :
        #   <issue ark="bd6t515928163">01 avril 1767</issue>
        # L'ARK peut être court (sans préfixe) ou complet selon les documents.
        for match in re.finditer(
            r'<issue ark="([^"]+)"[^>]*>([^<]*)</issue>', resp.text
        ):
            raw_ark = match.group(1)
            # Normalisation : certains ARK dans ce service sont abrégés
            issue_ark = (
                raw_ark if raw_ark.startswith("ark:/")
                else f"ark:/12148/{raw_ark}"
            )
            date_label = match.group(2).strip()
            issues.append({
                "ark":   issue_ark,
                "date":  date_label or year,   # date complète si disponible
                "year":  year,
                "title": date_label or year,
            })

        # Pause de courtoisie entre les appels pour chaque année
        time.sleep(0.3)

    # Tri chronologique par année (la date complète est une chaîne non normalisée)
    issues.sort(key=lambda x: x["year"])
    print(f"[INFO] {len(issues)} fascicule(s) trouvé(s) au total.")
    return issues


# ── Récupération du manifest IIIF ─────────────────────────────────────────────

def fetch_manifest(ark: str, session: requests.Session) -> dict | None:
    """
    Récupère et retourne le manifest IIIF Presentation 2.1 d'un fascicule.

    Le manifest contient la liste ordonnée des pages (``canvases``) et,
    pour chacune, l'URL de l'image via l'API IIIF Image.

    Parameters
    ----------
    ark : str
        ARK du fascicule (ex : ``ark:/12148/bd6t515928163``).
    session : requests.Session
        Session HTTP partagée.

    Returns
    -------
    dict or None
        Le manifest JSON parsé, ou ``None`` en cas d'erreur.
    """
    url = f"{IIIF_BASE}/{ark}/manifest.json"
    try:
        resp = session.get(url, timeout=30)
        resp.raise_for_status()
        return resp.json()
    except Exception as e:
        print(f"  [WARN] Manifest inaccessible pour {ark} : {e}")
        return None


def extract_page_urls(manifest: dict, width: int) -> list[str]:
    """
    Extrait depuis un manifest IIIF la liste des URLs JPEG de chaque page,
    en ajustant la largeur à la valeur demandée.

    L'API IIIF Image permet de spécifier la taille via le segment d'URL
    ``/full/{largeur},/0/``. Le script remplace la taille présente dans
    l'URL d'origine par la largeur cible.

    Parameters
    ----------
    manifest : dict
        Manifest IIIF parsé (retourné par ``fetch_manifest``).
    width : int
        Largeur cible en pixels (ex : 2500 pour ~300 dpi).

    Returns
    -------
    list[str]
        Liste ordonnée des URLs JPEG, une par page.
    """
    urls = []
    try:
        canvases = manifest["sequences"][0]["canvases"]
        for canvas in canvases:
            resource = canvas["images"][0]["resource"]
            base_url = resource.get("@id", "")

            # Substitution du paramètre de taille dans l'URL IIIF
            # Exemples de formats rencontrés sur Gallica :
            #   .../full/full/0/native.jpg
            #   .../full/2500,/0/native.jpg
            base_url = re.sub(
                r"/full/[^/]+/0/",
                f"/full/{width},/0/",
                base_url
            )

            # Garantit l'extension .jpg
            if not base_url.endswith(".jpg"):
                base_url = re.sub(r"native$", "native.jpg", base_url)
                if not base_url.endswith(".jpg"):
                    base_url += ".jpg"

            urls.append(base_url)

    except (KeyError, IndexError) as e:
        print(f"  [WARN] Structure manifest inattendue : {e}")

    return urls


# ── Téléchargement d'une image ────────────────────────────────────────────────

def download_image(
    url: str,
    dest: Path,
    session: requests.Session,
    pause: float,
) -> bool:
    """
    Télécharge une image JPEG depuis ``url`` et la sauvegarde dans ``dest``.

    Le téléchargement est effectué en streaming pour limiter l'empreinte
    mémoire sur les grandes images. Une pause est appliquée après chaque
    téléchargement réussi pour respecter les limites de débit de Gallica.

    Parameters
    ----------
    url : str
        URL IIIF de l'image à télécharger.
    dest : Path
        Chemin de destination du fichier JPEG.
    session : requests.Session
        Session HTTP partagée.
    pause : float
        Délai en secondes à attendre après le téléchargement.

    Returns
    -------
    bool
        ``True`` si le téléchargement a réussi, ``False`` sinon.
    """
    try:
        resp = session.get(url, timeout=60, stream=True)
        resp.raise_for_status()
        with open(dest, "wb") as f:
            for chunk in resp.iter_content(chunk_size=65536):
                f.write(chunk)
        time.sleep(pause)
        return True
    except Exception as e:
        print(f"    [ERREUR] {url} → {e}")
        return False


# ── Utilitaire : nettoyage des noms de fichiers ───────────────────────────────

def safe_filename(s: str) -> str:
    """
    Remplace les caractères non autorisés dans un nom de fichier/dossier
    (compatibilité Windows, macOS, Linux) et tronque à 80 caractères.

    Parameters
    ----------
    s : str
        Chaîne à nettoyer.

    Returns
    -------
    str
        Nom de fichier/dossier sûr.
    """
    s = re.sub(r"[^\w\-_. ]", "_", s)
    return s.strip()[:80]


# ── Point d'entrée principal ──────────────────────────────────────────────────

def main():
    """
    Point d'entrée du script. Parse les arguments, orchestre le téléchargement
    et produit un résumé final.

    Personnalisation rapide
    -----------------------
    Pour adapter ce script à un autre périodique sans passer d'arguments en
    ligne de commande, modifier les valeurs ``default`` des arguments
    ``--ark``, ``--start``, ``--end`` et ``--pause`` ci-dessous.
    """
    parser = argparse.ArgumentParser(
        description=(
            "Télécharge en masse les pages JPEG d'un périodique Gallica "
            "via l'API IIIF de la BnF."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Exemples :\n"
            "  python gallica_download.py\n"
            "  python gallica_download.py --ark ark:/12148/cb32683014r --start 1780 --end 1789\n"
            "  python gallica_download.py --dpi 150 --pause 2.0 --output ./images\n"
        ),
    )

    # ── Argument principal : ARK du périodique ────────────────────────────────
    # PERSONNALISER : remplacer la valeur default par l'ARK de votre périodique.
    # L'ARK se trouve dans l'URL Gallica du périodique :
    #   https://gallica.bnf.fr/ark:/12148/cb32683014r/date
    #                          ^^^^^^^^^^^^^^^^^^^^^^^^^^^^
    group = parser.add_mutually_exclusive_group(required=False)
    group.add_argument(
        "--ark",
        default="ark:/12148/cb32683014r",
        metavar="ARK",
        help=(
            "ARK pérenne du périodique (ex : ark:/12148/cb32683014r). "
            "Se trouve dans l'URL Gallica du périodique."
        ),
    )

    # ── Dossier de sortie ─────────────────────────────────────────────────────
    parser.add_argument(
        "--output",
        default="./gallica_output",
        metavar="DOSSIER",
        help="Chemin du dossier de destination (défaut : ./gallica_output).",
    )

    # ── Filtre temporel ───────────────────────────────────────────────────────
    # PERSONNALISER : définir les années souhaitées pour limiter le volume
    # de téléchargement.
    parser.add_argument(
        "--start",
        type=int,
        default=None,
        metavar="ANNEE",
        help="Année de début (incluse). Ex : 1766.",
    )
    parser.add_argument(
        "--end",
        type=int,
        default=None,
        metavar="ANNEE",
        help="Année de fin (incluse). Ex : 1768.",
    )

    # ── Résolution ────────────────────────────────────────────────────────────
    parser.add_argument(
        "--dpi",
        type=int,
        default=300,
        choices=sorted(DPI_TO_WIDTH.keys()),
        metavar="DPI",
        help=(
            f"Résolution cible parmi {sorted(DPI_TO_WIDTH.keys())} dpi "
            "(défaut : 300, recommandé pour le HTR)."
        ),
    )

    # ── Pause entre requêtes ──────────────────────────────────────────────────
    # PERSONNALISER : augmenter en cas d'erreurs 429 (Too Many Requests).
    parser.add_argument(
        "--pause",
        type=float,
        default=3.0,
        metavar="SECONDES",
        help=(
            "Délai en secondes entre chaque requête HTTP (défaut : 3.0). "
            "Augmenter si Gallica renvoie des erreurs 429."
        ),
    )

    # ── Reprise de téléchargement ─────────────────────────────────────────────
    parser.add_argument(
        "--resume",
        action="store_true",
        default=True,
        help=(
            "Ignore les images déjà téléchargées (activé par défaut). "
            "Permet de reprendre un téléchargement interrompu."
        ),
    )

    args = parser.parse_args()

    # ── Initialisation ────────────────────────────────────────────────────────
    ark = extract_ark(args.ark)
    width = DPI_TO_WIDTH[args.dpi]
    output_root = Path(args.output)
    output_root.mkdir(parents=True, exist_ok=True)

    print(f"[INFO] ARK périodique : {ark}")
    print(f"[INFO] Résolution     : {args.dpi} dpi (~{width} px de large)")
    print(f"[INFO] Destination    : {output_root.resolve()}")
    if args.start or args.end:
        print(f"[INFO] Période        : {args.start or '?'} → {args.end or '?'}")

    session = make_session()

    # ── 1. Lister les fascicules ──────────────────────────────────────────────
    issues = fetch_issues(ark, session, args.start, args.end)
    if not issues:
        sys.exit(
            "[ERREUR] Aucun fascicule trouvé. "
            "Vérifiez l'ARK et les filtres d'année."
        )

    # ── 2. Boucle principale : fascicule par fascicule ────────────────────────
    total_issues = len(issues)
    total_pages = 0
    errors = []

    for idx, issue in enumerate(issues, 1):

        # Création du dossier de l'année si nécessaire
        year_dir = output_root / issue["year"]
        year_dir.mkdir(exist_ok=True)

        # Nom du sous-dossier : date complète + ARK court pour l'unicité
        ark_short = issue["ark"].split("/")[-1]
        issue_dir_name = safe_filename(f"{issue['date']}_{ark_short}")
        issue_dir = year_dir / issue_dir_name
        issue_dir.mkdir(exist_ok=True)

        print(f"\n[{idx}/{total_issues}] {issue['date']} — {issue['title'][:60]}")
        print(f"  ARK : {issue['ark']}")

        # ── 3. Récupération du manifest IIIF ──────────────────────────────────
        manifest = fetch_manifest(issue["ark"], session)
        # Pause après chaque appel manifest pour éviter le rate limiting
        time.sleep(args.pause)

        if not manifest:
            errors.append(issue["ark"])
            continue

        page_urls = extract_page_urls(manifest, width)
        n_pages = len(page_urls)
        print(f"  {n_pages} page(s) trouvée(s)")

        # ── 4. Téléchargement des pages ───────────────────────────────────────
        for p_idx, page_url in enumerate(page_urls, 1):
            filename = f"p{p_idx:04d}.jpg"
            dest = issue_dir / filename

            # Skip si le fichier existe déjà et semble complet (> 1 Ko)
            if args.resume and dest.exists() and dest.stat().st_size > 1000:
                print(f"  [SKIP] {filename} (déjà présent)")
                continue

            print(f"  Téléchargement page {p_idx}/{n_pages} ...", end="\r")
            ok = download_image(page_url, dest, session, args.pause)
            if not ok:
                errors.append(f"{issue['ark']} p{p_idx}")

        total_pages += n_pages

    # ── 5. Résumé final ───────────────────────────────────────────────────────
    print(f"\n{'=' * 60}")
    print(f"[TERMINÉ] {total_issues} fascicule(s) traité(s), ~{total_pages} page(s) téléchargée(s)")
    print(f"Destination : {output_root.resolve()}")

    if errors:
        print(f"\n[ATTENTION] {len(errors)} erreur(s) rencontrée(s) :")
        for e in errors[:20]:
            print(f"  - {e}")
        log_path = output_root / "errors.log"
        log_path.write_text("\n".join(errors), encoding="utf-8")
        print(f"  → Journal complet : {log_path}")
        print(
            "  → Relancez le script avec --resume pour tenter de récupérer "
            "les fascicules manquants."
        )


if __name__ == "__main__":
    main()
