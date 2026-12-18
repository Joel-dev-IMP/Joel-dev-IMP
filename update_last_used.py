#!/bin/python
import re
import readline
from pathlib import Path

import duckdb


def load_history(hist_file: Path) -> int:
    """Load the input history from `hist_file`

    Args:
        hist_file (Path): The path to the history file

    Returns:
        int: The length of the input history
    """

    if hist_file.exists():
        deduplicated_history: list[str] = []
        full_history: list[str] = []
        with hist_file.open("r") as f:
            full_history = f.readlines()

        for item in reversed(full_history):
            if item not in deduplicated_history:
                deduplicated_history.append(item)

        with hist_file.open("w") as f:
            f.writelines(reversed(deduplicated_history))

    try:
        readline.read_history_file(hist_file)
        return readline.get_current_history_length()
    except FileNotFoundError:
        hist_file.open("w+").close()
        return 0
    finally:
        readline.set_auto_history(True)


def load_tools_and_skills(db: duckdb.DuckDBPyConnection) -> None:
    db.sql("""CREATE TABLE tools_and_skills (
    id INTEGER UNIQUE NOT NULL,
    name VARCHAR PRIMARY KEY,
    category VARCHAR NOT NULL,
    last_used DATE NOT NULL,
    update_count INTEGER NOT NULL,
    comment VARCHAR
);""")

    db.sql("""INSERT INTO
    tools_and_skills
SELECT
    row_number() OVER (
        ORDER BY
            category,
            name
    ) AS id,
    *,
FROM
    'tools_and_skills.csv'
ORDER BY
    category,
    name;
""")

    db.sql("""CREATE TABLE dependent_updates (
    update_of VARCHAR REFERENCES tools_and_skills (name),
    triggers_update VARCHAR REFERENCES tools_and_skills (name),
    PRIMARY KEY (update_of, triggers_update)
);""")

    db.sql("""INSERT INTO
    dependent_updates (update_of, triggers_update)
VALUES
    ('Typescript', 'Javascript'),
    ('Next.js', 'Typescript');
""")


def update_tools(id: str, db: duckdb.DuckDBPyConnection) -> None:
    if not re.match("^\\s*\\d+\\s*(,\\s*\\d+\\s*)*$", id):
        print("Invalid number(s)!")
        return

    ids = [int(i.strip()) for i in id.split(",")]

    tool_names = db.sql(
        """SELECT name FROM tools_and_skills WHERE id IN ?;""", params=(ids,)
    ).fetchall()
    last_tool = tool_names[-1][0]

    if len(tool_names) > 1:
        last_tool = " and " + last_tool

    last_used = input(
        f"When was your last use of {', '.join(n[0] for n in tool_names[:-1])}{last_tool}? (Defaults to now()) "
    )

    if not last_used:
        last_used = "now()"

    names = db.execute(
        """WITH RECURSIVE
    updates (tool) AS (
        SELECT
            name
        FROM
            tools_and_skills
        WHERE
            id IN ?
        UNION ALL
        SELECT
            triggers_update
        FROM
            dependent_updates
        WHERE
            update_of IN (
                SELECT
                    *
                FROM
                    updates
            )
    )
SELECT
    *
FROM
    updates;""",
        (ids,),
    ).fetchall()

    #! WARNING: THIS ALLOWS INJECTING SQL. DO NOT DO THIS IN YOUR APPLICATION UNLESS YOU HAVE A GOOD REASON TO!  # noqa: EXE005
    #! I am doing this here, because I am the only input source, and I actually want to be able to inject expressions like  # noqa: EXE005
    #! `now() - '4 days'::interval` or `'2026-10-13'` in order to be able to conveniently set the value of "last_used" to whatever I like  # noqa: EXE005
    db.execute(
        f"""UPDATE tools_and_skills
SET
    last_used = ({last_used})::date,
    update_count = update_count + 1
WHERE
    name IN ?
    AND last_used < ({last_used})::date;""",
        ([n[0] for n in names],),
    )

    print(
        db.sql(
            """SELECT
    *
FROM
    tools_and_skills
WHERE
    name IN ?;""",
            params=([n[0] for n in names],),
        )
    )


def main() -> None:
    db = duckdb.connect(":memory:")
    HIST_FILE = Path.home() / ".update_last_used_history"

    initial_history_length = load_history(HIST_FILE)
    load_tools_and_skills(db)

    print(db.sql("""SELECT * FROM tools_and_skills;"""))
    try:
        while (
            id := input(
                "Which tool(s) do you want to update? (Enter one or more comma separated digits or Q to quit) "
            ).lower()
        ) != "q":
            update_tools(id, db)
    except EOFError:
        print()
    except KeyboardInterrupt:
        print()

    db.sql("""SELECT
    name,
    category,
    last_used,
    update_count,
    comment
FROM
    tools_and_skills
ORDER BY
    id;""").to_csv("tools_and_skills.csv")

    new_history_length = readline.get_current_history_length()
    readline.set_history_length(100)
    readline.append_history_file(new_history_length - initial_history_length, HIST_FILE)


if __name__ == "__main__":
    main()
