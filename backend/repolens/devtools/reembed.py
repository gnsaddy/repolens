"""Make every stored vector again after the embedding model changes.

    python -m repolens.devtools.reembed [--dry-run]

Run it after changing REPOLENS_EMBEDDING_* (the model, the address or the size). It computes the new vectors from the
text already in the database, so nothing is cloned or indexed again, and swaps them in one transaction; if a vector
cannot be made, nothing changes. On PostgreSQL it also resizes the vector columns and rebuilds the index, and the
database user needs to own the tables. A model chosen in the app stays in use: choose "Return to the server default"
there first."""

import argparse

from .. import db as dbm
from ..services import search_models


def run(dry: bool = False) -> list[str]:
    dbm.init_engine()
    with dbm.session_factory()() as session:
        cfg = search_models.effective(session)
        done = [f"model in use: {cfg.model} ({cfg.dim} dimensions), set in the {cfg.source}"]
        if dbm.get_engine().dialect.name != "postgresql":
            done.append("SQLite stores vectors as JSON: there is no column to resize")
        if dry:
            done.append("dry run: nothing was changed")
            return done
        choice = {"base_url": cfg.base_url, "model": cfg.model, "dim": cfg.dim} if cfg.source == "settings" else None
        result = search_models.rebuild(session, choice)
        done.append(f"made {result['vectors']} vectors again and cleared the answer memory")
        if result["warning"]:
            done.append(result["warning"])
    return done


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="print what would change")
    for line in run(ap.parse_args().dry_run):
        print(line)


if __name__ == "__main__":
    main()
