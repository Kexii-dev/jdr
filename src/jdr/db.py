"""Accès à PostgreSQL."""

import psycopg


def ping(database_url: str, timeout: float = 2.0) -> bool:
    """Renvoie True si la base répond à une requête simple."""
    try:
        with psycopg.connect(database_url, connect_timeout=int(max(timeout, 1))) as conn:
            conn.execute("SELECT 1")
    except psycopg.Error:
        return False
    return True
