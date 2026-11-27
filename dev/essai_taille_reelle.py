#!/usr/bin/env python3
"""Essai du zip publié, tel qu'un joueur le reçoit, sur un faux jeu de taille réelle.
Les fichiers du jeu ne peuvent pas être mis en ligne : chaque fichier d'origine est remplacé par des octets
aléatoires de la même taille. Les fichiers de patch, eux, sont les vrais (mêmes opérations, mêmes tailles).
Le résultat attendu est calculé par vf.py, puis comparé à ce que produit l'installateur essayé.
Sous Windows : zip extrait par Windows, Installer.bat et Desinstaller.bat lancés sans argument (jeu trouvé
via Steam, déclaré dans le registre de la machine d'essai). Ailleurs : vf.py avec le dossier du jeu.
Usage : essai_taille_reelle.py <zip> [dossier de travail]"""
import sys, os, json, shutil, subprocess, hashlib, tempfile, time, zipfile, importlib.util
WIN = os.name == "nt"


def sha(p):
    if not os.path.isfile(p): return None
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()


def run(cmd):
    e = dict(os.environ); e["NJC_NOPAUSE"] = "1"
    t = time.time()
    r = subprocess.run(cmd, env=e, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    for l in r.stdout.decode("utf-8", "replace").strip().splitlines()[-12:]:
        print("      |", l.encode("ascii", "replace").decode())
    print("   -> code %d, %.0f s" % (r.returncode, time.time() - t))
    return r.returncode


def main():
    zp = os.path.abspath(sys.argv[1])
    work = os.path.abspath(sys.argv[2]) if len(sys.argv) > 2 else tempfile.mkdtemp(prefix="vfreel")
    work = os.path.join(work, "Essai réel")
    shutil.rmtree(work, ignore_errors=True); os.makedirs(work)
    dl = os.path.join(work, "Téléchargements", "patch fr")
    if WIN:   # extraction par Windows, comme « Extraire tout »
        ps1 = os.path.join(work, "extraire.ps1")
        open(ps1, "w", encoding="utf-8-sig").write("Expand-Archive -LiteralPath $args[0] -DestinationPath $args[1]\n")
        assert run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps1, zp, dl]) == 0
    else:
        zipfile.ZipFile(zp).extractall(dl)
    pkg = os.path.join(dl, "NeoJunkCity-FR")
    mp = os.path.join(pkg, "patch", "manifest.json")
    M = json.load(open(mp, encoding="utf-8"))
    print("Zip :", os.path.basename(zp), "- patch", M["patch_version"], "- jeu", M["build"], "-", len(M["files"]), "fichiers")
    spec = importlib.util.spec_from_file_location("vf", os.path.join(pkg, "vf.py")); vf = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(vf)

    steam = os.path.join(work, "Steam"); lib = os.path.join(work, "Jeux Steam (D)")
    game = os.path.join(lib, "steamapps", "common", "Neo Junk City"); data = os.path.join(game, "Neo Junk City_Data")
    bak = os.path.join(game, "VF_sauvegarde")
    os.makedirs(os.path.join(steam, "steamapps")); os.makedirs(data)
    open(os.path.join(game, "Neo Junk City.exe"), "wb").write(b"MZ faux")
    # faux fichiers d'origine de la taille réelle, résultat attendu calculé par vf.py
    tmp = os.path.join(work, "attendu.tmp"); orig = {}; new = {}; total = 0
    for f in M["files"]:
        p = os.path.join(data, f["path"].replace("/", os.sep)); os.makedirs(os.path.dirname(p), exist_ok=True)
        h = hashlib.sha256(); left = f["orig_size"]
        with open(p, "wb") as o:
            while left:
                b = os.urandom(min(left, 1 << 22)); o.write(b); h.update(b); left -= len(b)
        vf.apply_patch(p, os.path.join(pkg, "patch", f["patch"]), tmp)
        assert os.path.getsize(tmp) == f["new_size"], f["path"]
        orig[f["path"]] = f["orig_sha256"] = h.hexdigest(); new[f["path"]] = f["new_sha256"] = sha(tmp)
        total += f["orig_size"]
    os.remove(tmp)
    autre = os.path.join(data, "globalgamemanagers"); open(autre, "wb").write(os.urandom(100000)); h_autre = sha(autre)
    json.dump(M, open(mp, "w", encoding="utf-8"))
    print("Faux jeu : %.0f Mo dans %s" % (total / 1e6, game.encode("ascii", "replace").decode()))

    if WIN:
        import winreg
        vdf = '"libraryfolders"\n{\n\t"0"\n\t{\n\t\t"path"\t\t"%s"\n\t}\n\t"1"\n\t{\n\t\t"path"\t\t"%s"\n\t}\n}\n' % (
            steam.replace("\\", "\\\\"), lib.replace("\\", "\\\\"))
        open(os.path.join(steam, "steamapps", "libraryfolders.vdf"), "w", encoding="utf-8").write(vdf)
        k = winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam")
        winreg.SetValueEx(k, "SteamPath", 0, winreg.REG_SZ, steam.replace("\\", "/").lower())
        cmd = lambda act: 'cmd /s /c ""%s""' % os.path.join(pkg, "Installer.bat" if act == "install" else "Desinstaller.bat")
    else:
        cmd = lambda act: [sys.executable, os.path.join(pkg, "vf.py"), act, game]
    fails = []

    def check(cond, what):
        print("  ", "ok  " if cond else "FAIL", what)
        if not cond: fails.append(what)

    def state(ref):
        bad = [n for n in ref if sha(os.path.join(data, n.replace("/", os.sep))) != ref[n]]
        if bad: print("      différents :", bad[:5], len(bad))
        return not bad and sha(autre) == h_autre

    print("== installation")
    check(run(cmd("install")) == 0, "l'installateur se termine sans erreur")
    check(state(new), "les %d fichiers sont exactement ceux attendus" % len(new))
    check(all(sha(os.path.join(bak, n.replace("/", os.sep))) == orig[n] for n in orig), "copies de sécurité des fichiers d'origine")
    check(not os.path.exists(os.path.join(data, "_vf_tmp")), "dossier temporaire supprimé")
    print("== seconde installation")
    check(run(cmd("install")) == 0 and state(new), "sans effet")
    print("== désinstallation")
    check(run(cmd("uninstall")) == 0, "le désinstallateur se termine sans erreur")
    check(state(orig), "les %d fichiers d'origine sont revenus à l'identique" % len(orig))
    check(not os.path.exists(bak), "copies supprimées")
    print("== réinstallation après désinstallation")
    check(run(cmd("install")) == 0 and state(new), "installation")
    print("\nRÉSULTAT :", "tout est bon" if not fails else ("%d échec(s) : %s" % (len(fails), fails)).encode("ascii", "replace").decode())
    shutil.rmtree(work, ignore_errors=True)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
