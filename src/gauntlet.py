"""English gauntlet OCR, 1280x720. Unknown states never authorize input."""
import re
import numpy as np


def budget(progress, target, balance):
    remaining = max(0, min(150, target) - progress)
    if balance is not None:
        remaining = min(remaining, max(0, balance))
    return remaining // 30 * 30


def text(reader, img, rect, scale=3):
    words = reader.words(img, *rect, .75, scale)
    return "".join(s for s, x, y in sorted(words, key=lambda w: w[1])).casefold().replace("×", "x")


def wallet(reader, img, rect):
    match = re.fullmatch(r"(\d{1,4})/(\d{1,4})\+?", text(reader, img, rect))
    if match and 0 < int(match[2]) and int(match[1]) <= int(match[2]):
        return int(match[1])


def entry(reader, img, target):
    if reader.gauntlet_menu(img, target) and text(reader, img, (1030,594,1210,637)) == "cost:30":
        return wallet(reader, img, (1040,15,1180,64))


def reward_prompt(reader, img):
    if text(reader, img, (685,350,859,405)) == "claimrewards":
        return True if text(reader, img, (608,351,662,397)) == "f" else None


def dialog(reader, img):
    if not text(reader, img, (305,164,730,277)).startswith("claimrewards"):
        return None
    buttons = reader.words(img, 407,475,887,540,.83,3)
    if not any(s.casefold()=="claimrewards" and abs(x-754)<25 and abs(y-509)<12
               for s,x,y in buttons):
        return None
    balance = wallet(reader, img, (1145,15,1230,65))
    if balance is None:
        return None
    selected = []
    for mult,y in ((1,318),(2,408)):
        line = text(reader, img, (389,y-28,757,y+28))
        if not re.fullmatch(fr"x{mult}spend[.]?x{30*mult}" +
                            (r"toobtainrewards\.?" if mult==1 else r"for2xrewards\.?"), line):
            return None
        b,g,r = img[y-10:y+11,865:886].astype(int).transpose(2,0,1)
        if np.count_nonzero((r>175)&(g>145)&(r-b>40)) >= 15:
            selected.append(mult)
    return (balance, selected[0]) if len(selected)==1 else None


def receipt(reader, img):
    heading = reader.words(img,510,130,770,220,.78,3)
    if not {"gauntletcomplete","obtained"} <= {s.casefold() for s,_,_ in heading}:
        return None
    labels = reader.words(img,340,594,940,690,.78,3)
    def at(s, x, y):
        return any(word.casefold()==s and abs(cx-x)<25 and abs(cy-y)<14 for word,cx,cy in labels)
    if at("exitgauntlet",472,659):
        return "repeat" if at("tryagain",809,662) and at("cost:30",809,624) else "exit"
