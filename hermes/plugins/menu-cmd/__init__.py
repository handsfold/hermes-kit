"""Enregistre /menu dans le menu slash pour la decouvrabilite.

Sur Telegram, /menu est intercepte tot dans l'adaptateur (send_menu envoie les
boutons). Quand l'adaptateur ne se charge pas (versions de code decalees), /menu
retombe ici : on affiche alors le menu en TEXTE, ce qui reste utile.

Les categories vivent dans plugins/platforms/telegram/menu_boutons.py. On tente
l'import normal ; s'il echoue (le __init__ du paquet telegram importe
l'adaptateur, qui peut casser), on charge menu_boutons.py seul, par chemin, sans
passer par le paquet. menu_boutons.py ne depend que de `typing`, donc c'est sur.
"""

from __future__ import annotations


def _charger_categories():
    # 1. Import normal — marche si le paquet telegram se charge.
    try:
        from plugins.platforms.telegram import menu_boutons
        return menu_boutons.CATEGORIES
    except Exception:
        pass
    # 2. Repli : charger menu_boutons.py seul, par chemin de fichier, sans
    #    declencher le __init__ du paquet (qui importe l'adaptateur casse).
    try:
        import importlib.util
        import os
        import hermes_cli

        racine = os.path.dirname(os.path.dirname(os.path.abspath(hermes_cli.__file__)))
        chemin = os.path.join(
            racine, "plugins", "platforms", "telegram", "menu_boutons.py"
        )
        spec = importlib.util.spec_from_file_location("_menu_boutons_repli", chemin)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return getattr(mod, "CATEGORIES", None)
    except Exception:
        return None


def _commande_menu(raw_args: str) -> str:
    cats = _charger_categories()
    if not cats:
        return "Menu indisponible sur cette surface."
    lignes = ["Menu — catégories :", ""]
    for titre, cmds in cats:
        noms = " ".join(f"/{c}" for c, _ in cmds)
        lignes.append(f"{titre} : {noms}")
    lignes.append("")
    lignes.append("Astuce : touche une /commande pour la lancer.")
    return "\n".join(lignes)


def register(ctx) -> None:
    ctx.register_command(
        name="menu",
        handler=_commande_menu,
        description="Menu des commandes par catégorie",
    )
