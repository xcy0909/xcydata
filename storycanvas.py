#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
StoryCanvas 核心逻辑层

自主创新点全部落在这里：
1. Character Card（角色设定卡）：生成一次，冻结成不可变的英文视觉描述 + 色板，
   之后每一格、每一次续写都逐字注入 prompt，从结构上防止"人物漂移"。
2. Plot Summary（剧情摘要）：滚动摘要，作为跨轮次的长期上下文，
   续写分支时只喂摘要 + 设定卡，不喂全部历史，避免上下文膨胀导致情节失忆。
3. Prompt Compiler（分镜提示词编译器）：风格锁 + 角色锁 + 镜头 + 场景，
   统一组装，保证同一项目内所有画面共享同一套视觉语法。
"""

import json
import os
import re
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(ROOT, "config.json")

STYLE_PRESETS = {
    "japanese": {
        "label": "日式漫画",
        "en": "Japanese manga style, cel shaded, clean confident ink lineart, limited warm palette, cinematic lighting, soft screentone shadows",
    },
    "retro": {
        "label": "复古美漫",
        "en": "American retro comic book art, bold black ink outlines, halftone dots, faded 1960s print colors, dramatic angles",
    },
    "watercolor": {
        "label": "水彩绘本",
        "en": "soft watercolor picture book illustration, visible paper grain, gentle bleeding edges, muted pastel palette",
    },
    "noir": {
        "label": "黑白电影感",
        "en": "black and white comic noir, heavy chiaroscuro shadows, screentone gradients, high contrast, dramatic side lighting",
    },
    "cyber": {
        "label": "赛博霓虹",
        "en": "cyberpunk comic illustration, neon rim lighting, deep teal shadows with cyan and magenta accents, rain-slick reflections",
    },
}

PANEL_COUNT = 4

# ---------------------------------------------------------------- 配置读写


def load_config():
    cfg = {
        "baseUrl": "https://api.openai.com/v1",
        "apiKey": "",
        "chatModel": "gpt-4o-mini",
        "imageModel": "gpt-image-1",
        "imageSize": "1024x1024",
        "port": 8777,
    }
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                cfg.update(json.load(f) or {})
        except Exception:
            pass
    return cfg


def save_config(cfg):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------- LLM 调用


class LLMError(Exception):
    pass


def _post_json(url, payload, api_key, timeout=180):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("Authorization", "Bearer " + api_key)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")[:600]
        raise LLMError("接口返回 %s：%s" % (e.code, body))
    except urllib.error.URLError as e:
        raise LLMError("网络不可达：%s" % e.reason)


def _post_multipart(url, fields, files, api_key, timeout=300):
    """multipart/form-data，用于 /images/edits 这类带参考图的接口。"""
    import uuid

    boundary = "----StoryCanvas" + uuid.uuid4().hex
    buf = []
    for name, value in fields.items():
        buf.append(
            (
                '--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n'
                % (boundary, name, value)
            ).encode("utf-8")
        )
    for name, filename, blob in files:
        buf.append(
            (
                '--%s\r\nContent-Disposition: form-data; name="%s"; filename="%s"\r\n'
                "Content-Type: image/png\r\n\r\n" % (boundary, name, filename)
            ).encode("utf-8")
        )
        buf.append(blob)
        buf.append(b"\r\n")
    buf.append(("--%s--\r\n" % boundary).encode("utf-8"))
    body = b"".join(buf)

    req = urllib.request.Request(url, data=body, method="POST")
    req.add_header("Content-Type", "multipart/form-data; boundary=" + boundary)
    req.add_header("Authorization", "Bearer " + api_key)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:400]
        raise LLMError("参考图接口返回 %s：%s" % (e.code, detail))
    except urllib.error.URLError as e:
        raise LLMError("网络不可达：%s" % e.reason)


def chat(messages, cfg=None, temperature=0.8, json_mode=True, max_tokens=2600):
    cfg = cfg or load_config()
    if not cfg.get("apiKey"):
        raise LLMError("尚未配置 API Key")
    url = cfg["baseUrl"].rstrip("/") + "/chat/completions"
    payload = {
        "model": cfg.get("chatModel"),
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    data = _post_json(url, payload, cfg["apiKey"])
    try:
        return data["choices"][0]["message"]["content"]
    except (KeyError, IndexError):
        raise LLMError("模型返回结构异常：" + json.dumps(data, ensure_ascii=False)[:400])


def extract_json(text):
    if not text:
        raise LLMError("模型返回为空")
    text = text.strip()
    text = re.sub(r"^```(?:json)?", "", text).strip()
    text = re.sub(r"```$", "", text).strip()
    try:
        return json.loads(text)
    except Exception:
        pass
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        try:
            return json.loads(text[start:end + 1])
        except Exception:
            pass
    raise LLMError("无法解析模型返回的 JSON：" + text[:300])


# ---------------------------------------------------------------- 提示词编译器


def compile_character_lock(ch):
    """把角色设定卡冻结成一段逐字复用的描述——这是全项目一致性的唯一来源。"""
    bits = []
    if ch.get("name"):
        bits.append(ch["name"] if not ch.get("role") else "%s (%s)" % (ch["name"], ch["role"]))
    for key in ("age", "face", "hair", "outfit", "prop"):
        val = (ch.get(key) or "").strip().rstrip(",")
        if val:
            bits.append(val)
    visual = ", ".join(bits).strip()
    palette = ch.get("palette") or ""
    if palette:
        visual += " | color scheme: " + palette
    return "[LOCKED CHARACTER] " + visual


def compile_panel_prompt(story, panel, with_cards=True, style_key=None):
    """分镜提示词编译器：风格锁 + 角色锁 + 镜头 + 场景，稳定可复现。"""
    style_key = style_key or story.get("style") or "japanese"
    style_en = STYLE_PRESETS.get(style_key, STYLE_PRESETS["japanese"])["en"]
    parts = [style_en + "."]
    idx = panel.get("index") or 1
    total = max(PANEL_COUNT, idx)
    parts.append("Single comic panel %d of %d." % (idx, total))
    if panel.get("camera"):
        parts.append("Camera: %s." % panel["camera"].strip().rstrip("."))
    scene_bits = [x.strip().rstrip(".") for x in (panel.get("scene"), panel.get("action")) if x]
    if scene_bits:
        parts.append("; ".join(scene_bits) + ".")

    chars = story.get("characters") or []
    if with_cards and chars:
        present = panel.get("characters") or [c.get("name") for c in chars]
        picked = [c for c in chars if c.get("name") in present] or chars
        for c in picked:
            parts.append(compile_character_lock(c))
        parts.append(
            "All locked characters must look exactly identical to their locked description "
            "in every panel: same face, same hairstyle, same outfit, same age, same body type, "
            "same color scheme. Do not redesign them."
        )
    else:
        parts.append(
            "Depict the characters described by the scene; keep it simple and readable."
        )

    parts.append(
        "Composition leaves clean negative space for speech balloons added later. "
        "No text, no lettering, no speech bubbles, no watermark, no frame border."
    )
    return " ".join(p for p in parts if p)


def recompute_prompts(story):
    """按当前设定卡与风格，重算全部画面的提示词（改卡后一键生效）。"""
    for panel in story.get("panels", []):
        panel["imagePrompt"] = compile_panel_prompt(
            story, panel, story.get("withCards", True), story.get("style")
        )
    return story


def rebuild_summary(story):
    """滚动剧情摘要：每格一句，作为跨轮次的长期记忆。"""
    lines = []
    for p in story.get("panels", []):
        beat = (p.get("beat") or p.get("action") or "").strip()
        if beat:
            lines.append("%d. %s" % (p.get("index", 0), beat))
    story["summary"] = "；".join(lines)
    return story


# ---------------------------------------------------------------- 生成流程

SYSTEM_PLAN = """你是资深漫画编剧兼分镜师。用户给一个故事主题，你要产出一份可直接绘制的短篇漫画设定。
只输出 JSON，不要任何解释文字。严格遵循这个结构：
{
  "title": "作品名（中文，6-12字）",
  "logline": "一句话故事梗概（中文，40字内）",
  "tone": "整体基调（中文，10字内）",
  "characters": [
    {
      "name": "角色名",
      "role": "主角/配角/对立方",
      "age": "年龄或年龄段（英文短语）",
      "face": "面部特征（英文短语，含五官、肤色、神态）",
      "hair": "发型发色（英文短语）",
      "outfit": "服装（英文短语，含材质与主色）",
      "prop": "标志性道具（英文短语，可为空）",
      "palette": "该角色主色板，3个英文色名",
      "personality": "性格（中文，15字内）",
      "want": "该角色想要什么（中文，12字内）"
    }
  ],
  "panels": [
    {
      "index": 1,
      "beat": "这一格的剧情动作（中文，25字内）",
      "scene": "英文场景描述，含地点、时间、光线、背景细节（40词内）",
      "action": "英文画面主体动作与构图（30词内）",
      "camera": "英文镜头语言，如 wide shot, low angle, close-up on hands",
      "characters": ["出现在本格的角色名"],
      "dialogue": [{"speaker": "角色名或旁白", "text": "对白（中文，20字内）", "bubble": "speech|thought|narration|shout"}],
      "sfx": "拟声词（中文，可为空）"
    }
  ],
  "branches": [
    {"id": "a", "label": "分支选项文案（中文，12字内，以角色的抉择或行动开头）", "intent": "选择后剧情走向（中文，25字内）"},
    {"id": "b", "label": "另一个分支选项文案", "intent": "另一个走向"}
  ]
}
硬性要求：
- panels 必须正好 %d 格，构成完整起承转合，第 %d 格收在一个悬念或抉择点。
- characters 最多 3 个，每人描述必须具体到可复现（不要出现"普通""漂亮"这类空词）。
- dialogue 每格 1-2 条，总数不超过 7 条；narration 只在第 1 格用。
- 所有英文描述字段只写英文，不要中文。
""" % (PANEL_COUNT, PANEL_COUNT)

BRANCH_SYSTEM = """你是漫画分镜师，负责给已有故事续写一个分支。
只输出 JSON，结构如下：
{
  "panels": [
    {"index": 5, "beat": "中文剧情动作", "scene": "英文场景", "action": "英文动作", "camera": "英文镜头",
     "characters": ["角色名"], "dialogue": [{"speaker": "角色名", "text": "对白", "bubble": "speech"}], "sfx": ""},
    {"index": 6, "beat": "...", "scene": "...", "action": "...", "camera": "...", "characters": [], "dialogue": [], "sfx": ""}
  ],
  "ending": "这个分支的结局一句话（中文，20字内）"
}
硬性要求：严格延续给定的角色设定卡与既有剧情摘要，人物外观、关系、动机不得更改；正好 2 格。
"""


def plan_story(theme, style_key="japanese", with_cards=True, extra="", cfg=None):
    style_label = STYLE_PRESETS.get(style_key, STYLE_PRESETS["japanese"])["label"]
    user = "故事主题：%s\n画风：%s\n" % (theme, style_label)
    if extra:
        user += "额外要求：%s\n" % extra
    if not with_cards:
        user += "（本次为对照组实验，不需要输出 characters 字段的细节，可省略。）\n"
    raw = chat(
        [
            {"role": "system", "content": SYSTEM_PLAN},
            {"role": "user", "content": user},
        ],
        cfg=cfg,
        temperature=0.9,
    )
    story = extract_json(raw)
    return normalize_story(story, theme, style_key, with_cards)


def normalize_story(story, theme, style_key, with_cards):
    story.setdefault("characters", [])
    story.setdefault("panels", [])
    story.setdefault("branches", [])
    story["theme"] = theme
    story["style"] = style_key
    story["withCards"] = bool(with_cards)
    story["id"] = str(story.get("id") or abs(hash(theme + style_key + str(with_cards))) % 10 ** 8)
    for i, p in enumerate(story["panels"], start=1):
        p["index"] = i
        p.setdefault("dialogue", [])
        p.setdefault("characters", [])
        p.setdefault("sfx", "")
    for i, b in enumerate(story["branches"][:3]):
        b.setdefault("id", chr(97 + i))
    rebuild_summary(story)
    recompute_prompts(story)
    return story


def plan_branch(story, branch, cfg=None):
    chars_desc = "\n".join(
        "%s（%s）：%s" % (c.get("name"), c.get("role", ""), compile_character_lock(c))
        for c in story.get("characters", [])
    ) or "（本作无角色设定卡）"
    user = "作品：%s\n基调：%s\n画风：%s\n既有剧情摘要：%s\n角色设定卡（不得改动）：\n%s\n\n观众选择了分支：%s\n走向意图：%s\n请续写第 5、6 格。" % (
        story.get("title"),
        story.get("tone", ""),
        STYLE_PRESETS.get(story.get("style"), STYLE_PRESETS["japanese"])["label"],
        story.get("summary", ""),
        chars_desc,
        branch.get("label"),
        branch.get("intent", ""),
    )
    raw = chat(
        [
            {"role": "system", "content": BRANCH_SYSTEM},
            {"role": "user", "content": user},
        ],
        cfg=cfg,
        temperature=0.9,
    )
    data = extract_json(raw)
    panels = data.get("panels") or []
    story["style"] = story.get("style") or "japanese"
    for i, p in enumerate(panels, start=5):
        p["index"] = i
        p.setdefault("dialogue", [])
        p.setdefault("characters", [])
        p.setdefault("sfx", "")
        p["imagePrompt"] = compile_panel_prompt(
            story, p, story.get("withCards", True), story.get("style")
        )
    return {"panels": panels, "ending": data.get("ending", "")}


# ---------------------------------------------------------------- 图像生成


def build_image_prompt(story, panel):
    return panel.get("imagePrompt") or compile_panel_prompt(
        story, panel, story.get("withCards", True), story.get("style")
    )


def generate_image(prompt, out_name, cfg=None, ref_path=None):
    """调用兼容 OpenAI 的图像接口，落盘为本地文件，返回可访问的相对路径。

    传入 ref_path 时优先走 /images/edits，把第 1 格当成"定妆照"做视觉锚定；
    部分服务不支持该接口，会自动退回纯文生图，不阻断流程。
    """
    cfg = cfg or load_config()
    if not cfg.get("apiKey"):
        raise LLMError("尚未配置 API Key")
    base = cfg["baseUrl"].rstrip("/")
    payload = {
        "model": cfg.get("imageModel"),
        "prompt": prompt,
        "n": 1,
        "size": cfg.get("imageSize", "1024x1024"),
    }

    data = None
    anchored = False
    if ref_path and os.path.isfile(ref_path):
        try:
            with open(ref_path, "rb") as f:
                blob = f.read()
            fields = {k: str(v) for k, v in payload.items() if k != "n"}
            fields["n"] = "1"
            data = _post_multipart(
                base + "/images/edits",
                fields,
                [("image", os.path.basename(ref_path), blob)],
                cfg["apiKey"],
            )
            anchored = True
        except LLMError:
            data = None

    if data is None:
        try:
            data = _post_json(
                base + "/images/generations",
                dict(payload, response_format="b64_json"),
                cfg["apiKey"],
                timeout=300,
            )
        except LLMError:
            data = _post_json(base + "/images/generations", payload, cfg["apiKey"], timeout=300)

    item = (data.get("data") or [{}])[0]
    out_dir = os.path.join(ROOT, "data", "gen")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, out_name)

    if item.get("b64_json"):
        import base64

        with open(path, "wb") as f:
            f.write(base64.b64decode(item["b64_json"]))
    elif item.get("url"):
        req = urllib.request.Request(item["url"])
        with urllib.request.urlopen(req, timeout=300) as resp, open(path, "wb") as f:
            f.write(resp.read())
    else:
        raise LLMError("图像接口未返回图片：" + json.dumps(data, ensure_ascii=False)[:300])

    return "/data/gen/" + out_name, anchored
