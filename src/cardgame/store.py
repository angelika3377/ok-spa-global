"""Card-game persistence: run state, character rules and atomic JSON writes."""
from __future__ import annotations

import copy
import json
import os
import tempfile

try:  # imported as ``src.cardgame.store``
    from . import advise
    from .errors import CardGameExit
except ImportError:  # pragma: no cover - direct script-style import
    import advise  # type: ignore
    from errors import CardGameExit  # type: ignore


def fresh_persistent_state():
    defaults = copy.deepcopy(getattr(advise, "DEFAULT_STATE", {
        "levels": {}, "knowers": [], "seals": [], "last_discards": 3,
        "max_disc": 3, "max_plays": 3, "slots": 6, "targets": {},
    }))
    for key, value in {
        "levels": {}, "knowers": [], "seals": [], "owned": [], "played": {},
        "targets": {}, "pending": None,
    }.items():
        defaults.setdefault(key, copy.deepcopy(value))
    return defaults


class CardGameStore:
    """Own the state files and their atomic replacement semantics."""

    def __init__(self, state_dir=None, state_path=None):
        if state_path is None:
            if not state_dir:
                raise ValueError("state_dir or state_path is required")
            self.state_dir = os.fspath(state_dir)
            self.state_path = os.path.join(self.state_dir, "state.json")
        else:
            self.state_path = os.path.abspath(os.fspath(state_path))
            self.state_dir = (
                os.fspath(state_dir) if state_dir is not None else os.path.dirname(self.state_path)
            )
        os.makedirs(self.state_dir, exist_ok=True)
        self.character_path = os.path.join(self.state_dir, "character.json")

    def load_state(self):
        st = fresh_persistent_state()
        if os.path.exists(self.state_path):
            try:
                with open(self.state_path, encoding="utf-8-sig") as f:
                    data = json.load(f)
            except (OSError, ValueError) as exc:
                raise CardGameExit(f"状态文件无法读取：{self.state_path}") from exc
            if not isinstance(data, dict):
                raise CardGameExit(f"状态文件格式错误：{self.state_path}")
            st.update(data)
        # Old/partial files (for example from the pre-pilot auto.py) may lack
        # containers that strategy/market mutate unconditionally.
        for key, value in {
            "levels": {}, "knowers": [], "seals": [], "owned": [], "played": {},
            "targets": {}, "max_disc": 3, "max_plays": 3, "slots": 6,
        }.items():
            st.setdefault(key, copy.deepcopy(value))
        return st

    @staticmethod
    def atomic_write_json(path, obj, **dump):
        folder = os.path.dirname(os.path.abspath(path))
        os.makedirs(folder, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=f".{os.path.basename(path)}.", suffix=".tmp", dir=folder)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(obj, f, **dump)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
        finally:
            try:
                if os.path.exists(tmp):
                    os.unlink(tmp)
            except OSError:
                pass

    def save_state(self, state):
        self.atomic_write_json(self.state_path, state, ensure_ascii=False, indent=1)

    def read_character(self):
        if not os.path.exists(self.character_path):
            return {}
        try:
            with open(self.character_path, encoding="utf-8-sig") as f:
                data = json.load(f)
        except (OSError, ValueError) as exc:
            raise CardGameExit("角色规则文件无法读取") from exc
        if not isinstance(data, dict):
            raise CardGameExit("角色规则文件格式错误")
        return data

    def write_character(self, data):
        self.atomic_write_json(self.character_path, data, ensure_ascii=False, indent=1)

    def new_run(self, old):
        st = {
            "levels": {},
            "knowers": [],
            "seals": [],
            "last_discards": 3,
            "max_disc": old.get("max_disc", 3),
            "max_plays": old.get("max_plays", 3),
            "slots": old.get("slots", 6),
            "targets": copy.deepcopy(old.get("targets", {})),
        }
        st.update(self.read_character())  # e.g. no_face for a deck without J/Q/K
        self.save_state(st)
        return st
