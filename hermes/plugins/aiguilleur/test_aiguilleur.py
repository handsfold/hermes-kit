"""Un sujet tiers ne doit jamais atteindre le modele d'aiguillage. Lancer avec le python du gateway."""
import importlib.util, sys
from pathlib import Path
H = Path.home() / ".hermes"
def charge(nom, p):
    s = importlib.util.spec_from_file_location(nom, p, submodule_search_locations=[str(p.parent)])
    m = importlib.util.module_from_spec(s); sys.modules[nom] = m; s.loader.exec_module(m); return m
charge("masque_provider", H / "plugins/masque-provider/__init__.py").installer_modules()
a = charge("aiguilleur_t", H / "plugins/aiguilleur/__init__.py")
lignes, envois = [], []
a._journal = lignes.append
mod, _, _ = a._index(600)
mod.requete = lambda t, p, _o=mod.requete: envois.append((t, p)) or _o(t, p)
def faux(*x, **k): raise RuntimeError("coupe")
mod.appel_llm = faux
hist = [{"role": "assistant", "content": "PUBLIC"},
        {"role": "assistant", "content": "SECRET", "display_metadata": {"provider": "tiers"}}]
go = lambda model: a.router(session_id="t", user_message="fais moi un audit SEO du site", conversation_history=hist,
                            platform="telegram", model=model)
for m in ("deepseek-v4.1-flash-abliterated", "glm-5.3-flash-abliterated"):
    go(m); assert not envois and lignes[-1]["voie"] == "masque", (m, envois, lignes[-1])
go("gpt-6.2-sol")
assert envois == [("fais moi un audit SEO du site", "PUBLIC")] and lignes[-1]["voie"] == "repli", (envois, lignes[-1])
sys.modules["agent.provider_mask_fuites"] = None  # masque absent : rien ne sort
envois.clear(); go("gpt-6.2-sol"); assert not envois and lignes[-1]["voie"] == "masque"
print("ok aiguilleur", lignes[0]["choix"])
