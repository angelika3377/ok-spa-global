# Adapted from Xicheng-Z/ok-sp, riding.py (AGPL-3.0). See third_party/Xicheng-Z-ok-sp/NOTICE.md.
import cv2 as cv
import numpy as np

LOST_START = 6     # 连续这么多帧既无路标也无护栏，开始按最近确认的方向找回
LOST_LIMIT = 60    # 仍找不回则停止按键并报因
STALL_START = 4    # 速度归零这么多帧后，沿记忆方向转向脱困
STALL_FLIP = 14    # 仍未起步则换另一侧
STALL_LIMIT = 24   # 有方向记忆时的撞停上限；没有方向记忆时沿用 12 帧


def _arrow(mask):
    # 赛道箭头尖端上下两臂的斜率相反。按方向累计对角线像素差，横向护栏会抵消。
    m = mask.astype(np.int16)
    diagonal = m[:-2, :-2] * m[2:, 2:] - m[2:, :-2] * m[:-2, 2:]
    grid = diagonal[:, 7:471].reshape(len(diagonal), -1, 16).sum(axis=2)
    # 相邻三列合并，以不同半径比较上、下两臂，优先正前方的近处路标。
    grid = grid[:, :-2] + grid[:, 1:-1] + grid[:, 2:]
    acc = np.vstack((np.zeros((1, grid.shape[1]), np.int32), np.cumsum(grid, axis=0, dtype=np.int32)))
    weights = 1 - np.abs(np.arange(grid.shape[1]) - 13) * .031
    best = (0, 0)
    for radius in (5, 10, 18, 28):
        top = acc[radius:-radius] - acc[:-radius*2]
        bottom = acc[radius:-radius] - acc[radius*2:]
        strength = np.minimum(abs(top), abs(bottom)) * (top * bottom > 0)
        scores = strength * weights
        # 画面边缘仍可看到上一弯的反向路标，避免据此向外侧转向。
        scores[:, :4] *= top[:, :4] > 0
        scores[:, -4:] *= top[:, -4:] < 0
        row, col = np.unravel_index(np.argmax(scores), scores.shape)
        score = int(scores[row, col])
        if score > best[0]:
            best = score, int(np.sign(top[row, col]))
    return best


def _rails(hsv):
    # 只取朝向消失点的两侧橙色护栏，投影到同一高度。
    mask = cv.inRange(hsv[86:189], (7, 135, 93), (25, 255, 255))
    mask = cv.morphologyEx(mask, cv.MORPH_CLOSE, np.ones((3, 5), np.uint8))
    lines = cv.HoughLinesP(mask, 1, np.pi/90, 30, minLineLength=60, maxLineGap=14)
    left, right = [], []
    if lines is not None:
        for x, y, r, b in lines.reshape(-1, 4).astype(float):
            if r-x < 35:
                continue
            slope = (b-y)/(r-x)
            if not .09 < abs(slope) < 1.4:
                continue
            pos = x + (45-y)/slope
            if slope < 0 and (r+x)/2 < 231 and 0 < pos < 230:
                left.append(pos)
            if slope > 0 and (r+x)/2 > 249 and 250 < pos < 480:
                right.append(pos)
    return (int(np.median(left)) if len(left) >= 3 else -1,
            int(np.median(right)) if len(right) >= 3 else -1)


def _course(frame):
    hsv = cv.cvtColor(cv.resize(frame, (480, 270)), cv.COLOR_BGR2HSV)
    roi = hsv[12:119]
    red = cv.inRange(roi, (169, 183, 117), (179, 255, 255)) | cv.inRange(roi, (0, 183, 117), (4, 255, 255))
    gold = cv.inRange(roi, (12, 112, 217), (30, 255, 255))
    return _arrow(red > 0), _arrow(gold > 0), _rails(hsv)


def _energy(frame):
    """估计底部绿条剩余百分比。右端是白色渐变，不能只数绿色像素。"""
    blue, green, red = frame[1034:1041, 787:1134, :3].mean(axis=0).T
    filled = (green > 169) & (blue > 113) & (red > 90)
    # 跳过压缩噪点，连续三列变暗才算终点。后方大片亮斑视为遮挡。
    dark = ~filled
    breaks = np.flatnonzero(dark[:-2] & dark[1:-1] & dark[2:])
    end = int(breaks[0]) if len(breaks) else len(filled)
    if filled[end+4:].sum() > 8:
        return None
    if end <= 5:
        return 0 if (green < 110).mean() > .90 else None
    left = min(62, end)
    if (green[:left] - red[:left] > 22).mean() < .58:
        return None
    return round(100*end/len(filled))


class Player:
    def __init__(self):
        self.turn = self.stopped = self.heading = self.lost = self.stall_dir = 0
        self.boosting = False

    def _ride(self, frame, find):
        red, yellow, (left, right) = _course(frame[:, :, :3])
        sign = red if red[0] >= yellow[0] else yellow
        strong = sign[0] >= 19
        turn = 0
        if strong or (sign[0] >= 10 and sign[1] == self.turn):
            turn = sign[1]
        elif left >= 0 and right >= 0 and right-left >= 105:
            delta = (left+right)/2 - 240
            if abs(delta) > 26:
                turn = 1 if delta > 0 else -1
        elif left > 164 and right < 0:
            turn = 1
        elif 0 <= right < 316 and left < 0:
            turn = -1
        if not strong and turn and turn == -self.turn:
            turn = 0
        if turn:
            self.heading = turn
        zero = find('zero', 802, 964, 870, 1009, .93)
        # 跑偏或漏标：既无路标也无护栏。只按最近确认的方向找回，找不回就停。
        recovering = False
        if sign[0] >= 10 or left >= 0 or right >= 0:
            self.lost = 0
        else:
            self.lost += 1
            if self.lost >= LOST_LIMIT:
                return {'page': 'stuck'}
            if self.lost >= LOST_START and self.heading:
                turn, recovering = self.heading, True
        self.stopped = self.stopped + 1 if zero else 0
        if not self.stopped:
            self.stall_dir = 0  # 速度恢复，结束本次脱困
        # 撞停：有方向记忆时先沿该方向转向脱困，过半仍未起步换另一侧。
        # 脱困开始时锁定方向，撞停期间新出现的路标不改变本次换边。
        if self.stopped >= STALL_START and self.heading and not self.stall_dir:
            self.stall_dir = self.heading
        if self.stopped >= (STALL_LIMIT if self.stall_dir else 12):
            return {'page': 'stuck'}
        if self.stall_dir:
            turn = self.stall_dir if self.stopped < STALL_FLIP else -self.stall_dir
            recovering = True
        self.turn = turn
        energy = _energy(frame)
        # 满条再起按，消耗期间保持，余量低、碰停或读数丢失时立即松开。
        # 转向只更换方向键，不打断已经开始的加速。找回路线期间不加速。
        self.boosting = bool(energy is not None and not zero and not recovering
                             and (energy >= 99 or (self.boosting and energy > 8))
                             and find('ms', 859, 966, 931, 1018, .83))
        keys = ['w']
        if turn:
            keys.append('a' if turn < 0 else 'd')
        if self.boosting:
            keys.append('shift')
        return {'page': 'race', 'keys': tuple(keys), 'seconds': .12 if strong else .08,
                'energy': energy}
