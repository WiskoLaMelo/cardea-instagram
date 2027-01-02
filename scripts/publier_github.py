#!/usr/bin/env python3
"""Publication Instagram de @cardea_edu depuis GitHub Actions (le Mac peut être éteint). Décidé le 17/12/2026.

Le Mac envoie la file d'attente dans a-publier/<AAAA-MM-JJ>-<mot-clé>/ (images 1.jpg…, ou video.mp4 + couverture.jpg,
et legende.txt). Ce programme tourne toutes les heures :
- créneaux du jour (heure de Paris) : 12 h 30, 18 h 30, 20 h 30 ; une publication par créneau passé, au plus une par
  passage, la plus ancienne dont la date est arrivée ;
- fichier PAUSE à la racine : rien ne part ; fichier A-REVOIR dans un dossier : dossier laissé de côté ;
- une actu (« -actu- ») de plus d'un jour est laissée de côté ;
- après publication : publie/<dossier>.json (lien, date) et le dossier est retiré de a-publier/.
Meta va chercher les fichiers à leur adresse publique sur raw.githubusercontent.com (dépôt public).

  python3 publier_github.py            # passage normal
  python3 publier_github.py --essai    # prépare chez Meta la prochaine publication, sans la publier
"""
import json, os, re, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

PARIS = ZoneInfo("Europe/Paris")
IG = "17841477121176005"                      # @cardea_edu
API = "https://graph.facebook.com/v25.0/"
DEPOT = os.environ.get("GITHUB_REPOSITORY", "WiskoLaMelo/cardea-instagram")
BRANCHE = os.environ.get("GITHUB_REF_NAME", "main")
RAW = f"https://raw.githubusercontent.com/{DEPOT}/{BRANCHE}/"
CRENEAUX = [(12, 30), (18, 30), (20, 30)]
GLOBAL = ("API access blocked", "[code 190]", "[code 200]", "[code 10]", "[code 4]", "[code 17]", "[code 32]", "[code 613]", "Session has expired", "Invalid OAuth")


def dire(*a):
    print(*a, flush=True)


def appel(methode, chemin, donnees=None):
    jeton = os.environ["META_TOKEN"].strip()
    corps = urllib.parse.urlencode(donnees).encode() if donnees else None
    req = urllib.request.Request(API + chemin, data=corps, method=methode, headers={"Authorization": "Bearer " + jeton})
    try:
        return json.load(urllib.request.urlopen(req, timeout=120))
    except urllib.error.HTTPError as e:
        try:
            m = json.load(e).get("error", {})
        except Exception:
            m = {"message": str(e)}
        raise RuntimeError(f"Meta a refusé ({chemin.split('?')[0]}) : {m.get('message')} [code {m.get('code')}]")


def attendre(cid, minutes=10):
    fin = time.time() + minutes * 60
    while True:
        etat = appel("GET", f"{cid}?fields=status_code").get("status_code")
        if etat == "FINISHED":
            return
        if etat in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"conteneur {cid} : {etat}")
        if time.time() > fin:
            raise RuntimeError(f"conteneur {cid} pas prêt après {minutes} min")
        time.sleep(15)


def preparer(dossier):
    """Crée le conteneur chez Meta et renvoie son identifiant."""
    rel = f"a-publier/{dossier}/"
    fichiers = sorted(os.listdir(rel))
    legende = open(rel + "legende.txt", encoding="utf-8").read().strip()
    if "video.mp4" in fichiers:
        champs = {"media_type": "REELS", "video_url": RAW + rel + "video.mp4", "caption": legende, "share_to_feed": "true"}
        if "couverture.jpg" in fichiers:
            champs["cover_url"] = RAW + rel + "couverture.jpg"
        cid = appel("POST", f"{IG}/media", champs)["id"]
        attendre(cid, 15)
        return cid
    images = sorted((f for f in fichiers if re.fullmatch(r"\d+\.jpe?g", f)), key=lambda f: int(f.split(".")[0]))
    if not images:
        raise RuntimeError("aucune image")
    if len(images) == 1:
        cid = appel("POST", f"{IG}/media", {"image_url": RAW + rel + images[0], "caption": legende})["id"]
        attendre(cid)
        return cid
    enfants = [appel("POST", f"{IG}/media", {"image_url": RAW + rel + f, "is_carousel_item": "true"})["id"] for f in images]
    for e in enfants:
        attendre(e)
    cid = appel("POST", f"{IG}/media", {"media_type": "CAROUSEL", "children": ",".join(enfants), "caption": legende})["id"]
    attendre(cid)
    return cid


def git(*a):
    subprocess.run(["git", *a], check=True)


def main():
    essai = "--essai" in sys.argv
    if os.path.exists("PAUSE") and not essai:
        dire("PAUSE : rien ne part.")
        return
    maintenant = datetime.now(PARIS)
    auj = maintenant.date()
    os.makedirs("publie", exist_ok=True)
    faits_auj = 0
    for f in os.listdir("publie"):
        try:
            t = json.load(open(os.path.join("publie", f))).get("publie_le_paris", "")
            faits_auj += t.startswith(auj.isoformat())
        except Exception:
            pass
    creneaux_passes = sum(1 for h, m in CRENEAUX if (maintenant.hour, maintenant.minute) >= (h, m))
    file = []
    for nom in sorted(os.listdir("a-publier")) if os.path.isdir("a-publier") else []:
        m = re.match(r"(\d{4}-\d{2}-\d{2})-", nom)
        if not m or os.path.exists(f"a-publier/{nom}/A-REVOIR") or os.path.exists(f"publie/{nom}.json"):
            continue
        jour = date.fromisoformat(m.group(1))
        if jour > auj:
            continue
        if "-actu-" in nom and (auj - jour).days > 1:
            dire("Actu périmée, laissée de côté :", nom)
            continue
        file.append(nom)
    dire(f"{maintenant:%d/%m %H:%M} (Paris) : {creneaux_passes} créneau(x) passé(s), {faits_auj} publication(s) aujourd'hui, {len(file)} prête(s).")
    if not file:
        return
    if not essai and faits_auj >= creneaux_passes:
        dire("Pas de créneau libre pour l'instant.")
        return
    nom = file[0]
    dire("Prochaine :", nom)
    try:
        cid = preparer(nom)
        if essai:
            dire("ESSAI : prête chez Meta, rien n'est publié (le conteneur expirera seul).")
            return
        media = appel("POST", f"{IG}/media_publish", {"creation_id": cid})["id"]
    except RuntimeError as e:
        msg = str(e)
        if essai or any(k in msg for k in GLOBAL):
            raise          # panne générale (badge, compte bloqué…) : on ne touche à rien, on réessaiera
        # problème propre à cette publication : on la met de côté pour ne pas bloquer les suivantes
        open(f"a-publier/{nom}/A-REVOIR", "w").write(f"{datetime.now(PARIS):%d/%m/%Y %H:%M} : {msg}\n")
        git("add", f"a-publier/{nom}/A-REVOIR")
        git("commit", "-q", "-m", f"Mis de côté : {nom}")
        subprocess.run(["git", "push", "-q"])
        raise
    info = appel("GET", f"{media}?fields=permalink,timestamp")
    trace = {"dossier": nom, "media_id": media, "lien": info.get("permalink"), "publie_le": info.get("timestamp"),
             "publie_le_paris": datetime.now(PARIS).isoformat(timespec="minutes"), "publie_par": "GitHub Actions"}
    json.dump(trace, open(f"publie/{nom}.json", "w"), ensure_ascii=False, indent=1)
    dire("PUBLIÉ :", trace["lien"])
    git("rm", "-r", "-q", f"a-publier/{nom}")
    git("add", f"publie/{nom}.json")
    git("commit", "-q", "-m", f"Publié : {nom}")
    for _ in range(3):
        if subprocess.run(["git", "push", "-q"]).returncode == 0:
            return
        subprocess.run(["git", "pull", "-q", "--rebase"])
    raise RuntimeError("publié, mais le dépôt n'a pas pu être mis à jour")


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as e:
        dire("ÉCHEC :", e)
        sys.exit(1)
