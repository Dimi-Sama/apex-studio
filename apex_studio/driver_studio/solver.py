# SPDX-License-Identifier: GPL-3.0-or-later
"""Seating geometry (no bpy). Car space: Z up, forward -Y, left +X."""
import numpy as np

UP = np.array((0.0, 0.0, 1.0))
FORWARD = np.array((0.0, -1.0, 0.0))
LEFT = np.array((1.0, 0.0, 0.0))
ARM_COMFORT = 0.93  # share of the arm length: 1 = straight


def unit(v):
    v = np.asarray(v, float)
    n = np.linalg.norm(v)
    return v / n if n > 1e-9 else np.array((0.0, 0.0, 1.0))


def rot_x(angle):
    c, s = np.cos(angle), np.sin(angle)
    return np.array(((1, 0, 0), (0, c, -s), (0, s, c)))


def rot_z(angle):
    c, s = np.cos(angle), np.sin(angle)
    return np.array(((c, -s, 0), (s, c, 0), (0, 0, 1)))


def recline_matrix(angle):
    """Positive `angle` leans the upper body back."""
    return rot_x(-angle)


def frame(direction, normal):
    """Orthonormal basis with columns: direction, normal made perpendicular, third."""
    d = unit(direction)
    n = np.asarray(normal, float)
    n = unit(n - d * float(n @ d))
    return np.column_stack((d, n, np.cross(d, n)))


def hand_rotation(rest, side, direction, palm):
    """Rotation taking the rest hand to fingers along `direction`, palm facing `palm`.
    `rest` holds the wrist, knuckle and thumb points of that hand."""
    wrist, knuckle, thumb = (np.asarray(rest[k], float) for k in ("wrist", "knuckle", "thumb"))
    f, t = knuckle - wrist, thumb - wrist
    normal = np.cross(f, t) if side == "L" else np.cross(t, f)
    return frame(direction, palm) @ frame(f, normal).T


def wrist_for(point, rest, direction, palm, depth=0.025, along=0.8):
    """Wrist position that puts the palm on `point`."""
    length = np.linalg.norm(np.asarray(rest["knuckle"], float) - np.asarray(rest["wrist"], float))
    basis = frame(direction, palm)
    return np.asarray(point, float) - basis[:, 0] * length * along - basis[:, 1] * depth


def foot_rotation(toes_up):
    return rot_x(-toes_up)


def ankle_for(ball_point, ankle_rest, ball_rest, toes_up):
    """Ankle position that puts the ball of the foot on `ball_point`."""
    return np.asarray(ball_point, float) - foot_rotation(toes_up) @ (np.asarray(ball_rest) - np.asarray(ankle_rest))


def joint(root, target, upper, lower, pole):
    """Middle joint of a two-bone chain bending toward `pole`, and reach used (1 = straight)."""
    root, target = np.asarray(root, float), np.asarray(target, float)
    d = target - root
    dist = float(np.linalg.norm(d))
    ratio = dist / (upper + lower)
    axis = unit(d)
    dist = np.clip(dist, abs(upper - lower) + 1e-4, upper + lower - 1e-4)
    along = (upper**2 - lower**2 + dist**2) / (2 * dist)
    height = np.sqrt(max(upper**2 - along**2, 0.0))
    bend = np.asarray(pole, float) - root
    bend = unit(bend - axis * float(bend @ axis))
    return root + axis * along + bend * height, ratio


def rot_y(angle):
    c, s = np.cos(angle), np.sin(angle)
    return np.array(((c, 0, s), (0, 1, 0), (-s, 0, c)))


def lean_to_reach(body, side, pelvis, recline, lean, target, comfort=0.95):
    """Smallest (roll, pitch) of the torso about the hips that brings `target`
    within reach; roll positive toward +X, pitch positive forward."""
    shoulder = recline_matrix(recline - lean) @ body[f"shoulder_{side}"]
    total = length(body[f"shoulder_{side}"], body[f"elbow_{side}"]) \
        + length(body[f"elbow_{side}"], body[f"wrist_{side}"])
    toward = 1.0 if target[0] > pelvis[0] else -1.0
    best = None
    for roll in np.arange(0.0, 0.341, 0.02):
        for pitch in np.arange(0.0, 0.361, 0.02):
            moved = pelvis + rot_y(roll * toward) @ rot_x(pitch) @ shoulder
            ratio = length(moved, target) / total
            score = (ratio > comfort, roll + pitch if ratio <= comfort else ratio)
            if best is None or score < best[0]:
                best = (score, float(roll * toward), float(pitch), ratio)
    return best[1], best[2], best[3]


def length(a, b):
    return float(np.linalg.norm(np.asarray(a, float) - np.asarray(b, float)))


def solve(body, hands, feet, pelvis, recline, adjust_seat=True, roof=None, max_recline=0.7):
    """Place the body.

    body:   rest points relative to the middle of the hips (see character.measure)
    hands:  {side: wrist target}; feet: {side: ankle target}
    pelvis: hip middle on the seat; recline in radians
    Returns pelvis, recline, lean (upper body forward), poles and a report.
    """
    pelvis = np.array(pelvis, float)
    report = {"arm_reach": {}, "leg_reach": {}, "unreachable": [], "seat_shift": 0.0, "head_clearance": None}

    def leg_ratios(p, r):
        out = {}
        for side, target in feet.items():
            hip = p + recline_matrix(r) @ body[f"hip_{side}"]
            out[side] = length(hip, target) / (length(body[f"hip_{side}"], body[f"knee_{side}"])
                                              + length(body[f"knee_{side}"], body[f"ankle_{side}"]))
        return out

    if adjust_seat and feet:  # slide the seat until the knees are comfortably bent
        start = pelvis.copy()
        for _ in range(60):
            worst, closest = max(leg_ratios(pelvis, recline).values()), min(leg_ratios(pelvis, recline).values())
            if worst > 0.93 and pelvis[1] - start[1] > -0.25:
                pelvis[1] -= 0.01
            elif worst < 0.78 and closest < 0.78 and pelvis[1] - start[1] < 0.2:
                pelvis[1] += 0.01
            else:
                break
        report["seat_shift"] = round(float(pelvis[1] - start[1]), 3)

    if roof is not None:  # a tall character slouches instead of going through the roof
        top = body["top"]
        for _ in range(40):
            clearance = roof - (pelvis + recline_matrix(recline) @ top)[2]
            if clearance >= 0.02 or recline >= max_recline:
                break
            recline += 0.015
        report["head_clearance"] = round(float(roof - (pelvis + recline_matrix(recline) @ top)[2]), 3)

    def arm_ratio(side, r, lean, target=None):
        shoulder = pelvis + recline_matrix(r - lean) @ body[f"shoulder_{side}"]  # rigid about the hips
        total = length(body[f"shoulder_{side}"], body[f"elbow_{side}"]) \
            + length(body[f"elbow_{side}"], body[f"wrist_{side}"])
        return shoulder, length(shoulder, targets[side][0] if target is None else target) / total

    # each hand: its resting target first, then other places it will go
    targets = {s: [np.asarray(t, float)] if np.ndim(t) == 1 else [np.asarray(v, float) for v in t]
               for s, t in hands.items()}
    hands = {s: t[0] for s, t in targets.items()}
    lean = 0.0
    if hands:  # reach the controls: sit up, then move closer, then lean forward
        def stretched():
            return any(arm_ratio(s, recline, lean, t)[1] > (ARM_COMFORT if i == 0 else 0.995)
                       for s, all_ in targets.items() for i, t in enumerate(all_))

        floor = max(0.15, recline - 0.14)
        while stretched() and recline > floor:
            recline -= 0.01
        moved = 0.0
        while adjust_seat and stretched() and moved < 0.36 and \
                (not feet or min(leg_ratios(pelvis - (0, 0.01, 0), recline).values()) > 0.52):
            pelvis[1] -= 0.01
            moved += 0.01
        while stretched() and lean < 0.45:
            lean += 0.02
        report["seat_shift"] = round(report["seat_shift"] - moved, 3)

    out = {"pelvis": pelvis, "recline": recline, "lean": lean, "poles": {}, "report": report}
    for side, target in feet.items():
        hip = pelvis + recline_matrix(recline) @ body[f"hip_{side}"]
        sign = 1 if side == "L" else -1
        middle = (hip + np.asarray(target)) / 2
        pole = middle + unit((0.12 * sign, -0.35, 1.0)) * 0.6
        out["poles"][f"knee_{side}"] = pole
        ratio = leg_ratios(pelvis, recline)[side]
        report["leg_reach"][side] = round(ratio, 3)
        if ratio > 1.0:
            report["unreachable"].append(f"foot {side}")
    for side, target in hands.items():
        shoulder, ratio = arm_ratio(side, recline, lean)
        sign = 1 if side == "L" else -1
        out["poles"][f"elbow_{side}"] = (shoulder + np.asarray(target)) / 2 + unit((0.7 * sign, 0.35, -1.0)) * 0.6
        report["arm_reach"][side] = round(ratio, 3)
        if max(arm_ratio(side, recline, lean, t)[1] for t in targets[side]) > 1.0:  # anywhere it has to go
            report["unreachable"].append(f"hand {side}")
    return out
