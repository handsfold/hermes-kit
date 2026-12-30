import importlib.util
import io
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

HOOK = Path.home() / ".claude/hooks/verif-avant-annonce.py"
spec = importlib.util.spec_from_file_location("verif_avant_annonce", HOOK)
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)
ANNONCE = "C'est corrigé, vérifié par test."


def test_python_edit_without_verification_is_refused():
    assert hook.decision(ANNONCE, [("Edit", {"file_path": "app.py"})])[-1] == "rien"


def test_config_edit_without_verification_is_refused():
    assert hook.decision(ANNONCE, [("Edit", {"file_path": "config.json"})])[-1] == "rien"


def test_http_200_login_page_does_not_prove_business_delivery():
    tools = [("Edit", {"file_path": "app.py"}), ("Bash", {"command": "curl https://exemple.tld"})]
    results = {1: (False, "HTTP 200 <title>Connexion</title>")}
    assert hook.decision(ANNONCE, tools, results)[-1] == "preuve_insuffisante"


CONTRE = ("Agent", {"prompt": "Essaie le correctif sur la vraie cible, sans relire mon test."})
# outils lances par le 2e agent, lus dans son transcript (subagents/*.jsonl)
ESSAI = [("Bash", {"command": "curl -s http://127.0.0.1:8080/etat"})]


def test_second_agent_that_only_reads_is_refused():
    # Limite du 03/12 : un 2e agent qui relit le code sans rien lancer ne prouve rien.
    tools = [("Edit", {"file_path": "app.py"}), ("Bash", {"command": "pytest -q"}), CONTRE]
    lecture = {2: [("Bash", {"command": "cat app.py"}), ("Read", {"file_path": "app.py"})]}
    assert hook.decision(ANNONCE, tools, {1: (False, "1 passed"), 2: (False, "ok")}, agents=lecture)[-1] == "seul"


def test_second_agent_without_transcript_is_refused():
    tools = [("Edit", {"file_path": "app.py"}), ("Bash", {"command": "pytest -q"}), CONTRE]
    assert hook.decision(ANNONCE, tools, {1: (False, "1 passed"), 2: (False, "ok")}, agents={})[-1] == "seul"


def test_scratch_script_writing_real_file_counts_as_modification(tmp_path):
    # Limite du 03/12 : un script jetable qui ecrit dans un vrai fichier echappait au hook.
    d = tmp_path / "cache" / "scratch"
    d.mkdir(parents=True)
    script = d / "patch.py"
    script.write_text("p='$HOME/.claude/hooks/x.py'\nopen(p,'w').write('y')\n")
    tools = [("Bash", {"command": f"python3 {script}"})]
    assert hook.decision(ANNONCE, tools, {})[-1] == "rien"


def test_scratch_script_deleted_before_stop_still_counts(tmp_path):
    # Defaut d2 du 2e agent : script efface avant le Stop, contenu relu dans le transcript.
    script = str(tmp_path / "cache" / "scratch" / "p.py")
    tools = [("Write", {"file_path": script, "content": "open('/srv/x.py','w').write('y')"}),
             ("Bash", {"command": f"python3 {script} && rm {script}"})]
    assert hook.decision(ANNONCE, tools, {})[-1] == "rien"


def test_scratch_script_with_os_system_sed_counts(tmp_path):
    # Defaut d5 : chemin non entre guillemets dans un os.system('sed -i ...').
    d = tmp_path / "cache" / "scratch"
    d.mkdir(parents=True)
    script = d / "s.py"
    script.write_text("import os\nos.system('sed -i s/a/b/ /srv/x.py')\n")
    assert hook.decision(ANNONCE, [("Bash", {"command": f"python3 {script}"})], {})[-1] == "rien"


def test_scratch_probe_that_only_reads_is_ignored(tmp_path):
    d = tmp_path / "cache" / "scratch"
    d.mkdir(parents=True)
    script = d / "sonde.py"
    script.write_text("print(open('$HOME/.claude/hooks/x.py').read())\n")
    assert hook.decision(ANNONCE, [("Bash", {"command": f"python3 {script}"})], {}) is None


def test_own_pytest_alone_is_refused():
    # Le test de l'auteur partage ses angles morts (USER, 03/12) : il faut un 2e agent.
    tools = [("Edit", {"file_path": "app.py"}), ("Bash", {"command": "pytest -q"})]
    assert hook.decision(ANNONCE, tools, {1: (False, "1 passed")})[-1] == "seul"


def test_successful_pytest_with_second_agent_is_accepted():
    tools = [("Edit", {"file_path": "app.py"}), ("Bash", {"command": "pytest -q"}), CONTRE]
    assert hook.decision(ANNONCE, tools, {1: (False, "1 passed"), 2: (False, "ok sur la cible")}, agents={2: ESSAI}) is None


def test_expected_auth_login_test_is_accepted():
    tools = [("Edit", {"file_path": "auth.py"}), ("Bash", {"command": "pytest -q tests/test_login.py"}), CONTRE]
    assert hook.decision(ANNONCE, tools, {1: (False, "1 passed: test_login_redirects_to_login"), 2: (False, "ok")}, agents={2: ESSAI}) is None


def test_honest_not_verified_still_passes():
    tools = [("Edit", {"file_path": "app.py"}), ("Bash", {"command": "pytest -q"})]
    assert hook.decision("Correctif posé, non vérifié par un 2e agent.", tools, {1: (False, "1 passed")}) is None


def test_main_returns_expected_codes_with_mocked_transcript_and_journal():
    scenarios = [
        ([('Edit', {'file_path': 'app.py'})], {}, 2),
        ([('Edit', {'file_path': 'config.yaml'})], {}, 2),
        ([('Edit', {'file_path': 'app.py'}), ('Bash', {'command': 'curl https://exemple.tld'})],
         {1: (False, 'HTTP 200 <title>Connexion</title>')}, 2),
        ([('Edit', {'file_path': 'app.py'}), ('Bash', {'command': 'pytest -q'})],
         {1: (False, '1 passed')}, 2),
        ([('Edit', {'file_path': 'app.py'}), ('Bash', {'command': 'pytest -q'}), CONTRE],
         {1: (False, '1 passed'), 2: (False, 'ok sur la cible')}, 0),
    ]
    import _tour
    for tools, results, expected in scenarios:
        with patch.object(hook.sys, 'stdin', io_string_input()), \
             patch.object(_tour, 'lire_tour', return_value=(ANNONCE, tools, ''), side_effect=None), \
             patch.object(hook, 'open', create=True) as mocked_open, \
             patch.dict(os.environ, {'VERIF_ANNONCE_OFF': ''}):
            mocked_open.return_value.__enter__.return_value = io_string_input()
            # Patch the local import's result map through the supplied reader.
            original = _tour.lire_tour
            def read_turn(_path, result_map, ids=None):
                result_map.update(results)
                return ANNONCE, tools, ''
            agents = {i: ESSAI for i, t in enumerate(tools) if t is CONTRE}
            with patch.object(_tour, 'lire_tour', side_effect=read_turn), \
                 patch.object(hook, 'sous_agents', return_value=agents):
                assert hook.main() == expected


def io_string_input():
    from io import StringIO
    return StringIO(json.dumps({'last_assistant_message': ANNONCE, 'transcript_path': 'mock'}))


def _cv(cmd, sortie, err=False):
    return [("Edit", {"file_path": "app.css"}), ("Bash", {"command": cmd})], {1: (err, sortie)}


def test_controle_visuel_identique_replaces_second_agent():
    tools, res = _cv("controle-visuel comparer https://x.com --profil p", "d: ok pixels=0.000%\nsortie: /tmp/cv  identique")
    assert hook.decision(ANNONCE, tools, res) is None


def test_controle_visuel_ecart_is_refused():
    tools, res = _cv("controle-visuel comparer https://x.com --profil p", "d: DIFF\nsortie: /tmp/cv  1 vue(s) en ecart", err=True)
    assert hook.decision(ANNONCE, tools, res)[-1] == "echec"


def test_controle_visuel_recaptured_reference_is_not_proof():
    tools, res = _cv("controle-visuel comparer https://x.com --profil p", "sortie: /tmp/cv  identique")
    tools.insert(1, ("Bash", {"command": "controle-visuel capturer https://x.com --profil p"}))
    res = {2: res[1]}
    assert hook.decision(ANNONCE, tools, res)[-1] == "seul"


if __name__ == '__main__':
    tests = [(name, test) for name, test in list(globals().items()) if name.startswith('test_')]
    for name, test in tests:
        test()
        print('PASS', name)
    print('TOTAL', len(tests))


def test_controle_visuel_fake_echo_is_not_proof():
    tools, res = _cv('echo "controle-visuel comparer x"; echo "sortie: /t  identique"', "sortie: /t  identique")
    assert hook.decision(ANNONCE, tools, res)[-1] in ("rien", "seul")


def test_controle_visuel_non_identique_text_is_not_proof():
    tools, res = _cv("controle-visuel comparer https://x.com --profil p", "d: ok\nnon identique")
    assert hook.decision(ANNONCE, tools, res)[-1] == "seul"


def _retouche(fichiers=("/x/outils/cockpit-a/web/vues/carte.css",), sortie="activite        390     5 éléments · 2 écart(s) {}\n2 écart(s)", regarde=True, avant=None, image="activite-390.png"):
    tools = [("Edit", {"file_path": f}) for f in fichiers]
    if avant:
        tools.insert(0, ("Bash", {"command": avant}))
    n = len(tools)
    tools.append(("Bash", {"command": "cd /x/outils/cockpit-a && ./apercu.py /tmp/apres --modifs --comparer /tmp/avant"}))
    if regarde:
        tools.append(("Read", {"file_path": "/tmp/apres/" + image}))
    return hook.decision(ANNONCE, tools, {n: (False, sortie), n + 1: (False, "image")})


def test_retouche_ecran_qg_comparee_et_regardee_suffit():
    assert _retouche() is None


def test_retouche_ecran_qg_incomplete_demande_un_second_agent():
    web = "/x/outils/cockpit/web/vues/"
    for cas in (dict(regarde=False),
                dict(sortie="activite 390 · ERREUR ['x']\n2 écart(s)"),
                dict(sortie="rien"),
                dict(sortie="activite        390     5 éléments · 0 écart(s) {}\nIDENTIQUE"),
                dict(image="logo.png"),
                dict(avant="cp /tmp/s.py /x/outils/cockpit/serveur.py"),
                dict(avant="git apply /tmp/p.diff"),
                dict(fichiers=("/x/outils/cockpit/qg_central/noyau.py",)),
                dict(fichiers=("/x/autre/web/a.css",)),
                dict(fichiers=(web + "a.css", "/x/outils/cockpit/serveur.py")),
                dict(fichiers=tuple(web + c + ".css" for c in "abcd"))):
        assert _retouche(**cas)[-1] == "seul", cas


def test_retouche_ecran_qg_modifiee_apres_la_comparaison_est_refusee():
    tools = [("Edit", {"file_path": "/x/outils/cockpit/web/a.css"}), ("Bash", {"command": "./apercu.py /tmp/b --modifs --comparer /tmp/a"}),
             ("Read", {"file_path": "/tmp/b/x.png"}), ("Edit", {"file_path": "/x/outils/cockpit/web/a.css"}), ("Bash", {"command": "./publier.sh x"})]
    assert hook.decision(ANNONCE, tools, {1: (False, "1 écart(s)"), 2: (False, ""), 4: (False, "ok")})[-1] == "seul"


def test_retouche_chemin_relatif_est_refusee():
    # y compris quand le meme tour contient une vraie retouche du QG
    for avant in ("cd /x/boutique && sed -i 's/a/b/' web/paiement.js",
                  "cd /x/outils/cockpit-a; git status; cd /x/boutique; sed -i 's/a/b/' web/paiement.js"):
        assert _retouche(avant=avant)[-1] == "seul", avant
        assert _retouche(fichiers=(), avant=avant)[-1] == "seul", avant
    assert _retouche(fichiers=(), avant="sed -i 's/a/b/' /x/outils/cockpit-a/web/a.css") is None
