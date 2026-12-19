#!/usr/bin/env python3
"""實驗一結果圖（組員 2）：讀 aggregate_exp1.py 的輸出，每個子實驗畫一張圖。

  fig_h1_completion.png   H1 任務不遺失：每輪完成率 + DLQ
  fig_h2_recovery.png     H2 恢復延遲：(左) 各 timeout 的實測恢復時間 vs 預測；(右) 接手時間 實測 vs 預測
  fig_h3_duplicates.png   H3 重複處理：每輪 dup_rejected（重複處理但只留一份結果）與被重做的 PGN 比例

用法：python experiments/plot_exp1.py --data results/exp1_final [--out results/exp1_final/figures] [--lang zh|en]
需要 matplotlib。找不到中文字型時自動改用英文標籤（--lang en 可強制）。
圖是靜態 PNG：直接在軸上標數值與 n，不靠顏色單獨傳達資訊（實心＝乾淨資料、空心＝含排隊或等待）。
"""
import argparse
import csv
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

BLUE = "#2a6fdb"     # 實測
ORANGE = "#e07b00"   # 預測 / 對照
GREY = "#6b6b6b"
INK = "#222222"
GRID = "#dddddd"

CJK_FONTS = ["Microsoft JhengHei", "Noto Sans CJK TC", "Noto Sans TC", "PingFang TC", "Heiti TC",
             "WenQuanYi Zen Hei", "Arial Unicode MS"]

TXT = {
    "zh": {
        "t": "timeout（秒）", "h1": "H1 任務不遺失：每輪完成率", "h1y": "完成率（%）",
        "round": "第 {r} 輪", "dlq": "DLQ = {n}", "n": "每個 timeout {n} 輪，每輪 {j} 個任務",
        "h2a": "H2 恢復延遲（被殺任務從 Worker 被終止到重新完成）", "h2ay": "恢復時間（秒）",
        "meas": "實測", "pred": "預測 = (timeout − 已分析秒數) + 重做秒數", "mean": "平均",
        "solid": "實心＝乾淨資料", "hollow": "空心＝接手含排隊/等待（不採用）",
        "h2b": "接手時間：實測 vs 預測", "h2bx": "預測接手秒數 = timeout − 已分析", "h2by": "實測接手秒數",
        "h3": "H3 重複處理：同一任務被兩台 Worker 做，但只留一份結果",
        "h3a": "dup_rejected（重複處理被擋下的次數）", "h3b": "被重做的 PGN 比例（不含被殺的任務）",
        "h2c": "H2 去掉雜訊：任務從第一次開始到最後完成的總時間", "h2c_y": "總時間 = 被殺前已分析 + 恢復時間（秒）",
        "h2c_line": "理論：timeout + 重做 {b:.0f} 秒",
        "note3": "重複處理需要「訊息提早重現」且「有閒置 Worker」，滿載時多半只在佇列尾端發生",
    },
    "en": {
        "t": "visibility timeout (s)", "h1": "H1 No task loss: completion rate per round", "h1y": "completion rate (%)",
        "round": "round {r}", "dlq": "DLQ = {n}", "n": "{n} rounds per timeout, {j} jobs per round",
        "h2a": "H2 Recovery latency (kill -> job finished again)", "h2ay": "recovery time (s)",
        "meas": "measured", "pred": "predicted = (timeout - elapsed) + re-run", "mean": "mean",
        "solid": "filled = clean", "hollow": "hollow = pickup includes queueing/waiting (excluded)",
        "h2b": "Pickup time: measured vs predicted", "h2bx": "predicted pickup = timeout - elapsed (s)",
        "h2by": "measured pickup (s)",
        "h3": "H3 Duplicate processing (one result kept)",
        "h3a": "dup_rejected (blocked duplicates)", "h3b": "PGN jobs re-run",
        "h2c": "H2 noise removed: total time from first start to final completion",
        "h2c_y": "total = elapsed before kill + recovery (s)", "h2c_line": "theory: timeout + re-run {b:.0f} s",
        "note3": "A duplicate needs an early re-appearing message AND an idle Worker; under full load it mostly happens at the queue tail",
    },
}


def rows(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def pick_font(lang):
    if lang == "en":
        return "en"
    have = {f.name for f in font_manager.fontManager.ttflist}
    for n in CJK_FONTS:
        if n in have:
            plt.rcParams["font.family"] = [n, "DejaVu Sans"]
            return "zh"
    print("找不到中文字型，改用英文標籤（在自己電腦上畫會是中文）", file=sys.stderr)
    return "en"


def style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(GREY)
    ax.tick_params(colors=INK, labelsize=10)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def jitter(i, k, n, w=0.5):
    return i + (k - (n - 1) / 2) * (w / max(n, 1)) * 1.6


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, required=True, help="aggregate_exp1.py 的輸出資料夾")
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--lang", choices=["zh", "en"], default="zh")
    ap.add_argument("--dpi", type=int, default=200)
    a = ap.parse_args()
    out = a.out or a.data / "figures"
    out.mkdir(parents=True, exist_ok=True)
    L = TXT[pick_font(a.lang)]
    plt.rcParams["axes.unicode_minus"] = False

    h1 = rows(a.data / "exp1_h1_completion.csv")
    h2 = rows(a.data / "exp1_h2_recovery.csv")
    h3 = rows(a.data / "exp1_h3_duplicates.csv")
    ts = sorted({int(r["timeout_s"]) for r in h1})
    xi = {t: i for i, t in enumerate(ts)}
    labels = [str(t) for t in ts]
    per = max(sum(1 for r in h1 if int(r["timeout_s"]) == t) for t in ts)
    jobs = h1[0]["jobs"]

    # ---------------- H1
    fig, ax = plt.subplots(figsize=(7.2, 4.4))
    style(ax)
    pct = lambda r: float(r["done_rate"]) * 100 if float(r["done_rate"]) <= 1 else float(r["done_rate"])
    ylo = min(90.0, min(pct(r) for r in h1) - 5)      # 下限隨資料：全 100% 時不浪費版面，有遺失時看得到
    for t in ts:
        rs = [r for r in h1 if int(r["timeout_s"]) == t]
        for k, r in enumerate(rs):
            y = float(r["done_rate"]) * 100 if float(r["done_rate"]) <= 1 else float(r["done_rate"])
            ax.scatter(jitter(xi[t], k, len(rs)), y, s=70, color=BLUE, zorder=3,
                       edgecolor="white", linewidth=1.5)
        dl = [r["dlq"] for r in rs if r["dlq"] != ""]
        dsum = sum(int(x) for x in dl) if dl else None
        if dsum is not None:
            ax.annotate(L["dlq"].format(n=dsum), (xi[t], ylo), xytext=(0, 6), textcoords="offset points",
                        ha="center", fontsize=9, color=INK)
    ax.axhline(100, color=GREY, linewidth=1, linestyle=(0, (4, 3)))
    ax.set_ylim(ylo, 102)
    ax.set_xlim(-0.6, len(ts) - 0.4)
    ax.set_xticks(range(len(ts)), labels)
    ax.set_xlabel(L["t"], color=INK)
    ax.set_ylabel(L["h1y"], color=INK)
    ax.set_title(L["h1"], loc="left", color=INK, fontsize=12, fontweight="bold")
    fig.text(0.01, 0.01, L["n"].format(n=per, j=jobs), fontsize=8, color=GREY)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(out / "fig_h1_completion.png", dpi=a.dpi)
    plt.close(fig)

    # ---------------- H2
    fig, (ax, bx) = plt.subplots(1, 2, figsize=(12, 4.8), gridspec_kw={"width_ratios": [1.35, 1]})
    style(ax)
    style(bx)
    mean_pts = []
    for t in ts:
        rs = [r for r in h2 if int(r["timeout_s"]) == t]
        clean_y = []
        for k, r in enumerate(rs):
            y = num(r["recovery_s"])
            if y is None:
                continue
            x = jitter(xi[t], k, len(rs))
            clean = r["clean"] != "no"
            ax.scatter(x, y, s=75, zorder=3, color=BLUE if clean else "white", edgecolor=BLUE, linewidth=1.8)
            if clean:
                clean_y.append(y)
            pe, rr = num(r["pickup_expected_s"]), num(r["rerun_s"])
            if pe is not None and rr is not None:
                ax.scatter(x, pe + rr, s=55, marker="D", zorder=2, color=ORANGE, edgecolor="white", linewidth=1)
        if clean_y:
            m = sum(clean_y) / len(clean_y)
            mean_pts.append((xi[t], m))
            ax.hlines(m, xi[t] - 0.33, xi[t] + 0.33, color=INK, linewidth=2, zorder=4)
            ax.annotate(f"{m:.0f}", (xi[t] + 0.35, m), xytext=(4, -3), textcoords="offset points", fontsize=9, color=INK)
    if len(mean_pts) > 1:
        ax.plot(*zip(*mean_pts), color=INK, linewidth=1, alpha=0.5, zorder=1)
    ax.set_xticks(range(len(ts)), labels)
    ax.set_xlim(-0.6, len(ts) - 0.1)
    ax.set_xlabel(L["t"], color=INK)
    ax.set_ylabel(L["h2ay"], color=INK)
    ax.set_title(L["h2a"], loc="left", color=INK, fontsize=12, fontweight="bold")
    ax.scatter([], [], s=75, color=BLUE, label=L["meas"] + "（" + L["solid"] + "）" if a.lang == "zh" or L is TXT["zh"] else L["meas"] + " (" + L["solid"] + ")")
    ax.scatter([], [], s=75, color="white", edgecolor=BLUE, linewidth=1.8, label=L["hollow"])
    ax.scatter([], [], s=55, marker="D", color=ORANGE, label=L["pred"])
    ax.plot([], [], color=INK, linewidth=2, label=L["mean"])
    ax.legend(frameon=False, fontsize=8.5, loc="upper left")

    xs, ys = [], []
    for r in h2:
        p, e = num(r["pickup_s"]), num(r["pickup_expected_s"])
        if p is None or e is None:
            continue
        xs.append(e)
        ys.append(p)
        bx.scatter(e, p, s=75, zorder=3, color=BLUE if r["clean"] != "no" else "white", edgecolor=BLUE, linewidth=1.8)
    if xs:
        hi = max(xs + ys) * 1.08
        bx.plot([0, hi], [0, hi], color=GREY, linewidth=1, linestyle=(0, (4, 3)))
        bx.set_xlim(0, hi)
        bx.set_ylim(0, hi)
        bx.set_aspect("equal", adjustable="box")
    bx.set_xlabel(L["h2bx"], color=INK)
    bx.set_ylabel(L["h2by"], color=INK)
    bx.set_title(L["h2b"], loc="left", color=INK, fontsize=12, fontweight="bold")
    fig.text(0.01, 0.01, L["n"].format(n=per, j=jobs), fontsize=8, color=GREY)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(out / "fig_h2_recovery.png", dpi=a.dpi)
    plt.close(fig)

    # ---------------- H2 補充：消掉「被殺時間點不同」的雜訊（從任務第一次開始算到最後完成）
    fig, ax = plt.subplots(figsize=(7.2, 4.8))
    style(ax)
    xs_all, ys_all = [], []
    for r in h2:
        el, rec, t = num(r["elapsed_before_kill_s"]), num(r["recovery_s"]), int(r["timeout_s"])
        if el is None or rec is None:
            continue
        clean = r["clean"] != "no"
        ax.scatter(t, el + rec, s=75, zorder=3, color=BLUE if clean else "white", edgecolor=BLUE, linewidth=1.8)
        xs_all.append(t)
        ys_all.append(el + rec)
    rer = [num(r["rerun_s"]) for r in h2 if num(r["rerun_s"]) is not None]
    base = sum(rer) / len(rer) if rer else 40.0
    lo, hi = min(xs_all) - 8, max(xs_all) + 8
    ax.plot([lo, hi], [lo + base, hi + base], color=ORANGE, linewidth=1.8, zorder=2)
    ax.annotate(L["h2c_line"].format(b=base), (hi, hi + base), xytext=(-6, 8), textcoords="offset points",
                ha="right", fontsize=9, color=ORANGE)
    ax.set_xticks(ts, labels)
    ax.set_xlim(lo, hi)
    ax.set_xlabel(L["t"], color=INK)
    ax.set_ylabel(L["h2c_y"], color=INK)
    ax.set_title(L["h2c"], loc="left", color=INK, fontsize=12, fontweight="bold")
    ax.scatter([], [], s=75, color=BLUE, label=L["solid"])
    ax.scatter([], [], s=75, color="white", edgecolor=BLUE, linewidth=1.8, label=L["hollow"])
    ax.legend(frameon=False, fontsize=8.5, loc="upper left")
    fig.text(0.01, 0.01, L["n"].format(n=per, j=jobs), fontsize=8, color=GREY)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(out / "fig_h2_total_time.png", dpi=a.dpi)
    plt.close(fig)

    # ---------------- H3
    fig, (ax, bx) = plt.subplots(1, 2, figsize=(12, 4.4))
    for axx, col, fmt_pct in ((ax, "dup_rejected_total", False), (bx, "pgn_retry_rate", True)):
        style(axx)
        for t in ts:
            rs = [r for r in h3 if int(r["timeout_s"]) == t]
            vals = [num(r[col]) or 0.0 for r in rs]
            vals = [v * 100 if fmt_pct else v for v in vals]
            for k, v in enumerate(vals):
                axx.scatter(jitter(xi[t], k, len(vals)), v, s=75, color=BLUE, zorder=3, edgecolor="white", linewidth=1.5)
            if vals:
                m = sum(vals) / len(vals)
                axx.hlines(m, xi[t] - 0.33, xi[t] + 0.33, color=INK, linewidth=2, zorder=4)
                axx.annotate(f"{m:.1f}" if fmt_pct else f"{m:.2g}", (xi[t] + 0.35, m), xytext=(4, -3),
                             textcoords="offset points", fontsize=9, color=INK)
        axx.set_xticks(range(len(ts)), labels)
        axx.set_xlim(-0.6, len(ts) - 0.1)
        axx.set_ylim(bottom=-0.05 * (axx.get_ylim()[1]))
        axx.set_xlabel(L["t"], color=INK)
    ax.set_ylabel(L["h3a"], color=INK)
    bx.set_ylabel(L["h3b"] + " (%)", color=INK)
    ax.set_title(L["h3"], loc="left", color=INK, fontsize=12, fontweight="bold")
    ax.yaxis.get_major_locator().set_params(integer=True)
    fig.text(0.01, 0.01, L["note3"] + "    " + L["n"].format(n=per, j=jobs), fontsize=8, color=GREY)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(out / "fig_h3_duplicates.png", dpi=a.dpi)
    plt.close(fig)

    print("已輸出：", *[p.name for p in sorted(out.glob("fig_*.png"))], "→", out)


if __name__ == "__main__":
    main()
