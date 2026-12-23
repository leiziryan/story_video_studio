"""Exercise P1.2 examples against the current Python story contract, in memory."""
import json
import sys
import unittest
from copy import deepcopy
from pathlib import Path

import jsonschema

ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / ".agents/skills/story-creator"
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(SKILL / "scripts"))
from common import ProjectError
from read_prompt import PROMPT, SECTIONS, select
from validate import validate_story_continuity
from visual_tasks import check_story
from voice_events import flatten_voice_events


def example(text):
    return json.loads(text.split("\n```json\n", 1)[1].split("\n```", 1)[0])


class StoryGuides(unittest.TestCase):
    def setUp(self):
        self.text = PROMPT.read_text(encoding="utf-8")
        self.story = example(select(self.text, ["deliver"]))
        self.schema = json.loads((ROOT / "schemas/story.schema.json").read_text(encoding="utf-8"))

    def check(self):
        jsonschema.validate(self.story, self.schema)
        validate_story_continuity(self.story, self.story["shots"])
        check_story(self.story)
        flatten_voice_events(self.story)

    def test_topics_are_lossless_and_selective(self):
        self.assertEqual(select(self.text, SECTIONS), self.text)
        self.assertEqual(select(self.text, ["voice", "voice"]), select(self.text, ["voice"]))
        self.assertLess(len(select(self.text, ["plan"])), len(self.text) // 2)
        with self.assertRaises(ValueError):
            select(self.text + "\n## Unindexed\n", ["plan"])
        with self.assertRaises(ValueError):
            select(select(self.text, ["plan"]), ["voice"])

    def test_zero_video_and_silent_shot(self):
        self.check()
        self.story["shots"][0]["voice_events"] = []
        self.check()

    def test_local_beat_and_count(self):
        fragment = example((SKILL / "references/voice-delivery.md").read_text(encoding="utf-8"))
        previous = self.story["shots"][0]
        shot = deepcopy(previous)
        shot.update(fragment, id="shot_002", shot_no=2, visual_mode="video", camera_motion="none")
        continuity = shot["continuity"]
        state = continuity.pop("frame_state")
        continuity.update(from_shot_id=previous["id"], relation="continuous_action",
                          start_state=state, end_state=deepcopy(state))
        self.story["shots"].append(shot)
        with self.assertRaises(ProjectError):
            check_story(self.story)
        self.story["visual_plan"]["max_video_shots"] = 1
        self.check()
        shot["animation"]["beats"][0]["event_id"] = previous["voice_events"][0]["id"]
        with self.assertRaises(ProjectError):
            check_story(self.story)

    def test_python_all_video_compatibility(self):
        # Existing workbench format stays executable, even for a motionless shot.
        shot = self.story["shots"][0]
        hold = shot["continuity"].pop("frame_state")
        shot["continuity"].update(start_state=hold, end_state=deepcopy(hold))
        shot.update(visual_mode="video", camera_motion="none", voice_events=[],
                    animation={"action": "停在原地，保持姿态与构图。"})
        self.story["visual_plan"]["max_video_shots"] = len(self.story["shots"])
        self.check()
        self.story["visual_plan"] = {"strategy": "full_animation", "video_backend": "threejs"}
        with self.assertRaises(ProjectError):
            check_story(self.story)
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(self.story, self.schema)
