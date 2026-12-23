"""Read selected sections of the same standalone prompt served by the workbench."""
import argparse
from pathlib import Path

PROMPT = Path(__file__).resolve().parents[4] / "prompts/story_generation_prompt.md"
SECTIONS = {
    "plan": ("用户输入", "创作交互流程"),
    "shots": ("一、先设计故事", "二、建立全片", "三、画面", "五、分镜", "六、统一镜头"),
    "voice": ("七、声音事件",),
    "deliver": ("八、输出 JSON", "九、字段规则"),
}


def select(text, topics):
    intro, *sections = text.split("\n## ")
    requested = set(topics)
    remaining = {prefix: key for key, prefixes in SECTIONS.items() for prefix in prefixes}
    result = [intro]
    for section in sections:
        prefix = next((key for key in remaining if section.startswith(key)), None)
        if prefix is None:
            raise ValueError("发现未归类章节，请读完整原文并更新索引：" + section.splitlines()[0])
        if remaining.pop(prefix) in requested:
            result.append(section)
    if remaining:
        raise ValueError(f"提示词章节已变化，请读取完整原文并更新索引：{list(remaining)}")
    return "\n## ".join(result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("topics", nargs="+", choices=SECTIONS)
    print(select(PROMPT.read_text(encoding="utf-8"), parser.parse_args().topics), end="")
