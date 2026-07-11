from unittest import TestCase

from console import CYAN, RESET, cyan


class ConsoleColorTests(TestCase):
    def test_cyan_wraps_message_in_original_ansi_codes(self):
        self.assertEqual(cyan("Migrating songs"), f"{CYAN}Migrating songs{RESET}")
        self.assertEqual(CYAN, "\033[1;36m")
        self.assertEqual(RESET, "\033[0m")
