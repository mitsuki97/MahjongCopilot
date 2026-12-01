"""通过 TensorBoard HTTP API 读取 scalars（无需 tensorboard Python 包，任意机器可跑）。

URL 优先级：命令行参数 > 环境变量 TB_URL > DEFAULT_BASE_URL。
用法：
    python tb_http.py --url http://127.0.0.1:6006
"""
import argparse
import json
import os
import urllib.request
import urllib.parse

# ---- DEFAULT_* 常量区（换机只需改这里；环境变量 / 命令行参数优先）----
DEFAULT_BASE_URL = 'http://127.0.0.1:6006'


def build_parser():
    p = argparse.ArgumentParser(description='通过 TensorBoard HTTP API 读取 scalars')
    p.add_argument('--url', '--base', '--base-url', dest='url', default=None,
                   help='TensorBoard 根 URL（env TB_URL，默认 ' + DEFAULT_BASE_URL + '）')
    return p


def get(base, path):
    with urllib.request.urlopen(base + path, timeout=10) as r:
        return json.loads(r.read().decode())


def main():
    args = build_parser().parse_args()
    base = (args.url or os.environ.get('TB_URL') or DEFAULT_BASE_URL).rstrip('/')

    # list runs/tags via the scalars plugin
    data = get(base, "/data/plugin/scalars/tags")
    for run, tags in data.items():
        print("=== RUN", run, "===")
        for tag in sorted(tags):
            pts = get(base, f"/data/plugin/scalars/scalars?tag={urllib.parse.quote(tag)}&run={urllib.parse.quote(run)}")
            if pts:
                # TB returns [wall_time, step, value]
                recent = pts[-5:]
                trend = " -> ".join(f"{int(p[1])}:{p[2]:.4f}" for p in recent)
                print(f"  {tag:24s} latest step={int(pts[-1][1]):8d} val={pts[-1][2]:.6f} (n={len(pts)})")
                print(f"      trend: {trend}")


if __name__ == '__main__':
    main()
