"""Bake the authored Rive transform tracks into Web Animations keyframes."""

import json
from pathlib import Path
from xml.etree import ElementTree as ET

scene = ET.parse(Path(__file__).with_name("scene.rml"))
tracks = []
for animation in scene.findall(".//LinearAnimation"):
    obj = animation.find("KeyedObject")
    node = scene.find(f'.//Node[@id="{obj.get("objectId")}"]')
    length = int(animation.get("duration"))
    frames = {}
    for prop in obj.findall("KeyedProperty"):
        for key in prop:
            values = frames.setdefault(int(key.get("frame")), dict(node.attrib))
            values[prop.get("property")] = key.get("value")
            c = key.find("CubicEaseInterpolator")
            values["ease"] = (
                "cubic-bezier("
                + ",".join(c.get(p) for p in ("x1", "y1", "x2", "y2"))
                + ")"
            )
    keys = []
    for frame, v in sorted(frames.items()):
        transform = (
            f"translate({v.get('x', 0)}px,{v.get('y', 0)}px) "
            f"rotate({v.get('rotation', 0)}rad) scale({v.get('scaleX', 1)},{v.get('scaleY', 1)})"
        )
        keys.append(
            {"offset": frame / length, "transform": transform, "easing": v["ease"]}
        )
    tracks.append(
        {
            "name": node.get("name"),
            "duration": length * 1000 / 60,
            "alternate": animation.get("loopValue") == "pingPong",
            "keys": keys,
        }
    )
Path(__file__).with_name("motion.json").write_text(json.dumps(tracks, indent=2) + "\n")
