#!/usr/bin/env python3
"""pieces : archive et index de toutes les pieces jointes que USER envoie a Hermes.

Pourquoi : le gateway efface `~/.hermes/cache/{images,documents,...}` apres 24 h
(`_housekeeping_cache_cleanup`, gateway/run.py). Mesure du 2026-10-03 : sur 137
pieces citees par USER en 30 jours, 13 existaient encore. Au-dela d'un jour,
l'agent ne pouvait plus rouvrir un passeport, un contrat, une capture.

  pieces collecter            copie les pieces encore en cache, OCR, indexe
  pieces cherche "passeport"  recherche plein texte (legende, description, OCR)
  pieces lire <id|chemin>     texte stocke (OCR/PDF), 3000 car. max (--max)
  pieces recents [--n 10]     les dernieres pieces archivees
  pieces stats                volume archive
  pieces collecter-disques    indexe sur place les disques (sans copie)
  pieces collecter-drive      indexe Google Drive (lecture seule, jeton ~/.config/codex369-google/drive)
  pieces ocr-disques          OCR des images de documents (lent, nice)

Archive : ~/.hermes/pieces/AAAA-MM/ (mode 700, hors Syncthing : il y a des
pieces d'identite). Index : ~/.hermes/pieces/index.db (SQLite FTS5).
Collecte lancee par pieces-collecte.timer (utilisateur, toutes les 20 min).
"""
import tempfile, argparse, fnmatch, hashlib, os, re, shutil, sqlite3, subprocess, sys, time, zipfile
from datetime import datetime
from pathlib import Path

HOME = Path.home()
STATE = HOME / ".hermes/state.db"
ARCH = HOME / ".hermes/pieces"
DB = ARCH / "index.db"
CACHE = str(HOME / ".hermes/cache")

RX = [
    re.compile(r"Image attached at: ([^\]\n]+)\]"),
    re.compile(r"saved at: (" + re.escape(CACHE) + r"/.+?)\. Its text"),
    re.compile(r"(" + re.escape(CACHE) + r"/(?:images|documents|videos|audio)/[^\s\]\)]+)"),
]
BRUIT = re.compile(r"Gateway message origin \(JSON data.*", re.S)
IMG = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff"}


def base():
    ARCH.mkdir(mode=0o700, exist_ok=True)
    os.chmod(ARCH, 0o700)
    con = sqlite3.connect(DB, timeout=120)
    con.executescript("""
    create table if not exists pieces(
      sha text primary key, nom text, archive text, source text, sujet text,
      session_id text, msg_id integer, recu_le real, taille integer);
    create virtual table if not exists pieces_fts using fts5(
      sha unindexed, nom, contexte, ocr, tokenize='trigram remove_diacritics 1');
    create table if not exists vus(chemin text primary key);
    create table if not exists exemplaires(chemin text primary key, sha text, taille integer, mtime real, ocr integer default 1);
    create index if not exists ex_sha on exemplaires(sha);
    """)
    return con


def ocr(p: Path) -> str:
    ext = p.suffix.lower()
    try:
        if ext in IMG:
            r = subprocess.run(["tesseract", str(p), "-", "-l", "tha+fra+eng"],
                               capture_output=True, text=True, timeout=90)
            return r.stdout.strip()
        if ext == ".pdf":
            r = subprocess.run(["pdftotext", "-layout", "-l", "20", str(p), "-"],
                               capture_output=True, text=True, timeout=90)
            return r.stdout.strip()
        if ext in {".txt", ".md", ".csv", ".json"}:
            return p.read_text(errors="replace")[:200_000]
        if ext in {".docx", ".odt"}:
            with zipfile.ZipFile(p) as z:
                xml = z.read("word/document.xml" if ext == ".docx" else "content.xml")
            return re.sub(r"<[^>]+>", " ", xml.decode("utf-8", "replace"))[:200_000]
    except Exception as e:  # une piece illisible ne bloque pas la collecte
        return f"(OCR impossible : {e.__class__.__name__})"
    return ""


def collecter(args):
    con = base()
    st = sqlite3.connect(f"file:{STATE}?mode=ro", uri=True, timeout=120)
    sujets = {r[0]: f"{r[1]}/{r[2] or '-'} {r[3] or ''}".strip()
              for r in st.execute("select id, source, thread_id, title from sessions")}
    depuis = time.time() - args.jours * 86400
    rows = st.execute(
        "select id, session_id, content, timestamp from messages where role='user' "
        "and timestamp > ? and content like ? order by id", (depuis, f"%{CACHE}%"))
    neuf = perdu = 0
    for mid, sid, contenu, ts in rows:
        chemins = []
        for rx in RX:
            for c in rx.findall(contenu or ""):
                c = c.strip()
                if c not in chemins and not any(c in x for x in chemins):
                    chemins.append(c)
        for c in chemins:
            if con.execute("select 1 from vus where chemin=?", (c,)).fetchone():
                continue
            p = Path(c)
            if not p.is_file():
                perdu += 1
                continue
            sha = hashlib.sha256(p.read_bytes()).hexdigest()
            con.execute("insert or ignore into vus values(?)", (c,))
            if con.execute("select 1 from pieces where sha=?", (sha,)).fetchone():
                continue
            d = datetime.fromtimestamp(ts)
            dest = ARCH / d.strftime("%Y-%m") / f"{d:%Y%m%d-%H%M}_{p.name}"
            dest.parent.mkdir(mode=0o700, exist_ok=True)
            shutil.copy2(p, dest)
            texte = BRUIT.sub("", contenu or "").strip()[:8000]
            con.execute("insert into pieces values(?,?,?,?,?,?,?,?,?)",
                        (sha, p.name, str(dest), sujets.get(sid, "?").split(" ")[0],
                         sujets.get(sid, "?"), sid, mid, ts, dest.stat().st_size))
            con.execute("insert into pieces_fts values(?,?,?,?)",
                        (sha, p.name, texte, ocr(dest)))
            con.commit()
            neuf += 1
    con.commit()
    if not args.silencieux or neuf:
        print(f"{neuf} piece(s) archivee(s) · {perdu} deja effacee(s) par le gateway")


def collecter_disques(args):
    import pieces_disques
    con = base()
    neuf = ignore = n = 0
    for chemin, taille, mtime in pieces_disques.candidats(args.racine or pieces_disques.RACINES):
        if con.execute("select 1 from exemplaires where chemin=? and taille=? and mtime=?",
                       (chemin, taille, mtime)).fetchone():
            ignore += 1
            continue
        h = hashlib.sha256()
        try:
            with open(chemin, "rb") as f:
                while bloc := f.read(1 << 20):
                    h.update(bloc)
        except OSError:  # fichier disparu ou illisible entre le parcours et la lecture
            continue
        sha = h.hexdigest()
        ext = pieces_disques.extension(chemin)
        if ext in {"pdf", "txt", "docx", "odt"}:
            ocr_etat = 1
        elif ext in {"jpg", "jpeg", "png", "webp"} and (args.racine or pieces_disques.indice_ocr(chemin)):  # dossiers chauds : toute image
            ocr_etat = 0
        else:
            ocr_etat = 2
        con.execute("insert or replace into exemplaires values(?,?,?,?,?)",
                    (chemin, sha, taille, mtime, ocr_etat))
        if not con.execute("select 1 from pieces where sha=?", (sha,)).fetchone():
            con.execute("insert into pieces values(?,?,?,?,?,?,?,?,?)",
                        (sha, os.path.basename(chemin), chemin, "disque",
                         os.path.dirname(chemin), None, None, mtime, taille))
            con.execute("insert into pieces_fts values(?,?,?,?)",
                        (sha, os.path.basename(chemin), chemin,
                         ocr(Path(chemin)) if ocr_etat == 1 else ""))
            neuf += 1
        n += 1
        if n % 200 == 0:
            con.commit()
    con.commit()
    print(f"{neuf} piece(s) neuve(s) · {ignore} ignoree(s)")


def collecter_ocr(args):
    con = base()
    n = 0
    filtre = [os.path.realpath(r).rstrip("/") + "/*" for r in args.racine or ["/"]]
    for chemin, sha in con.execute("select chemin, sha from exemplaires where ocr=0").fetchall():
        if not any(fnmatch.fnmatchcase(chemin, f) for f in filtre):
            continue
        p = Path(chemin)
        if not p.is_file():
            con.execute("update exemplaires set ocr=2 where chemin=?", (chemin,))
        else:
            con.execute("update pieces_fts set ocr=? where sha=?", (ocr(p), sha))
            con.execute("update exemplaires set ocr=1 where chemin=?", (chemin,))
        n += 1
        if n % 20 == 0:
            con.commit()
    con.commit()


def collecter_drive(args):
    import pieces_drive as D
    con = base()
    dr = D.Drive()
    fichiers = list(dr.liste())
    rel = D.chemins(fichiers)
    neuf = ignore = erreurs = 0
    types = {}
    for f in fichiers:
        if f["mimeType"] == D.DOSSIER:
            continue
        chemin = D.chemin_exemplaire(f["id"], rel[f["id"]])
        mtime = datetime.fromisoformat(f["modifiedTime"].replace("Z", "+00:00")).timestamp()
        taille = int(f.get("size") or 0)
        if con.execute("select 1 from exemplaires where chemin=? and mtime=?", (chemin, mtime)).fetchone():
            ignore += 1
            continue
        try:
            texte = dr.texte(f, ocr)
        except Exception as e:  # un fichier illisible ne bloque pas la passe
            texte, erreurs = "", erreurs + 1
            print(f"  {f['name']}: {e.__class__.__name__}", file=sys.stderr)
        sha = hashlib.sha256(("gdrive:" + f["id"]).encode()).hexdigest()
        con.execute("insert or replace into exemplaires values(?,?,?,?,1)", (chemin, sha, taille, mtime))
        con.execute("delete from pieces where sha=?", (sha,))
        con.execute("delete from pieces_fts where sha=?", (sha,))
        con.execute("insert into pieces values(?,?,?,?,?,?,?,?,?)",
                    (sha, f["name"], chemin, "drive", os.path.dirname(rel[f["id"]]) or "Drive",
                     None, None, mtime, taille))
        con.execute("insert into pieces_fts values(?,?,?,?)", (sha, f["name"], chemin, texte))
        con.commit()
        neuf += 1
        t = f["mimeType"].split("/")[-1].replace("vnd.google-apps.", "gdoc-")
        types[t] = types.get(t, 0) + 1
        if neuf % 50 == 0:
            print(f"  ... {neuf} indexes", flush=True)
    print(f"{neuf} fichier(s) drive indexe(s) · {ignore} ignore(s) · {erreurs} erreur(s) · types {types}")


def afficher(rows):
    for nom, archive, sujet, ts, extrait in rows:
        print(f"{datetime.fromtimestamp(ts):%Y-%m-%d %H:%M}  [{sujet[:60]}]")
        print(f"   {archive}")
        if extrait:
            print("   " + re.sub(r"\s+", " ", extrait)[:220])


COPIE = re.compile(r"\s*\(\d+\)|_\d+_|[\s_-]*cop(?:ie|y)")
GENERIQUE = re.compile(r"^(doc|img|dsc|pxl|scan|photo|image)[-_ ]?\d|wa\d{4}")  # nom genere par un appareil


def qualite(chemin, taille, mtime, mots=()) -> float:
    nom = os.path.basename(chemin).lower()
    q = 0.0
    if COPIE.search(nom):
        q -= 40
    if GENERIQUE.search(nom):
        q -= 20
    if any(m in nom for m in (".lisible", ".extracted", "cropped")):
        q -= 30
    q += min(taille / 1e6, 10) * 3
    if nom.endswith(".pdf"):
        q += 15
    if time.time() - mtime < 365 * 86400:
        q += 10
    if any(m.lower() in nom for m in mots):
        q += 20
    return q


def cle_copie(chemin):
    """(dossier, nom sans motif de copie ni .lisible) : deux copies d'un meme document."""
    nom = COPIE.sub("", os.path.basename(chemin).lower()).replace(".lisible", "")
    return os.path.dirname(chemin), nom


def grouper(trouves, exemplaires, mots):
    """trouves : sha -> ligne SQL ; exemplaires : sha -> [(chemin, taille, mtime)].
    Rend [(qualite, ligne du meilleur, [chemins tries])] tries par qualite decroissante."""
    parent = {sha: sha for sha in trouves}

    def racine(s):
        while parent[s] != s:
            s = parent[s]
        return s
    par_cle = {}
    for sha, ex in exemplaires.items():
        for chemin, _, _ in ex:
            autre = par_cle.setdefault(cle_copie(chemin), sha)
            parent[racine(sha)] = racine(autre)
    groupes = {}
    for sha, ex in exemplaires.items():
        for chemin, taille, mtime in ex:
            groupes.setdefault(racine(sha), []).append(
                (qualite(chemin, taille, mtime, mots), chemin, sha))
    res = []
    for g in groupes.values():
        g.sort(key=lambda x: -x[0])
        res.append((g[0][0], trouves[g[0][2]], [c for _, c, _ in g]))
    return sorted(res, key=lambda x: -x[0])


def cherche(args):
    con = base()
    mots = [m.replace('"', '') for m in args.question.split() if len(m) >= 3]
    if not mots:
        sys.exit("Mot trop court : 3 caracteres minimum (index par trigrammes).")
    sql = ("select f.sha, p.archive, p.sujet, p.recu_le, "
           "snippet(pieces_fts, -1, '[', ']', ' ... ', 40) from pieces_fts f "
           "join pieces p on p.sha=f.sha where pieces_fts match ? "
           "order by bm25(pieces_fts) limit ?")
    try:
        rows = con.execute(sql, (" ".join(f'"{m}"' for m in mots), args.n * 5)).fetchall()
    except sqlite3.OperationalError:
        rows = []
    if not rows:  # repli : un seul mot suffit
        rows = con.execute(sql, (" OR ".join(f'"{m}"' for m in mots), args.n * 5)).fetchall()
    trouves = {r[0]: r for r in rows}
    exemplaires = {}
    for sha, archive, *_ in rows:
        ex = [tuple(e) for e in con.execute(
            "select chemin, taille, mtime from exemplaires where sha=?", (sha,))]
        if archive and archive not in (e[0] for e in ex):
            ex.append((archive, None, None))
        vus = [e for e in ex if e[0].startswith("drive://")]  # distants : valeurs stockees
        for chemin, _, _ in ex:  # taille et mtime reels, chemins absents ignores
            if chemin.startswith("drive://"):
                continue
            try:
                st = os.stat(chemin)
            except OSError:
                continue
            vus.append((chemin, st.st_size, st.st_mtime))
        if vus:
            exemplaires[sha] = vus
    groupes = grouper(trouves, exemplaires, mots)[:args.n]
    if not groupes:
        print("Aucune piece ne correspond.")
    for _, (sha, _, sujet, ts, extrait), chemins in groupes:
        print(f"{datetime.fromtimestamp(ts):%Y-%m-%d %H:%M}  [{(sujet or '')[:60]}]  id:{sha[:10]}")
        print(f"   {chemins[0]}")
        if extrait:
            print("   " + re.sub(r"\s+", " ", extrait)[:220])
        if len(chemins) > 1:
            print(f"   autres copies: {len(chemins) - 1}")
            for c in chemins[1:]:
                print(f"      {c}")


def lire(args):
    con = base()
    q = args.cible
    if os.path.exists(q):
        q = (con.execute("select sha from exemplaires where chemin=?", (os.path.realpath(q),)).fetchone() or [q])[0]
    ids = [r[0] for r in con.execute("select sha from pieces where sha like ?", (q + "%",))]
    if len(ids) != 1:
        sys.exit("id inconnu ou ambigu" if not ids else f"id ambigu ({len(ids)} pieces)")
    sha = ids[0]
    arch, ts, taille = con.execute("select archive, recu_le, taille from pieces where sha=?", (sha,)).fetchone()
    chemins = [c for (c,) in con.execute("select chemin from exemplaires where sha=?", (sha,)) if os.path.exists(c) or c.startswith("drive://")]
    if arch and os.path.exists(arch) and arch not in chemins:
        chemins.append(arch)
    chemins.sort(key=lambda c: c.startswith("drive://") or -qualite(c, os.path.getsize(c), os.path.getmtime(c)))  # meilleure copie d'abord, comme cherche
    texte = (con.execute("select ocr from pieces_fts where sha=?", (sha,)).fetchone() or [""])[0] or ""
    if not texte.strip() and chemins and not chemins[0].startswith("drive://"):  # pas de texte stocke : un seul OCR, puis memorise
        texte = ocr(Path(chemins[0]))
        if not texte.strip() and chemins[0].lower().endswith(".pdf"):  # PDF scanne : 3 premieres pages
            with tempfile.TemporaryDirectory() as d:
                subprocess.run(["pdftoppm", "-r", "200", "-l", "3", "-png", chemins[0], d + "/p"], timeout=120)
                texte = "\n".join(ocr(Path(d, f)) for f in sorted(os.listdir(d)))
        con.execute("update pieces_fts set ocr=? where sha=?", (texte, sha))
        con.execute("update exemplaires set ocr=1 where sha=?", (sha,))
        con.commit()
    print(f"{sha[:10]} | {chemins[0] if chemins else arch} | {datetime.fromtimestamp(ts):%Y-%m-%d} | "
          f"{(taille or 0) // 1024} Ko | autres copies: {max(len(chemins) - 1, 0)}")
    if chemins and chemins[0].startswith("drive://"):
        print("https://drive.google.com/file/d/" + chemins[0].split("/")[2] + "/view")
    print(re.sub(r"[ \t]{2,}", "  ", texte.strip())[:args.max] or "(aucun texte)")


def recents(args):
    con = base()
    afficher(con.execute(
        "select p.nom, p.archive, p.sujet, p.recu_le, substr(f.contexte,1,200) "
        "from pieces p join pieces_fts f on f.sha=p.sha where p.source != 'disque' order by p.recu_le desc limit ?",
        (args.n,)).fetchall())


def stats(args):
    con = base()
    n, t = con.execute("select count(*), coalesce(sum(taille),0) from pieces").fetchone()
    print(f"{n} pieces archivees, {t/1e6:.1f} Mo, dans {ARCH}")
    for s, k in con.execute("select source, count(*) from pieces group by 1 order by 2 desc"):
        print(f"   {s}: {k}")


def main():
    ap = argparse.ArgumentParser(prog="pieces", description=__doc__.split("\n")[0])
    sp = ap.add_subparsers(dest="cmd", required=True)
    a = sp.add_parser("collecter"); a.add_argument("--jours", type=float, default=3)
    a.add_argument("--silencieux", action="store_true"); a.set_defaults(f=collecter)
    a = sp.add_parser("cherche"); a.add_argument("question"); a.add_argument("--n", type=int, default=8)
    a.set_defaults(f=cherche)
    a = sp.add_parser("lire", help="texte stocke d'une piece (id de cherche ou chemin)")
    a.add_argument("cible"); a.add_argument("--max", type=int, default=3000); a.set_defaults(f=lire)
    a = sp.add_parser("recents"); a.add_argument("--n", type=int, default=10); a.set_defaults(f=recents)
    sp.add_parser("stats").set_defaults(f=stats)
    a = sp.add_parser("collecter-disques", help="indexe sur place les disques de hote-1 (nom, texte PDF)")
    a.add_argument("--racine", action="append", help="limite a ce dossier (repetable)"); a.set_defaults(f=collecter_disques)
    sp.add_parser("collecter-drive", help="indexe Google Drive (lecture seule, texte exporte/OCR)").set_defaults(f=collecter_drive)
    a = sp.add_parser("ocr-disques", help="OCR tesseract des images de documents deja indexees")
    a.add_argument("--racine", action="append", help="limite a ce dossier (repetable)"); a.set_defaults(f=collecter_ocr)
    args = ap.parse_args()
    args.f(args)


if __name__ == "__main__":
    main()
