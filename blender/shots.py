"""
The camera: one or more shots per scene, each with its own view, subject and move.

    shots = [{"view": "wide" | "medium" | "close-up", "on": "<character>", "move": "push-in"}, …]

Every shot gets its own camera; markers on the timeline switch between them, so a cut is a clean jump.
"""
import math

import bpy
from mathutils import Vector

LENS, SENSOR = 40, 36
HALF_VIEW = SENSOR / 2 / LENS  # half the square frame's width, per unit of distance
HALF_CROP = HALF_VIEW * 9 / 16  # the same for the 9:16 platform crop
FILL = 0.9  # actors may use this much of the crop's width
MIN_DISTANCE, MAX_DISTANCE = 5.2, 12.0
ORBIT = math.radians(20)
PAN = 0.25
# Aiming below the actors' middle lifts them in the frame, clear of the captions.
AIM = Vector((0, 1, 0.8))
UP = 0.6  # how far the camera is above what it aims at in a wide shot

SHORTEST = 1.3  # seconds
NEAR = {"medium": 55, "close-up": 75}  # lenses for the nearer views: longer ones don't distort faces
FACING = 35  # degrees that the camera goes round to the side for the face of a fish
# How far out of focus the distance is, in thousandths of the picture's height.
BLUR = {"wide": 7, "medium": 12, "close-up": 16}


def plan(shots, move, frames, fps, beats=()):
    """[(shot, first frame, last frame), …]. A cut close to a change of action is moved onto it."""
    shots = (shots or [])[:max(1, int(frames / fps / SHORTEST))] or [{"view": "wide", "move": move}]
    cuts = [1]
    for i in range(1, len(shots)):
        even = 1 + frames * i / len(shots)
        beat = min(beats, key=lambda b: abs(b - even), default=even)
        cut = round(beat if abs(beat - even) < 0.6 * fps else even)
        cuts.append(cut if cut - cuts[-1] >= fps else round(even))
    return [(s, a, b - 1) for s, a, b in zip(shots, cuts, [*cuts[1:], frames + 1])]


def break_up(planned, longest, free, fps):
    """Puts a nearer shot into every wide one that is longer than `longest` seconds. `free(first, last)` → who can be
    shown from near during that time, or None when everybody has to be seen."""
    out, seen, rest = [], round(2.2 * fps), round(1.5 * fps)  # frames of a wide shot before and after the near one
    todo = list(planned)
    while todo:
        shot, first, last = todo.pop(0)
        length = last - first + 1
        if shot.get("view", "wide") in NEAR or length <= longest * fps:
            out.append((shot, first, last))
            continue
        after = todo[0][0] if todo else {}
        for long, a in ((n, a) for n in (round(s * fps) for s in (2.8, 2.3, 1.8)) for a in range(first + seen, last - n + 2, max(1, round(0.2 * fps)))):
            b = a + long - 1
            if last - b < rest:
                b = last
            star = free(a, b)
            if star and not (b == last and after.get("view") in NEAR and after.get("on", star) == star):
                out += [(shot, first, a - 1), ({"view": "medium", "on": star, "move": "static"}, a, b)]
                if b < last:
                    todo.insert(0, ({"view": "wide", "move": "static"}, b + 1, last))
                break
        else:
            out.append((shot, first, last))
    return out


def fit_distance(points, yaws=(0.0,), shifts=(0.0,)):
    """Closest camera distance that keeps every actor inside the 9:16 crop."""
    need = MIN_DISTANCE
    for p in points:
        x0, y0 = p.x - AIM.x, p.y - AIM.y
        for yaw in yaws:
            x = x0 * math.cos(yaw) + y0 * math.sin(yaw)
            y = -x0 * math.sin(yaw) + y0 * math.cos(yaw)
            need = max(need, (p.z - AIM.z) / (HALF_VIEW * 0.85) - y)  # tall ones: keep the head in
            for s in shifts:
                need = max(need, abs(x - s) / (HALF_CROP * FILL) - y)
    return min(need, MAX_DISTANCE)


def wide(points, move, room=1.0):
    """Everybody in the picture. More `room` leaves space around them."""
    distance = fit_distance(
        points,
        yaws=(-ORBIT, 0.0, ORBIT) if move == "orbit" else (0.0,),
        shifts=(-PAN, PAN) if move in ("pan-left", "pan-right") else (0.0,),
    )
    return dict(aim=AIM, distance=distance * room, lens=LENS, up=UP, yaw=0.0, push=1.35, orbit=ORBIT, pan=PAN)


def near(view, subject, blocked):
    """One character: from the waist up (animals: all of it), or the face. `subject` says where its head is
    (see render_scene.py), `blocked(camera, head, size)` how much is hidden from a place for the camera."""
    upright, head, height = subject["upright"], subject["head_size"], subject["extent"]
    if view == "close-up":
        half = max(1.1 * head, 0.22 * height, min(subject["head_width"] / 2 * 16 / 9 / 0.9, 0.6 * height)) if upright else max(1.4 * head, 0.38 * height)
    else:
        half = max(1.3 * head, 0.38 * height) if upright else max(1.5 * head, 0.62 * height)
    half += subject["travel"] / 2  # the head moves: a jump, a bow
    if subject.get("table") and view == "medium":  # with what the hands do
        half *= 1.18
    spot = subject["at"] + Vector((0, 0, (0.45 if upright else 0.1) * head))
    yaws = {"medium": -13, "close-up": 9}
    side = -1 if subject["at"].x > 0.05 else 1  # the two views come from different sides, so a cut between them doesn't look like a jump
    yaw = yaws[view] * side * (0.4 if subject.get("table") else 1)
    if subject["face"] and view == "close-up":
        # from the side that it looks to, or the nearer eye hides the rest of the face
        yaw = max(-FACING, min(FACING, 0.6 * math.degrees(subject["heading"])))
        c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
        across = [p.x * c + p.y * s for p in subject["face"]]
        low, high = min(p.z for p in subject["face"]), max(p.z for p in subject["face"])
        half = max((max(across) - min(across)) / 2 * 16 / 9 / FILL, (high - low) / 2 / 0.6, 0.16 * height)
        middle, depth = (min(across) + max(across)) / 2, sum(p.y * c - p.x * s for p in subject["face"]) / len(subject["face"])
        spot = Vector((middle * c - depth * s, middle * s + depth * c, (low + high) / 2))
        aim = spot - Vector((0, 0, 0.12 * half))
    elif subject["body"] and view == "medium":
        low, high = (Vector(f(p[k] for p in subject["body"]) for k in range(3)) for f in (min, max))
        half = max((high.z - low.z) / 2, (high.x - low.x) / 2 * 16 / 9) / 0.75
        aim = (low + high) / 2 - Vector((0, 0, 0.15 * half))
    else:
        aim = spot - Vector((0, 0, (0.2 if view == "close-up" else 0.56 if subject.get("table") else 0.42) * half))
    lens = NEAR[view]
    distance = half * 2 * lens / SENSOR
    if distance < 1.6:  # small ones: from further away with a longer lens, not with the camera on their nose
        distance, lens = 1.6, 1.6 * SENSOR / 2 / half
    up = 0.06 * distance

    def hidden(turn, height):
        turn = math.radians(turn)
        eye = aim + Vector((math.sin(turn) * distance, -math.cos(turn) * distance, height))
        return blocked(eye, spot, head)

    # from another side, or from a bit higher, when something stands in the way
    turns = (yaw, 0.6 * yaw, 1.3 * yaw) if subject["face"] and view == "close-up" else (yaw, -yaw, 0, 2 * yaw, -2 * yaw)
    places = [(a, h) for h in (up, 0.3 * distance) for a in turns]
    yaw, up = min(places, key=lambda p: hidden(*p))
    return dict(aim=aim, distance=distance, lens=lens, up=up, yaw=math.radians(yaw), push=1.16, orbit=math.radians(7), pan=0.12 * half)


def film(scene, number, first, last, view, move, frame, follow, focus):
    """A camera for the frames first…last. `follow(f)` is how far its subject has walked, `focus(f)` what has
    to be sharp; `frame` comes from wide() or near(). Its "turn", if any, says how far the camera looks aside in a frame."""
    data = bpy.data.cameras.new(f"shot_{number}")
    cam = bpy.data.objects.new(f"shot_{number}", data)
    scene.collection.objects.link(cam)
    data.sensor_width, data.lens = SENSOR, frame["lens"]
    data.clip_start = 0.05
    data.dof.use_dof = True
    d = frame["distance"]
    # the blur of something far away is lens² / (f-number × distance)
    data.dof.aperture_fstop = max(0.1, (frame["lens"] / 1000) ** 2 / (d * frame.get("blur", BLUR[view]) / 1000 * SENSOR / 1000))
    cam.rotation_mode = "QUATERNION"
    for f in range(first, last + 2):  # one more, for the motion blur of the last frame
        t = (f - first) / max(1, last - first)
        yaw, back, across = frame["yaw"], d, 0.0
        if move == "push-in":
            back = d * (frame["push"] + (1 - frame["push"]) * t)
        elif move == "orbit":
            yaw += frame["orbit"] * (2 * t - 1)
        elif move in ("pan-left", "pan-right"):
            across = frame["pan"] * (2 * t - 1) * (1 if move == "pan-right" else -1)
        aim = frame["aim"] + follow(f) + Vector((across, 0, 0))
        cam.location = aim + Vector((math.sin(yaw) * back, -math.cos(yaw) * back, frame["up"]))
        cam.location.z = max(0.25, cam.location.z)
        look = (aim + (frame["turn"](f) if "turn" in frame else Vector()) - cam.location).normalized()
        cam.rotation_quaternion = look.to_track_quat("-Z", "Y")
        data.dof.focus_distance = max(0.3, (focus(f) - cam.location).dot(look))
        cam.keyframe_insert("location", frame=f)
        cam.keyframe_insert("rotation_quaternion", frame=f)
        data.dof.keyframe_insert("focus_distance", frame=f)
    for block in (cam, data):
        for curve in block.animation_data.action.fcurves:
            for point in curve.keyframe_points:
                point.interpolation = "LINEAR"
    marker = scene.timeline_markers.new(f"shot_{number}", frame=first)
    marker.camera = cam
    if number == 0:
        scene.camera = cam
    print(f"shot {number} {view} {move} frames {first}-{last} distance {d:.2f} lens {frame['lens']:.0f}")
    return cam
