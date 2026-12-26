"""One order for Hilbert's Hotel: check in, play, repeat a lost stay, claim the free rewards."""
from __future__ import annotations

from src.hotel.entry import LOBBY_ONLY, EntryOptions, HotelEntry, read_entry
from src.hotel.rewards import FreeRewards
from src.hotel.runner import HotelRunner
from src.hotel.session import HotelExit

MAX_RETRIES = 3


def play_stay(session, vision, options, in_world, entry=None, retries=0, claim_free=False):
    """Play until a stay is not lost and return the message for the player.

    ``entry`` (EntryOptions) is needed to check in, so also to repeat a stay.
    """
    def left(frame):
        step = read_entry(frame, vision, entry or EntryOptions(LOBBY_ONLY))
        return step.kind != "inside" if step else in_world(frame)

    retries = min(retries, MAX_RETRIES) if entry else 0
    if entry:
        HotelEntry(session, vision, entry, in_world).run()
    losses = 0
    while True:
        runner = HotelRunner(session, vision, options, left)
        result = runner.run()
        if not runner.lost:
            break
        losses += 1
        if losses > retries:
            raise HotelExit(f"{result} Stays repeated after a loss: {retries}.")
        session.log(f"Repeating the lost stay, {losses} of {retries}")
        HotelEntry(session, vision, entry, in_world, hand_over=False).run()
    if losses:
        result = f"{result} Stays repeated after a loss: {losses}."
    if claim_free and runner.checked_out:
        try:
            HotelEntry(session, vision, EntryOptions(LOBBY_ONLY), in_world, hand_over=False).run()
            result = f"{result} {FreeRewards(session, vision).run()}"
        except HotelExit as exc:  # The stay itself is finished.
            session.log(f"Weekly rewards: {exc}")
            result = f"{result} Weekly rewards: {exc}"
    return result
