"""Local read-only guide. No game access other than an existing Bureau checklist."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def gift_guide(character: str = "") -> list[dict]:
    """Find favourite gifts, Trust and Antique Coin prices by English or Chinese character name."""
    data = json.loads((ROOT / "assets/bureau/gifts.json").read_text(encoding="utf-8"))
    return [c for c in data if character.strip().casefold() in
            (c["name"] + " " + c["name_zh"]).casefold()]


def exploration_left(district: str = "") -> dict:
    """Read last recorded counts by district, if Bureau has saved a checklist. No live tracking."""
    try:
        devices = json.loads((ROOT / "configs/devices.json").read_text(encoding="utf-8-sig"))
        exe = Path(devices.get("pc_full_path", ""))
        if not exe.is_absolute() or exe.parent.parent.parent.name.lower() != "silverpalace":
            return {"note": "Game directory unavailable."}
        path = exe.parents[2] / "Saved/LocalCache/BureauExploration.txt"
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, ValueError):
        return {"note": "No Bureau exploration data available."}
    rows = []
    for line in lines:
        fields = line.split("\t")
        if len(fields) != 4:
            continue
        area, kind, left, total = fields
        if (district.casefold() in area.casefold() and left.isdecimal() and total.isdecimal()
                and int(left) <= int(total)):
            rows.append(dict(district=area, kind=kind, left=int(left), total=int(total)))
    return {"last_recorded": rows} if rows else {"note": "No matching records."}


if __name__ == "__main__":
    from mcp.server.mcpserver import MCPServer
    server = MCPServer("OK-SPA Guide")
    server.tool()(gift_guide)
    server.tool()(exploration_left)
    server.run(transport="stdio")
