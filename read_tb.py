"""读取 TensorBoard event 文件，列出 scalars/tensors tags 及最新值。

路径优先级：命令行参数 > 环境变量 MORTAL_TB_DIR > 推导路径 > DEFAULT_* 常量。
用法：
    python read_tb.py --log-dir /path/to/tensorboard/grp_v2
"""
import argparse
import glob
import os

# ---- DEFAULT_* 常量区（换机只需改这里；环境变量 / 命令行参数优先）----
DEFAULT_TB_DIR = '/home/administrator/Mortal/tensorboard/grp_v2'
DEFAULT_TB_SUBDIR = 'grp_v2'


def build_parser():
    p = argparse.ArgumentParser(description='读取 TensorBoard event 文件并列出 tags/最新值')
    p.add_argument('--log-dir', '--tb-dir', dest='log_dir', default=None,
                   help='event 文件目录（env MORTAL_TB_DIR，默认 '
                        '<home>/Mortal/tensorboard/' + DEFAULT_TB_SUBDIR + '）')
    return p


def main():
    args = build_parser().parse_args()
    if args.log_dir:
        d = os.path.expanduser(args.log_dir)
    elif os.environ.get('MORTAL_TB_DIR'):
        d = os.path.expanduser(os.environ['MORTAL_TB_DIR'])
    else:
        home_dir = os.path.join(os.path.expanduser('~'), 'Mortal', 'tensorboard',
                                DEFAULT_TB_SUBDIR)
        d = home_dir if os.path.exists(home_dir) else DEFAULT_TB_DIR

    # tensorboard 是 WSL/conda 专属依赖：延迟导入，保证 Windows 上 --help 可用。
    from tensorboard.backend.event_processing.event_accumulator import EventAccumulator

    evs = sorted(glob.glob(os.path.join(d, 'events.out.tfevents.*')))
    print("event files:", len(evs))
    ea = EventAccumulator(d, size_guidance={"tensors": 0, "scalars": 0})
    ea.Reload()
    print("tags(scalars):", ea.Tags().get("scalars", []))
    print("tags(tensors):", ea.Tags().get("tensors", []))

    def show(kind, tags):
        for tag in tags:
            try:
                s = getattr(ea, kind)(tag)
            except Exception:
                continue
            if s:
                last = s[-1]
                print(f"  [{kind}] {tag:32s} step={last.step:8d}  "
                      f"val={last.value:.6f}  (n={len(s)})")

    show("Scalars", ea.Tags().get("scalars", []))
    show("Tensors", ea.Tags().get("tensors", []))


if __name__ == '__main__':
    main()
