"""migrations/*.sql fayllarını ardıcıl tətbiq edir (hamısı IF NOT EXISTS, təkrar işlədilə bilər)."""

import logging
import pathlib

from src.ingest import connect

MIGRATIONS = pathlib.Path(__file__).resolve().parent.parent / "migrations"


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    conn = connect()
    with conn, conn.cursor() as cur:
        for path in sorted(MIGRATIONS.glob("*.sql")):
            logging.info("applying %s", path.name)
            cur.execute(path.read_text(encoding="utf-8"))
    conn.close()


if __name__ == "__main__":
    main()
