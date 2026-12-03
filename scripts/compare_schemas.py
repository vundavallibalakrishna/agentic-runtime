"""Compare two Postgres databases object by object and print what differs.

Used to show that a rewritten migration history builds the same schema as the one it
replaces. It reads the catalog, so column order and dump formatting do not matter:
tables and columns, constraints, indexes, row-level security and its policies,
triggers, functions, grants, default privileges, sequences and extensions.

Usage:
    python scripts/compare_schemas.py <url-a> <url-b> [--ignore-schema NAME ...]

Each URL is a plain ``postgresql://`` address. Exit code 1 when anything differs.
"""

import argparse
import asyncio
import sys

import asyncpg

_SCHEMAS = "n.nspname NOT LIKE 'pg\\_%' AND n.nspname <> 'information_schema'"

QUERIES: dict[str, str] = {
    "extension": "SELECT extname AS k, extversion AS v FROM pg_extension",
    "table": """
        SELECT n.nspname || '.' || c.relname AS k,
               c.relrowsecurity::text || '/' || c.relforcerowsecurity::text || ' acl='
               || coalesce((SELECT string_agg(a::text, ',' ORDER BY a::text)
                            FROM unnest(c.relacl) a), '') AS v
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE c.relkind = 'r' AND __SCHEMAS__ AND c.relname <> 'alembic_version'""",
    "column": """
        SELECT n.nspname || '.' || c.relname || '.' || a.attname AS k,
               format_type(a.atttypid, a.atttypmod) || ' notnull=' || a.attnotnull::text
               || ' default=' || coalesce(pg_get_expr(d.adbin, d.adrelid), '')
               || ' generated=' || a.attgenerated::text || ' identity=' || a.attidentity::text AS v
        FROM pg_attribute a
        JOIN pg_class c ON c.oid = a.attrelid JOIN pg_namespace n ON n.oid = c.relnamespace
        LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
        WHERE c.relkind = 'r' AND a.attnum > 0 AND NOT a.attisdropped AND __SCHEMAS__
          AND c.relname <> 'alembic_version'""",
    "constraint": """
        SELECT n.nspname || '.' || c.relname || '.' || o.conname AS k,
               pg_get_constraintdef(o.oid) AS v
        FROM pg_constraint o
        JOIN pg_class c ON c.oid = o.conrelid JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE __SCHEMAS__ AND c.relname <> 'alembic_version' AND o.contype <> 'n'""",
    "not-null": """
        SELECT n.nspname || '.' || c.relname || '.' || a.attname AS k, 'not null' AS v
        FROM pg_attribute a
        JOIN pg_class c ON c.oid = a.attrelid JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE c.relkind = 'r' AND a.attnum > 0 AND a.attnotnull AND NOT a.attisdropped
          AND __SCHEMAS__ AND c.relname <> 'alembic_version'""",
    "index": """
        SELECT n.nspname || '.' || i.relname AS k, pg_get_indexdef(i.oid) AS v
        FROM pg_index x
        JOIN pg_class i ON i.oid = x.indexrelid JOIN pg_namespace n ON n.oid = i.relnamespace
        JOIN pg_class c ON c.oid = x.indrelid
        WHERE __SCHEMAS__ AND c.relname <> 'alembic_version'""",
    "policy": """
        SELECT schemaname || '.' || tablename || '.' || policyname AS k,
               permissive || ' ' || cmd || ' ' || roles::text || ' using=' || coalesce(qual, '')
               || ' check=' || coalesce(with_check, '') AS v
        FROM pg_policies""",
    "trigger": """
        SELECT n.nspname || '.' || c.relname || '.' || t.tgname AS k, pg_get_triggerdef(t.oid) AS v
        FROM pg_trigger t
        JOIN pg_class c ON c.oid = t.tgrelid JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE NOT t.tgisinternal AND __SCHEMAS__""",
    "function": """
        SELECT n.nspname || '.' || p.proname || '(' || pg_get_function_identity_arguments(p.oid)
               || ')' AS k,
               regexp_replace(pg_get_functiondef(p.oid), '\\s+', ' ', 'g') || ' acl='
               || coalesce((SELECT string_agg(a::text, ',' ORDER BY a::text)
                            FROM unnest(p.proacl) a), '') AS v
        FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
        WHERE __SCHEMAS__
          AND NOT EXISTS (SELECT 1 FROM pg_depend d WHERE d.objid = p.oid AND d.deptype = 'e')""",
    "sequence": """
        SELECT n.nspname || '.' || c.relname AS k,
               coalesce((SELECT string_agg(a::text, ',' ORDER BY a::text)
                         FROM unnest(c.relacl) a), '') AS v
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE c.relkind = 'S' AND __SCHEMAS__""",
    "schema": """
        SELECT n.nspname AS k,
               coalesce((SELECT string_agg(a::text, ',' ORDER BY a::text)
                         FROM unnest(n.nspacl) a), '') AS v
        FROM pg_namespace n WHERE __SCHEMAS__""",
    "default-privilege": """
        SELECT coalesce(defaclnamespace::regnamespace::text, '') || '/'
               || defaclobjtype::text AS k,
               (SELECT string_agg(a::text, ',' ORDER BY a::text) FROM unnest(defaclacl) a) AS v
        FROM pg_default_acl""",
}


async def facts(url: str, ignore: set[str]) -> dict[tuple[str, str], str]:
    connection = await asyncpg.connect(url)
    try:
        found: dict[tuple[str, str], str] = {}
        for kind, sql in QUERIES.items():
            for row in await connection.fetch(sql.replace("__SCHEMAS__", _SCHEMAS)):
                key = str(row["k"])
                if key.split(".", 1)[0] in ignore:
                    continue
                found[(kind, key)] = str(row["v"])
        return found
    finally:
        await connection.close()


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("a")
    parser.add_argument("b")
    parser.add_argument("--ignore-schema", action="append", default=[])
    args = parser.parse_args()
    ignore = set(args.ignore_schema)
    left, right = await facts(args.a, ignore), await facts(args.b, ignore)
    differences = 0
    for key in sorted(set(left) | set(right)):
        if left.get(key) == right.get(key):
            continue
        differences += 1
        kind, name = key
        if key not in right:
            print(f"only in A  {kind:18} {name}")
        elif key not in left:
            print(f"only in B  {kind:18} {name}")
        else:
            print(f"differs    {kind:18} {name}\n    A: {left[key]}\n    B: {right[key]}")
    print(f"{len(left)} objects in A, {len(right)} in B, {differences} differences")
    return 1 if differences else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
