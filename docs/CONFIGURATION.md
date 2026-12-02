# 配置参考（CONFIGURATION）

> 全量设置项：键名 / 默认值 / 取值范围 / 生效时机。
> 默认值均从 `common/settings.py` 的 `_get_value()` 调用逐一核对。
> 配置文件：`settings.json`（gitignore，运行时生成）。

---

## 0. 生效时机速查（最关键）

| 生效时机 | 涉及配置 |
|---|---|
| 🔴 **改完需重启程序** | `model_backend`、`model_device`、`model_type`、`model_file*`、`browser_channel`、`enable_mitm`、`mitm_port`、`enable_skin_unlock`、`skin_unlock_fast`、`enable_emoji_unlock`、`language` |
| 🟡 **重启浏览器生效** | `hud_style`、`hud_theme`、`hud_opacity`、`hud_scale`、`fullscreen_browser`、`browser_width/height`、`enable_chrome_ext` |
| 🟢 **下一局生效** | `alert_turn`、`warning_display`、`enable_warning_engine`、HUD 显示开关 |
| ⚡ **立即生效** | `enable_overlay`、`enable_automation`、`hud_panel_positions`（拖动后自动保存） |

---

## 1. 浏览器 / 窗口

| 键 | 默认 | 范围/可选 | 时机 | 说明 |
|---|---|---|---|---|
| `browser_channel` | `"bundled"` | `bundled`/`msedge`/`chrome`/`auto` | 🔴 | 浏览器内核。`bundled`=Playwright 自带 Chromium；选系统浏览器可省 286 MB 打包体积；失败自动回退 |
| `browser_width` | `1280` | 1–19998 | 🟡 | 视口宽。HUD 几何据此计算，全屏时须与实际窗口一致 |
| `browser_height` | `720` | 1–19998 | 🟡 | 视口高 |
| `fullscreen_browser` | `false` | bool | 🟡 | 用 `--window-size` + `--window-position=0,0`，**不用 `--kiosk`** |
| `enable_chrome_ext` | `false` | bool | 🟡 | 加载 `chrome_ext/` 下的扩展 |
| `ms_url` | `"https://game.maj-soul.com/1/"` | http(s) URL | 🔴 | 游戏地址 |
| `auto_launch_browser` | `false` | bool | — | 启动程序时自动开浏览器 |

---

## 2. MITM / 代理

| 键 | 默认 | 范围 | 时机 | 说明 |
|---|---|---|---|---|
| `enable_mitm` | `true` | bool | 🔴 | **总开关**。开=MITM 抓包；关=拉起 `MahjongVision`（纯视觉） |
| `mitm_port` | `10999` | 有效端口 | 🔴 | 注意：`run.ps1` 实际监听 `11018`，两者需一致 |
| `upstream_proxy` | `""` | `http://ip:port` | 🔴 | 上游代理（走 Clash 等） |
| `enable_proxinject` | `false` | bool | 🔴 | 对客户端（非网页版）注入代理 |
| `inject_process_name` | `"jantama_mahjongsoul"` | 进程名 | 🔴 | 注入目标 |
| `vision_root` | `""` | 路径 | 🔴 | MahjongVision 目录；空则用 `../MahjongVision` |

---

## 3. 模型 / 推理

| 键 | 默认 | 范围 | 时机 | 说明 |
|---|---|---|---|---|
| `model_type` | `"Local"` | `Local`/`AkagiOT`/`MJAPI` | 🔴 | 模型来源 |
| `model_file` | `"mortal.pth"` | 文件名 | 🔴 | 4 麻模型，相对 `models/`。**常用值：`mortal_official.pth`** |
| `model_file_3p` | `"mortal_3p.pth"` | 文件名 | 🔴 | 3 麻模型（当前环境缺 `libriichi3p`，实际不可用） |
| `model_device` | `"auto"` | `auto`/`cpu`/`cuda` | 🔴 | 推理设备；`auto` = 有 CUDA 就用 |
| `model_backend` | `"torch"` | `torch`/`onnx`/`auto` | 🔴 | 推理后端。`onnx` 需同名 `.onnx`；失败自动回退 torch |
| `akagi_ot_url` / `akagi_ot_apikey` | `""` | — | 🔴 | AkagiOT 在线服务 |
| `mjapi_url` | `"http://127.0.0.1:4001"` | URL | 🔴 | MJAPI 端点（可指向自托管 `mjapi_server.py`） |
| `mjapi_user` / `mjapi_secret` | `""` | — | 🔴 | 留空会自动注册 |
| `mjapi_trial_code` | `""` | — | 🔴 | 试用码 |
| `shadow_mjapi_enabled` | `false` | bool | 🔴 | 影子模型（仅提示不出牌） |
| `shadow_mjapi_url` | `"http://127.0.0.1:4001"` | URL | 🔴 | 影子端点 |

### ONNX 切换操作步骤

```bash
# 1. 导出（首次，需 torch + onnx==1.16.2）
.venv-test/Scripts/python.exe scripts/export_onnx.py models/mortal_official.pth

# 2. 确认产物成对
ls -l models/mortal_official.onnx models/mortal_official.json

# 3. 设置里「推理后端」选 onnx（或 auto），重启程序

# 4. 验证日志
grep "4P engine backend" log/<最新>.log
# 期望: 4P engine backend: onnx (models/mortal_official.onnx)
```

**体积收益**：依赖 torch 1.2 GB → onnxruntime 54 MB；模型 125 MB → 42 MB。

---

## 4. HUD 外观

| 键 | 默认 | 范围/可选 | 时机 | 说明 |
|---|---|---|---|---|
| `hud_style` | `"card"` | `card`/`side`/`pill` | 🟡 | 卡片（右上）/ 侧栏（左）/ 胶囊（底部） |
| `hud_theme` | `"jade"` | `jade`/`azure`/`sakura`/`gold`/`mono` | 🟡 | 主题色 |
| `hud_opacity` | `0.62` | 0.2–0.95 | 🟡 | 不透明度 |
| `hud_scale` | `1.0` | 0.7–1.6 | 🟡 | 整体缩放 |
| `hud_offset_x` | `0` | −400–400 | 🟡 | 全局横向偏移 |
| `hud_offset_y` | `0` | −300–300 | 🟡 | 全局纵向偏移 |
| `hud_panel_mode` | `"drag"` | `drag`/`static` | 🟡 | `drag`=显示拖动把手；`static`=固定 |
| `hud_panel_positions` | `{}` | dict | ⚡ | 各面板 `{panel: [dx, dy]}`，拖动后自动保存 |

**重置 HUD 位置**：设置窗口有「重置 HUD 面板位置」按钮，或手动清空 `hud_panel_positions`。

---

## 5. HUD 数据项

| 键 | 默认 | 时机 | 说明 |
|---|---|---|---|
| `hud_show_shanten_ukeire` | `true` | 🟢 | 显示向听数/进张数 |
| `hud_show_danger` | `true` | 🟢 | 显示放铳危险度 |
| `hud_show_suit_warning` | `true` | 🟢 | 花色预警（清一色/混一色） |
| `hud_show_score` | `false` | 🟢 | 显示得点估计 |
| `hud_show_winrate` | `true` | 🟢 | 显示和牌率/放铳率/顺位概率（蒙特卡洛，较耗 CPU） |
| `hud_data_mode` | `"realtime"` | 🟢 | `realtime`/`replay`/`off` |

---

## 6. 预警（防御）

| 键 | 默认 | 范围 | 时机 | 说明 |
|---|---|---|---|---|
| `enable_warning_engine` | `true` | bool | 🟢 | 规则预警引擎总开关 |
| `warning_display` | `"radar"` | `radar`/`badges`/`both`/`off` | 🟢 | 顶部雷达 / 座位徽章 / 两者 / 关闭 |
| `alert_turn` | `8` | 0–30 | 🟢 | 第 N 巡后进入"警戒"（0=禁用） |

---

## 7. 全解锁（默认全关）

| 键 | 默认 | 时机 | 说明 |
|---|---|---|---|
| `enable_skin_unlock` | **`false`** | 🔴 | 总开关。⚠️ 仅本地视觉、**可能封号** |
| `skin_unlock_fast` | `false` | 🔴 | 快速模式：每角色只给 1 个皮肤（494→122）、背包物品 487→5，首次进游戏更快 |
| `skin_unlock_prewarm` | `true` | 🔴 | 进游戏前预热静态资源 |
| `static_cache_enabled` | `true` | 🔴 | 静态资源磁盘缓存（首次下载，之后秒开） |
| `enable_emoji_unlock` | **`false`** | 🔴 | 角色专属表情。⚠️ 别人看到的是你原角色表情，**对局中发送可能暴露** |

**配置文件**：`skin_unlock_config.json`（角色/皮肤/称号/装扮选择，每 10 分钟自动落盘）。
**缓存目录**：`static_cache/`（可在设置里「清理资源缓存」）。

---

## 8. 牌谱

| 键 | 默认 | 时机 | 说明 |
|---|---|---|---|
| `enable_replay` | `true` | 🔴 | 记录对局到 `replays/*.jsonl.gz` |

复盘统计窗口：GUI 里「牌谱统计」。

---

## 9. 自动化

| 键 | 默认 | 范围 | 时机 | 说明 |
|---|---|---|---|---|
| `enable_automation` | `false` | bool | ⚡ | 自动打牌总开关 |
| `auto_idle_move` | `false` | bool | ⚡ | 空闲时随机移动鼠标 |
| `auto_random_move` | `false` | bool | ⚡ | 随机化移动轨迹 |
| `auto_dahai_drag` | `true` | bool | ⚡ | 用拖拽方式出牌（更拟人） |
| `ai_randomize_choice` | `1` | 0–5 | ⚡ | AI 推荐随机化程度（0=总选最优） |
| `delay_random_lower` / `delay_random_upper` | `1` / 见源码 | 秒 | ⚡ | 操作延迟随机区间 |
| `auto_reply_emoji_rate` | `0.3` | 0–1 | ⚡ | 回应表情概率 |
| `auto_emoji_intervel` | `5.0` | 1–30 秒 | ⚡ | 表情间隔（源码拼写如此） |
| `auto_retry_interval` | `1.5` | 0.5–30 秒 | ⚡ | 失败重试间隔 |
| `auto_join_game` | `false` | bool | ⚡ | 自动加入对局 |
| `auto_join_level` | `1` | 0–4 | ⚡ | 场次：0 铜 / 1 银 / 2 金 / 3 玉 / 4 王座 |
| `auto_join_mode` | `4P` | `4P`/`3P` | ⚡ | 对局模式 |

---

## 10. 界面 / 其他

| 键 | 默认 | 说明 |
|---|---|---|
| `language` | 中文 | 语言代码（见 `common/lan_str.py` `LAN_OPTIONS`） |
| `gui_set_dpi` | `true` | Windows DPI 感知 |
| `enable_overlay` | `true` | HUD 总开关（**未在设置界面暴露**） |
| `update_url` | `"https://update.mjcopilot.com"` | 更新检查地址（未暴露） |

---

## 11. 运行时文件位置

| 路径 | 内容 | 入库 |
|---|---|---|
| `settings.json` | 全部设置 | ❌ |
| `skin_unlock_config.json` | 全解锁选择 | ❌ |
| `browser_data/` | 浏览器 profile（登录态） | ❌ |
| `browser_data/prewarm_urls.json` | 静态资源 URL 清单 | ❌ |
| `static_cache/` | 资源磁盘缓存（可删） | ❌ |
| `browser_data/profile_msedge/`、`profile_chrome/` | 系统浏览器独立 profile | ❌ |
| `replays/` | 牌谱 | ❌ |
| `log/` | 运行日志 | ❌ |
| `mitm_config/` | 证书 | ❌ |
| `models/*.pth`、`*.onnx`、`*.json` | 模型 | ❌ |

---

## 12. 手工编辑 settings.json 的注意事项

1. **先关闭程序**，否则会被运行中的实例覆盖
2. 字段名拼错会被 `_get_value` 回退到默认值，并在日志打 `use default value ... due to error`
3. 校验失败的字段同样回退默认值（不报错），所以要**看日志确认生效**
4. 布尔值用 `true`/`false`（JSON），不要写 `True`
