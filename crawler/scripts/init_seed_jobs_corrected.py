from __future__ import annotations

import argparse

from crawler.core.database import resolve_runtime_database
from crawler.core.seeds import load_seeds_from_sqlite, upsert_seed_jobs


def _parse_ags_list(raw: str | None) -> list[str] | None:
    if raw is None:
        return None

    values = [part.strip() for part in raw.split(",") if part.strip()]
    if not values:
        raise ValueError("--ags was provided but no AGS values were found")

    return list(dict.fromkeys(values))


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--db",
        default=None,
        help="Crawl SQLite database; overrides KLIMA_DB_PATH for this invocation",
    )
    ap.add_argument(
        "--ags",
        default=None,
        help=(
            "Optional comma-separated municipality AGS IDs. "
            "If omitted, all municipality seeds are initialized."
        ),
    )
    args = ap.parse_args(argv)

    try:
        requested_ags = _parse_ags_list(args.ags)
    except ValueError as exc:
        ap.error(str(exc))

    seeds, _ = load_seeds_from_sqlite()

    if requested_ags is not None:
        requested_set = set(requested_ags)
        seeds = [
            (municipality_id, seed_url)
            for municipality_id, seed_url in seeds
            if municipality_id in requested_set
        ]

        found_ids = {municipality_id for municipality_id, _ in seeds}
        missing_ids = [ags for ags in requested_ags if ags not in found_ids]

        if missing_ids:
            ap.error(
                "The following AGS IDs were not found in municipalities.sqlite "
                "or have no valid homepage URL: "
                + ", ".join(missing_ids)
            )

        seed_by_id = {
            municipality_id: seed_url
            for municipality_id, seed_url in seeds
        }
        seeds = [(ags, seed_by_id[ags]) for ags in requested_ags]

        print(f"Selected {len(seeds)} municipality seed(s) via --ags")

    database = resolve_runtime_database(args.db)
    n = upsert_seed_jobs(seeds, crawl_db_path=database.path)
    print(
        f"Upserted {n} seed_jobs into {database.path} "
        f"(database_id={database.database_id})"
    )


if __name__ == "__main__":
    main()
