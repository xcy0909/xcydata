#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
StoryCanvas 本地服务器（零第三方依赖，只用 Python 标准库）

作用：
1. 托管前端静态页面；
2. 代理大模型 / 图像模型请求，避免浏览器 CORS，并让 API Key 只留在本机 config.json；
3. 提供离线演示数据（无 Key 也能完整走流程答辩）。
"""

import json
import mimetypes
import os
import re
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import storycanvas as sc

ROOT = os.path.dirname(os.path.abspath(__file__))
WEB_DIR = os.path.join(ROOT, "web")
DATA_DIR = os.path.join(ROOT, "data")


def safe_join(base, rel):
    rel = rel.replace("\\", "/").lstrip("/")
    target = os.path.normpath(os.path.join(base, rel))
    if not target.startswith(os.path.normpath(base)):
        return None
    return target


class Handler(BaseHTTPRequestHandler):
    server_version = "StoryCanvas/1.0"

    # ------------------------------------------------------------ 基础响应
    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _file(self, path):
        if not path or not os.path.isfile(path):
            self.send_error(404, "Not Found")
            return
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        if path.endswith(".js"):
            ctype = "application/javascript; charset=utf-8"
        if path.endswith(".css"):
            ctype = "text/css; charset=utf-8"
        if path.endswith(".json"):
            ctype = "application/json; charset=utf-8"
        if path.endswith(".html"):
            ctype = "text/html; charset=utf-8"
        with open(path, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt, *args):
        try:
            msg = fmt % args
        except Exception:
            msg = str(fmt)
        if "/api/" in msg:
            sys.stderr.write("[api] %s\n" % msg)

    # ------------------------------------------------------------ GET
    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/":
            return self._file(os.path.join(WEB_DIR, "index.html"))
        if path == "/api/config":
            cfg = sc.load_config()
            return self._json(
                {
                    "ok": True,
                    "baseUrl": cfg.get("baseUrl", ""),
                    "chatModel": cfg.get("chatModel", ""),
                    "imageModel": cfg.get("imageModel", ""),
                    "imageSize": cfg.get("imageSize", "1024x1024"),
                    "hasKey": bool(cfg.get("apiKey")),
                }
            )
        if path == "/api/demo":
            return self._json({"ok": True, "stories": load_demo()})
        if path.startswith("/web/"):
            return self._file(safe_join(WEB_DIR, path[5:]))
        if path.startswith("/data/"):
            return self._file(safe_join(DATA_DIR, path[6:]))
        return self.send_error(404, "Not Found")

    # ------------------------------------------------------------ POST
    def do_POST(self):
        path = self.path.split("?")[0]
        try:
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
        except Exception as e:
            return self._json({"ok": False, "error": "请求体解析失败：%s" % e}, 400)

        try:
            if path == "/api/config":
                return self._save_config(body)
            if path == "/api/plan":
                return self._plan(body)
            if path == "/api/draw":
                return self._draw(body)
            if path == "/api/branch":
                return self._branch(body)
            if path == "/api/test":
                return self._test(body)
        except sc.LLMError as e:
            return self._json({"ok": False, "error": str(e)})
        except Exception as e:  # 兜底，前端永远拿到结构化错误
            return self._json({"ok": False, "error": "%s: %s" % (type(e).__name__, e)})

        return self.send_error(404, "Not Found")

    # ------------------------------------------------------------ 业务
    def _save_config(self, body):
        cfg = sc.load_config()
        for key in ("baseUrl", "chatModel", "imageModel", "imageSize"):
            if body.get(key):
                cfg[key] = str(body[key]).strip()
        if body.get("apiKey"):
            cfg["apiKey"] = str(body["apiKey"]).strip()
        sc.save_config(cfg)
        return self._json({"ok": True, "hasKey": bool(cfg.get("apiKey"))})

    def _test(self, body):
        try:
            reply = sc.chat(
                [{"role": "user", "content": "只回复两个字：就绪"}],
                json_mode=False,
                max_tokens=20,
            )
            return self._json({"ok": True, "reply": (reply or "").strip()[:40]})
        except sc.LLMError as e:
            return self._json({"ok": False, "error": str(e)})

    def _plan(self, body):
        story = sc.plan_story(
            body.get("theme", "").strip(),
            body.get("style", "japanese"),
            bool(body.get("withCards", True)),
            body.get("extra", ""),
        )
        story["createdAt"] = time.strftime("%Y-%m-%d %H:%M:%S")
        return self._json({"ok": True, "story": story})

    def _draw(self, body):
        story = body.get("story") or {}
        panel = body.get("panel") or {}
        story_id = re.sub(r"[^0-9A-Za-z_-]", "", str(story.get("id") or "s")) or "s"
        tag = "card" if story.get("withCards") else "nocard"
        name = "%s_%s_p%s_%d.png" % (
            story_id,
            tag,
            panel.get("index", 0),
            int(time.time() * 1000) % 100000,
        )
        prompt = body.get("prompt") or sc.build_image_prompt(story, panel)

        # 视觉锚点：第 1 格当定妆照，后续格做 image-to-image 参考
        ref_path = None
        ref = str(body.get("refUrl") or "")
        if ref.startswith("/data/"):
            ref_path = safe_join(DATA_DIR, ref[len("/data/"):])

        url, anchored = sc.generate_image(prompt, name, ref_path=ref_path)
        return self._json({"ok": True, "url": url, "prompt": prompt, "anchored": anchored})

    def _branch(self, body):
        data = sc.plan_branch(body.get("story") or {}, body.get("branch") or {})
        return self._json({"ok": True, **data})


def load_demo():
    path = os.path.join(DATA_DIR, "demo.json")
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def main():
    cfg = sc.load_config()
    port = int(cfg.get("port") or 8777)
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = "http://127.0.0.1:%d/" % port
    print("StoryCanvas 已启动 -> %s" % url)
    print("按 Ctrl+C 停止")
    threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")


if __name__ == "__main__":
    main()
