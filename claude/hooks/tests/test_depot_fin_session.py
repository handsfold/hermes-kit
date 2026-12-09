"""Garde dépôt principal (04/12) : la fin réelle d'une session libère le dépôt tout de suite.

Un faux `claude` (copie de python3, comm = claude) porte l'appel du hook, comme le vrai CLI.
DEPOT_HOOK permet de rejouer les tests sur l'ancienne version (preuve du rouge).
"""
import json, os, shutil, signal, subprocess, sys, tempfile, time, unittest, uuid

H = os.environ.get("DEPOT_HOOK", os.path.expanduser("~/.claude/hooks/depot-principal-propre.py"))
RACINE = os.path.expanduser("~/Bureau/Projets/perso")
SCR = os.environ.get("TMPDIR", tempfile.gettempdir())
FAUX = os.path.join(tempfile.mkdtemp(dir=SCR, prefix="fauxclaude-"), "claude")
shutil.copy("/usr/bin/python3", FAUX)
REG = tempfile.mktemp(dir=SCR, prefix="reg-fin-")
ENV = {k: v for k, v in dict(os.environ, DEPOT_REGISTRE=REG, DEPOT_JOURNAL=REG + ".log").items()
       if k != "PROXY_TOUR"}  # la session qui lance les tests peut tourner sous le proxy
# Le faux claude lance le hook puis selon le mode (argv[3]) : 'garder' reste vivant jusqu'à une ligne
# sur stdin, 'erreur' sort en code 1, 'enfant' laisse un `setsid sleep 60` détaché (pid dans argv[4]).
PORTEUR = ("import subprocess,sys;m=sys.argv[3];r=subprocess.run(['python3',sys.argv[1]],input=sys.argv[2],"
           "capture_output=True,text=True)\n"
           "if m=='enfant':open(sys.argv[4],'w').write(str(subprocess.Popen(['setsid','sleep','60'],"
           "stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).pid))\n"
           "if m=='tmux':subprocess.run(['tmux','-L',sys.argv[4].rsplit('/',1)[1],'new-session','-d'])\n"
           "print(r.stdout.strip() or 'OK',flush=True);m=='garder' and sys.stdin.readline();sys.exit(m=='erreur')")
# Père qui imite claude-proxy (server.js dans son cmdline) : il lance le faux claude avec PROXY_TOUR.
PERE = (f"import os,subprocess,sys;env=dict(os.environ);sys.argv[2] and env.update(PROXY_TOUR=sys.argv[2]);"
        f"subprocess.run([{FAUX!r},'-c',{PORTEUR!r},{H!r},sys.argv[1],sys.argv[3],sys.argv[4]],env=env)")


def ev(sid, fp, **k):
    return json.dumps({"session_id": sid, "tool_name": "Write", "tool_input": {"file_path": fp}, **k})


def direct(e):
    return subprocess.run(["python3", H], input=e, capture_output=True, text=True, env=ENV).stdout


def par_claude(e, garder=False):
    """Appel du hook porté par un faux processus claude. Rend (sortie, processus ou None)."""
    p = subprocess.Popen([FAUX, "-c", PORTEUR, H, e, "garder" if garder else "-"], env=ENV,
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    out = p.stdout.readline().strip()
    if not garder:
        p.wait()
        return out, None
    return out, p


def par_proxy(e, tour, mode):
    """Appel du hook porté par un faux `claude -p` lancé par un faux claude-proxy.
    Rend (sortie, x) : x = Popen du père ('garder'), pid de l'enfant détaché ('enfant'), sinon None."""
    fpid = tempfile.mktemp(dir=SCR, prefix="pid-enfant-")
    p = subprocess.Popen(["python3", "-c", PERE, e, tour or "", mode, fpid, "/x/claude-proxy/server.js"],
                         env=ENV, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    out = p.stdout.readline().strip()
    if mode == "garder":
        return out, p
    p.wait()
    if mode == "enfant":
        pid = int(open(fpid).read()); os.remove(fpid)
        return out, pid
    return out, None


def enfants(pid):
    try:
        return [int(x) for x in open(f"/proc/{pid}/task/{pid}/children").read().split()]
    except OSError:
        return []


class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(dir=RACINE, prefix="zz-test-fin-")
        self.g = lambda *a: subprocess.run(["git", "-C", self.d, "-c", "user.name=t", "-c", "user.email=t@t", *a],
                                           check=True, capture_output=True, text=True)
        self.g("init", "-q", "-b", "main")
        self.g("commit", "-q", "--allow-empty", "-m", "i")
        for f in (REG, REG + ".lock"):
            if os.path.exists(f):
                os.remove(f)
        self.vivants = []
        self.pids = []  # processus lancés hors Popen (faux claude sous le père, enfants détachés)

    def tearDown(self):
        for p in self.vivants:
            self.pids += enfants(p.pid)
            p.kill(); p.wait()
        for pid in self.pids:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        shutil.rmtree(self.d)

    def garde(self, sid, fp):
        out, p = par_claude(ev(sid, fp), garder=True)
        self.vivants.append(p)
        return out, p

    def test_session_terminee_libere(self):
        self.assertEqual(par_claude(ev("A", self.d + "/a"))[0], "OK")
        self.assertEqual(direct(ev("B", self.d + "/b")), "")

    def test_session_vivante_protege_puis_fin(self):
        self.assertEqual(self.garde("A", self.d + "/a")[0], "OK")
        self.assertIn('"deny"', direct(ev("B", self.d + "/b")))
        p = self.vivants.pop(); p.stdin.write("\n"); p.stdin.flush(); p.wait()  # fin normale
        self.assertEqual(direct(ev("B", self.d + "/b")), "")

    def test_crash_libere(self):
        _, p = self.garde("A", self.d + "/a")
        p.send_signal(signal.SIGKILL); p.wait(); self.vivants.remove(p)
        self.assertEqual(direct(ev("B", self.d + "/b")), "")

    def test_pid_reutilise(self):
        """Même PID vivant mais autre heure de démarrage : l'entrée est celle d'un mort."""
        depot = os.path.realpath(self.d + "/.git")
        json.dump({depot: {"A:": time.time()}, "#proc": {"A:": [os.getpid(), "1"]}}, open(REG, "w"))
        self.assertEqual(direct(ev("B", self.d + "/b")), "")
        debut = open(f"/proc/{os.getpid()}/stat").read().rsplit(")", 1)[1].split()[19]
        json.dump({depot: {"A:": time.time()}, "#proc": {"A:": [os.getpid(), debut]}}, open(REG, "w"))
        self.assertIn('"deny"', direct(ev("B", self.d + "/b")))

    def test_entree_heritee_sans_identite_protege(self):
        depot = os.path.realpath(self.d + "/.git")
        json.dump({depot: {"A:": time.time()}}, open(REG, "w"))
        self.assertIn('"deny"', direct(ev("B", self.d + "/b")))

    def test_hermes_sans_processus_claude_protege(self):
        self.assertEqual(direct(ev("hermes:abc", self.d + "/a")), "")
        self.assertIn('"deny"', direct(ev("B", self.d + "/b")))

    def test_claude_vivant_bloque_hermes(self):
        self.garde("A", self.d + "/a")
        self.assertIn('"deny"', direct(ev("hermes:abc", self.d + "/b")))

    def test_session_end_libere(self):
        self.garde("A", self.d + "/a")
        self.assertIn('"deny"', direct(ev("B", self.d + "/b")))
        par_claude(json.dumps({"hook_event_name": "SessionEnd", "session_id": "A"}))  # hors proxy
        self.assertEqual(direct(ev("B", self.d + "/b")), "")

    def test_subagent_stop_libere_le_parent(self):
        out, p = par_claude(ev("S", self.d + "/a", agent_id="x"), garder=True); self.vivants.append(p)
        self.assertIn('"deny"', direct(ev("S", self.d + "/b")))  # parent bloqué par son sous-agent
        direct(json.dumps({"hook_event_name": "SubagentStop", "session_id": "S", "agent_id": "x"}))
        self.assertEqual(direct(ev("S", self.d + "/b")), "")

    def test_fusion_reelle_apres_fin_garde_les_changements(self):
        open(self.d + "/a.txt", "w").write("base\n"); self.g("add", "a.txt"); self.g("commit", "-qm", "a")
        self.g("checkout", "-qb", "chantier"); open(self.d + "/b.txt", "w").write("neuf\n")
        self.g("add", "b.txt"); self.g("commit", "-qm", "b"); self.g("checkout", "-q", "main")
        # session A modifie a.txt sans commiter, encore vivante : la fusion est refusée
        _, p = self.garde("A", self.d + "/a.txt"); open(self.d + "/a.txt", "a").write("travail A\n")
        fusion = {"session_id": "B", "tool_name": "Bash", "cwd": self.d,
                  "tool_input": {"command": "git merge --no-edit chantier"}}
        self.assertIn('"deny"', direct(json.dumps(fusion)))
        p.stdin.write("\n"); p.stdin.flush(); p.wait(); self.vivants.remove(p)
        self.assertEqual(direct(json.dumps(fusion)), "")
        self.g("merge", "-q", "--no-edit", "chantier")
        self.assertEqual(open(self.d + "/a.txt").read(), "base\ntravail A\n")
        self.assertTrue(os.path.exists(self.d + "/b.txt"))

    # --- sous claude-proxy : PROXY_TOUR suit le tour au-delà du `claude -p` ---
    B = property(lambda self: direct(ev("B", self.d + "/b")))

    def proxy_garde(self, sid, fp, tour):
        out, p = par_proxy(ev(sid, fp), tour, "garder")
        self.vivants.append(p)
        return out, p

    def finir(self, p):
        p.stdin.write("\n"); p.stdin.flush(); p.wait(); self.vivants.remove(p)

    def test_proxy_fin_normale_libere(self):
        self.assertEqual(par_proxy(ev("P", self.d + "/a"), uuid.uuid4().hex, "fin")[0], "OK")
        self.assertEqual(self.B, "")

    def test_proxy_erreur_libere(self):
        self.assertEqual(par_proxy(ev("P", self.d + "/a"), uuid.uuid4().hex, "erreur")[0], "OK")
        self.assertEqual(self.B, "")

    def test_proxy_garde_protege_puis_fin(self):
        _, p = self.proxy_garde("P", self.d + "/a", uuid.uuid4().hex)
        self.assertIn('"deny"', self.B)
        self.finir(p)
        self.assertEqual(self.B, "")

    def test_proxy_interruption_sigkill_libere(self):
        _, p = self.proxy_garde("P", self.d + "/a", uuid.uuid4().hex)
        self.assertIn('"deny"', self.B)
        faux = enfants(p.pid)
        self.assertEqual(len(faux), 1)
        os.kill(faux[0], signal.SIGKILL); p.wait(); self.vivants.remove(p)
        self.assertEqual(self.B, "")

    def test_proxy_enfant_actif_protege(self):
        out, pid = par_proxy(ev("P", self.d + "/a"), uuid.uuid4().hex, "enfant")
        self.pids.append(pid)
        self.assertEqual(out, "OK")
        self.assertIn('"deny"', self.B)
        os.kill(pid, signal.SIGKILL)
        for _ in range(50):  # l'enfant détaché est réclamé par init : attendre que /proc le perde
            if not os.path.exists(f"/proc/{pid}"):
                break
            time.sleep(0.05)
        self.assertEqual(self.B, "")

    def test_proxy_tmux_inactif_libere_puis_enfant_protege(self):
        # cas réel 04/12 : tour 0ae2581f gardé par un `-bash` tmux sans enfant, verrou jusqu'à la fenêtre
        sock = "zz-garde-" + uuid.uuid4().hex[:8]
        tm = lambda *a: subprocess.run(["tmux", "-L", sock, *a], capture_output=True)
        self.addCleanup(tm, "kill-server")
        p = subprocess.Popen(["python3", "-c", PERE, ev("P", self.d + "/a"), uuid.uuid4().hex, "tmux",
                              os.path.join(SCR, sock), "/x/claude-proxy/server.js"], env=ENV,
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.assertEqual(p.stdout.readline().strip(), "OK"); p.wait()
        time.sleep(0.3)
        self.assertEqual(self.B, "")  # shell inactif : fin du tour, dépôt libre
        direct(ev("B", self.d + "/b")); open(REG, "w").write("{}")
        p = subprocess.Popen(["python3", "-c", PERE, ev("P", self.d + "/a"), uuid.uuid4().hex, "-", "x",
                              "/x/claude-proxy/server.js"], env=ENV, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        p.stdout.readline(); p.wait()
        tour = json.load(open(REG))["#proc"]["P:"][2]
        tm("new-session", "-d", "-e", f"PROXY_TOUR={tour}", "sleep 60")  # enfant actif du tour
        time.sleep(0.3)
        self.assertIn('"deny"', self.B)

    def test_hermes_bail_fin_de_tour(self):
        g = subprocess.Popen(["sleep", "60"]); self.vivants.append(g)
        hp = [g.pid, open(f"/proc/{g.pid}/stat").read().rsplit(")", 1)[1].split()[19]]
        self.assertEqual(direct(ev("hermes:abc", self.d + "/a", hermes_proc=hp)), "")
        self.assertIn('"deny"', direct(ev("B", self.d + "/b")))
        direct(json.dumps({"hook_event_name": "SessionEnd", "session_id": "hermes:xyz", "hermes_proc": hp}))  # autre session
        self.assertIn('"deny"', direct(ev("B", self.d + "/b")))
        direct(json.dumps({"hook_event_name": "SessionEnd", "session_id": "hermes:abc", "hermes_proc": hp}))  # fin du tour
        self.assertEqual(direct(ev("B", self.d + "/b")), "")

    def test_hermes_enfant_fond_retient(self):
        """Un processus de fond lancé par le tour (HERMES_SESSION_ID) survit au tour : le dépôt reste tenu."""
        g = subprocess.Popen(["sleep", "60"]); self.vivants.append(g)
        hp = [g.pid, open(f"/proc/{g.pid}/stat").read().rsplit(")", 1)[1].split()[19]]
        autre = subprocess.Popen(["sleep", "60"], env={**os.environ, "HERMES_SESSION_ID": "autre"})
        self.vivants.append(autre)
        enfant = subprocess.Popen(["sleep", "60"], env={**os.environ, "HERMES_SESSION_ID": "abc"})
        self.vivants.append(enfant)
        self.assertEqual(direct(ev("hermes:abc", self.d + "/a", hermes_proc=hp)), "")
        fin = json.dumps({"hook_event_name": "SessionEnd", "session_id": "hermes:abc", "hermes_proc": hp})
        direct(fin)
        self.assertIn('"deny"', direct(ev("B", self.d + "/b")))
        enfant.kill(); enfant.wait()
        direct(fin)  # l'enfant HERMES_SESSION_ID=autre, encore vivant, ne retient pas
        self.assertEqual(direct(ev("B", self.d + "/b")), "")

    def test_hermes_relais_porte_la_session_libere(self):
        """garde-claude.py (relais) et le hook héritent HERMES_SESSION_ID du gateway : ils ne retiennent pas."""
        g = subprocess.Popen(["sleep", "60"]); self.vivants.append(g)
        hp = [g.pid, open(f"/proc/{g.pid}/stat").read().rsplit(")", 1)[1].split()[19]]
        direct(ev("hermes:abc", self.d + "/a", hermes_proc=hp))
        fin = json.dumps({"hook_event_name": "SessionEnd", "session_id": "hermes:abc", "hermes_proc": hp})
        relais = "import subprocess,sys;subprocess.run(['python3',sys.argv[1]],input=sys.argv[2],text=True)"
        subprocess.run(["python3", "-c", relais, H, fin], env={**ENV, "HERMES_SESSION_ID": "abc"})
        self.assertEqual(direct(ev("B", self.d + "/b")), "")

    def test_hermes_crash_gateway_libere(self):
        g = subprocess.Popen(["sleep", "60"])
        hp = [g.pid, open(f"/proc/{g.pid}/stat").read().rsplit(")", 1)[1].split()[19]]
        direct(ev("hermes:abc", self.d + "/a", hermes_proc=hp))
        self.assertIn('"deny"', direct(ev("B", self.d + "/b")))
        g.kill(); g.wait()
        self.assertEqual(direct(ev("B", self.d + "/b")), "")

    def test_proxy_reprise_nouveau_tour(self):
        self.assertEqual(par_proxy(ev("P", self.d + "/a"), uuid.uuid4().hex, "fin")[0], "OK")
        self.proxy_garde("P", self.d + "/a", uuid.uuid4().hex)
        self.assertIn('"deny"', self.B)
        self.assertEqual(direct(ev("P", self.d + "/b")), "")

    def test_proxy_sans_tour_ne_libere_pas(self):
        """Sous claude-proxy sans PROXY_TOUR, la mort du `claude -p` ne prouve pas la fin."""
        self.assertEqual(par_proxy(ev("P", self.d + "/a"), None, "fin")[0], "OK")
        self.assertIn('"deny"', self.B)

    def test_proxy_fusion_reelle_apres_fin_garde_les_changements(self):
        open(self.d + "/a.txt", "w").write("base\n"); self.g("add", "a.txt"); self.g("commit", "-qm", "a")
        self.g("checkout", "-qb", "chantier"); open(self.d + "/b.txt", "w").write("neuf\n")
        self.g("add", "b.txt"); self.g("commit", "-qm", "b"); self.g("checkout", "-q", "main")
        # tour proxy P modifie a.txt sans commiter, encore vivant : la fusion est refusée
        _, p = self.proxy_garde("P", self.d + "/a.txt", uuid.uuid4().hex)
        open(self.d + "/a.txt", "a").write("travail P\n")
        fusion = {"session_id": "B", "tool_name": "Bash", "cwd": self.d,
                  "tool_input": {"command": "git merge --no-edit chantier"}}
        self.assertIn('"deny"', direct(json.dumps(fusion)))
        self.finir(p)
        self.assertEqual(direct(json.dumps(fusion)), "")
        self.g("merge", "-q", "--no-edit", "chantier")
        self.assertEqual(open(self.d + "/a.txt").read(), "base\ntravail P\n")
        self.assertTrue(os.path.exists(self.d + "/b.txt"))

if __name__ == "__main__":
    unittest.main()
