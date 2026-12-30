#!/usr/bin/env bash
# Test de ouvert-ferme.py : ferme ce que la session a ouvert, rien d'autre.
H=~/.claude/hooks/ouvert-ferme.py; S=test-$$; ok=0
srv() { CLAUDE_CODE_SESSION_ID=$1 python3 -m http.server --bind 127.0.0.1 0 >/dev/null 2>&1 & }
srv $S; ANCIEN=$!              # ma session, mais ne AVANT la note : doit survivre
sleep 3.5
echo "{\"session_id\":\"$S\",\"tool_input\":{\"command\":\"python3 -m http.server 0 &\"}}" | python3 $H note
srv $S; NOUVEAU=$!
srv autre-session; AUTRE=$!    # autre session, meme moment : doit survivre
sleep 1
echo "{\"session_id\":\"$S\"}" | python3 $H ferme; sleep 1
kill -0 $NOUVEAU 2>/dev/null && { echo "ECHEC : serveur de la session encore ouvert"; ok=1; }
kill -0 $ANCIEN 2>/dev/null || { echo "ECHEC : serveur plus ancien ferme a tort"; ok=1; }
kill -0 $AUTRE 2>/dev/null || { echo "ECHEC : serveur d'une autre session ferme"; ok=1; }
kill $ANCIEN $AUTRE $NOUVEAU 2>/dev/null
[ $ok = 0 ] && echo "OK 3 controles"; exit $ok
