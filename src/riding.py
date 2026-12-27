"""One foreground race on the English 16:9 client."""
from contextlib import ExitStack
from functools import lru_cache
from pathlib import Path
import re
import time

import cv2
import numpy as np

from src.riding_steering import Player

COURSES = (
    "Finance Quarter, Four Crowns Course",
    "North Church Quarter, Dayfair Way Course",
    "UMI Branch Quarter, Four Crowns Course",
    "Bridgehead, Morgue Street Course",
)


def compact(text):
    return re.sub("[^a-z0-9]", "", text.lower())


def navigation(frame, read, course):
    index = COURSES.index(course)

    def text(x, y, r, b):
        return compact(" ".join(row[0] for row in read(frame[y:b, x:r]) if row[1] >= .6))

    if "recreationalpursuits" in text(40, 20, 400, 110):
        if text(380, 745, 600, 825) == "royalequestriantournament":
            return 1, 482, 785
        return None
    y = 275 + index * 68
    if "activitylocation" not in text(50, 120, 420, 200):
        return None
    if text(50, y-32, 420, y+32) != compact(course):
        return None
    title = text(1340, 18, 1810, 105)
    if title == compact(course):
        if text(1400, 950, 1840, 1025) == "fasttravel":
            return 3, 1617, 990
    elif title in map(compact, COURSES):
        return 2, 225, y
    return None


@lru_cache(None)
def template(name):
    path = Path(__file__).resolve().parents[1] / "assets" / "riding" / (name + ".png")
    if name == "hud_h":
        path = path.parents[1] / "navigation/templates/sp_auto_hud_h_1920x1080_322_41.png"
    return cv2.imdecode(np.frombuffer(path.read_bytes(), np.uint8), cv2.IMREAD_COLOR)


def detector(frame):
    def find(name, x, y, r, b, threshold):
        score = cv2.matchTemplate(frame[y:b, x:r, :3], template(name), cv2.TM_CCOEFF_NORMED)
        return bool(score.max() >= threshold)
    return find


def racing(find):
    return (find("hoof", 756, 956, 813, 1018, .84)
            and find("shift", 1803, 770, 1880, 825, .80)
            and (find("ms", 859, 966, 931, 1018, .83)
                 or find("lap_total", 215, 122, 255, 151, .85)))


def at_course(frame, read, course):
    labels = [compact(row[0]) for row in read(frame[90:340, 460:1350]) if row[1] >= .75]
    target = compact(course)
    return (any(t in (target, target[:-1]) for t in labels)
            and any("equestriantournament" in t for t in labels))


def take_part(frame, read, course, find):
    if not find("nav_key", 914, 497, 980, 552, .72):
        return False
    if find("nav_key", 914, 573, 980, 628, .65):
        return False

    def option(y):
        return [compact(row[0]) for row in read(frame[y:y+53, 1049:1300]) if row[1] >= .8]

    return (option(498) == ["takepart"] and option(574) == ["leave"]
            and at_course(frame, read, course))


def organizer(frame, read, course, find):
    if not find("hud_h", 310, 25, 365, 88, .70) or not at_course(frame, read, course):
        return None
    actions = [compact(row[0]) for row in read(frame[532:600, 1048:1340]) if row[1] >= .75]
    if actions or find("nav_key", 914, 495, 980, 596, .60):
        if actions == ["royalequestriantournament"] and find("nav_key", 914, 536, 980, 590, .72):
            return "talk"
        return "wait"
    return "walk"


def course_screen(frame, read, course):
    """Find the expanded gold card, even when the course list has scrolled."""
    b, g, r = cv2.split(frame[115:1000, 140:525, :3])
    gold = (r > 195) & (g > 175) & (b < 225) & (r.astype(int) - b > 20)
    lines = np.flatnonzero(gold.mean(axis=1) > .85) + 115
    tops = [y for y in lines if np.any((lines-y >= 165) & (lines-y <= 175))]
    if not tops:
        return None

    def label(crop):
        return compact(" ".join(row[0] for row in read(crop) if row[1] >= .75))

    if label(frame[920:978, 1440:1720]) != "confirmcourse13":
        return None
    if label(frame[30:102, 88:480]) != "royalequestriantournament":
        return None
    y = int(tops[0]) + 7
    if not re.fullmatch(r"laps[1-9]", label(frame[y:y+41, 412:546])):
        return None
    title = label(cv2.resize(frame[y:y+41, 101:408], None, fx=3, fy=3))
    if title == compact(course):
        return "confirm"
    return "mismatch" if title in map(compact, COURSES) else None


def course_preview(frame, read, course, stage):
    def label(crop):
        return compact(" ".join(row[0] for row in read(crop) if row[1] >= .75))

    if (frame[925:975, 1450:1710, 1] > 185).mean() > .70:
        if label(frame[920:978, 1440:1720]) != "ready33":
            return None
        action = "ready"
        title = label(frame[708:752, 1420:1820])
    elif stage < 7 and (frame[986:996, 1550:1610, 1] > 190).mean() >= .25:
        if (label(frame[925:981, 1440:1720]) != "confirmcourse23"
                or label(frame[560:608, 1360:1580]) != "rewardspreview"):
            return None
        action = "preview"
        title = label(frame[24:98, 1430:1816])
    else:
        return None
    if label(frame[30:102, 88:480]) != "royalequestriantournament":
        return None
    if title == compact(course):
        return action
    return "mismatch" if title in map(compact, COURSES) else None


def pulse(session, move):
    session._ready()
    with ExitStack() as release:
        for key in move["keys"]:
            release.callback(session.task.send_key_up, key)
            session.task.send_key_down(key)
        time.sleep(move["seconds"])


def finish_race(session, read, timeout, claim):
    deadline = time.monotonic() + timeout
    previous = before = None
    continued = False
    session.status("Waiting for race results")
    while time.monotonic() < deadline:
        frame = session.screen()

        def text(x, y, r, b):
            return "".join(row[0] for row in read(frame[y:b, x:r]) if row[1] >= .8).lower()

        action = None
        if not continued:
            if compact(text(650, 968, 1270, 1056)) == "pressanywheretocontinue":
                action = "continue"
        else:
            balance = re.fullmatch(r"(\d{1,3})/300", text(1710, 32, 1855, 92).replace(" ", ""))
            energy = int(balance[1]) if balance else None
            button = compact(text(1080, 953, 1350, 1026))
            if before is not None:
                if energy == before - 25 and button in ("tryagain", "raceagain", "again"):
                    return "Race reward claimed. Energy spent: 25."
            elif button == "claimrewards":
                if not claim:
                    return "Race complete. Reward left for manual collection."
                cost = text(1090, 900, 1340, 952).replace(" ", "")
                skip = compact(text(555, 950, 862, 1026))
                if (energy is not None and 25 <= energy <= 300
                        and re.fullmatch(r"(?:cost|energycost|consume):?25", cost)
                        and skip in ("skip", "skiprewards", "forfeitrewards", "giveup", "giveuprewards")
                        and text(880, 810, 1040, 861).replace(",", "").strip() == "25000"):
                    action = energy
                else:
                    action = "manual"
            elif button in ("tryagain", "raceagain", "again"):
                return "Race complete. No claim button shown."
        if action and action == previous:
            if action == "manual":
                raise RuntimeError("Could not verify the 25-energy reward. Claim manually.")
            if action == "continue":
                session.click(.5, .82)
                continued = True
                session.status("Checking race reward")
                deadline = time.monotonic() + timeout
            else:
                before = action
                session.click(1215/1920, 989/1080)
                session.status("Checking energy after claim")
                deadline = time.monotonic() + timeout
        previous = action
        session.sleep(.3)
    if before is not None:
        raise RuntimeError("Claim sent once. Check rewards manually. No retry.")
    raise RuntimeError("Race results not recognized. Check the game screen.")


def run_race(session, read, course, timeout, claim=False):
    player = Player()
    deadline = time.monotonic() + timeout
    stage = seen = steps = 0
    previous = last_hud = None
    session.status("Open Recreational Pursuits, Activity Location or start a race.")
    while time.monotonic() < deadline:
        frame = session.screen()
        find = detector(frame)
        now = time.monotonic()
        if now >= deadline:
            break
        if racing(find):
            previous = None
            seen += 1
            if seen < 2:
                continue
            if last_hud is None:
                deadline = now + 300
                session.status("Riding one race")
            last_hud = now
            move = player._ride(frame, find)
            if move["page"] != "race":
                raise RuntimeError("Horse stalled or course lost. Take over manually.")
            pulse(session, move)
            continue
        seen = 0
        if last_hud is not None:
            if now - last_hud > 1:
                return finish_race(session, read, timeout, claim)
            session.sleep(.08)
            continue
        setup = course_screen(frame, read, course) if stage < 6 else None
        if not setup and stage < 8:
            setup = course_preview(frame, read, course, stage)
        if setup:
            if previous == setup:
                if setup == "mismatch":
                    raise RuntimeError("Selected course differs from task settings. Check unlocked courses.")
                session.click(1770/1920, 959/1080)
                stage = {"confirm": 6, "preview": 7, "ready": 8}[setup]
                deadline = time.monotonic() + timeout
                session.status({6: "Waiting for course preview.", 7: "Waiting for Ready.",
                                8: "Waiting for the race HUD."}[stage])
            previous = setup
            session.sleep(.2)
            continue
        if stage < 5 and take_part(frame, read, course, find):
            if previous == "join":
                session.press("f")
                stage = 5
                deadline = time.monotonic() + timeout
                session.status("Take part selected. Waiting for the race HUD.")
            previous = "join"
            session.sleep(.2)
            continue
        if stage < 4:
            prompt = organizer(frame, read, course, find)
            if prompt:
                stage = 3
                if previous == prompt == "walk" and steps < 3:
                    session.hold("w", .18)
                    steps += 1
                    prompt = None
                elif previous == prompt == "talk":
                    session.press("f")
                    stage = 4
                    deadline = time.monotonic() + timeout
                    session.status("Waiting for Take part.")
                elif steps >= 3 or prompt == "wait":
                    session.status("Interact with the organizer manually to start the race.")
                previous = prompt
                session.sleep(.25)
                continue
        if stage < 3:
            action = navigation(frame, read, course)
            if action and action == previous and action[0] > stage:
                stage, x, y = action
                session.click(x/1920, y/1080)
                deadline = time.monotonic() + timeout
                if stage == 3:
                    session.status("Waiting for the organizer.")
            previous = action
        else:
            previous = None
        session.sleep(.18)
    raise RuntimeError("Race time limit reached." if last_hud else "Timed out waiting for the menu or race HUD.")
