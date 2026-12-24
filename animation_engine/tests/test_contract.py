"""P1 reference bundle only. No project assets, production CLI or renderer."""

import json
import math
import unittest
from copy import deepcopy
from pathlib import Path

from jsonschema import Draft202012Validator, ValidationError


REFERENCES = Path(__file__).resolve().parents[1] / "references"


def read(name):
    folder = REFERENCES.parent / "examples" if name.endswith("example.json") else REFERENCES
    return json.loads((folder / name).read_text(encoding="utf-8"))


def index(items):
    by_id = {item["id"]: item for item in items}
    if len(by_id) != len(items):
        raise ValueError("duplicate id")
    return by_id


def check_example(data):
    """Check references in this single-character, single-scene fixture."""
    character = data["character"]
    if data["parts"]["asset"] != character["asset"]:
        raise ValueError("part version")
    parts = index(data["parts"]["parts"])
    for part in parts.values():
        seen = set()
        node = part["id"]
        while node is not None:
            if node not in parts or node in seen:
                raise ValueError("part hierarchy")
            seen.add(node)
            node = parts[node]["parent"]

    scene = data["scene"]["asset"]
    index(data["scene"]["layers"])
    tasks = index(data["tasks"])
    shots = index(data["shots"])
    if tasks.keys() != shots.keys():
        raise ValueError("task ids")
    if "story" in data:
        intents = index(data["story"]["shots"])
        if list(intents) != list(shots):
            raise ValueError("story sequence")
        for sid, intent in intents.items():
            if intent["scene_id"] != tasks[sid]["scene_id"]:
                raise ValueError("story scene")
            events = index(tasks[sid]["events"])
            for beat in intent["animation"].get("beats", []):
                if beat["event_id"] not in events:
                    raise ValueError("story event")
    frames = {}
    for sid, shot in shots.items():
        task = tasks[sid]
        if shot["scene"] != scene or task["scene_id"] != scene["id"] or shot["mode"] != task["mode"]:
            raise ValueError("task mismatch")
        actors = index(shot["actors"])
        for actor in actors.values():
            if actor["character"] != character["asset"]:
                raise ValueError("actor version")
            if "clip" in actor and actor["clip"] not in character["clips"]:
                raise ValueError("unknown clip")
            if actor.get("controls", {}).keys() - character["controls"].keys():
                raise ValueError("unknown control")
        events = index(task["events"])
        frames[sid] = []
        for cue in shot.get("timeline", []):
            if cue["actor"] not in actors or cue["control"] not in character["controls"]:
                raise ValueError("unknown target")
            if "frame" in cue:
                frame = cue["frame"]
            else:
                if cue["event"] not in events:
                    raise ValueError("unknown event")
                event = events[cue["event"]]
                seconds = event[cue["edge"] + "_sec"] + cue.get("offsetSec", 0)
                if seconds < 0:
                    raise ValueError("outside shot")
                frame = math.ceil(seconds * task["fps"] - 1e-8)
            if not 0 <= frame < task["frames"]:
                raise ValueError("outside shot")
            frames[sid].append(frame)
    return frames


class ContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        schema = read("asset-contract.schema.json")
        Draft202012Validator.check_schema(schema)
        cls.validator = Draft202012Validator(schema)
        cls.example = read("example.json")

    def test_example(self):
        self.validator.validate(self.example)
        self.assertEqual(check_example(self.example), {"shot_001": [], "shot_002": [15, 42]})

    def test_structure(self):
        for path, value in [
            (("parts", "parts"), []),
            (("parts", "parts", 0, "crop"), [0, 0, 10, 10]),
            (("parts", "pixelsPerUnit"), 0),
            (("scene", "camera", "type"), "perspective"),
            (("shots", 0, "mode"), "image"),
            (("shots", 1, "timeline", 0, "frame"), 12),
            (("shots", 1, "timeline", 0, "value"), 1.2),
            (("character", "model"), "../outside.json"),
            (("character", "model"), "assets/../outside.json"),
            (("character", "model"), "/tmp/model.json"),
        ]:
            with self.subTest(path=path, value=value):
                data = deepcopy(self.example)
                obj = data
                for key in path[:-1]:
                    obj = obj[key]
                obj[path[-1]] = value
                with self.assertRaises(ValidationError):
                    self.validator.validate(data)

    def test_references(self):
        for path, value, reason in [
            (("parts", "parts", 0, "parent"), "tail", "part hierarchy"),
            (("parts", "parts", 1, "parent"), "missing", "part hierarchy"),
            (("parts", "parts", 1, "id"), "body", "duplicate id"),
            (("parts", "asset", "version"), 1, "part version"),
            (("shots", 1, "scene", "version"), 2, "task mismatch"),
            (("shots", 0, "actors", 0, "character", "version"), 1, "actor version"),
            (("shots", 1, "actors", 0, "clip"), "jump", "unknown clip"),
            (("shots", 1, "timeline", 0, "event"), "voice_001_001", "unknown event"),
            (("shots", 1, "timeline", 0, "actor"), "other", "unknown target"),
            (("shots", 1, "timeline", 0, "control"), "unknown", "unknown target"),
            (("shots", 1, "timeline", 0, "offsetSec"), -0.51, "outside shot"),
            (("shots", 1, "timeline", 1, "frame"), 60, "outside shot"),
        ]:
            with self.subTest(path=path, value=value):
                data = deepcopy(self.example)
                obj = data
                for key in path[:-1]:
                    obj = obj[key]
                obj[path[-1]] = value
                self.validator.validate(data)
                with self.assertRaisesRegex(ValueError, reason):
                    check_example(data)


class FullAnimationTests(unittest.TestCase):
    def setUp(self):
        self.data = {**read("example.json"), **read("full-animation.example.json")}
        self.validator = Draft202012Validator(read("asset-contract.schema.json"))

    def test_hold_and_response_share_assets(self):
        self.validator.validate(self.data)
        self.assertEqual(check_example(self.data), {"shot_001": [], "shot_002": [15, 42]})
        first, second = self.data["story"]["shots"]
        self.assertEqual(first["continuity"]["start_state"], first["continuity"]["end_state"])
        self.assertEqual(first["continuity"]["end_state"], second["continuity"]["start_state"])
        self.assertEqual(self.data["tasks"][0]["frames"], 48)

    def test_levels_without_quotas(self):
        for level in ("ambient", "subtle", "action", "performance", "custom"):
            with self.subTest(level=level):
                self.data["story"]["shots"][1]["animation"]["motion_level"] = level
                self.validator.validate(self.data)

    def test_incompatible_fields(self):
        for path, value in [
            (("story", "visual_plan", "max_video_shots"), 2),
            (("story", "visual_plan", "strategy"), "hybrid_image_video"),
            (("story", "visual_plan", "video_backend"), "python"),
            (("story", "shots", 0, "visual_mode"), "image"),
            (("story", "shots", 0, "camera_motion"), "zoom_in"),
            (("story", "shots", 0, "continuity", "frame_state"), {}),
            (("story", "shots", 0, "animation", "motion_level"), "static"),
            (("story", "shots", 0, "animation", "action"), " "),
            (("shots", 0, "mode"), "image"),
            (("tasks", 0, "mode"), "image"),
        ]:
            with self.subTest(path=path):
                data = deepcopy(self.data)
                obj = data
                for key in path[:-1]:
                    obj = obj[key]
                obj[path[-1]] = value
                with self.assertRaises(ValidationError):
                    self.validator.validate(data)

    def test_missing_intent(self):
        for group, key in (("continuity", "start_state"), ("continuity", "end_state"),
                           ("animation", "motion_level")):
            with self.subTest(key=key):
                data = deepcopy(self.data)
                del data["story"]["shots"][0][group][key]
                with self.assertRaises(ValidationError):
                    self.validator.validate(data)

    def test_story_task_mismatch(self):
        shots = self.data["story"]["shots"]
        shots.reverse()
        with self.assertRaisesRegex(ValueError, "story sequence"):
            check_example(self.data)
        shots.reverse()
        shots[1]["animation"]["beats"][0]["event_id"] = "voice_001_001"
        with self.assertRaisesRegex(ValueError, "story event"):
            check_example(self.data)
