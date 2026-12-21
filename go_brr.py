#!/usr/bin/env python3

import argparse
import csv
import math
import os
import random
import shutil
import traceback
from pathlib import Path

import csv2pdf

import rosters
import seatingchart

OUT_PATH = Path.cwd() / "out"
HTML_PATH = Path.home() / "html" / "seating"
HTML_IMAGES_PATH = HTML_PATH / "images"
HTML_PDF_PATH = HTML_PATH / "seat.pdf"

# ANSI color codes
GREEN = "\033[01;92m"
RED = "\033[01;91m"
END = "\033[0m"

ASCII_ART = r"""
 ________  ________          ________  ________  ________     
|\   ____\|\   __  \        |\   __  \|\   __  \|\   __  \    
\ \  \___|\ \  \|\  \       \ \  \|\ /\ \  \|\  \ \  \|\  \   
 \ \  \  __\ \  \\\  \       \ \   __  \ \   _  _\ \   _  _\  
  \ \  \|\  \ \  \\\  \       \ \  \|\  \ \  \\  \\ \  \\  \| 
   \ \_______\ \_______\       \ \_______\ \__\\ _\\ \__\\ _\ 
    \|_______|\|_______|        \|_______|\|__|\|__|\|__|\|__|
                                                              
"""

def rename_images(img_path: Path) -> None:
    for img in img_path.glob("*"):
        if img.suffix == ".jpeg":
            img.rename(img.with_suffix('.jpg'))


def create_html_directory(html_path: Path) -> None:
    # Remove the directory if it exists
    if html_path.exists():
        shutil.rmtree(HTML_PATH)

    # Create the directory
    html_path.mkdir(parents=True, exist_ok=True)
    html_path.chmod(0o755)


def init_seat_csv(seat_csv_path: Path, include_room: bool) -> None:
    header = "UNI,Name,Seat,Room\n" if include_room else "UNI,Name,Seat\n"
    seat_csv_path.write_text(header)
    seat_csv_path.chmod(0o744)

def load_room_pins(path) -> dict[str, str]:
    if path is None:
        return {}
    pins = {}
    with Path(path).open() as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            uni, room = line.split()
            pins[uni] = room
    return pins

def load_unis(path) -> set:
    # read list of UNIs from first/last file
    if path is None:
        return set()
    with Path(path).open('r') as f:
        return {line.strip() for line in f if line.strip() and not line.lstrip().startswith('#')}

def write_unis(unis, path: Path):
    # write set of unis to file in expected format
    path.write_text("".join(f"{uni}\n" for uni in sorted(unis)))

def main():
    print(ASCII_ART)

    parser = argparse.ArgumentParser(description="Go brrr with the seating charts")
    parser.add_argument("rooms", type=str, metavar='<rooms_file>')
    parser.add_argument("roster", type=str, metavar='<roster_file>')
    parser.add_argument("--assign-first", type=str, metavar='<file>')
    parser.add_argument("--assign-last", type=str, metavar='<file>')
    parser.add_argument("--assign-room", type=str, metavar = '<file>')
    args = parser.parse_args()

    ROOM_FILE = Path(args.rooms)

    students = rosters.load_roster(args.roster)  
    print(f"Found {len(students)} students in the roster file")

    # assign first and last if they're there
    assign_first = load_unis(args.assign_first)
    assign_last = load_unis(args.assign_last)

    # load room file if it's there
    pins = load_room_pins(args.assign_room)

    roster_unis = {uni for uni, _ in students}
    for label, unis in (("assign-first", assign_first), ("assign-last", assign_last)):
        missing = unis - roster_unis
        if missing:
            print(RED + f"Warning: {label} UNIs not found in roster: {",".join(sorted(missing))}" + END)
    
    overlap = assign_first & assign_last
    if overlap:
        print(RED + f"Warning: UNIs in both lists will be assigned first: {",".join(sorted(overlap))}" + END)

    random.shuffle(students)
    student_count = len(students)
    seat_count = 0
    
    rename_images(Path("images"))

    with ROOM_FILE.open('r') as f:
        rooms = [r.strip().split() for r in f.readlines() if r.strip()]
    
    # don't make room column if there is only 1 room
    include_room = (len(rooms) > 1)

    print("Rooms:")

    for room_name, count in rooms:
        print(f"- {room_name}: {count} seats")
        seat_count += int(count)
    print(f"Total seats: {seat_count}")

    room_caps = {r: int(c) for r, c in rooms}

    bad = {u: r for u, r in pins.items() if r not in room_caps}
    if bad:
        print(RED + f"Error: unknown rooms in assign room file: {bad}" + END)
        exit(1)
    missing = set(pins) - roster_unis
    if missing:
        print(RED + f"Warning: UNIs from assign-room not found in roster: {','.join(sorted(missing))}" + END)
    
    pinned = {r: [] for r in room_caps}
    pool = []
    for s in students:
        room = pins.get(s[0])
        (pinned[room] if room else pool).append(s)

    for r, lst in pinned.items():
        if len(lst) > room_caps[r]:
            print(RED + f"Error: {len(lst)} students assigned to {r}, which has {room_caps[r]} seats" + END)
            exit(1)

    # decide every room's roster
    room_rosters = {}
    for rname, cap in room_caps.items():
        quota = min(math.ceil(student_count / seat_count * cap), cap)
        room_rosters[rname] = list(pinned[rname])
        take = max(0, quota - len(room_rosters[rname]))
        room_rosters[rname] += pool[:take]
        pool = pool[take:]

    # put any leftover students into rooms that still have seats
    for rname, cap in room_caps.items():
        space = cap - len(room_rosters[rname])
        if space > 0 and pool:
            room_rosters[rname] += pool[:space]
            pool = pool[space:]
    if pool:
        print(RED + f"Error: not enough seats for {len(pool)} students" + END)
        exit(1)

    create_html_directory(HTML_PATH)

    # Create the file
    seat_csv_path = HTML_PATH / "seat.csv"
    init_seat_csv(seat_csv_path, include_room)
    
    for room in rooms:
        rname, rcount = room[0], room[1]
        ROOM_OUT_PATH = Path(OUT_PATH) / rname
        ROOM_ROSTER_PATH = ROOM_OUT_PATH / f"roster_{rname}.csv"
        ROOM_LIST_PATH = ROOM_OUT_PATH / f"list_{rname}.csv"
        ROOM_CHART_PATH = ROOM_OUT_PATH / f"chart_{rname}.html"
        ROOM_IMAGES_PATH = ROOM_OUT_PATH / "images"

        HTML_ROOM_PATH = HTML_PATH / f"{rname}.html"

        shutil.rmtree(ROOM_OUT_PATH, ignore_errors=True)
        ROOM_OUT_PATH.mkdir(parents=True)
        ROOM_IMAGES_PATH.symlink_to(Path("images"))

        room_students = room_rosters[rname]

        rosters.save_roster(room_students, ROOM_ROSTER_PATH)

        room_unis = {uni for uni, _ in room_students}
        room_first = assign_first & room_unis
        room_last = assign_last & room_unis

        write_unis(room_first, ROOM_OUT_PATH / f"assign-first_{rname}.txt")
        write_unis(room_last, ROOM_OUT_PATH / f"assign-last_{rname}.txt")

        if room_first or room_last:
            print(f"{rname}: {len(room_first)} assign_first, {len(room_last)} assign_last")

        try:
            seatingchart.run(slug=rname, layout=rname)
        except Exception as e:
            print(traceback.format_exc())
            print(RED + "Error: seatingchart.py failed" + END)
            exit(1)

        shutil.copy(ROOM_CHART_PATH, HTML_ROOM_PATH)

        with ROOM_LIST_PATH.open('r') as list_file:
            with seat_csv_path.open('a') as seat_file:
                for line in list_file:
                    suffix = f",{rname}" if include_room else ""
                    seat_file.write(line.strip() + suffix + "\n")

        HTML_ROOM_PATH.chmod(0o644)

    shutil.copytree("images", HTML_IMAGES_PATH)
    HTML_IMAGES_PATH.chmod(0o711)
    for img in HTML_IMAGES_PATH.glob("*.*"):
        img.chmod(0o644)

    csv2pdf.convert(seat_csv_path, HTML_PDF_PATH)
    HTML_PDF_PATH.chmod(0o644)
    seat_csv_path.unlink()

    print(GREEN + "Success!" + END)

if __name__ == "__main__":
    main()

