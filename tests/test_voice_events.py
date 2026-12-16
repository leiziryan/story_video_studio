from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from common import ProjectError
from voice_events import flatten_voice_events


class VoiceEventSchemaTests(unittest.TestCase):
    def setUp(self):
        self.story = {
            "characters": [
                {"id": "char_brother", "name": "哥哥"},
                {"id": "char_younger", "name": "弟弟"},
            ],
            "voice_cast": [
                {"id": "voice_narrator", "type": "narrator", "name": "旁白"},
                {"id": "voice_brother", "type": "character", "character_id": "char_brother", "name": "哥哥"},
                {"id": "voice_younger", "type": "character", "character_id": "char_younger", "name": "弟弟"},
            ],
            "shots": [{
                "id": "shot_001",
                "shot_no": 1,
                "title": "兄弟对话",
                "voice_events": [
                    {"id": "voice_001_001", "type": "narration", "speaker_id": "voice_narrator", "text": "他们来到河边。"},
                    {"id": "voice_001_002", "type": "dialogue", "speaker_id": "voice_brother", "text": "小心一点！", "pause_after_sec": 0.2},
                    {"id": "voice_001_003", "type": "dialogue", "speaker_id": "voice_younger", "text": "好的，哥哥。"},
                ],
            }],
        }

    def test_flattens_multiple_speakers_in_order(self):
        events = flatten_voice_events(self.story)
        self.assertEqual([event["speaker_id"] for event in events], [
            "voice_narrator", "voice_brother", "voice_younger"
        ])
        self.assertEqual([event["sequence_in_shot"] for event in events], [1, 2, 3])
        self.assertEqual(events[1]["pause_after_sec"], 0.2)
        self.assertEqual(events[1]["emotion_text"], "自然、平静，吐字清晰，语气亲切。")

    def test_requires_explicit_voice_cast_and_events(self):
        for key, obj in [("voice_cast", self.story), ("voice_events", self.story["shots"][0])]:
            with self.subTest(key=key):
                value = obj.pop(key)
                with self.assertRaisesRegex(ProjectError, key):
                    flatten_voice_events(self.story)
                obj[key] = value

    def test_legacy_emotion_and_delivery_are_normalized_to_one_field(self):
        self.story["shots"][0]["voice_events"][1]["emotion"] = "警觉"
        self.story["shots"][0]["voice_events"][1]["delivery"] = "轻声提醒，吐字清晰"
        events = flatten_voice_events(self.story)
        event = events[1]
        self.assertEqual(event["emotion_text"], "警觉，轻声提醒，吐字清晰")
        self.assertNotIn("emotion", event)
        self.assertNotIn("delivery", event)

    def test_explicit_emotion_text_is_preserved(self):
        expected = "紧张、害怕，语速稍快，声音略微颤抖。"
        self.story["shots"][0]["voice_events"][1]["emotion_text"] = expected
        events = flatten_voice_events(self.story)
        self.assertEqual(events[1]["emotion_text"], expected)

    def test_event_controls_are_preserved_and_normalized(self):
        event = self.story["shots"][0]["voice_events"][1]
        event["emotion_weight"] = 0.78
        event["speed"] = 1.12
        normalized = flatten_voice_events(self.story)[1]
        self.assertEqual(normalized["emotion_weight"], 0.78)
        self.assertEqual(normalized["speed"], 1.12)

    def test_rejects_event_controls_outside_supported_ranges(self):
        event = self.story["shots"][0]["voice_events"][1]
        for field, value in (("emotion_weight", 1.01), ("emotion_weight", -0.01),
                             ("speed", 2.01), ("speed", 0.49), ("speed", True)):
            event[field] = value
            with self.subTest(field=field, value=value):
                with self.assertRaises(ProjectError):
                    flatten_voice_events(self.story)
            event.pop(field, None)

    def test_rejects_emotion_text_over_500_characters(self):
        self.story["shots"][0]["voice_events"][1]["emotion_text"] = "情" * 501
        with self.assertRaises(ProjectError):
            flatten_voice_events(self.story)

    def test_rejects_unknown_speaker(self):
        self.story["shots"][0]["voice_events"][1]["speaker_id"] = "voice_missing"
        with self.assertRaises(ProjectError):
            flatten_voice_events(self.story)

    def test_rejects_narration_dialogue_type_mismatch(self):
        self.story["shots"][0]["voice_events"][1]["type"] = "narration"
        with self.assertRaises(ProjectError):
            flatten_voice_events(self.story)

    def test_rejects_duplicate_event_ids(self):
        self.story["shots"][0]["voice_events"][2]["id"] = "voice_001_002"
        with self.assertRaises(ProjectError):
            flatten_voice_events(self.story)


if __name__ == "__main__":
    unittest.main()
