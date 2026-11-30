"""Tes tidak membaca .env pribadi (kunci, password, URL cloud): semua pengaturan memakai default."""

import os

os.environ.setdefault("SIAGA_ENV_FILE", os.devnull)

import pytest


@pytest.fixture(autouse=True)
def _fresh_api_cache():
    """Cache endpoint (api.main.cached) tidak boleh membawa hasil dari satu tes ke tes lain."""
    from api import main
    main.clear_caches()
    yield
    main.clear_caches()
