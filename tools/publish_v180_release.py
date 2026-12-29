"""Publica el paquete ya validado; usa el acceso ya iniciado en gh."""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from tools.prepare_v180_release import ROOT, TAG, digest, verify_executable

REPO = "FoorKeM/buscador-de-codigos"
FOLDER = ROOT / "dist"
PACKAGE = FOLDER / f"BuscadorCodigos-{TAG}.zip"
NOTES = ROOT / "dist" / "release-notes-v180.md"
LAUNCHER = ROOT / "dist" / "release-assets-v180" / "BuscadorCodigos.exe"
ENV = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never", GH_PROMPT_DISABLED="1")
ENV.pop("GH_DEBUG", None)


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, env=ENV, text=True,
                          capture_output=True, check=True).stdout.strip()


def gh(*args):
    return subprocess.run(["gh", *args], cwd=ROOT, env=ENV, text=True,
                          encoding="utf-8", capture_output=True, check=True,
                          timeout=300).stdout.strip()


def api(path):
    return json.loads(gh("api", f"repos/{REPO}/{path}"))


def release():
    return next((item for item in api("releases?per_page=30") if item["tag_name"] == TAG), None)


def inspect():
    repo = json.loads(gh("api", f"repos/{REPO}"))
    latest = api("releases/latest")
    checks = api("commits/master/check-runs")["check_runs"]
    status = api("commits/master/status")
    assert repo["default_branch"] == "master" and repo["permissions"]["push"]
    assert latest["tag_name"] in ("v179", TAG), "Cambió la versión oficial; revisar antes de reemplazarla."
    assert all(c["status"] == "completed" and c["conclusion"] in ("success", "neutral", "skipped") for c in checks)
    assert all(s["state"] == "success" for s in status["statuses"])
    current = release()
    print(json.dumps({"repository": REPO, "default_branch": repo["default_branch"],
                      "latest": latest["tag_name"], "checks": len(checks), "statuses": len(status["statuses"]),
                      TAG: {"draft": current["draft"], "id": current["id"]} if current else None,
                      "assets": [{"name": a["name"], "size": a["size"]} for a in latest["assets"]]}, ensure_ascii=False), flush=True)


def prepare_launcher():
    """Conservar exactamente el lanzador 1.1 distribuido en v179."""
    previous = api("releases/tags/v179")
    asset = next(a for a in previous["assets"] if a["name"] == LAUNCHER.name)
    LAUNCHER.parent.mkdir(exist_ok=True)
    if not LAUNCHER.exists():
        gh("release", "download", "v179", "--repo", REPO, "--pattern", LAUNCHER.name, "--dir", str(LAUNCHER.parent))
    assert LAUNCHER.stat().st_size == asset["size"]
    assert asset.get("digest") == "sha256:" + digest(LAUNCHER), "El lanzador no coincide con el publicado en v179."
    git("diff", "--exit-code", "HEAD", "--", "launcher.py")
    print("Mismo lanzador 1.1 de v179 verificado por SHA-256; no se requiere otro acceso.", flush=True)


def verify_asset(item):
    report = json.loads((ROOT / "dist" / "validation-v180.json").read_text(encoding="utf-8"))
    assert digest(PACKAGE) == report["zip_sha256"]
    # Comprobar también los bytes recuperados de GitHub antes de publicar el borrador.
    with tempfile.TemporaryDirectory(prefix="buscador-release-download-") as folder:
        for path in (PACKAGE, LAUNCHER):
            asset = next(a for a in item["assets"] if a["name"] == path.name)
            assert asset["state"] == "uploaded" and asset["size"] == path.stat().st_size
            if asset.get("digest"):
                assert asset["digest"] == "sha256:" + digest(path)
            gh("release", "download", TAG, "--repo", REPO, "--pattern", path.name, "--dir", folder)
            assert digest(Path(folder) / path.name) == digest(path)
    print("Descargas de GitHub: ZIP y lanzador coinciden con los archivos validados.", flush=True)


def publish():
    inspect()
    prepare_launcher()
    sha = git("rev-parse", "HEAD")
    git("diff", "--exit-code", "HEAD", "--", "buscador_codigos.py", "buscador", "launcher.py")
    verify_executable(FOLDER / f"BuscadorCodigos-{TAG}" / f"BuscadorCodigos-{TAG}.exe")
    git("fetch", "origin", "master")
    git("merge-base", "--is-ancestor", "origin/master", "HEAD")
    item = release()
    if item and not item["draft"]:
        verify()
        return
    git("push", "origin", "HEAD:refs/heads/master")
    remote_tag = git("ls-remote", "origin", f"refs/tags/{TAG}", f"refs/tags/{TAG}^{{}}")
    if remote_tag:
        assert sha in remote_tag, f"El tag remoto {TAG} corresponde a otro commit."
    else:
        if git("tag", "--list", TAG):
            assert git("rev-list", "-n", "1", TAG) == sha
        else:
            git("tag", "-a", TAG, "-m", "v180: aviso al exportar precios con un filtro puesto", sha)
        git("push", "origin", f"refs/tags/{TAG}")
    if item is None:
        gh("release", "create", TAG, "--repo", REPO, "--verify-tag", "--target", sha,
           "--draft", "--title", "v180 · Aviso al guardar precios con un filtro puesto",
           "--notes-file", str(NOTES))
        for _ in range(20):  # GitHub tarda en listar un borrador recién creado.
            item = release()
            if item:
                break
            time.sleep(3)
    assert item and item["draft"] and not item["prerelease"]
    for path in (PACKAGE, LAUNCHER):
        if not any(a["name"] == path.name for a in item["assets"]):
            print(f"Subiendo {path.name} ({path.stat().st_size:,} bytes) al borrador…", flush=True)
            gh("release", "upload", TAG, str(path), "--repo", REPO)
    verify_asset(release())
    gh("release", "edit", TAG, "--repo", REPO, "--draft=false", "--prerelease=false", "--latest",
       "--notes-file", str(NOTES))
    verify()


def verify():
    latest = api("releases/latest")
    assert latest["tag_name"] == TAG and not latest["draft"] and not latest["prerelease"]
    sha = git("rev-parse", "HEAD")
    assert api("commits/master")["sha"] == api(f"commits/{TAG}")["sha"] == sha
    verify_asset(latest)
    import launcher
    installed = launcher._get_latest_release_info()
    assert installed["tag"] == TAG and installed["size"] == PACKAGE.stat().st_size
    print(json.dumps({"published": latest["html_url"], "tag": TAG, "commit": sha,
                      "launcher_detects": installed["tag"], "asset": PACKAGE.name}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    {"inspect": inspect, "prepare-launcher": prepare_launcher, "publish": publish, "verify": verify}[sys.argv[1]]()
