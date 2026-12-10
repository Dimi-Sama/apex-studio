# SPDX-License-Identifier: GPL-3.0-or-later
"""Keyframeable channels stored as custom properties on the rig object."""

# name: (default, min, max, subtype, description)
CHANNELS = {
    "steering": (0.0, -1.0, 1.0, "FACTOR", "Steering input: +1 full left, -1 full right"),
    "dist_FL": (0.0, -1e7, 1e7, "NONE", "Distance rolled by the front left wheel (m)"),
    "dist_FR": (0.0, -1e7, 1e7, "NONE", "Distance rolled by the front right wheel (m)"),
    "dist_RL": (0.0, -1e7, 1e7, "NONE", "Distance rolled by the rear left wheel (m)"),
    "dist_RR": (0.0, -1e7, 1e7, "NONE", "Distance rolled by the rear right wheel (m)"),
    "wheel_spin": (0.0, -1e7, 1e7, "NONE", "Extra rear wheel travel for burnouts (m)"),
    "wheel_spin_front": (0.0, -1e7, 1e7, "NONE", "Extra front wheel travel (m)"),
    "speed": (0.0, -150.0, 150.0, "NONE", "Speed (m/s), used by the driving assistant"),
    "accel": (0.0, -50.0, 50.0, "NONE", "Longitudinal acceleration (m/s^2)"),
    "throttle": (0.0, 0.0, 1.0, "FACTOR", "Throttle"),
    "brake": (0.0, 0.0, 1.0, "FACTOR", "Brake"),
    "handbrake": (0.0, 0.0, 1.0, "FACTOR", "Handbrake (locks the rear wheels in Solve Motion)"),
    "gear": (1.0, -1.0, 10.0, "NONE", "Gear (-1 reverse, 0 neutral)"),
    "rpm": (900.0, 0.0, 20000.0, "NONE", "Engine speed"),
    "speed_target": (0.0, -120.0, 120.0, "NONE", "Speed you ask for (m/s); used by Drive From Speed"),
    "steering_auto": (0.0, -1.0, 1.0, "FACTOR", "Steering computed by Solve Motion (adds to Steering)"),
    "pitch_auto": (0.0, -0.4, 0.4, "ANGLE", "Pitch computed by Solve Motion"),
    "roll_auto": (0.0, -0.4, 0.4, "ANGLE", "Roll computed by Solve Motion"),
    "brake_auto": (0.0, 0.0, 1.0, "FACTOR", "Braking detected by Solve Motion"),
    "gear_auto": (1.0, -1.0, 10.0, "NONE", "Gear estimated by Solve Motion"),
    "rpm_auto": (900.0, 0.0, 20000.0, "NONE", "Engine speed estimated by Solve Motion"),
    "susp_FL": (0.0, -0.2, 0.2, "DISTANCE", "Front left travel from ground contact"),
    "susp_FR": (0.0, -0.2, 0.2, "DISTANCE", "Front right travel from ground contact"),
    "susp_RL": (0.0, -0.2, 0.2, "DISTANCE", "Rear left travel from ground contact"),
    "susp_RR": (0.0, -0.2, 0.2, "DISTANCE", "Rear right travel from ground contact"),
    "exhaust_flame_auto": (0.0, 0.0, 1.0, "FACTOR", "Backfires generated from the animation"),
    "brake_heat_auto": (0.0, 0.0, 1.0, "FACTOR", "Disc heat generated from braking"),
    "drift_angle": (0.0, -1.6, 1.6, "ANGLE", "Yaw of the car against its direction of travel"),
    "ride_height": (0.0, -0.2, 0.3, "DISTANCE", "Body height offset"),
    "pitch": (0.0, -0.4, 0.4, "ANGLE", "Body pitch, positive = nose up (squat)"),
    "roll": (0.0, -0.4, 0.4, "ANGLE", "Body roll, positive = leans to the right"),
    "suspension_intensity": (1.0, 0.0, 3.0, "NONE", "Scales weight transfer from Solve Motion"),
    "exhaust_flame": (0.0, 0.0, 1.0, "FACTOR", "Manual exhaust flame trigger"),
    "smoke": (0.0, 0.0, 1.0, "FACTOR", "Manual tyre smoke intensity"),
    "brake_heat": (0.0, 0.0, 1.0, "FACTOR", "Brake disc glow"),
    "lights_head": (0.0, 0.0, 1.0, "FACTOR", "Low beam (also lights tail lamps)"),
    "lights_high": (0.0, 0.0, 1.0, "FACTOR", "High beam"),
    "lights_drl": (0.0, 0.0, 1.0, "FACTOR", "Daytime running lights"),
    "lights_brake": (0.0, 0.0, 1.0, "FACTOR", "Brake lamp override (also automatic from brake)"),
    "lights_reverse": (0.0, 0.0, 1.0, "FACTOR", "Reverse lamps (also automatic in reverse gear)"),
    "lights_fog": (0.0, 0.0, 1.0, "FACTOR", "Fog lamps"),
    "lights_indicator_l": (0.0, 0.0, 1.0, "FACTOR", "Left indicator (blinks)"),
    "lights_indicator_r": (0.0, 0.0, 1.0, "FACTOR", "Right indicator (blinks)"),
    "lights_hazard": (0.0, 0.0, 1.0, "FACTOR", "Hazard lights"),
    "lights_interior": (0.0, 0.0, 1.0, "FACTOR", "Interior lights"),
    "lights_dash": (0.0, 0.0, 1.0, "FACTOR", "Dashboard lights"),
}


def ensure(obj, name, default=None):
    base, lo, hi, subtype, text = CHANNELS.get(name, (0.0, -1e7, 1e7, "NONE", name))
    if default is not None:
        base = default
    if name not in obj:
        obj[name] = float(base)
    ui = obj.id_properties_ui(name)
    ui.update(min=lo, max=hi, soft_min=max(lo, -1e4), soft_max=min(hi, 1e4), default=float(base),
              subtype=subtype, description=text)
    obj.property_overridable_library_set(f'["{name}"]', True)
