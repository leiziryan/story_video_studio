import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from common import ProjectError  # noqa: E402
from validate import validate_story_continuity  # noqa: E402


def video_shot(shot_id, scene_id, previous_id, relation):
    shot = {
        "id": shot_id,
        "scene_id": scene_id,
        "visual_mode": "video", "camera_motion":"none", "animation":{"action":"保持姿态","motion_level":"ambient"},
        "image_prompt": "完整的静态画面提示词",
        "continuity": {
            "from_shot_id": previous_id,
            "relation": relation,
            "start_state": {
                "characters": [],
                "props": [],
                "environment": "当前场景环境与光线",
            },
            "screen_direction": "static",
            "camera_axis": "固定机位，位于动作轴线南侧",
            "context_shot_ids": [],
            "must_match": ["角色身份和服装保持一致"],
        },
    }


    shot["continuity"]["end_state"] = dict(shot["continuity"]["start_state"])
    return shot


class StoryContinuitySchemaTests(unittest.TestCase):
    def setUp(self):
        self.story = {
            "schema_version": "3.1",
            "scenes": [{"id": "scene_001"}, {"id": "scene_002"}],
            "shots": [
                video_shot("shot_001", "scene_001", None, "establishing"),
                video_shot("shot_002", "scene_002", "shot_001", "location_change"),
            ],
        }

    def test_accepts_held_pose(self):
        validate_story_continuity(self.story, self.story["shots"])

    def test_rejects_continuous_action_across_different_scenes(self):
        self.story["shots"][1]["continuity"]["relation"] = "continuous_action"
        with self.assertRaises(ProjectError):
            validate_story_continuity(self.story, self.story["shots"])

    def test_rejects_wrong_previous_shot_reference(self):
        self.story["shots"][1]["continuity"]["from_shot_id"] = None
        with self.assertRaises(ProjectError):
            validate_story_continuity(self.story, self.story["shots"])

    def test_rejects_frame_state(self):
        self.story["shots"][0]["continuity"]["frame_state"] = {
            "characters": [], "props": [], "environment": "误加的视频状态"
        }
        with self.assertRaises(ProjectError):
            validate_story_continuity(self.story, self.story["shots"])

    def test_accepts_video_start_and_end_states(self):
        first = self.story["shots"][0]
        first["visual_mode"] = "video"
        first["camera_motion"] = "none"
        first["animation"] = {"action": "小兔子停下"}
        first["continuity"]["start_state"] = {
            "characters": [], "props": [], "environment": "首帧环境"
        }
        first["continuity"]["end_state"] = {
            "characters": [], "props": [], "environment": "尾帧环境"
        }
        validate_story_continuity(self.story, self.story["shots"])

    def test_rejects_missing_action(self):
        self.test_accepts_video_start_and_end_states()
        del self.story["shots"][0]["animation"]
        with self.assertRaisesRegex(ProjectError, "animation.action"):
            validate_story_continuity(self.story, self.story["shots"])


if __name__ == "__main__":
    unittest.main()
