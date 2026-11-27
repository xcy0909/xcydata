# StoryCanvas · AI 互动漫画工坊

期末项目（方向：创意生成 / 第 10 号课题）。输入一个故事主题，产出 4 格漫画、对白，以及一条可选剧情分支。

## 跑起来

双击 `启动.bat`，浏览器会自动打开 http://127.0.0.1:8777/

没装 Python 的话先装 Python 3.9+（勾选 Add to PATH）。零第三方依赖，不用 pip install。

## 两种模式

- **离线演示**：没有 API Key 时默认进入。内置两个短故事（《最后一班地铁》《第七次日落》），图片是预生成的，可以完整走完"分镜 → 分支 → 对比"。
- **在线生成**：点右上角「接入模型」，填 Base URL / API Key / 文本模型 / 图像模型，点「测试连通」通过即可真跑。

支持任何 OpenAI 兼容接口：

| 服务 | Base URL | 文本模型 | 图像模型 |
| --- | --- | --- | --- |
| OpenAI | `https://api.openai.com/v1` | `gpt-4o-mini` | `gpt-image-1` |
| DeepSeek（仅文本） | `https://api.deepseek.com/v1` | `deepseek-chat` | 需另配图像服务 |
| 智谱 | `https://open.bigmodel.cn/api/paas/v4` | `glm-4-flash` | `cogview-4` |
| 通义（DashScope 兼容） | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `qwen-plus` | `wanx2.1-t2i-turbo` |

Key 只写在本机 `config.json`，不上传。

## 核心机制（对应课题的"自主创新"）

1. **角色设定卡**：LLM 一次产出角色的面部 / 发型 / 服装 / 道具 / 色板，冻结成英文描述，之后每一格逐字注入 prompt。
2. **视觉锚点**：第 1 格画完即当"定妆照"，第 2–4 格走 `/images/edits` 做 image-to-image 参考，把"长得像"从文字约束升级成图像约束（服务不支持时自动退回文生图）。
3. **滚动剧情摘要**：每格一句话累积成摘要，续写分支时只喂「摘要 + 设定卡」，不喂全部历史，避免上下文膨胀后情节失忆。
4. **提示词编译器**：风格锁 + 角色锁 + 镜头 + 场景，统一组装；界面上点每格的 `prompt` 可以看编译结果。

## 目录

```
server.py            本地服务器 + 模型代理（标准库，无依赖）
storycanvas.py       提示词编译器 / LLM 调度 / 出图
web/                 前端（原生 JS，无构建）
data/demo.json       离线演示数据
data/images/         演示用漫画图片
tools/build_demo.py  用同一套编译器重建演示数据
config.example.json  配置模板（复制成 config.json）
```

## 两个短故事 + 对照实验

打开第一个故事后点「对比：有 / 无设定卡」，左右并排看同一段剧情在开启 / 关闭设定卡时的出图差异。
