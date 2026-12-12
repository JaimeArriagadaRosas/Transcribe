from __future__ import annotations

import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from app.main import _clear_console, menu


class ConsoleTests(unittest.TestCase):
    def test_menu_clears_before_work_and_only_after_acknowledgement(self):
        events = []
        responses = iter(["4", "https://www.instagram.com/p/example/", "", "", "6"])

        def read(prompt):
            events.append(("input", prompt))
            return next(responses)

        def process(*args):
            events.append(("process", args[1]))
            print("[OK] Trabajo completado")

        with redirect_stdout(io.StringIO()) as output, \
             patch("app.main.check_environment", return_value=[]), \
             patch("app.main._clear_console", side_effect=lambda: events.append(("clear", None))), \
             patch("app.main.process_url", side_effect=process), \
             patch("builtins.input", side_effect=read):
            self.assertEqual(menu(), 0)

        self.assertEqual([event[0] for event in events],
                         ["clear", "input", "clear", "input", "input", "process", "input", "clear", "input"])
        self.assertIn("Presiona Enter para continuar", events[6][1])
        self.assertIn("[OK] Trabajo completado", output.getvalue())

    def test_error_remains_visible_before_pause(self):
        with redirect_stdout(io.StringIO()) as output, \
             patch("app.main.check_environment", return_value=[]), \
             patch("app.main._clear_console") as clear, \
             patch("builtins.input", side_effect=["2", "", "", "6"]) as read:
            self.assertEqual(menu(), 0)
        self.assertIn("La URL no puede estar vacía", output.getvalue())
        self.assertIn("Presiona Enter para continuar", read.call_args_list[2].args[0])
        self.assertEqual(clear.call_count, 3)

    def test_local_cancel_waits_before_returning(self):
        with redirect_stdout(io.StringIO()) as output, \
             patch("app.main.check_environment", return_value=[]), \
             patch("app.main._clear_console") as clear, \
             patch("app.main.select_local_file", return_value=None), \
             patch("builtins.input", side_effect=["5", "", "6"]) as read:
            self.assertEqual(menu(), 0)
        self.assertIn("Selección cancelada", output.getvalue())
        self.assertIn("Presiona Enter para continuar", read.call_args_list[1].args[0])
        self.assertEqual(clear.call_count, 3)

    def test_invalid_choice_redraws_without_job_pause(self):
        with redirect_stdout(io.StringIO()) as output, \
             patch("app.main.check_environment", return_value=["Aviso de prueba"]), \
             patch("app.main._clear_console") as clear, \
             patch("builtins.input", side_effect=["9", "6"]) as read:
            self.assertEqual(menu(), 0)
        self.assertEqual(clear.call_count, 2)
        self.assertEqual(read.call_count, 2)
        self.assertIn("Opción inválida", output.getvalue())
        self.assertIn("Aviso de prueba", output.getvalue())

    def test_windows_uses_cls_only_for_interactive_output(self):
        with patch("app.main.sys.stdout.isatty", return_value=True), \
             patch("app.main.os.name", "nt"), patch("app.main.os.system") as system:
            _clear_console()
            system.assert_called_once_with("cls")
        with patch("app.main.sys.stdout.isatty", return_value=False), \
             patch("app.main.os.system") as system:
            _clear_console()
            system.assert_not_called()


if __name__ == "__main__":
    unittest.main()
