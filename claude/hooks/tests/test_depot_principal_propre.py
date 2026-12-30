import json, os, subprocess, tempfile, time, unittest, shutil
H = os.path.expanduser("~/.claude/hooks/depot-principal-propre.py")
RACINE = os.path.expanduser("~/Bureau/Projets/perso")

REG = tempfile.mktemp(prefix="reg-depots-")
ENV = dict(os.environ, DEPOT_REGISTRE=REG)

JNL = tempfile.mktemp(prefix="jnl-depots-")
ENV["DEPOT_JOURNAL"] = JNL

def run(fp, sid="s1"):
    t = time.time()
    r = subprocess.run(["python3", H], input=json.dumps({"session_id": sid, "tool_input": {"file_path": fp}}), capture_output=True, text=True, env=ENV)
    return r.returncode, r.stdout, time.time() - t

def run_bash(cmd, cwd, sid="s1", entree=None):
    e = entree or {"session_id": sid, "tool_name": "Bash", "cwd": cwd, "tool_input": {"command": cmd}}
    r = subprocess.run(["python3", H], input=json.dumps(e), capture_output=True, text=True, env=ENV)
    return r.returncode, r.stdout

class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(dir=RACINE, prefix="zz-test-hook-")
        g = lambda *a, d=self.d: subprocess.run(["git", "-C", d, *a], check=True, capture_output=True)
        g("init", "-q"); g("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "i")
        self.g = g
        for f in (REG, REG + ".lock"):
            if os.path.exists(f): os.remove(f)
    def tearDown(self):
        shutil.rmtree(self.d); shutil.rmtree(self.d + "-wt", ignore_errors=True)
    def charge(self, n, d=None):
        for i in range(n): open(os.path.join(d or self.d, f"f{i}"), "w").close()
    def test_rappel(self):
        self.charge(11); rc, out, dt = run(self.d + "/f0")
        self.assertEqual(rc, 0); self.assertIn("11 fichiers", out); self.assertLess(dt, 0.3)
    def test_sous_seuil(self):
        self.charge(10); self.assertEqual(run(self.d + "/f0")[1], "")
    def test_variable_hors_depot(self):
        # 28/12 : écrire dans $S (dossier temporaire) ne réserve pas le dépôt ; écrire dedans, si
        for cmd in ("echo x > $INCONNUE/f", "S=/tmp/zz; echo x > $S/f", "S=/tmp/zz\necho x > ${S}/f"):
            run_bash(cmd, self.d, "s1")
            self.assertEqual(run_bash("echo x > g", self.d, "s2")[1], "", cmd)
            os.remove(REG)
        run_bash(f"R={self.d}; echo x > $R/f", "/tmp", "s1")
        self.assertIn("deny", run_bash("echo x > g", self.d, "s2")[1])
    def test_worktree_secondaire(self):
        self.g("worktree", "add", "-q", "-b", "b", self.d + "-wt"); self.charge(15, self.d + "-wt")
        self.assertEqual(run(self.d + "-wt/f0")[1], "")
    def test_hors_projets(self):
        self.assertEqual(run("/tmp/x")[1], "")

    def test_deux_sessions(self):
        self.assertEqual(run(self.d + "/a", "s1")[1], "")
        self.assertEqual(run(self.d + "/a", "s1")[1], "")  # meme session : libre
        out = run(self.d + "/b", "s2")[1]
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "deny")
    def test_deux_sessions_worktree_libre(self):
        run(self.d + "/a", "s1"); self.g("worktree", "add", "-q", "-b", "b", self.d + "-wt")
        self.assertEqual(run(self.d + "-wt/a", "s2")[1], "")
    def test_petite_correction(self):
        run(self.d + "/a", "s1"); open(os.path.join(self.d, ".git", "petite-correction"), "w").close()
        self.assertEqual(run(self.d + "/b", "s2")[1], "")
    def test_touch_echappatoire_libre(self):
        run(self.d + "/a", "s1")
        self.assertEqual(run_bash("touch " + os.path.join(self.d, ".git", "petite-correction"), self.d, "s2")[1], "")
    def test_fenetre_expiree(self):
        json.dump({os.path.realpath(self.d + "/.git"): {"s1:": time.time() - 1300}}, open(REG, "w"))
        self.assertEqual(run(self.d + "/b", "s2")[1], "")

    def refuse(self, out):
        return out and json.loads(out)["hookSpecificOutput"].get("permissionDecision") == "deny"
    def test_bash_ecritures_refusees(self):
        run(self.d + "/a", "s1")
        for cmd in ("sed -i s/a/b/ f.txt", "echo x > f.txt", "echo x >> f.txt", "echo x | tee f.txt",
                    "mv a.txt f.txt", "cp a.txt f.txt", "rm f.txt"):
            with self.subTest(cmd=cmd):
                self.assertTrue(self.refuse(run_bash(cmd, self.d, "s2")[1]))
    def test_bash_lecture_et_hors_depot(self):
        run(self.d + "/a", "s1")
        for cmd in ("ls -la", "cat f.txt", "echo x > /tmp/zz-x", "sed s/a/b/ f.txt"):
            with self.subTest(cmd=cmd):
                self.assertEqual(run_bash(cmd, self.d, "s2")[1], "")
    def test_bash_cp_source_et_cd(self):
        run(self.d + "/a", "s1")
        self.assertEqual(run_bash("cp f.txt /tmp/zz-x", self.d, "s2")[1], "")  # source seule : pas une ecriture
        self.assertTrue(self.refuse(run_bash(f"cd {self.d} && echo x > f.txt", "/tmp", "s2")[1]))
    def test_bash_contournements_refuses(self):
        run(self.d + "/a", "s1")
        for cmd in ("echo x>f", "echo x>>f", "ls 2>f", "ls &>f", "echo $(echo x > f)", "echo `tee f`",
                    "ls | xargs rm", "ls | xargs -n1 mv", "find . -name f -delete", "find . -exec rm {} +",
                    "truncate -s 0 f", "dd if=/dev/zero of=f", "install a f", "ln -sf a f",
                    "python3 -c \"open('f','w').write('x')\"", "perl -pi -e s/a/b/ f",
                    "git checkout -- f", "git restore f", "git reset --hard", "git clean -fd"):
            with self.subTest(cmd=cmd):
                self.assertTrue(self.refuse(run_bash(cmd, self.d, "s2")[1]))
        self.assertTrue(self.refuse(run_bash(f"git -C {self.d} reset --hard", "/tmp", "s2")[1]))
    def test_bash_lectures_pures_libres(self):
        run(self.d + "/a", "s1")
        for cmd in ("cat f", "grep -r x .", "git status", "git log --oneline", "git diff", "ls", "ls > /dev/null",
                    "ls 2>/dev/null", "ls 2>&1", "ls >/dev/null 2>&1", "find . -name f",  # git checkout main : refusé depuis le 03/12 (change la branche de la voisine)
                    "python3 -c 'print(1)'"):
            with self.subTest(cmd=cmd):
                self.assertEqual(run_bash(cmd, self.d, "s2")[1], "")
    def test_bash_cd_initial_et_lecture_python_libres(self):
        # Faux refus vus le 03/12 : le dossier de départ restait visé malgré un `cd` en tête.
        run(self.d + "/a", "s1")
        for cmd in ("python3 -c \"import json; print(json.load(open('/etc/hostname')))\"",
                    "cd /tmp && echo x | tee zz-g.txt", "cd /tmp; sed -i s/a/b/ zz-g.txt",
                    "cd /tmp && python3 -c \"open('zz-g','w')\""):
            with self.subTest(cmd=cmd):
                self.assertEqual(run_bash(cmd, self.d, "s2")[1], "")
        self.assertTrue(self.refuse(run_bash("echo x | tee f; cd /tmp", self.d, "s2")[1]))
    def test_bash_python_lecture_puis_texte_libre(self):
        # Limite du 03/12 : `open(` et 'w' hors du code python (message de commit) faisaient refuser.
        run(self.d + "/a", "s1")
        cmd = "python3 -c 'print(1)' && git log -1 --format=\"open('f','w')\""
        self.assertEqual(run_bash(cmd, self.d, "s2")[1], "")
        self.assertTrue(self.refuse(run_bash("python3 -c \"import os; open('f','w')\"", self.d, "s2")[1]))
    def test_bash_cd_au_milieu(self):
        # Faux refus du 03/12 : `cd` vers un dossier jetable au milieu de la commande.
        run(self.d + "/a", "s1")
        for cmd in ("T=$(mktemp -d) && cd $T && printf a > .gitattributes && git restore config.yaml",
                    "echo ok && cd /tmp && git restore zz-f", "ls; cd /tmp\necho x | tee zz-g.txt"):
            with self.subTest(cmd=cmd):
                self.assertEqual(run_bash(cmd, self.d, "s2")[1], "")
        for cmd in ("cd /tmp && cd " + self.d + " && git restore f", "git restore f && cd /tmp",
                    "cd /tmp; cd -- " + self.d + "; echo x > f"):
            with self.subTest(cmd=cmd):
                self.assertTrue(self.refuse(run_bash(cmd, "/tmp", "s2")[1] or run_bash(cmd, self.d, "s2")[1]))
    def test_defauts_2e_agent(self):
        # Défauts trouvés par le 2e agent le 03/12 : touch non vu, corps de heredoc lu comme commande.
        run(self.d + "/a", "s1")
        self.assertTrue(self.refuse(run_bash("touch new.txt", self.d, "s2")[1]))
        cmd = "python3 - <<'P'\nprint('a > b')\nimport x; x.tee = 1\nP"
        self.assertEqual(run_bash(cmd, self.d, "s2")[1], "")
        self.assertTrue(self.refuse(run_bash("cat > f.py <<'P'\nx\nP", self.d, "s2")[1]))
    def test_limites_restantes(self):
        # 3 limites laissées le 03/12 : bash -c, git checkout -b, petite-correction sans borne.
        run(self.d + "/a", "s1")
        for cmd in ("bash -c 'echo x > f.txt'", 'sh -c "rm a"', "bash -lc 'cd sous && touch y'",
                    "git checkout -b nouv", "git switch main", "git stash pop", "git -C . merge b"):
            self.assertTrue(self.refuse(run_bash(cmd, self.d, "s2")[1]), cmd)
        for cmd in ("bash -c 'cat a'", "git stash list", "git log -1", "git checkout-index --help"):
            self.assertEqual(run_bash(cmd, self.d, "s2")[1], "", cmd)
        open(os.path.join(self.d, ".git", "petite-correction"), "w").close()
        self.assertEqual(run(self.d + "/b", "s2")[1], "")  # fichier libre : permis
        self.assertTrue(self.refuse(run(self.d + "/a", "s2")[1]))  # fichier de s1 : refusé
        self.assertTrue(self.refuse(run_bash("git checkout -b x", self.d, "s2")[1]))  # dépôt entier : refusé
        self.assertEqual(run(self.d + "/a", "s1")[1], "")  # s1 n'est pas bloquée par la correction de s2
    def test_contournements_2e_passe(self):
        # 2e agent, 03/12 : texte envoyé à un shell, eval calculé, git add -A qui prend les fichiers voisins.
        run(self.d + "/a", "s1")
        for cmd in ("echo 'touch f' | bash", "printf 'rm a' | sh", "bash <<< 'touch f'", 'eval "$(echo touch f)"',
                    "curl -s x | bash", "git add -A", "git add .", "git commit -am x", "git commit -a -m x"):
            self.assertTrue(self.refuse(run_bash(cmd, self.d, "s2")[1]), cmd)
        for cmd in ("echo 'cat a' | bash", "git add a", "git commit -m 'fix -a b' a", "git commit --amend --no-edit a"):
            self.assertEqual(run_bash(cmd, self.d, "s2")[1], "", cmd)
    def test_contournements_3e_passe(self):
        # 2e agent, 3e passe 03/12 : shell derrière un préfixe, source, script lancé, git add/commit larges.
        run(self.d + "/a", "s1")
        open(os.path.join(self.d, "ecrit.sh"), "w").write("echo x > sortie.txt\n")
        open(os.path.join(self.d, "lit.sh"), "w").write("cat a\n")
        for cmd in ("echo 'touch f' | /bin/bash", "echo 'touch f' | env bash", "echo x | sudo bash", "echo x | (bash)",
                    "echo x | ssh h bash", "echo x | python3", "python3 - <<< 'open(1)'", "bash < ecrit.sh",
                    "source ecrit.sh", ". ecrit.sh", "bash ecrit.sh", "./ecrit.sh",
                    "git add -- .", "git add *", "git add :/", "git add -uA", "git commit --all -m x", "git commit -m x -a"):
            self.assertTrue(self.refuse(run_bash(cmd, self.d, "s2")[1]), cmd)
        for cmd in ("bash lit.sh", "source lit.sh", "git commit -m 'fix -a b' a", "bash --version", "echo x | sha256sum",
                    "curl -s x | python3 -c 'import json,sys; print(json.load(sys.stdin))'", "python3 -m json.tool a"):
            self.assertEqual(run_bash(cmd, self.d, "s2")[1], "", cmd)
    def test_interpreteur_nomme_sans_etre_lance(self):
        # 29/12 : faux refus relevés sur 14 jours ; le vrai envoi à un shell reste refusé juste après.
        run(self.d + "/a", "s1")
        for cmd in ("PY=~/venv/bin/python; $PY --version", "git ls-files | grep -E '\\.(js|py|sh|css)$'",
                    "python3 -V; /usr/bin/python3 -V", "ls | grep -iE 'wol|dash|qg'"):
            self.assertEqual(run_bash(cmd, self.d, "s2")[1], "", cmd)
        for cmd in ("PY=/x/python; echo x | python3", "cat <<'E' >/dev/null\nl'été\nE\necho 'touch f' | bash",
                    'X="$(cat x.py | python3)"', 'echo "$(cat x.py | python3 -)" ; ls', 'echo "$(date)" | python3; echo "x"',
                    'printf "import os\nopen(1)" | python3 && echo "ok"', 'echo "l1\nl2"; cat x.py | python3; echo "ok"',
                    "echo it\\'s | bash; echo it\\'s", "ls # l'un\ncat x | bash; ls # l'autre"):
            self.assertTrue(self.refuse(run_bash(cmd, self.d, "s2")[1]), cmd)
    def test_journal_petite_correction(self):
        run(self.d + "/a", "s1"); open(os.path.join(self.d, ".git", "petite-correction"), "w").close()
        run(self.d + "/b", "s2")
        self.assertIn("petite-correction", open(JNL).read())
    def test_journal_erreur_laisse_passer(self):
        rc, out = run_bash("", "", entree={"tool_name": "Bash", "tool_input": "pas-un-dict"})
        self.assertEqual((rc, out), (0, ""))
        self.assertIn("erreur", open(JNL).read())

unittest.main()
