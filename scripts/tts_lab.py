"""Isolated workbench auditions. Only write beneath build/tts_lab."""
import json
import sys
import time
from pathlib import Path

from common import ProjectError, probe_duration, require_tool
from generate_tts import build_command, valid_wav
from voice_events import resolve_event_tts_controls
from yovoice_serve_client import generate_with_serve
from yovoice_utils import resolve_cli, run_yovoice

AUDIO = {".wav", ".mp3", ".aac", ".ogg", ".m4a", ".flac"}


def lab_dir(project, *, serve=False):
    root = project / "build" / "tts_lab"
    if root.parent.is_symlink() or root.is_symlink():
        raise ProjectError("调试目录不能使用符号链接")
    if serve:
        state = root / "build" / "yovoice_serve_state.json"
        if any(p.is_symlink() for p in (state.parent, state, state.with_suffix(".json.tmp"))):
            raise ProjectError("试听服务状态路径不能使用符号链接")
    return root


def references(project):
    folder = project / "assets" / "reference"
    if folder.resolve() != project.resolve() / "assets" / "reference":
        return []
    return sorted(
        p.relative_to(project).as_posix() for p in folder.rglob("*")
        if p.suffix.lower() in AUDIO and p.is_file() and p.stat().st_size
        and p.resolve() == project.resolve() / p.relative_to(project)
    )


def validate_trial(project, form):
    if not isinstance(form, dict):
        raise ProjectError("缺少调试参数")
    refs = form.get("references")
    choices = references(project)
    if not isinstance(refs, list) or not refs or any(r not in choices for r in refs):
        raise ProjectError("请选择 assets/reference 中的有效音频")
    if form.get("backend") not in ("cli", "serve"):
        raise ProjectError("请选择 CLI 或 serve")
    text = form.get("text")
    if not isinstance(text, str) or not text.strip() or len(text.strip()) > 500:
        raise ProjectError("请填写 1–500 字试听文本")
    shared = dict(text=text.strip(), backend=form["backend"], references=list(dict.fromkeys(refs)))
    if "groups" not in form:
        return {**shared, **validate_group(form)}
    groups = form["groups"]
    if len(refs) != 1 or not isinstance(groups, list) or not groups:
        raise ProjectError("参数对比需要一段参考音频和至少一组参数")
    shared["groups"] = []
    for i, group in enumerate(groups, 1):
        try:
            shared["groups"].append(validate_group(group))
        except ProjectError as exc:
            raise ProjectError(f"第 {i} 组：{exc}") from exc
    return shared


def validate_group(group):
    if not isinstance(group, dict):
        raise ProjectError("参数组必须是对象")
    controls = resolve_event_tts_controls({}, group)
    emotion = group.get("emotion_text", "")
    if not isinstance(emotion, str) or len(emotion.strip()) > 500:
        raise ProjectError("情绪描述限 500 字")
    if controls["mode"] == "text" and not emotion.strip():
        raise ProjectError("text 模式需填写情绪描述")
    return dict(controls, emotion_text=emotion.strip())


def samples(project):
    root = lab_dir(project)
    rows = []
    for folder in sorted(root.glob("*"), reverse=True):
        if not folder.name.isdigit() or folder.is_symlink() or not folder.is_dir():
            continue
        item, wav = folder / "sample.json", folder / "sample.wav"
        if not item.is_symlink() and not wav.is_symlink() and item.is_file() and valid_wav(wav):
            row = json.loads(item.read_text("utf8"))
            rows.append(dict(row, file=wav.relative_to(project).as_posix()))
    return rows


def generate(project, trial, serve):
    root = lab_dir(project, serve=trial["backend"] == "serve")
    ffprobe = require_tool("ffprobe")
    trial = trial.copy()
    refs = trial.pop("references")
    groups = trial.pop("groups", None)
    batch = str(time.time_ns())
    if groups:
        versions = [dict(trial, **g, reference=refs[0], batch=batch, group=i)
                    for i, g in enumerate(groups, 1)]
    else:
        versions = [dict(trial, reference=ref) for ref in refs]
    failed = 0
    for i, version in enumerate(versions, 1):
        ref = version["reference"]
        print(f"[{i}/{len(versions)}] {ref} · {version['mode']} · seed {version['seed']}")
        key = str(time.time_ns())
        folder = root / key
        folder.mkdir(parents=True)
        text = folder / "text.txt"
        text.write_text(version["text"], encoding="utf8")
        wav = folder / "sample.wav"
        cfg = dict(version, model="index-2.5-q8", reference=str((project / ref).resolve()))
        try:
            if trial["backend"] == "serve":
                generate_with_serve(
                    project_dir=root, shot={"id": "lab_" + key}, text_path=text,
                    final_wav=wav, tts_cfg=cfg, serve_cfg=serve, force=True,
                )
            else:
                cmd = build_command(resolve_cli("yovoice"), root, text, wav, cfg)
                run_yovoice(cmd, timeout_sec=1800, retries=0, log_path=folder / "cli.log",
                            expected_output=wav, output_is_json=False)
            if not valid_wav(wav):
                raise ProjectError("返回的 WAV 无效")
            row = dict(version, seconds=round(probe_duration(wav, ffprobe), 2))
            tmp = folder / "sample.tmp"
            tmp.write_text(json.dumps(row, ensure_ascii=False, indent=2), encoding="utf8")
            tmp.replace(folder / "sample.json")
            print("已保存", row["seconds"], "秒")
        except (ProjectError, OSError) as exc:
            failed += 1
            print("试听失败", exc)
    return int(bool(failed))


if __name__ == "__main__":
    request = json.load(sys.stdin)
    project = Path(sys.argv[1]).resolve()
    try:
        sys.exit(generate(project, validate_trial(project, request["trial"]), request["serve"]))
    except ProjectError as exc:
        sys.exit(str(exc))
