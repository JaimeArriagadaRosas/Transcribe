from __future__ import annotations

import os
import sys
from pathlib import Path

from app.core.pipeline import process_local_file, process_url
from app.core.local_media import select_local_file
from app.core.diagnostics import check_environment


def _clear_console() -> None:
    # Do not emit clear-screen commands into redirected output or test logs.
    if sys.stdout.isatty():
        os.system("cls" if os.name == "nt" else "clear")


def _wait_to_continue() -> None:
    input("\nPresiona Enter para continuar...")


def _root() -> Path:
    return Path(__file__).resolve().parents[1]


def _read_url(label: str) -> str:
    value = input(label).strip()
    if not value:
        raise ValueError("La URL no puede estar vacía")
    return value


def _read_transcription_name(allow_automatic: bool = False) -> str:
    if allow_automatic:
        return input("Nombre de la transcripción (Enter para nombre automático): ").strip()
    while True:
        value = input("Nombre de la transcripción: ").strip()
        if value:
            return value
        print("El nombre no puede estar vacío.")


def _process(provider: str) -> None:
    print(f"\n---------------- {provider.upper()} ----------------")
    try:
        url = _read_url("Pega la URL: ")
        transcription_name = _read_transcription_name(allow_automatic=True)
        process_url(_root(), provider, url, transcription_name)
    except EOFError:
        raise
    except KeyboardInterrupt:
        print("\nInterrumpido. Si se inició el trabajo, queda guardado para reanudarlo.")
    except Exception as exc:
        print(f"\n[ERROR] {exc}")


def _process_local() -> None:
    print("\n---------------- ARCHIVO LOCAL ----------------")
    try:
        source = select_local_file()
        if source is None:
            print("Selección cancelada.")
            return
        print(f"Archivo: {source.name}")
        transcription_name = _read_transcription_name()
        process_local_file(_root(), source, transcription_name)
    except EOFError:
        raise
    except KeyboardInterrupt:
        print("\nInterrumpido. Si se inició el trabajo, queda guardado para reanudarlo.")
    except Exception as exc:
        print(f"\n[ERROR] {exc}")


def menu() -> int:
    warnings = check_environment(_root())
    options = {"1": "zoom", "2": "youtube", "3": "tiktok", "4": "instagram"}
    invalid_choice = False
    while True:
        _clear_console()
        if warnings:
            print("Comprobación del entorno:")
            for warning in warnings:
                print(f"[AVISO] {warning}")
        print("\n========================================")
        print("               TRANSCRIBE")
        print("========================================")
        print("1) Zoom")
        print("2) YouTube")
        print("3) TikTok")
        print("4) Instagram")
        print("5) Archivo local")
        print("6) Salir")
        if invalid_choice:
            print("\nOpción inválida.")
        choice = input("\nSelecciona una opción (1-6): ").strip()
        if choice == "6":
            return 0
        invalid_choice = choice not in options and choice != "5"
        if invalid_choice:
            continue
        _clear_console()
        if choice == "5":
            _process_local()
        else:
            _process(options[choice])
        _wait_to_continue()


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    try:
        return menu()
    except (EOFError, KeyboardInterrupt):
        print()
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
