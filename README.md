# netease-playlist-builder

![netease-playlist-builder](assets/hero-banner.png)

一个面向 AI Agent 的 **网易云歌单策展与创建 Skill**：给一个音乐节、场景、心情、风格或几首种子歌曲，自动完成调研、候选清单、用户确认，并在确认后创建网易云歌单、写入曲目。

## 能力

- **音乐节 / 演出歌单**：查官宣阵容与分天主题、搜艺人近期现场 setlist、推测可能演唱曲目、标注置信度
- **场景 / 心情 / 风格歌单**：把模糊需求拆成可检索维度（场景、情绪、能量、曲风、年代、语言、规模），整理候选清单
- **种子歌曲 / 艺人延展**：从种子曲提取特征并扩展到相似艺人/同类曲
- **平台核实**：逐首核实网易云是否可播，标记 Live/Remix/未收录，并给出替换
- **确认后建单**：解析歌曲 ID → 创建歌单 → 批量加歌 → 回查数量与缺失 → 返回歌单链接
- **安全护栏**：先清单后建单；`create_playlist.py` 默认 dry-run，必须 `--yes`；不打印/不提交 cookie

## 工作流

![工作流](assets/workflow.png)

## 真实案例：2027 宜宾星辰时代音乐节

这次不是模板演示，而是一次真实执行：用户发来一张音乐节海报，希望做一份专属预习歌单，确认后直接创建到网易云账号。

<p align="center">
  <img src="assets/festival-poster.jpg" width="40%" alt="2027 宜宾星辰时代音乐节原海报（输入）" />
  &nbsp;&nbsp;
  <img src="assets/playlist-poster.png" width="52%" alt="2027宜宾星辰时代音乐节·专属精选（103首）歌单宣传海报（输出）" />
</p>
<p align="center"><sub>输入：音乐节原海报　→　输出：自动整理生成的歌单宣传海报（含扫码直达歌单的二维码）</sub></p>

![音乐节真实案例](assets/festival-case.png)

发生了什么：

- **输入**：一张「2027 宜宾星辰时代音乐节」阵容海报（1.2 摇滚 / 1.3 说唱，24 组艺人）
- **调研**：查官方全阵容与分天主题，搜艺人近期音乐节/巡演现场，核对每位艺人的网易云热门曲；给出带 ★ 置信度的候选清单
- **核实与纠偏**：整理出 267 首候选池并逐首检索网易云，修正 24 首未检索/匹配项
  - 同名歌手纠偏：「李宇帆」不是 QQ 音乐同名歌手，而是四川兴文的「弦木李宇帆」
  - 平台差异：陈佳伟在网易云仅收录《爱情治疗》；双子座乐队仅收录《圈套》
  - 未上架替换：耿斯汉《浪人情歌》网易云未上架，替换为《你的一生我只借一晚 (Live)》
  - 版本标注：部分老歌仅存 Live / Remix 版本，交付时明确说明
- **用户确认**：从候选池收敛为 **103 首精选**（Day 1 50 首 + Day 2 53 首）
- **自动建单**：`resolve_tracks.py` 解析 103 个网易云歌曲 ID → 分批创建并写入 → 回查 `103 / 103`、无缺失
- **结果**：歌单「2027宜宾星辰时代音乐节·专属精选（103首）」，ID `18756069297`，链接：
  https://music.163.com/#/playlist?id=18756069297

> 示例数据来源：2026-12-21 真实执行记录；歌单为公开状态，可直接在网易云打开。

## 安装

把整个目录放到你的 Agent Skill 目录：

- Trae：`.trae/skills/netease-playlist-builder/` 或用户级 skills 目录
- Claude Code：`~/.claude/skills/netease-playlist-builder/`

也可以直接用 `npx skills add https://github.com/MinChess/netease-playlist-builder`。

安装 Python 依赖：

```bash
pip install -r requirements.txt
```

要求 Python 3.10+。客户端 cookie 导出仅支持 Windows；其他系统使用 `NETEASE_COOKIE` 环境变量。

## 快速使用

在对话里说：

> 帮我做一份 2027 宜宾星辰时代音乐节的专属精选歌单，两天合并，先给清单我确认，确认后直接创建到网易云。

或：

> 给我做一个适合深夜写代码的器乐 / Lo-fi 歌单，约 60 首，先列清单。

Agent 会按 `SKILL.md` 的工作流：

1. 调研 → 2. 候选清单 → 3. 等待你确认 → 4. 解析网易云歌曲 ID → 5. 创建歌单并回查 → 6. 返回链接

## 手动脚本示例

```bash
# 只读调研
python scripts/search_netease.py song "西湖 痛仰" --limit 5
python scripts/search_netease.py hot "痛仰乐队" --limit 20

# 解析确认后的清单
python scripts/resolve_tracks.py --input outputs/plan.json --output outputs/resolved.json

# 先 dry-run 查看摘要
python scripts/create_playlist.py --input outputs/resolved.json

# 用户确认后真正创建
python scripts/create_playlist.py --input outputs/resolved.json --yes --result-out outputs/playlist_result.json
```

## 登录态

默认自动按 `环境变量 → .cache 缓存 → 本机网易云 PC 客户端` 顺序解析：

- 环境变量：`NETEASE_COOKIE="MUSIC_U=...; __csrf=..."`（跨平台）
- Windows 客户端：`python scripts/export_client_cookie.py --check`
- 扫码登录（实验性）：`python scripts/qr_login.py`，可能被网易云风控返回 `8821`

## 目录结构

```
SKILL.md                          # Agent 执行规范（工作流、护栏、脚本用法）
README.md
requirements.txt
LICENSE
.gitignore
assets/                           # README 配图
  hero-banner.png
  workflow.png
  festival-case.png
  festival-poster.jpg             # 本次音乐节原海报（输入示例）
  playlist-poster.png             # 生成的歌单宣传海报（输出示例，含歌单二维码）
scripts/
  netease_common.py               # WEAPI、cookie 导出、搜索、解析、建单
  search_netease.py               # 只读搜索
  export_client_cookie.py         # Windows 客户端 cookie 导出
  qr_login.py                     # 实验性扫码登录
  resolve_tracks.py               # 曲目清单 -> 网易云歌曲 ID
  create_playlist.py              # dry-run / 创建歌单 + 批量加歌 + 回查
references/
  workflow.md                     # 音乐节/场景/种子歌曲的调研与选曲方法
  networking-and-auth.md          # 接口、WEAPI、cookie 解密与常见坑
templates/
  playlist-plan.md                # 候选清单 Markdown 模板
examples/
  resolve-input.example.json      # 解析输入示例
```

## 免责声明

本项目仅用于个人歌单整理与自动化学习，与网易云音乐官方无隶属关系。请遵守网易云音乐用户协议与相关法律法规，控制请求频率；因使用本工具导致的账号风控或数据问题由使用者自行承担。

## License

MIT
