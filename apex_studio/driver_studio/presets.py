# SPDX-License-Identifier: GPL-3.0-or-later
"""Pose presets: each changes the options the seating is built from."""

# `gaze_out` is toward the occupant's own window, `gaze_in` toward the other seat (degrees).
DRIVER = {
    "RELAXED": ("Relaxed Driving", {"recline": 22.0, "grip_angle": 84.0, "lean_gain": 0.8}),
    "SPORT": ("Sport Driving", {"recline": 15.0, "grip_angle": 90.0, "lean_gain": 1.0}),
    "DRIFT": ("Drift Driving", {"recline": 14.0, "grip_angle": 78.0, "lean_gain": 1.6, "steer_limit": 70.0}),
    "ONE_HAND": ("One-Hand Driving", {"recline": 24.0, "grip_angle": 40.0, "hands": "ONE", "lean_gain": 0.8}),
    "WINDOW_CHILL": ("Window Chill", {"recline": 24.0, "grip_angle": 40.0, "hands": "SILL", "gaze": 0.0}),
    "SHOWCASE": ("Stationary Showcase", {"recline": 20.0, "hands": "LAP", "gaze_out": 40.0, "lean_gain": 0.0}),
}
PASSENGER = {
    "RELAXED": ("Relaxed Passenger", {"recline": 26.0, "hands": "LAP"}),
    "LOOK_OUT": ("Looking Outside", {"hands": "LAP", "gaze_out": 65.0}),
    "LOOK_DRIVER": ("Looking Toward Driver", {"hands": "LAP", "gaze_in": 55.0}),
    "HANDS_LAP": ("Hands on Lap", {"recline": 14.0, "hands": "LAP"}),
    "CONVERSATION": ("Conversation", {"recline": 15.0, "hands": "LAP", "gaze_in": 40.0, "head_tilt": -4.0}),
    "SLEEPING": ("Sleeping", {"recline": 36.0, "hands": "LAP", "head_tilt": 24.0, "lean_gain": 1.2}),
    "WINDOW_REST": ("Window Rest", {"recline": 24.0, "hands": "SILL", "gaze_out": 15.0}),
}


def options(seat, key):
    table = DRIVER if seat == "DRIVER" else PASSENGER
    return dict(table[key][1]) if key in table else {}
