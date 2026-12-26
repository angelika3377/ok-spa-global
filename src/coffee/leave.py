"""Return from the Coffeehouse to the world, so that the next daily step can start.

``Peak`` and ``Standard`` stop on the Coffeehouse menu. Only that menu and the pages on the way
to it are closed here. A shift, a result or a reward is never touched: the player decides there.
"""
import cv2
import numpy as np

from src.coffee import peak

BUSY = ("claim", "exit2", "try_again", "complete", "hdr_beans", "hdr_base", "tamp_label", "froth_btn")
MENU = ("start_peak", "start")
ROUTE = ("map_coffee", "rp_title", "ca_title", "menu_logo")
CLOSE_BUTTON = (2461, 81)   # the cross at the top right of the menu, in 2560x1440 pixels
MAX_CLOSES = 6              # menu (Esc, then the cross) or the four pages of the route


def read_page(frame, in_world):
    """'busy', 'menu', 'route', 'world' or None for a 2560x1440 picture."""
    if any(peak.seen(frame, name) for name in BUSY):
        return "busy"
    if any(peak.seen(frame, name) for name in MENU):
        return "menu"
    if any(peak.seen(frame, name) for name in ROUTE):
        return "route"
    if peak.seen(frame, "prompt_coffee") or in_world(frame):
        return "world"
    return None


def leave_coffeehouse(session, timeout=30):
    """True once the world is on screen. False, without any input, on a page that must stay open."""
    peak.load_templates()
    screen = peak.Peak(session, 0, 1)
    end = session.now() + timeout
    previous, closes, menu_closes = None, 0, 0
    while session.now() < end:
        frame = screen.grab()
        page = read_page(frame, screen.in_world)
        if page is None or page != previous:   # every decision needs two pictures in a row
            previous = page
            session.sleep(.3)
            continue
        if page == "world":
            return True
        if page == "busy" or closes >= MAX_CLOSES:
            break
        if page == "menu" and menu_closes % 2:
            screen.click(*CLOSE_BUTTON)   # Esc did not close it
        else:
            session.press("esc")
        menu_closes += page == "menu"
        closes += 1
        previous = None
        session.sleep(1.5)
    session.save(cv2.resize(np.ascontiguousarray(screen.grab()), (1920, 1080), interpolation=cv2.INTER_AREA),
                 "coffee_not_left")
    return False
