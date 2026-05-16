
import os
import json
import argparse
import subprocess
import re
import vdf
from pathlib import Path
from datetime import datetime, timezone
from sys import argv

SHORTCUTS_FILE = (
    Path.home()
    / ".steam/steam/userdata/184231118/config/shortcuts.vdf"
)
STEAM_APPS = Path.home() / ".steam/steam/steamapps"
ALIAS_FILE = Path(__file__).parent / "aliases.json"
MINUTE = 60
HOUR = 3600
DAY = 86400
WEEK = 604800
MONTH = 2592000
YEAR = 31536000
VALID_SORT_KEYS = {"name", "appid", "last_played", "alias"}
LOGO = False
BLACK_BG = "\033[40m"
WHITE = "\033[1;37m"
YELLOW = "\033[1;33m"
RESET = "\033[0m"
# -------------------------
# vanity logo
# -------------------------
def should_show_logo():
    try:
        tty = os.ttyname(0)
    except OSError:
        return False

    tty_id = tty.replace("/", "_")

    base = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    marker = base / f"indigal_{tty_id}"

    if marker.exists():
        return False

    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.touch()
    return True

LOGO = should_show_logo()


def logo():
    RESET = "\033[0m"

    # soft gray divider
    DIVIDER_COLOR = "\033[38;5;245m"

    # neon terminal green
    BIGTEXT_COLOR = "\033[38;5;46m"

    # neon synthwave purple
    LOGO_COLOR = "\033[38;5;129m"
    print(f"""{DIVIDER_COLOR} ------------------------------------------  {LOGO_COLOR}__________ 
{BIGTEXT_COLOR}  _____           _ _  _____       _       {LOGO_COLOR} / ___  ___ \\
{BIGTEXT_COLOR} |_   _|         | (_)/ ____|     | |    {LOGO_COLOR}  / / @ \\/ @ \\ \\
{BIGTEXT_COLOR}   | |  _ __   __| |_| |  __  __ _| |      {LOGO_COLOR}\\ \\___/\\___/ /\\
{BIGTEXT_COLOR}   | | | '_ \\ / _` | | | |_ |/ _` | |       {LOGO_COLOR}\\____\\/____/||
{BIGTEXT_COLOR}  _| |_| | | | (_| | | |__| | (_| | |____   {LOGO_COLOR}/     /\\\\\\\\\\//
{BIGTEXT_COLOR} |_____|_| |_|\\__,_|_|\\_____|\\__,_|______| {LOGO_COLOR}|     |\\\\\\\\\\\\
                                            {LOGO_COLOR}\\      \\\\\\\\\\\\
{DIVIDER_COLOR} index my Game Library, a steam cli wrapper   {LOGO_COLOR}\\______/\\\\\\\\
{DIVIDER_COLOR} ------------------------------------------    {LOGO_COLOR}_||_||_ {RESET}""")

# -------------------------
# general functions
# -------------------------

def confirm_prompt():
    confirm = input(
        f"{BLACK_BG}{WHITE}[{YELLOW}Y/n{WHITE}] -> {RESET}"
    ).strip().lower()
    return confirm == "y"

def attach_aliases(games):
    aliases = load_aliases()
    for g in games:
        g["alias"] = ""

    for alias, appid in aliases.items():
        for g in games:
            if g["appid"] == appid:
                if g["alias"]:
                    g["alias"] += "," + alias
                else:
                    g["alias"] = alias
def order_games(games):
    return sorted(
        games,
        key=lambda g: (
            g.get("last_played", 0) == 0,     # never played last
            -g.get("last_played", 0),         # most recent first
            g.get("name", "").lower()         # stable tie-break
        )
    )
def get_all_appmanifests():
    files = []
    files.extend(STEAM_APPS.glob("appmanifest_*.acf"))
    return files

def get_last_played_map():
    userdata_dir = Path.home() / ".steam/steam/userdata"

    last_played = {}

    if not userdata_dir.exists():
        return last_played

    # find config file(s)
    for cfg in userdata_dir.glob("*/config/localconfig.vdf"):
        try:
            text = cfg.read_text(errors="ignore")

            # VERY simple extraction:
            # matches appid + last played timestamp
            matches = re.findall(r'"(\d{4,})".*"LastPlayed"\s*"(\d+)"', text)

            for appid, ts in matches:
                last_played[appid] = int(ts)

        except:
            continue

    return last_played

def format_last_played(ts):
    if ts == 0:
        return "never"

    now = int(datetime.now(timezone.utc).timestamp())
    age = now - ts

    if age < HOUR:
        return "<1h"
    if age < DAY:
        return f"{age // HOUR} H"
    if age < WEEK:
        return f"{age // DAY} D"
    if age < MONTH:
        return f"{age // WEEK} W"
    if age < YEAR:
        return f"{age // MONTH} M"

    return ">1 y"
# -------------------------
# Alias managment
# -------------------------

def load_aliases():
    if not ALIAS_FILE.exists():
        return {}

    try:
        return json.loads(ALIAS_FILE.read_text())
    except:
        return {}

def save_aliases(data):
    ALIAS_FILE.write_text(json.dumps(data, indent=2))
def add_alias(query, alias, games, aliases):
    # resolve EVERYTHING first
    appid = resolve(query, games, aliases)

    if not appid:
        return

    # validation
    if not alias.isalnum():
        print("Alias must be alphanumeric (no spaces/symbols).")
        return

    if alias in aliases:
        print(f"Alias '{alias}' already exists -> {aliases[alias]}")
        return

    # find game name (for preview only)
    game = next((g for g in games if g["appid"] == appid), None)

    name = game["name"] if game else "Unknown"

    print("Alias preview:")
    print(f"  {alias} -> {name} ({appid})")

    if confirm_prompt() == False:
        print("Cancelled.")
        return

    aliases[alias] = appid
    save_aliases(aliases)

    print("Alias saved.")
def remove_alias(alias, aliases, games):
    if alias not in aliases:
        print("Alias not found")
        return

    target_appid = aliases[alias]

    # remove from alias map first
    del aliases[alias]
    save_aliases(aliases)

    print(f"Removed alias '{alias}' from {target_appid}")
# -------------------------
# Parse Steam manifests
# -------------------------
def get_games():
    games = []

    for file in get_all_appmanifests():
        try:
            content = file.read_text(errors="ignore")

            appid = None
            name = None
            last_played = 0

            for line in content.splitlines():
                line = line.strip()

                if '"appid"' in line:
                    appid = line.split('"')[3]

                elif '"name"' in line and name is None:
                    name = line.split('"')[3]

                elif '"LastPlayed"' in line:
                    try:
                        last_played = int(line.split('"')[3])
                    except:
                        last_played = 0

            if appid and name:
                
                #debug
                #print(appid, name, last_played)
                #print("TYPE last_played:", type(last_played))
                games.append({
                    "appid": appid,
                    "name": name,
                    "last_played": last_played,
                    "alias": ""
                })

        except:
            continue

    
    # Non-Steam imported games
    games.extend(get_shortcut_games())

    # add aliases 
    attach_aliases(games)


    return games


def get_shortcut_games():
    games = []

    if not SHORTCUTS_FILE.exists():
        return games

    try:
        with open(SHORTCUTS_FILE, "rb") as f:
            data = vdf.binary_load(f)

        shortcuts = data.get("shortcuts", {})

        for _, shortcut in shortcuts.items():

            raw_appid = int(shortcut.get("appid", 0))
            name = shortcut.get("AppName", "").strip()
            last_played = shortcut.get("LastPlayTime", "")

            if not name:
                continue

            # Convert to Steam rungameid format # unused because it messed with how it looked
            #appid = raw_appid & 0xFFFFFFFF
            #steam_rungameid = (appid << 32) | 0x02000000



            games.append({
                "appid": str(raw_appid),
                "name": name,
                "last_played": last_played,
                "alias": "",
            })

    except Exception as e:
        print(f"Failed to read shortcuts.vdf: {e}")

    return games

# -------------------------
# Run game
# -------------------------
def run_game(appid):
    try:
        if int(appid) < 0:
            appid = int(appid) & 0xFFFFFFFF
            steam_rungameid = (appid << 32) | 0x02000000
        else:
            steam_rungameid = appid 
        #print(steam_rungameid)
        subprocess.Popen(
            ["steam", "-silent", f"steam://rungameid/{steam_rungameid}"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )
    except Exception as e:
        print(f"Failed to launch game: {e}")

# -------------------------
# Resolve input (alias or id)
# -------------------------
def resolve(query, games, aliases):

    query = str(query).strip()

    # safety filter (prevents crash)
    games = [g for g in games if isinstance(g, dict) and "appid" in g]

    # 0. quicklaunch (single digit index)
    if query.isdigit() and len(query) == 1:
        index = int(query)
        games_sorted = order_games(games)
        

        if 0 <= index <= 9:
            return games_sorted[index]["appid"]

        print("Quicklaunch index out of range")
        return None

    # 1. direct appid match
    for g in games:
        if g["appid"] == query:
            return query

    # 2. alias match
    if query in aliases:
        return aliases[query]

    # 3. exact name match
    for g in games:
        if g["name"].lower() == query.lower():
            return g["appid"]

    # 4. partial name match (simple fallback)
    matches = [
        g for g in games
        if query.lower() in g["name"].lower()
    ]

    if len(matches) == 1:
        return matches[0]["appid"]

    if len(matches) > 1:
        print("Multiple matches found:")
        for m in matches[:10]:
            print(f"  {m['name']} ({m['appid']})")
        return None

    print("No match found. Try: name, alias, or -l to browse.")
    return None

# -------------------------
# CL render
# -------------------------
# -------------------------
# ANSI colors
# -------------------------

RESET = "\033[0m"

ROW_DARK = "\033[48;5;235m"
ROW_LIGHT = "\033[48;5;232m"

HEADER = "\033[1;37m"


# -------------------------
# Column definitions
# -------------------------

COLUMN_DEFS = {

    "index": {
        "title": "#",
        "width": 3,
        "centered": True,
    },

    "name": {
        "title": "GAME",
        "width": 30,
    },

    "appid": {
        "title": "APPID",
        "width": 12,
    },

    "last_played": {
        "title": "LAST PLAYED",
        "width": 13,
        "centered": True,
    },

    "alias": {
        "title": "ALIAS",
        "width": 16,
    }
}


# -------------------------
# Format one cell
# -------------------------

def format_cell(value, width, centered=False):

    value = str(value)

    # trim long text
    if len(value) > width:
        value = value[:width - 1] + "…"

    # center if requested
    if centered:
        return value.center(width)

    # default align left
    return value.ljust(width)


# -------------------------
# Build one row
# -------------------------

def build_row(data, columns):

    cells = []

    for col in columns:

        conf = COLUMN_DEFS[col]

        value = data.get(col, "")

        cells.append(
            format_cell(
                value,
                conf["width"],
                conf.get("centered", False)
            )
        )

    return " │ ".join(cells)

# -------------------------
# Build devider
# -------------------------
def build_divider(columns):

    parts = []

    for col in columns:

        width = COLUMN_DEFS[col]["width"]

        parts.append("─" * width)

    return "─┼─".join(parts)
# -------------------------
# Render table
# -------------------------

def render_games(
    games,
    columns=None,
    limit=None,
    sort_by="last_played",
    reverse=True,
    zebra=True,
):

    if columns is None:
        columns = [
            "name",
            "appid",
            "last_played",
            "alias"
        ]

    # sort
    games_sorted = sorted(
        games,
        key=lambda g: g.get(sort_by, 0),
        reverse=reverse
    )

    # limit rows
    if limit:
        games_sorted = games_sorted[:limit]

    # -------------------------
    # Header
    # -------------------------

    header_data = {}

    for col in columns:
        header_data[col] = COLUMN_DEFS[col]["title"]

    header = build_row(header_data, columns)

    print(HEADER + header + RESET)

    # divider
    print(build_divider(columns))

    # -------------------------
    # Rows
    # -------------------------

    for i, g in enumerate(games_sorted, start=0):

        row_data = {}

        for col in columns:

            if col == "index":
                row_data[col] = i

            elif col == "last_played":

                lp = g.get("last_played", 0)

                row_data[col] = (
                    "Never"
                    if lp == 0
                    else format_last_played(lp)
                )

            else:
                row_data[col] = g.get(col, "")

        row = build_row(row_data, columns)

        # zebra striping
        if zebra:

            bg = ROW_DARK if i % 2 == 0 else ROW_LIGHT

            print(bg + row + RESET)

        else:
            print(row)
    print(build_divider(columns))
    

# -------------------------
# Default use
# -------------------------

#def show_default(games):


# -------------------------
# for the --columns 
# -------------------------
def parse_columns(raw):
    return [c.strip() for c in raw.split(",") if c.strip()]

# -------------------------
# CLI
# -------------------------
def main():
    games = get_games()
    aliases = load_aliases()

    parser = argparse.ArgumentParser(prog="indiGal")

    parser.add_argument("query", nargs="?", help="game query")
    parser.add_argument("-r", help="run game (name, alias, or id)")
    parser.add_argument("-a", nargs=2, metavar=("ALIAS", "APPID"), help="add alias")
    parser.add_argument("-d", nargs=1, metavar=("ALIAS",), help="delete alias")
    parser.add_argument("-l", action="store_true", help="list games")


    parser.add_argument("--sort", default="last_played", help="allowed sorting args: name, appid, last_played, alias")
    parser.add_argument("--columns", default="name,appid,last_played,alias", help="what colums show up: index,name,appid,last_played,alias")
    parser.add_argument("--limit", type=int, default=None, help="max numbers of games listed")
    parser.add_argument("--reverse", action="store_true",help="reverse sort")
    parser.add_argument("--no-zebra", action="store_true",help="disable zebra list")

    parser.add_argument("--logo", action="store_true", help="force show logo")

    args = parser.parse_args()

    force_logo = args.logo
    if force_logo:
        logo()
    # default view

    # list
    if args.l:

        columns = parse_columns(args.columns)

        render_games(
            games,
            columns=columns,
            limit=args.limit,
            sort_by=args.sort,
            reverse=args.reverse,
            zebra=not args.no_zebra,
        )

        return


    # run
    elif args.r:
        appid = resolve(args.r, games, aliases)
        if appid:
            run_game(appid)
        return

    # add alias
    elif args.a:
        alias, appid = args.a
        add_alias(appid, alias, games, aliases)

    # remove alias
    elif args.d:
        remove_alias(args.d[0], aliases, games)

    # last effort, did you forget the -r?
    elif args.query:

        appid = resolve(args.query, games, aliases)

        if not appid:
            print("sorry i did not understand, do indigal -h to get help")
            return
        game = next((g for g in games if g["appid"] == appid), None)
        name = game["name"] if game else "Unknown"

        print()
        print(f"{BLACK_BG} \033[1;37m> Run:\033[0m{BLACK_BG} \033[1;36m{name}  {RESET}")
        if confirm_prompt():
            run_game(appid)

        return
    else: #"default" view

        if not force_logo and LOGO:
            logo()
        render_games(
            games,
            limit=10,
            columns=["index","name", "alias"]
        )
        print("Use 'indigal -h' to see all commands")
        return
if __name__ == "__main__":
    main()