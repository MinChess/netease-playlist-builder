---
name: netease-playlist-builder
description: 网易云歌单策展与创建。根据用户给出的场景、心情、需求、风格、音乐节阵容或几首种子歌曲，自动完成资料调研（官宣信息/近期现场/热门曲目/平台可用性）、整理候选曲目清单并与用户确认，确认后通过网易云登录态自动创建新歌单并写入曲目。适用于“帮我做一份XX音乐节专属歌单”“来一份适合深夜写代码的歌单”“按这几首歌的风格做一个歌单”等请求。
---

# 网易云歌单策展与创建（netease-playlist-builder）

## 适用场景

- **音乐节 / 演出专属歌单**：用户给阵容图、官方链接、日期或城市，需要预习歌单、现场大合唱曲、按天拆分等
- **场景 / 心情 / 功能歌单**：通勤、健身、深夜写代码、雨天、咖啡馆、跑步、助眠……
- **风格 / 年代 / 语言主题**：City Pop、华语摇滚、Lo-fi、90 年代粤语、器乐后摇……
- **种子歌曲 / 种子艺人延展**：给几首歌或几个艺人，按相似风格/情绪扩展
- **已有主题的完善**：补充热门曲、核实可播版本、删改候选清单
- **确认后自动建单**：把最终曲目写入用户自己的网易云账号

## 核心原则

1. **先澄清再动手**：如果场景、规模、是否真正建单等关键信息缺失，先问 1–3 个关键问题；能从上下文合理推断的不要反复追问。
2. **调研先于选曲**：优先查官方/一手信息、近期现场歌单与真实平台数据，不凭印象直接列歌。
3. **先清单，后建单**：把候选清单交用户确认；**未获得用户明确确认，绝不调用写接口创建歌单**。`create_playlist.py` 默认 dry-run，必须显式加 `--yes`。
4. **只收录网易云可播曲目**：逐一通过网易云检索核实；找不到、无版权、仅其他平台有的曲目单独列出并说明替换方案。
5. **保留用户偏好**：用户要求删/换/缩短时严格照做；不擅自加入未确认的曲目。
6. **凭据安全**：不打印、不提交 cookie / 私钥；`.cache/` 已被 `.gitignore` 忽略，任务结束后删除临时会话文件。
7. **只新建不改旧**：除非用户明确要求，不删除、不重命名、不修改已有歌单。
8. **说明不确定性**：预测性内容（如音乐节可能演唱曲目）标注置信度；版本差异（Live/Remix/伴奏）明确告知。

## 工作流

### 第 0 步：澄清需求

识别需求类型并补齐关键参数：

- **音乐节/演出**：名称、日期、城市/场地、阵容（图/链接/文字）、想两天合一还是分天、是否要「可能唱的歌」
- **场景/心情/风格**：使用场景、情绪/能量、语言/年代、希望时长或曲目数、有没有不想听的艺人/曲风
- **种子歌曲/艺人**：种子列表、延展尺度（同艺人为主 / 同风格 / 跨语种）、排除项
- **统一问题**：歌单叫什么、约多少首/多长时间、公开或隐私、是否确认后直接创建到网易云账号

只有「是否创建」不明确时，先做清单，等用户确认后再建单。

### 第 1 步：调研

按需求类型选择调研路径，详见 `references/workflow.md`：

- **音乐节/演出**
  1. 搜索官方阵容、日期、分天主题、演出时间表（官方微博/公众号/大麦/秀动/地方融媒）
  2. 对每位艺人搜索最近 3–6 个月的音乐节/巡演 setlist、新专辑/新单曲
  3. 推测可能曲目并用置信度标注：官宣明示 / 近期现场实唱 / 热门代表作 / 纯推测
- **场景/心情/风格**
  1. 拆解为可检索的维度：能量、情绪、曲风、年代、语言、器乐/人声、BPM 区间
  2. 检索参考歌单/榜单/乐评，结合网易云热门曲目与艺人页
- **种子歌曲/艺人**
  1. 提取种子曲目的曲风、情绪、时代、语言、人声特征
  2. 用相似艺人/同曲风热门单曲/相关歌单扩展，避免只堆同一艺人

同时用本 skill 的搜索脚本获取网易云真实数据（热门曲目、歌曲 ID、专辑、时长）：

```bash
python scripts/search_netease.py song "西湖 痛仰" --limit 5
python scripts/search_netease.py artist "痛仰乐队"
python scripts/search_netease.py hot "痛仰乐队" --limit 20
python scripts/search_netease.py playlist 18756069297
```

### 第 2 步：生成候选清单并请用户确认

用 `templates/playlist-plan.md` 的格式输出（可先写文件再在对话里给摘要）：

- 基本信息 / 假设与置信度说明
- 分组表格：分段（如 Day 1/Day 2、情绪段、场景段）× 艺人/来源 × 主推曲目 × 热门补充 × 备选 × 推荐理由/置信度
- 数量与时长估算（按每首约 4 分钟粗算）
- 网易云不可播/仅其他平台清单与替换建议
- 明确列出需要用户拍板的问题（精选版/全量版、删改项、公开/隐私、歌单名）

**停下来等待用户确认或修改。** 用户确认前不要进行下一步的写操作。

### 第 3 步：曲目核实与解析

用户确认后，把最终曲目整理为 JSON（格式见 `examples/resolve-input.example.json`），解析为网易云歌曲 ID：

```bash
python scripts/resolve_tracks.py --input outputs/plan.json --output outputs/resolved.json
```

- 检查输出中的 `unresolved`：更换更精确的曲名/歌手、补别名后重跑，或与用户确认替换
- 检查是否有重复 ID（脚本自动去重）以及版本是否合理（优先录音室版；只有 Live/Remix 时保留并在交付时说明）
- 对不确定的匹配可人工核对 `matched_title` / `matched_artist`，必要时在输入里加 `aliases`

### 第 4 步：创建网易云歌单

先做 dry-run 核对摘要：

```bash
python scripts/create_playlist.py --input outputs/resolved.json
```

获得用户确认且信息无误后，附加 `--yes` 真正创建：

```bash
python scripts/create_playlist.py --input outputs/resolved.json --yes --result-out outputs/playlist_result.json
```

成功后会返回歌单 ID、链接、实际曲目数与缺失 ID；把链接交给用户：

```
https://music.163.com/#/playlist?id=<歌单ID>
```

如果返回曲目数不一致或 `missing_ids` 非空，说明原因（版权/下架/接口限制）并告知用户。

### 第 5 步：交付与记录

- 告知：歌单名称、链接、曲目数、账号昵称、被替换/仅 Live 版本的曲目
- 将最终清单与结果写入项目的 `outputs/`（或用户指定目录）
- 删除临时 `.cache/netease_session.json`（如果不再需要）
- 如项目有 `MEMORY.md`，记录本次歌单 ID、名称、链接与关键决定

## 登录态

创建歌单需要一个**已登录的网易云会话**（包含 `MUSIC_U` 和 `__csrf`）。按以下优先级：

1. **本机网易云 PC 客户端（Windows，推荐，无需 API Key）**

   ```bash
   python scripts/export_client_cookie.py --check
   ```

   脚本从网易云客户端本地 Chromium cookie 库（`webapp91x64/Cookies` + `LocalPrefs.json`，DPAPI + AES-GCM）解密并保存到 `.cache/netease_session.json`，只输出 cookie 名称与账号昵称，不输出 cookie 值。

2. **环境变量**

   ```bash
   # 二选一
   export NETEASE_COOKIE="MUSIC_U=...; __csrf=..."
   export NETEASE_MUSIC_U="..." NETEASE_CSRF="..."
   ```

3. **扫码登录（实验性）**

   ```bash
   python scripts/qr_login.py --qr-out .cache/netease_login_qr.png
   ```

   网易云网页扫码接口可能触发风控返回 `8821 请切换其他登录方式或升级新版本再试`；遇到时改用方案 1 或让用户从已登录浏览器复制 cookie。

> 官方 `@music163/ncm-cli` + `NetEase/skills` 也可以完成建单，但需要网易云开放平台 `appId/privateKey` 与开发者入驻，本 skill 默认不依赖它。

## 脚本速查

| 脚本 | 用途 | 副作用 |
| --- | --- | --- |
| `scripts/search_netease.py` | 搜歌/搜艺人/艺人热门曲/歌单详情 | 只读 |
| `scripts/export_client_cookie.py` | 从本机网易云客户端导出登录态 | 写 `.cache/` |
| `scripts/qr_login.py` | 扫码登录（实验性，可能遇 8821） | 写 `.cache/` |
| `scripts/resolve_tracks.py` | 曲目清单解析为网易云歌曲 ID，输出去重结果与未解析项 | 只读网络，写输出文件 |
| `scripts/create_playlist.py` | 创建歌单并批量加歌/回查；默认 dry-run，需 `--yes` | **写网易云账号** |
| `scripts/netease_common.py` | 公共库：WEAPI、cookie 导出、搜索、解析、建单函数 | — |

依赖安装：

```bash
pip install -r requirements.txt
```

## 文件约定

- 中间会话/缓存：`.cache/`（不要提交，不要输出到对话）
- 候选清单、最终顺序表、创建结果：`outputs/YYYY-MM-DD_<topic>/` 或用户指定位置
- 候选清单命名示例：`2026-12-21_festival-playlist-plan.md`
- 解析输入/输出：`plan.json` → `resolved.json` → `playlist_result.json`

## 参考文件

- `references/workflow.md`：各场景调研方法、置信度标准、选曲结构、时长估算
- `references/networking-and-auth.md`：网易云接口、WEAPI、cookie 解密、常见坑（8821、Live-only、别名）
- `templates/playlist-plan.md`：候选清单 Markdown 模板
- `examples/resolve-input.example.json`：解析脚本输入示例
- `README.md`：安装为 Trae / Claude / 其他 Agent Skill 的方式
