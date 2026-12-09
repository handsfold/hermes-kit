#!/usr/bin/env python3
"""Hook Stop conservé comme no-op : ne jamais arrêter un AVD automatiquement.

Les émulateurs peuvent être partagés avec une session parente ou un utilisateur.
Leur arrêt exige une demande explicite; aucun appel adb n’est effectué ici.
"""

# Intentionnellement vide : Stop Claude Code ne possède pas les émulateurs.
