# -*- coding: utf-8 -*-
"""
构建离线演示数据：把 demo_spec 里的原始设定，走一遍和线上完全相同的
提示词编译器，产出 data/demo.json，并把全部画面提示词导出到 tools/prompts.txt。
"""

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import storycanvas as sc
from demo_spec import STORY_1, STORY_2

IMG_DIR = os.path.join(ROOT, "data", "images")

THEMES = {
    "s1": "深夜末班地铁，一只流浪猫跟着女孩上了车，它脖子上挂着一把钥匙",
    "s2": "废弃观测站里，老机器人陪小机器人等第七次日落",
}


def build_story(spec, sid, theme, with_cards, img_prefix):
    story = json.loads(json.dumps(spec))
    story["id"] = sid
    if not with_cards:
        story["characters"] = []
    story = sc.normalize_story(story, theme, spec.get("style", "japanese"), with_cards)
    story["id"] = sid
    story["_demo"] = True
    for p in story["panels"]:
        name = "%s_p%d.png" % (img_prefix, p["index"])
        p["image"] = "/data/images/" + name if os.path.exists(os.path.join(IMG_DIR, name)) else ""
        p["_state"] = "idle"
    for b in story["branches"]:
        for p in b.get("panels", []):
            name = "%s_b%d.png" % (img_prefix, p["index"])
            p["image"] = "/data/images/" + name if os.path.exists(os.path.join(IMG_DIR, name)) else ""
            p["_state"] = "idle"
            p["imagePrompt"] = sc.compile_panel_prompt(story, p, with_cards, story.get("style"))
    return story


def main():
    s1c = build_story(STORY_1, "demo1c", THEMES["s1"], True, "s1c")
    s1n = build_story(STORY_1, "demo1n", THEMES["s1"], False, "s1n")
    s2c = build_story(STORY_2, "demo2c", THEMES["s2"], True, "s2c")

    cases = [
        {
            "id": "case1",
            "label": "短故事一 · 最后一班地铁",
            "withCards": s1c,
            "withoutCards": s1n,
        },
        {
            "id": "case2",
            "label": "短故事二 · 第七次日落",
            "withCards": s2c,
            "withoutCards": None,
        },
    ]

    out = os.path.join(ROOT, "data", "demo.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(cases, f, ensure_ascii=False, indent=1)
    print("已写入", out)

    # 导出提示词，供图像生成使用（保证演示图与线上编译器同源）
    lines = []
    for story, prefix in ((s1c, "s1c"), (s1n, "s1n"), (s2c, "s2c")):
        for p in story["panels"]:
            lines.append("[%s_p%d] %s" % (prefix, p["index"], p["imagePrompt"]))
        for b in story["branches"]:
            for p in b.get("panels", []):
                lines.append("[%s_b%d] %s" % (prefix, p["index"], p["imagePrompt"]))
    with open(os.path.join(ROOT, "tools", "prompts.txt"), "w", encoding="utf-8") as f:
        f.write("\n\n".join(lines) + "\n")
    print("已导出 %d 条提示词" % len(lines))


if __name__ == "__main__":
    main()
