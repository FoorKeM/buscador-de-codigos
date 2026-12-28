"""Editor del acceso utilizado por el Buscador, sin abrir Tk ni acceder a servicios."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from buscador import config, protection, storage
from buscador.ui import credentials, widgets
from buscador.ui.app import RootApp


class CredentialStorageTests(unittest.TestCase):
    """Usa el cifrado real de Windows, solo con contraseñas inventadas y archivos temporales."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "credenciales_auto.json"
        patch = mock.patch.object(config, "AUTO_CREDENTIALS_PATH", self.path)
        patch.start()
        self.addCleanup(patch.stop)

    def write(self, **data):
        self.path.write_text(json.dumps(data), encoding="utf-8")

    def test_guarda_cifrada_y_recupera_la_clave_exacta(self):
        for password in (" clave con espacios ", "ñandú€\"\\漢字", "x" * 500):
            with self.subTest(password=password[:20]):
                self.assertTrue(storage.save_auto_credentials("nuevo@example.com", password))
                text = self.path.read_text(encoding="utf-8")
                self.assertNotIn(password.strip(), text)
                self.assertNotIn("password", json.loads(text))
                self.assertEqual(storage.load_auto_credentials(), {"usuario": "nuevo@example.com", "password": password})
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_cifra_una_sola_vez_la_clave_legible_de_una_version_anterior(self):
        self.write(usuario="anterior@example.com", password="clave anterior")
        before = storage.load_auto_credentials()
        storage.protect_saved_credentials()
        protected = self.path.read_bytes()
        self.assertNotIn(b"clave anterior", protected)
        self.assertEqual(storage.load_auto_credentials(), before)
        self.assertEqual(before, {"usuario": "anterior@example.com", "password": "clave anterior"})
        storage.protect_saved_credentials()
        self.assertEqual(self.path.read_bytes(), protected)

    def test_si_no_se_puede_cifrar_no_se_pierde_ni_se_escribe_nada(self):
        self.write(usuario="anterior@example.com", password="clave anterior")
        previous = self.path.read_bytes()
        failures = (mock.patch.object(storage.os, "replace", side_effect=OSError("Disco no disponible")),
                    mock.patch.object(protection, "protect", side_effect=OSError("Sin cifrado")),
                    mock.patch.object(protection, "unprotect", return_value="otra cosa"))
        for failure in failures:
            with failure:
                storage.protect_saved_credentials()
                self.assertFalse(storage.save_auto_credentials("otro@example.com", "otra clave"))
            self.assertEqual(self.path.read_bytes(), previous)
        self.assertEqual(storage.load_auto_credentials()["password"], "clave anterior")
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_un_cifrado_ajeno_o_danado_vuelve_a_pedir_la_clave(self):
        damaged = protection.protect("clave")
        for value in ("no es base64 ñ", "AAAA", damaged[:-8] + "AAAAAAA=", 25):
            with self.subTest(value=str(value)[:15]):
                self.write(usuario="cuenta@example.com", password_cifrada=value)
                self.assertEqual(storage.load_auto_credentials(), {"usuario": "cuenta@example.com", "password": ""})

    def test_borrar_la_clave_rechazada_y_no_crear_el_archivo_sin_datos(self):
        storage.protect_saved_credentials()
        self.assertFalse(self.path.exists())
        storage.save_auto_credentials("cuenta@example.com", "clave")
        self.assertTrue(storage.save_auto_credentials("cuenta@example.com", ""))
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")), {"usuario": "cuenta@example.com"})
        self.assertEqual(storage.load_auto_credentials()["password"], "")


class CredentialEditorTests(unittest.TestCase):
    def make_root(self):
        root = object.__new__(RootApp)
        root._credentials_window = None
        root._auto_load_busy = False
        root.winfo_rootx = mock.Mock(return_value=100)
        root.winfo_rooty = mock.Mock(return_value=100)
        root.winfo_width = mock.Mock(return_value=1120)
        root.winfo_height = mock.Mock(return_value=720)
        return root

    def test_la_tuerca_permite_editar_y_se_bloquea_durante_una_actualizacion(self):
        root = self.make_root()
        root.ask_auto_credentials = mock.Mock()
        root.open_settings()
        root.ask_auto_credentials.assert_called_once_with(force_prompt=True)
        root._auto_load_busy = True
        root.open_settings()
        self.assertEqual(root.ask_auto_credentials.call_count, 1)

    def test_el_acceso_guardado_se_utiliza_sin_abrir_un_editor(self):
        root = self.make_root()
        with mock.patch.object(storage, "load_auto_credentials",
                return_value={"usuario": "cuenta@example.com", "password": "guardada"}), \
             mock.patch.object(widgets.tk, "Toplevel") as window:
            self.assertEqual(root.ask_auto_credentials(), ("cuenta@example.com", "guardada"))
        window.assert_not_called()

    def test_el_editor_guarda_y_se_cierra_o_permita_cancelar(self):
        for accept in (True, False):
            with self.subTest(accept=accept):
                root = self.make_root()
                buttons = []
                dialog = mock.Mock()
                dialog.winfo_width.return_value = 500
                dialog.winfo_height.return_value = 400

                def button(*args, **kwargs):
                    buttons.append(kwargs)
                    return mock.Mock()

                def wait(_dialog):
                    label = "Guardar" if accept else "Cancelar"
                    next(item["command"] for item in buttons if item["text"] == label)()

                root.wait_window = wait
                with mock.patch.object(storage, "load_auto_credentials",
                        return_value={"usuario": "cuenta@example.com", "password": " clave "}), \
                     mock.patch.object(storage, "save_auto_credentials", return_value=True) as save, \
                     mock.patch.object(widgets.tk, "Toplevel", return_value=dialog), \
                     mock.patch.object(credentials.tk, "StringVar",
                         side_effect=lambda value: mock.Mock(get=mock.Mock(return_value=value))), \
                     mock.patch.object(credentials.ttk, "Frame"), mock.patch.object(credentials.ttk, "Label"), \
                     mock.patch.object(credentials.ttk, "Entry") as entry, \
                     mock.patch.object(credentials.ttk, "Button", side_effect=button):
                    result = root.ask_auto_credentials(force_prompt=True)
                if accept:
                    save.assert_called_once_with("cuenta@example.com", " clave ")
                    self.assertEqual(result, ("cuenta@example.com", " clave "))
                else:
                    save.assert_not_called()
                    self.assertIsNone(result)
                dialog.destroy.assert_called_once()
                self.assertIsNone(root._credentials_window)
                self.assertEqual(entry.call_args_list[1].kwargs["show"], "*")



if __name__ == "__main__":
    unittest.main()
