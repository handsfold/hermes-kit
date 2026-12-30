"""Reconstitue les bulles WhatsApp depuis les vues Android, avec ou sans identifiants."""
from datetime import datetime, timedelta
import re
from zoneinfo import ZoneInfo

PAQUETS = {"com.whatsapp", "com.whatsapp.w4b"}
JOURS = ("lundi mardi mercredi jeudi vendredi samedi dimanche "
         "monday tuesday wednesday thursday friday saturday sunday").split()
HEURE = re.compile(r"(?:[01]?\d|2[0-3]):[0-5]\d(?:\s?[ap]m)?", re.I)
STATUT = re.compile(r"(?:lu|vu|envoyé|distribué|livré|read|sent|delivered|seen)(?:[., ]+(?:à |at )?\d.*)?", re.I)
DATE = re.compile(r"\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|\d{1,2} [^\W\d_]+\.? \d{4}|[a-zA-Z]+ \d{1,2}, \d{4}")
LIGNE = re.compile(r"^\[([GD?])\] [^|]+\| ([^|]+) \| (.+)$")


def jour_affiche(texte, aujourd):
    mot = texte.casefold().replace("’", "'")
    if mot in ("today", "aujourd'hui"):
        jours = 0
    elif mot in ("yesterday", "hier"):
        jours = 1
    elif mot in JOURS:
        jours = (aujourd.weekday() - JOURS.index(mot)) % 7 or 7
    else:
        return texte if DATE.fullmatch(texte) else ""
    return f"{texte} {aujourd - timedelta(days=jours):%d/%m/%Y}"


def lire_vues(racine, bornes, largeur):
    """Les anciennes versions du Pixel fournissent seulement la place et le libellé."""
    paquet = next((n.get("package") for n in racine.iter("node") if n.get("package") in PAQUETS), None)
    if not paquet:
        return None
    vues = []
    for n in racine.iter("node"):
        if n.get("package") != paquet:
            continue
        texte = (n.get("text") or n.get("content-desc") or "").strip()
        texte = " ".join(texte.replace("\u200e", "").replace("\u200f", "").split())
        if not texte:
            continue
        ident = (n.get("resource-id") or "").split("/")[-1]
        b = bornes(n)
        gauche, droite = (round(100 * b[0] / largeur), round(100 * b[2] / largeur)) if b else (0, 100)
        vue = (ident, texte, gauche, droite)
        if not vues or vue != vues[-1]:
            vues.append(vue)
    return conversation(paquet, vues, datetime.now(ZoneInfo("Asia/Bangkok")).date())


def conversation(paquet, vues, aujourd):
    if any(ident.startswith("conversations_row_") for ident, *_ in vues):
        return None
    nom, debut = "", 0
    for i, (ident, texte, gauche, droite) in enumerate(vues[:14]):
        if ident == "conversation_contact_name":
            nom, debut = texte, i + 1
        elif texte.casefold() in ("photo de profil", "profile photo", "profile picture") and i + 1 < len(vues):
            nom, debut = vues[i + 1][1], i + 2
        elif texte.casefold() in ("plus d'options", "plus d’options", "more options") and droite > 85:
            debut = i + 1
            break
    if not any(ident == "message_text" or HEURE.fullmatch(t) for ident, t, _, _ in vues[debut:]):
        return None
    if not nom and not any(v[0] in ("entry", "message_text") for v in vues):
        return None

    jour = "jour inconnu"
    message = None
    bulles = []

    def ajouter(heure="heure inconnue", accuse=False):
        contenu, g, d, _ = message
        if accuse or (d >= 76 and g >= 14):
            cote, auteur = "D", "USER"
        elif g <= 12 and d < 91:
            cote, auteur = "G", "contact"
        else:
            cote, auteur = "?", "auteur incertain"
        bulles.append(f"[{cote}] {auteur} | {jour} {heure} | {contenu[:4000]}")

    for i in range(debut, len(vues)):
        ident, texte, gauche, droite = vues[i]
        suivant = vues[i + 1] if i + 1 < len(vues) else ("", "", 0, 0)
        if ident in ("entry", "emoji_picker_btn", "input_attach_button") or texte.casefold().startswith("emojis, gif") or (
                not ident and gauche <= 15 and droite >= 55 and texte.casefold() in ("message", "type a message")
                and not HEURE.fullmatch(suivant[1])):
            break
        if ident.startswith("quoted_") or ident in ("status", "message_status"):
            continue
        if ident != "message_text":
            date = jour_affiche(texte, aujourd)
            if date and (ident in ("date_header", "date_divider") or abs(gauche + droite - 100) <= 10):
                if message and message[3]:
                    ajouter()
                jour = date
                message = None
                continue
            if re.match(r"^(?:lire la vidéo|play video|transférer (?:la vidéo|la photo|le message)|forward video)$", texte, re.I):
                continue
            if STATUT.fullmatch(texte) and gauche >= 85:
                continue
            if re.search(r"messages? (?:non lus?|unread)|unread messages?|chiffrés de bout en bout|end-to-end encrypted", texte, re.I):
                continue
        if ident == "message_text" or not HEURE.fullmatch(texte):
            if message and message[3]:
                if ident != "message_text":
                    continue
                ajouter()
            message = (texte, gauche, droite, ident == "message_text")
            continue
        if not message:
            continue
        # Les durées audio (0:01) précèdent l'heure de la bulle.
        if HEURE.fullmatch(suivant[1]) and suivant[0] != "message_text":
            continue
        accuse = suivant[0] in ("status", "message_status") or (
            suivant[0] != "message_text" and suivant[2] >= 85 and STATUT.fullmatch(suivant[1]))
        ajouter(texte, accuse)
        message = None
    if message and message[3]:
        ajouter()
    if not bulles:
        return None
    entete = f"Appli au premier plan : {paquet}\nContact WhatsApp : {nom[:150]}\n"
    fin, taille = [], len(entete)
    for bulle in reversed(bulles):
        taille += len(bulle) + 1
        if taille > 5950:
            break
        fin.append(bulle)
    return entete + "\n".join(reversed(fin))
