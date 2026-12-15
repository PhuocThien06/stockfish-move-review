"""Portable data location without breaking existing release installs."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app_paths import app_home


class AppHomeTests(unittest.TestCase):
    def test_source_uses_checkout_directory(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(Path(__file__).resolve().parents[1], app_home())

    def test_override_takes_precedence(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            with patch.dict(os.environ, {"STOCKFISH_REVIEW_HOME": temporary}):
                self.assertEqual(Path(temporary).resolve(), app_home())

    def test_frozen_release_keeps_project_data(self) -> None:
        with patch.dict(os.environ, {}, clear=True), \
             patch.object(sys, "frozen", True, create=True), \
             patch.object(sys, "executable", str(Path("C:/Chess/release/StockfishReview/StockfishReview.exe"))):
            self.assertEqual(Path("C:/Chess").resolve(), app_home())

    def test_frozen_portable_build_uses_executable_directory(self) -> None:
        with patch.dict(os.environ, {}, clear=True), \
             patch.object(sys, "frozen", True, create=True), \
             patch.object(sys, "executable", str(Path("C:/Apps/StockfishReview/StockfishReview.exe"))):
            self.assertEqual(Path("C:/Apps/StockfishReview").resolve(), app_home())

    def test_versioned_release_keeps_project_data(self) -> None:
        with patch.dict(os.environ, {}, clear=True), \
             patch.object(sys, "frozen", True, create=True), \
             patch.object(sys, "executable", str(Path(
                 "C:/Chess/release-builds/20261216-120000/StockfishReview/StockfishReview.exe"))):
            self.assertEqual(Path("C:/Chess").resolve(), app_home())


if __name__ == "__main__":
    unittest.main()
