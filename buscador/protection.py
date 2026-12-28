"""Cifrado de textos con la protección de datos de Windows (DPAPI).

Solo puede descifrarlos el mismo usuario de Windows, en el mismo equipo. No hay
una clave propia que guardar.
"""
import base64
import ctypes
from ctypes import wintypes

_NO_WINDOWS = 0x1  # CRYPTPROTECT_UI_FORBIDDEN


class _Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]


def _convert(function_name: str, data: bytes) -> bytes:
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.LocalFree.argtypes, kernel32.LocalFree.restype = [ctypes.c_void_p], ctypes.c_void_p
    function = getattr(crypt32, function_name)
    function.argtypes = [ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                         ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_Blob)]
    function.restype = wintypes.BOOL

    buffer = ctypes.create_string_buffer(data, len(data))
    source = _Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
    result = _Blob()
    if not function(ctypes.byref(source), None, None, None, None, _NO_WINDOWS, ctypes.byref(result)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        kernel32.LocalFree(result.data)


def protect(text: str) -> str:
    return base64.b64encode(_convert("CryptProtectData", text.encode("utf-8"))).decode("ascii")


def unprotect(protected: str) -> str:
    """Lanza OSError o ValueError si el texto está dañado o lo cifró otro usuario o equipo."""
    return _convert("CryptUnprotectData", base64.b64decode(protected, validate=True)).decode("utf-8")
