"""Daily partner gifts. The catalogue restricts permission, never proves ownership."""
from __future__ import annotations

from dataclasses import dataclass

PLAN_KEY = "Partner Gift Plan"
SWITCH = "Send Partner Gifts"
BLUE = "blue"
PRICES = {"purple": 2000, "gold": 10000}
# Reference prices only. Never accept a different price at checkout.
PURPLE = {
    "大耳兔牛奶糖": "汀思黎 阿芙 咯噔队长 馨西亚二世",
    "花边杂志": "菲斯 格林 尔阁 库拉蒂",
    "科学尖端(合订本)": "汀思黎 法索 灰姑娘",
    "观叶植物": "考狄莱 古科 红蔷薇",
    "自律机械猫咪玩偶": "梭闪 阿芙 劳伦 馨西亚二世",
    "复古唱片": "摩戈 蓝舌 尔阁 边沁",
    "珐琅怀表": "法索 边沁 雷可司",
    "好运护符": "库拉蒂",
    "魔术扑克牌": "蓝舌 格林 咯噔队长",
}
GOLD = {
    "永生花束": "摩戈 灰姑娘", "柔蜜金酒": "劳伦 尔阁 红蔷薇",
    "小型训练器械组": "梭闪 库拉蒂 雷可司", "袖珍液银卡尺": "汀思黎 咯噔队长 古科",
    "观赏型液银生物": "法索 阿芙 古科", "关键情报": "蓝舌 劳伦 边沁",
    "限量口红": "考狄莱 菲斯 摩戈 红蔷薇", "精致的异国衣装": "考狄莱 格林 灰姑娘",
    "珍稀热带水果": "菲斯 梭闪 馨西亚二世",
}
CATALOG = {**PURPLE, **GOLD}
PARTNERS = sorted({name for names in CATALOG.values() for name in names.split()})
# The saved plan keeps the Chinese ids. These are the names on the English client.
PARTNERS_EN = {
    "阿芙": "Alf",
    "尔阁": "Argos",
    "灰姑娘": "Ashley",
    "边沁": "Bentham",
    "咯噔队长": "Captain Kaboom",
    "考狄莱": "Cordelia",
    "馨西亚二世": "Cynthia II",
    "菲斯": "Feys",
    "法索": "Firtho",
    "库拉蒂": "Gratia",
    "格林": "Grimm",
    "古科": "Gucia",
    "劳伦": "Lorin",
    "摩戈": "Morgane",
    "红蔷薇": "Red Rose",
    "雷可司": "Rex",
    "蓝舌": "Skink",
    "梭闪": "Susan",
    "汀思黎": "Tinsley",
}
ITEMS_EN = {
    "大耳兔牛奶糖": "Bunny Milk Sweets",
    "花边杂志": "Gossip Magazine",
    "科学尖端(合订本)": "Scientific Frontiers: The Compendium",
    "观叶植物": "Hardy Foliage",
    "自律机械猫咪玩偶": "Automaton Cat Doll",
    "复古唱片": "Vintage Records",
    "珐琅怀表": "Enamel Pocket Watch",
    "好运护符": "Fortuitous Amulet",
    "魔术扑克牌": "Magician's Cards",
    "永生花束": "Preserved Bouquet",
    "柔蜜金酒": "Honey Gin",
    "小型训练器械组": "Small Weights Set",
    "袖珍液银卡尺": "Pocket Silverium Calliper",
    "观赏型液银生物": "Silverium Terrarium",
    "关键情报": "Key Intel",
    "限量口红": "Limited-Edition Lipstick",
    "精致的异国衣装": "Exotic Finery",
    "珍稀热带水果": "Rare Tropical Fruit",
}


def quality(item):
    return BLUE if item == BLUE else "gold" if item in GOLD else "purple"


def options(name):
    return [BLUE, *(item for item, names in CATALOG.items() if name in names.split())]


def default_row(name):
    return {"name": name, "goal": 3, "allow": [i for i in options(name) if i not in GOLD]}


def defaults():
    return {"rows": []}


def display(name):
    """The English name of a partner or gift."""
    return PARTNERS_EN.get(name) or ITEMS_EN.get(name, name)


def invalid(plan):
    if not (isinstance(plan, dict) and isinstance(plan.get("rows"), list)):
        return "Invalid partner gift settings."
    seen = set()
    for row in plan["rows"]:
        if not (isinstance(row, dict) and row.get("name") in PARTNERS
                and row["name"] not in seen and type(row.get("goal")) is int
                and 1 <= row["goal"] <= 3 and isinstance(row.get("allow"), list)
                and all(item in options(row["name"]) for item in row["allow"])):
            return "Invalid partner, daily target or gift permission."
        seen.add(row["name"])
    return None


@dataclass(frozen=True)
class Counts:
    left: int
    shared: int

    def needed(self, goal):
        return max(0, min(self.shared, self.left, goal - (3 - self.left)))
