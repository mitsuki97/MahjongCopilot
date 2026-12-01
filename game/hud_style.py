"""HUD overlay styling: theme palettes + layout generators.

The overlay is drawn on a <canvas> injected into the Majsoul page (see game/browser.py).
Canvas cannot use CSS backdrop-filter, so "glassmorphism" is approximated with
semi-transparent rounded rects, a top highlight, gradient bars and a soft shadow.

This module only builds JavaScript strings; it has no Playwright dependency.

Public functions:
    guide_geometry(w, h, style, scale) -> (x, y, bw, bh)
    js_draw_guide(...)  -> JS IIFE string that clears + draws the AI guidance
    js_clear_guide(...) -> JS IIFE string that clears the guidance region
    js_draw_botleft(...) -> JS IIFE string for the bottom-left info strip
"""

import json

# theme -> palette. Values are JS string literals (without quotes handling done via json.dumps).
THEMES = {
    'jade':   {'accent': '#7FD9B0', 'accent2': '#4FB894', 'bg': '16, 30, 28',  'glow': '127, 217, 176'},
    'azure':  {'accent': '#8FB8FF', 'accent2': '#5A8FE0', 'bg': '16, 24, 36',  'glow': '143, 184, 255'},
    'sakura': {'accent': '#FFB7D0', 'accent2': '#E87AA8', 'bg': '34, 20, 28',  'glow': '255, 183, 208'},
    'gold':   {'accent': '#F5D98A', 'accent2': '#D4AF37', 'bg': '30, 26, 16',  'glow': '245, 217, 138'},
    'mono':   {'accent': '#D7DEE2', 'accent2': '#94A0A8', 'bg': '20, 24, 28',  'glow': '215, 222, 226'},
}
DEFAULT_THEME = 'jade'
VALID_STYLES = ('card', 'side', 'pill')

# Snapshot of the exact clear geometry used by the last js_draw_guide call,
# keyed by canvas id. js_clear_guide uses this instead of recomputing from
# live settings, so changing scale/style between draw and clear cannot leave
# a stale guide region behind.
_DRAW_RECTS: dict[str, tuple[int, int, int, int]] = {}


def _theme(name):
    return THEMES.get(name, THEMES[DEFAULT_THEME])


def _js(value):
    """Serialize a Python value into a JS literal safely."""
    return json.dumps(value, ensure_ascii=False)


def guide_geometry(w, h, style, scale=1.0, num_options=4):
    """Return (x, y, bw, bh) box geometry in canvas pixels for the guide panel."""
    fs = max(12, int(h / 45 * scale))
    ls = max(5, int(fs / 2))
    if style == 'side':
        bw = int(w * 0.17 * scale)
        bh = int((fs * 2 + ls * 2 + (fs + ls) * min(num_options, 4) + fs) * scale)
        return (int(w * 0.02), int(h / 2 - bh / 2), bw, bh)
    if style == 'pill':
        bw = int(w * 0.52 * scale)
        bh = int(fs * 2.2 * scale)
        return (int(w * 0.5 - bw / 2), int(h * 0.76), bw, bh)
    # default: card (top-right)
    bw = int(max(w * 0.22, fs * 15) * scale)
    bh = int((ls * 2 + (fs * 2) + (fs + ls) * min(num_options, 4) + fs) * scale)
    return (int(w * 0.755), int(h * 0.06), bw, bh)


# JS helper snippet: rounded rect path + glass fill. Shared by all styles.
_JS_HELPERS = r"""
const roundRect = (x, y, w, h, r) => {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
};
const glass = (x, y, w, h, r, alpha) => {
  ctx.save();
  ctx.shadowColor = 'rgba(0,0,0,0.45)';
  ctx.shadowBlur = 18;
  ctx.shadowOffsetY = 6;
  const grad = ctx.createLinearGradient(x, y, x, y + h);
  grad.addColorStop(0, `rgba(${BG}, ${Math.min(0.92, alpha + 0.08)})`);
  grad.addColorStop(1, `rgba(${BG}, ${Math.max(0.25, alpha - 0.10)})`);
  roundRect(x, y, w, h, r);
  ctx.fillStyle = grad;
  ctx.fill();
  ctx.restore();
  // subtle top highlight (glass edge)
  ctx.save();
  roundRect(x + 0.5, y + 0.5, w - 1, h - 1, r);
  ctx.strokeStyle = 'rgba(255,255,255,0.14)';
  ctx.lineWidth = 1;
  ctx.stroke();
  ctx.beginPath();
  ctx.moveTo(x + r, y + 1.5);
  ctx.lineTo(x + w - r, y + 1.5);
  ctx.strokeStyle = `rgba(${GLOW}, 0.35)`;
  ctx.lineWidth = 1.5;
  ctx.stroke();
  ctx.restore();
};
"""


def js_draw_guide(canvas_id, w, h, line1, option_title, options,
                  style='card', theme='jade', opacity=0.62, scale=1.0,
                  offset_x=0, offset_y=0):
    """Build JS that clears the guide region and draws styled AI guidance.

    options: list of (text, percentage_float) where percentage is 0..1
    """
    p = _theme(theme)
    x, y, bw, bh = guide_geometry(w, h, style, scale, len(options))
    x += offset_x
    y += offset_y
    fs = max(12, int(h / 45 * scale))
    ls = max(5, int(fs / 2))
    opts = [[str(t), f"{float(pct) * 100:.0f}%"] for t, pct in options]

    # per-style drawing body
    if style == 'side':
        body = r"""
        glass(X, Y, BW, BH, 14, ALPHA);
        ctx.textBaseline = 'top';
        ctx.fillStyle = ACCENT;
        ctx.font = `600 ${Math.round(FS*0.62)}px "Microsoft YaHei", "PingFang SC", sans-serif`;
        ctx.fillText('MORTAL', X + FS*0.7, Y + FS*0.55);
        ctx.fillStyle = '#FFFFFF';
        ctx.font = `800 ${FS*1.35}px "Microsoft YaHei", "PingFang SC", sans-serif`;
        ctx.fillText(LINE1, X + FS*0.7, Y + FS*1.2);
        let yy = Y + FS*3.0;
        ctx.font = `${FS}px "Microsoft YaHei", "PingFang SC", sans-serif`;
        OPTIONS.forEach((o, i) => {
          ctx.fillStyle = i === 0 ? ACCENT : '#DCE6EA';
          ctx.beginPath(); ctx.arc(X + FS*0.9, yy + FS*0.35, 3, 0, Math.PI*2); ctx.fill();
          ctx.fillStyle = i === 0 ? '#FFFFFF' : '#DCE6EA';
          ctx.fillText(o[0], X + FS*1.7, yy);
          ctx.fillStyle = '#9FB2B8';
          const pw = ctx.measureText(o[1]).width;
          ctx.fillText(o[1], X + BW - pw - FS*0.7, yy);
          yy += FS + LS;
        });
        """
    elif style == 'pill':
        body = r"""
        glass(X, Y, BW, BH, BH/2, ALPHA);
        ctx.textBaseline = 'middle';
        const cy = Y + BH/2;
        ctx.font = `800 ${FS*1.15}px "Microsoft YaHei", "PingFang SC", sans-serif`;
        ctx.fillStyle = '#FFFFFF';
        ctx.fillText(LINE1, X + FS*0.9, cy);
        let xx = X + FS*0.9 + ctx.measureText(LINE1).width + FS*0.9;
        ctx.font = `${FS*0.9}px "Microsoft YaHei", "PingFang SC", sans-serif`;
        ctx.fillStyle = ACCENT;
        ctx.fillText('推荐', xx, cy);
        xx += ctx.measureText('推荐').width + FS;
        ctx.fillStyle = 'rgba(255,255,255,0.18)';
        ctx.fillRect(xx, Y + BH*0.28, 1, BH*0.44);
        xx += FS;
        ctx.fillStyle = '#CFE0E4';
        const summary = OPTIONS.slice(0,2).map(o => `${o[0]} ${o[1]}`).join('  ·  ');
        ctx.fillText(summary, xx, cy);
        """
    else:  # card
        body = r"""
        glass(X, Y, BW, BH, 16, ALPHA);
        ctx.textBaseline = 'top';
        ctx.font = `800 ${FS*1.5}px "Microsoft YaHei", "PingFang SC", sans-serif`;
        ctx.fillStyle = '#FFFFFF';
        ctx.fillText(LINE1, X + FS*0.75, Y + FS*0.8);
        // recommend badge
        const badgeW = ctx.measureText(LINE1).width;
        ctx.font = `700 ${FS*0.62}px "Microsoft YaHei", "PingFang SC", sans-serif`;
        const badge = '推荐';
        const bw2 = ctx.measureText(badge).width + FS*0.9;
        roundRect(X + FS*0.75 + badgeW + FS*0.5, Y + FS*0.9, bw2, FS*1.25, FS*0.62);
        ctx.fillStyle = ACCENT; ctx.fill();
        ctx.fillStyle = '#0B1A14';
        ctx.fillText(badge, X + FS*0.75 + badgeW + FS*0.5 + FS*0.45, Y + FS*1.05);
        let yy = Y + FS*2.9;
        ctx.font = `${FS*0.85}px "Microsoft YaHei", "PingFang SC", sans-serif`;
        ctx.fillStyle = '#9FB2B8';
        ctx.fillText(OPT_TITLE, X + FS*0.9, yy);
        yy += FS + LS*1.5;
        ctx.font = `${FS}px "Microsoft YaHei", "PingFang SC", sans-serif`;
        OPTIONS.forEach((o, i) => {
          ctx.fillStyle = '#E6EDEF';
          ctx.fillText(o[0], X + FS*0.9, yy);
          const barX = X + FS*5.2;
          const barW = BW - FS*9.5;
          roundRect(barX, yy + FS*0.18, barW, FS*0.45, FS*0.22);
          ctx.fillStyle = 'rgba(255,255,255,0.12)'; ctx.fill();
          const val = parseFloat(o[1]);
          if (val > 0) {
            const g = ctx.createLinearGradient(barX, 0, barX + barW, 0);
            g.addColorStop(0, ACCENT2); g.addColorStop(1, ACCENT);
            roundRect(barX, yy + FS*0.18, Math.max(2, barW*val/100), FS*0.45, FS*0.22);
            ctx.fillStyle = g; ctx.fill();
          }
          ctx.fillStyle = '#B9CDD2';
          const pw = ctx.measureText(o[1]).width;
          ctx.fillText(o[1], X + BW - pw - FS*0.7, yy);
          yy += FS + LS;
        });
        """

    # Remember the exact region this draw cleared so a later clear (possibly
    # after a scale/style change) erases the same pixels.
    _DRAW_RECTS[str(canvas_id)] = (x, y, bw, bh)

    js = f"""
(() => {{
  const canvas = document.getElementById({_js(canvas_id)});
  if (!canvas || !canvas.getContext) return;
  const ctx = canvas.getContext('2d');
  const BG = {_js(p['bg'])}, GLOW = {_js(p['glow'])};
  const ACCENT = {_js(p['accent'])}, ACCENT2 = {_js(p['accent2'])};
  const LINE1 = {_js(str(line1))}, OPT_TITLE = {_js(str(option_title))};
  const OPTIONS = {_js(opts)};
  const X = {x}, Y = {y}, BW = {bw}, BH = {bh};
  const FS = {fs}, LS = {ls}, ALPHA = {opacity};
  {_JS_HELPERS}
  ctx.clearRect(X - 4, Y - 4, BW + 8, BH + 8);
  {body}
}})();"""
    return js


def js_clear_guide(canvas_id, w, h, style='card', scale=1.0, num_options=4):
    # Prefer the geometry captured at draw time; fall back to recomputing
    # only when no draw has happened yet on this canvas.
    rect = _DRAW_RECTS.pop(str(canvas_id), None)
    if rect is None:
        x, y, bw, bh = guide_geometry(w, h, style, scale, num_options)
    else:
        x, y, bw, bh = rect
    return (f"(() => {{ const c = document.getElementById({_js(canvas_id)}); "
            f"if (c && c.getContext) c.getContext('2d').clearRect({x-4}, {y-4}, {bw+8}, {bh+8}); }})();")



def js_draw_analysis(canvas_id, w, h, lines, style='card', theme='jade', opacity=0.55, scale=1.0,
                     offset_x=0, offset_y=0):
    """绘制辅助学习/防御分析面板（左下角上方）。纯 canvas 绘制，无 CSS 依赖。"""
    p = _theme(theme)
    fs = max(11, int(h / 52 * scale))
    ls = max(3, int(fs * 0.35))
    n = len(lines)
    bw = int(w * 0.30 * scale)
    bh = int((fs + ls) * n + fs * 0.8)
    x = int(w * 0.02) + offset_x
    y = int(h * 0.55 - bh) + offset_y   # 左下角 botleft 之上
    rows = [[str(t)] for t in lines]
    return f"""
(() => {{
  const c = document.getElementById({_js(canvas_id)});
  if (!c || !c.getContext) return;
  const ctx = c.getContext('2d');
  const BG = {_js(p['bg'])}, GLOW = {_js(p['glow'])}, ACCENT = {_js(p['accent'])};
  const ROWS = {_js(rows)};
  const X = {x}, Y = {y}, BW = {bw}, BH = {bh}, FS = {fs}, LS = {ls}, ALPHA = {opacity};
  {_JS_HELPERS}
  ctx.clearRect(X-4, Y-4, BW+8, BH+8);
  if (!ROWS.length) return;
  glass(X, Y, BW, BH, 10, ALPHA);
  ctx.textBaseline = 'top';
  let yy = Y + FS*0.4;
  ROWS.forEach((r) => {{
    ctx.fillStyle = ACCENT;
    ctx.fillRect(X + FS*0.35, yy + FS*0.15, 3, FS*0.7);
    ctx.fillStyle = '#E6EDEF';
    ctx.font = `${{FS}}px "Microsoft YaHei", "PingFang SC", sans-serif`;
    ctx.fillText(r[0], X + FS*0.75, yy);
    yy += FS + LS;
  }});
}})();"""


def js_draw_botleft(canvas_id, w, h, text, theme='jade', opacity=0.28):
    p = _theme(theme)
    fs = max(11, int(h / 48))
    box_top, box_left, box_w = int(h * 0.885), 0, int(w * 0.115)
    # json.dumps escapes quotes, backslashes, CR, U+2028/U+2029 and newlines,
    # avoiding hand-rolled escaping that breaks on unusual characters.
    js_text = _js(text if text else '')
    # U+2028/U+2029 and CR are legal in JSON strings but break/complicate JS
    # string literals; escape them explicitly.
    js_text = (js_text.replace('\u2028', '\\u2028')
                      .replace('\u2029', '\\u2029')
                      .replace('\r', '\\r'))
    return f"""
(() => {{
  const c = document.getElementById({_js(canvas_id)});
  if (!c || !c.getContext) return;
  const ctx = c.getContext('2d');
  const L = {box_left}, T = {box_top}, W = {box_w}, H = c.height - T;
  const BG = {_js(p['bg'])}, GLOW = {_js(p['glow'])}, ACCENT = {_js(p['accent'])};
  {_JS_HELPERS}
  ctx.clearRect(L - 2, T - 2, W + 4, H + 4);
  glass(L, T, W, H, 10, {opacity});
  const text = {js_text};
  if (!text) return;
  ctx.fillStyle = '#FFFFFF';
  ctx.textBaseline = 'top';
  ctx.font = `{fs}px "Microsoft YaHei", "PingFang SC", sans-serif`;
  let yy = T + {max(4, fs // 3)};
  text.split('\\n').forEach(line => {{ ctx.fillText(line, L + {max(4, fs // 3)}, yy); yy += {int(fs*1.2)}; }});
}})();"""
