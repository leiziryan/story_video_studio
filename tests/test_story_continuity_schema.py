import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from common import ProjectError  # noqa: E402
from validate import validate_story_continuity  # noqa: E402


def image_shot(shot_id, scene_id, previous_id, relation):
    return {
        "id": shot_id,
        "scene_id": scene_id,
        "visual_mode": "image",
        "image_prompt": "完整的静态画面提示词",
        "camera_motion": "zoom_in",
        "continuity": {
            "from_shot_id": previous_id,
            "relation": relation,
            "frame_state": {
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


class StoryContinuitySchemaTests(unittest.TestCase):
    def setUp(self):
        self.story = {
            "schema_version": "3.1",
            "scenes": [{"id": "scene_001"}, {"id": "scene_002"}],
            "shots": [
                image_shot("shot_001", "scene_001", None, "establishing"),
                image_shot("shot_002", "scene_002", "shot_001", "location_change"),
            ],
        }

    def test_accepts_static_multi_scene_story_with_frame_state(self):
        validate_story_continuity(self.story, self.story["shots"])

    def test_rejects_continuous_action_across_different_scenes(self):
        self.story["shots"][1]["continuity"]["relation"] = "continuous_action"
        with self.assertRaises(ProjectError):
            validate_story_continuity(self.story, self.story["shots"])

    def test_rejects_wrong_previous_shot_reference(self):
        self.story["shots"][1]["continuity"]["from_shot_id"] = None
        with self.assertRaises(ProjectError):
            validate_story_continuity(self.story, self.story["shots"])

    def test_rejects_video_state_fields_on_static_shot(self):
        self.story["shots"][0]["continuity"]["start_state"] = {
            "characters": [], "props": [], "environment": "误加的视频状态"
        }
        with self.assertRaises(ProjectError):
            validate_story_continuity(self.story, self.story["shots"])

    def test_accepts_video_start_and_end_states(self):
        first = self.story["shots"][0]
        first["visual_mode"] = "video"
        first["camera_motion"] = "none"
        first["video_prompt"] = "从首帧开始，角色向前走，最后停下。"
        first["video_negative_prompt"] = "不要换脸、换衣服或瞬移。"
        first["video_duration_sec"] = 5
        first["continuity"].pop("frame_state")
        first["continuity"]["start_state"] = {
            "characters": [], "props": [], "environment": "首帧环境"
        }
        first["continuity"]["end_state"] = {
            "characters": [], "props": [], "environment": "尾帧环境"
        }
        first["continuity"]["wan_start_frame_source"] = "shot_keyframe"
        validate_story_continuity(self.story, self.story["shots"])

    def test_rejects_previous_video_frame_without_previous_video(self):
        first = self.story["shots"][0]
        first["visual_mode"] = "video"
        first["camera_motion"] = "none"
        first["video_prompt"] = "动作提示词"
        first["video_negative_prompt"] = "负面提示词"
        first["video_duration_sec"] = 5
        first["continuity"].pop("frame_state")
        first["continuity"]["start_state"] = {
            "characters": [], "props": [], "environment": "首帧环境"
        }
        first["continuity"]["end_state"] = {
            "characters": [], "props": [], "environment": "尾帧环境"
        }
        first["continuity"]["wan_start_frame_source"] = "shot_keyframe"

        second = self.story["shots"][1]
        second["visual_mode"] = "video"
        second["camera_motion"] = "none"
        second["video_prompt"] = "继续动作"
        second["video_negative_prompt"] = "不要瞬移"
        second["video_duration_sec"] = 5
        second["continuity"].pop("frame_state")
        second["continuity"]["start_state"] = {
            "characters": [], "props": [], "environment": "首帧环境"
        }
        second["continuity"]["end_state"] = {
            "characters": [], "props": [], "environment": "尾帧环境"
        }
        second["continuity"]["relation"] = "continuous_action"
        second["continuity"]["wan_start_frame_source"] = "previous_video_last_frame"
        second["scene_id"] = "scene_001"
        with self.assertRaises(ProjectError):
            validate_story_continuity(self.story, self.story["shots"])


if __name__ == "__main__":
    unittest.main()
