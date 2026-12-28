"""Empaqueta la v177 probada y verifica ambos lanzadores sin abrir ventanas."""
import hashlib
import json
import marshal
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path
from types import CodeType, ModuleType, SimpleNamespace
from unittest import mock

from PyInstaller.archive.readers import CArchiveReader

ROOT = Path(__file__).resolve().parents[1]
TAG = "v177"
EXE_SHA = "02e37323a1fb11621af7498dd1d1c38f60dd5beb9eb76d201c2f20d5b45a839c"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def normalized(code):
    return code.replace(co_filename="buscador_codigos.py", co_consts=tuple(
        normalized(value) if isinstance(value, CodeType) else value for value in code.co_consts))


def verify_executable(path):
    assert digest(path) == EXE_SHA, "El ejecutable cambió desde la prueba del usuario."
    archive = CArchiveReader(str(path))
    modules = archive.open_embedded_archive("PYZ.pyz")
    sources = sorted((ROOT / "buscador").rglob("*.py"))
    names = {}
    for source in sources:
        parts = source.relative_to(ROOT).with_suffix("").parts
        names[".".join(parts[:-1] if parts[-1] == "__init__" else parts)] = source
    packed_names = {name for name in modules.toc if name.split(".")[0] == "buscador"}
    assert packed_names == set(names), f"Módulos distintos: {packed_names ^ set(names)}"
    same_code(marshal.loads(archive.extract("buscador_codigos")), ROOT / "buscador_codigos.py")
    for name, source in names.items():
        same_code(modules.extract(name), source)
    return len(names) + 1


def same_code(packed, source):
    expected = compile(source.read_bytes(), source.name, "exec", dont_inherit=True)
    assert normalized(packed) == normalized(expected), f"El código empaquetado no coincide con {source.name}."


def verify_launchers(package, manifest):
    for version, source in (
        ("1.0", subprocess.check_output(["git", "show", "d4e0a62:launcher.py"], cwd=ROOT).decode("utf-8")),
        ("1.1", (ROOT / "launcher.py").read_text(encoding="utf-8")),
    ):
        module = ModuleType("launcher_under_test")
        module.__file__ = str(ROOT / "launcher.py")
        exec(compile(source, module.__file__, "exec"), module.__dict__)
        with tempfile.TemporaryDirectory(prefix="buscador-release-check-") as directory:
            scratch = Path(directory)
            candidate = scratch / package.name
            shutil.copyfile(package, candidate)
            with mock.patch.object(module, "VERSIONS_DIR", scratch / "versions"), \
                 mock.patch.object(module, "tempfile", SimpleNamespace(gettempdir=lambda: str(scratch))):
                exe = module._install_version(candidate, TAG)
                assert exe.name == f"BuscadorCodigos-{TAG}.exe"
                actual = {p.relative_to(exe.parent).as_posix(): digest(p)
                          for p in exe.parent.rglob("*") if p.is_file()}
                assert actual == manifest, "La instalación no conserva todos los archivos del paquete."
                verify_executable(exe)
                latest = {"tag": TAG, "url": f"https://example.com/{package.name}", "size": package.stat().st_size}
                for old_installed in (False, True):
                    cached = scratch / "versions" / "v176" / "BuscadorCodigos-v176.exe"
                    assert cached.resolve().is_relative_to(scratch.resolve())
                    if old_installed:
                        cached.parent.mkdir(parents=True)
                        cached.write_bytes(b"MZ")
                    with mock.patch.object(module, "_load_state", return_value={"tag": "v176"}), \
                         mock.patch.object(module, "_get_latest_release_info", return_value=latest), \
                         mock.patch.object(module, "_show_progress_and_install") as install, \
                         mock.patch.object(module, "_launch") as launch, \
                         mock.patch.object(module.tk, "Tk", side_effect=AssertionError("No debe abrir una ventana")):
                        module.main()
                        install.assert_called_once_with(latest, cached if old_installed else None)
                        launch.assert_not_called()
        print(f"Lanzador {version}: instala el ZIP completo y detecta v177 desde v176.", flush=True)


def main():
    folder = ROOT / "dist" / "v177-correccion" / f"BuscadorCodigos-{TAG}"
    package = folder.with_suffix(".zip")
    exe = folder / f"BuscadorCodigos-{TAG}.exe"
    verify_executable(exe)
    required = [exe.name, "_internal/python313.dll", "_internal/playwright/driver/node.exe"]
    files = [exe] + sorted(p for p in (folder / "_internal").rglob("*") if p.is_file())
    manifest = {p.relative_to(folder).as_posix(): digest(p) for p in files}
    assert set(required).issubset(manifest)
    assert not any("credenciales" in name.lower() or name.endswith("buscador_prefs.json") for name in manifest)
    if not package.exists():
        with zipfile.ZipFile(package, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for path in files:
                archive.write(path, path.relative_to(folder).as_posix())
    with zipfile.ZipFile(package) as archive:
        assert archive.testzip() is None
        assert set(archive.namelist()) == set(manifest)
        for name, sha in manifest.items():
            assert hashlib.sha256(archive.read(name)).hexdigest() == sha, name
    verify_launchers(package, manifest)
    report = {"tag": TAG, "zip": str(package), "bytes": package.stat().st_size,
              "files": len(files), "zip_sha256": digest(package), "exe_sha256": EXE_SHA}
    (ROOT / "dist" / "validation-v177.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
