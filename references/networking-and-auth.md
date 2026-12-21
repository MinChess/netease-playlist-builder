# 网易云接口、登录态与常见坑

## 1. 只读接口（无需登录）

| 用途 | 请求 |
| --- | --- |
| 搜歌曲 | `GET https://music.163.com/api/search/get/web?s=<kw>&type=1&limit=10&offset=0` |
| 搜艺人 | `GET https://music.163.com/api/search/get/web?s=<kw>&type=100&limit=5&offset=0` |
| 艺人热门曲 | `GET https://music.163.com/api/v1/artist/<artist_id>` → `hotSongs` |
| 歌单详情 | `GET https://music.163.com/api/v6/playlist/detail?id=<playlist_id>&n=1000` |

请求头带 `User-Agent` 与 `Referer: https://music.163.com/`。搜索接口返回的歌曲字段是 `ar`（艺人数组）、`al`（专辑）、`dt`（时长毫秒）、`id`；部分旧接口用 `artists`/`album`/`duration`，`netease_common.simplify_song` 已兼容。

## 2. 写接口（WEAPI，需要登录态）

创建歌单与加歌使用 WEAPI 加密：

- 将 JSON 参数 AES-CBC（key=`0CoJUm6Qyw8W8jud`, iv=`0102030405060708`）加密一次，再用随机 16 字符 secret key 加密一次
- secret key 反转后 RSA 加密（指数 `010001`，模数见 `netease_common.py`）得到 `encSecKey`
- POST 到 `https://music.163.com/weapi/playlist/create?csrf_token=<__csrf>`
  - 参数：`name`, `privacy`（`"0"` 公开 / `"10"` 隐私）, `type: "NORMAL"`, `description`, `csrf_token`
- 加歌：POST `https://music.163.com/weapi/playlist/manipulate/tracks?csrf_token=<__csrf>`
  - 参数：`op: "add"`, `pid`, `trackIds: JSON.stringify([id...])`, `csrf_token`
  - 每批 50 首左右，批次间 sleep 1 秒以上

## 3. 登录态来源

写接口需要 cookie 中的 `MUSIC_U` 和 `__csrf`（csrf 用于 URL/参数）。

### 方式一：本机网易云客户端（Windows，推荐）

网易云 PC 客户端内置 Chromium CEF，配置目录通常是：

```
%LOCALAPPDATA%\Netease\CloudMusic\webapp91x64\
  Cookies
  LocalPrefs.json
```

cookie 值为 Chromium `v10/v11` 格式：`v10` + 12 字节 nonce + AES-GCM 密文（带 tag）。密钥从 `LocalPrefs.json` 的 `os_crypt.encrypted_key` 解出：base64 解码后去掉 `DPAPI` 前缀，再用 Windows DPAPI（`win32crypt.CryptUnprotectData`）解出 32 字节 AES key。

`scripts/export_client_cookie.py` 会自动定位客户端目录、解密、只输出 cookie 名称并保存到 `.cache/netease_session.json`。

> 安全提醒：`netease_session.json` 等同于账号登录态，不要打印、不要提交 git、不要发到聊天里；任务结束后删除。

### 方式二：环境变量

```bash
export NETEASE_COOKIE="MUSIC_U=...; __csrf=..."
# 或
export NETEASE_MUSIC_U="..." NETEASE_CSRF="..."
```

### 方式三：扫码登录（实验性）

`scripts/qr_login.py` 调用网页二维码接口（`/api/login/qrcode/unikey` + `/api/login/qrcode/client/login`），并尝试带上本机客户端的设备指纹 cookie。实测网易云会对部分请求返回：

```
8821 请切换其他登录方式或升级新版本再试
```

此时应改用方式一（客户端已登录）或让用户从已登录浏览器复制 cookie。

### 官方 CLI（需要 API Key）

网易云官方 `@music163/ncm-cli` + [NetEase/skills](https://github.com/NetEase/skills) 也能创建歌单与加歌，但需要先在网易云开放平台申请 `appId` + `privateKey`，没有凭据时连 `--help` 都无法运行（登录会报 RSA 签名失败）。本 skill 不依赖它。

## 4. 常见坑

- **网易云未收录 / 仅 Live 版本**：老歌或新专可能只有 Live/Remix/伴奏在架；`search_netease.py` / `resolve_tracks.py` 只返回搜到的结果，匹配到 Live 版本时要在交付里说明，或换同艺人其他可播曲。
- **同名歌手与同名曲**：例如“李宇帆”有不同同名艺人；`resolve_tracks.py` 会按歌手名过滤，但仍需人工检查 `matched_artist`/`matched_title`，必要时增加 `aliases`。
- **歌手名在网易云不同**：海报名可能比网易云名多空格/英文（如 `Kawa乐队`、`雾也至Woo Yeah`、`太白Great White Planet`），用 `search_netease.py artist` 确认。
- **艺人热度榜不等于必唱**：`hot` 接口结果反映平台热度，适合做“热门补充”；现场预测仍需搜 setlist。
- **去重**：合唱曲可能同时出现在两个艺人名下，`resolve_tracks.py` 会按 NetEase ID 去重，保留先出现的。
- **写操作确认**：`create_playlist.py` 不加 `--yes` 只做 dry-run；得到用户明确确认后才加 `--yes`。
- **频率控制**：批量搜索间隔 0.2–0.3s，加歌每批间 1.2s，避免触发风控。
- **跨平台**：客户端 cookie 解密仅支持 Windows；macOS/Linux 请用环境变量 `NETEASE_COOKIE`。
