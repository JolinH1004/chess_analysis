"""實驗一流程圖：python docs/make_exp1_flow.py  ->  docs/exp1_flow.png
需要 matplotlib 與繁中字型（Windows：Microsoft JhengHei；Linux：Noto Sans CJK TC）。"""
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

for name in ("Microsoft JhengHei", "Noto Sans CJK TC", "PingFang TC", "Noto Sans TC"):
    if any(f.name == name for f in font_manager.fontManager.ttflist):
        plt.rcParams["font.family"] = name
        break
plt.rcParams["axes.unicode_minus"] = False

OUT = Path(__file__).with_name("exp1_flow.png")
W, H = 24, 17.2
fig, ax = plt.subplots(figsize=(W, H), dpi=100)
ax.set_xlim(0, W)
ax.set_ylim(0, H)
ax.axis("off")

INK, GRAY = "#1f2937", "#6b7280"
BLUE, BLUE_BG = "#1d4ed8", "#dbeafe"
GREEN, GREEN_BG = "#15803d", "#dcfce7"
ORANGE, ORANGE_BG = "#c2410c", "#ffedd5"
PURPLE, PURPLE_BG = "#7e22ce", "#f3e8ff"
RED, RED_BG = "#b91c1c", "#fee2e2"


def box(x, y, w, h, title, lines=(), ec=INK, fc="#ffffff", lw=2, tsize=15, lsize=12.5):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=0.15",
                                ec=ec, fc=fc, lw=lw))
    ax.text(x + w / 2, y + h - 0.32, title, ha="center", va="top", fontsize=tsize,
            fontweight="bold", color=ec if ec != INK else INK)
    for i, s in enumerate(lines):
        ax.text(x + w / 2, y + h - 0.95 - i * 0.43, s, ha="center", va="top", fontsize=lsize, color=INK)


def arrow(p1, p2, color=INK, lw=2, style="-|>", rad=0.0, ls="-"):
    ax.add_patch(FancyArrowPatch(p1, p2, arrowstyle=style, mutation_scale=20, lw=lw, color=color,
                                 connectionstyle=f"arc3,rad={rad}", linestyle=ls))


# ---- 標題 ----
ax.text(W / 2, H - 0.5, "實驗一：Worker 當機下的任務恢復（Visibility Timeout × 3 個子實驗）",
        ha="center", va="center", fontsize=24, fontweight="bold", color=INK)
ax.text(W / 2, H - 1.2, "自變數：visibility timeout = 30 / 45 / 60 / 120 秒　每個值 3 輪，共 12 輪　固定：配置 C（2 台 Worker）、同一批 20 個任務（10 FEN + 10 長 PGN）",
        ha="center", va="center", fontsize=13.5, color=GRAY)

# ---- 左：每輪流程 ----
ax.text(0.4, 15.2, "每一輪（./infra/scripts/exp1_round.sh <timeout> <輪次>）", fontsize=16,
        fontweight="bold", color=BLUE)
steps = [
    ("0  檢查", "配置是 C、兩台 Worker InService、輸出檔名未用過"),
    ("1  確認", "上一輪資料已匯出才清空（y/N）"),
    ("2  設定 timeout", "set_visibility.sh t，並讀回佇列屬性確認"),
    ("3  清空", "reset_data.sh：清佇列與 jobs 表（含等 60 秒）"),
    ("4  送任務", "submit_batch.py：20 個任務（10 FEN + 10 PGN）"),
    ("5  排空後殺 Worker", "等佇列無等待中訊息 → kill_worker.sh --mode PGN，記下 T0"),
    ("6  等結束", "status.sh --wait 15（最多 20 分），再多等 60 秒"),
    ("7  匯出", "collect_exp1.py（摘要與恢復延遲）＋ collect.py（原始資料）"),
    ("8  等補機", "等 ASG 把被殺的 Worker 補回，2/2 InService"),
]
x0, bw, bh, gap = 0.4, 8.3, 1.02, 0.3
y = 14.6
ys = []
for i, (t, d) in enumerate(steps):
    hi = i == 5
    ax.add_patch(FancyBboxPatch((x0, y - bh), bw, bh, boxstyle="round,pad=0,rounding_size=0.12",
                                ec=RED if hi else BLUE, fc=RED_BG if hi else BLUE_BG, lw=2.2 if hi else 1.6))
    ax.text(x0 + 0.25, y - 0.32, t, fontsize=14.5, fontweight="bold", va="top",
            color=RED if hi else BLUE)
    ax.text(x0 + 0.25, y - 0.72, d, fontsize=11.8, va="top", color=INK)
    ys.append(y)
    if i < len(steps) - 1:
        arrow((x0 + bw / 2, y - bh), (x0 + bw / 2, y - bh - gap + 0.02), color=BLUE, lw=1.8)
    y -= bh + gap
# 迴圈箭頭
ax.text(x0 + bw / 2, ys[-1] - bh - 0.45, "回到步驟 0，進行下一輪（4 個 timeout × 3 輪 = 12 輪）",
        fontsize=12.5, color=GRAY, ha="center", va="center")

# ---- 中：故障時序 ----
cx, cw = 10.2, 5.4
ax.text(cx, 15.2, "第 5 步之後，SQS 內發生的事", fontsize=16, fontweight="bold", color=ORANGE)
mid = [
    ("Worker A 取走 PGN 訊息", "訊息被藏起來 t 秒（visibility timeout）"),
    ("Worker A 被終止（T0）", "分析到一半，沒有刪除訊息"),
    ("t 秒後訊息重新出現", "排空後無排隊，可直接被接手"),
    ("Worker B 接手", "attempts +1，重新分析約 40 秒"),
    ("寫入 DONE、刪除訊息", "條件式寫入：只有第一個寫入成功"),
]
my = 14.6
mys = []
for i, (t, d) in enumerate(mid):
    ax.add_patch(FancyBboxPatch((cx, my - 1.0), cw, 1.0, boxstyle="round,pad=0,rounding_size=0.12",
                                ec=ORANGE, fc=ORANGE_BG, lw=1.6))
    ax.text(cx + 0.2, my - 0.3, t, fontsize=13.5, fontweight="bold", va="top", color=ORANGE)
    ax.text(cx + 0.2, my - 0.68, d, fontsize=11.3, va="top", color=INK)
    mys.append(my)
    if i < len(mid) - 1:
        arrow((cx + cw / 2, my - 1.0), (cx + cw / 2, my - 1.0 - 0.3), color=ORANGE, lw=1.6)
    my -= 1.3
# 步驟 5 連到時序
arrow((x0 + bw, ys[5] - bh / 2), (cx, mys[1] - 0.5), color=RED, lw=2, rad=-0.12)
# 重複處理旁支
box(cx, 4.8, cw, 2.4, "旁支：誤判的重複處理（timeout < 任務耗時）",
    ["Worker A 其實還活著，訊息提早重現", "Worker B 也開始做 → 先寫的成功", "後寫的被擋下，dup_rejected +1"],
    ec=PURPLE, fc=PURPLE_BG, tsize=13, lsize=11.3)
arrow((cx + cw / 2, mys[-1] - 1.0), (cx + cw / 2, 7.2), color=PURPLE, lw=1.6, ls="--")
ax.text(cx + cw / 2 + 0.2, 7.75, "timeout 太短時，Worker A 其實沒死", fontsize=10.8, color=PURPLE, va="center")

# ---- 右：三個子實驗 ----
rx, rw = 16.6, 7.0
ax.text(rx, 15.2, "三個子實驗與正式數據", fontsize=16, fontweight="bold", color=GREEN)
subs = [
    ("子實驗 1（H1）  任務不遺失", GREEN, GREEN_BG,
     ["問題：Worker 被殺後，任務會不會不見？",
      "指標：完成率 DONE/20、MISSING、DLQ 數量",
      "預期：四種 timeout 都是 100%，DLQ = 0",
      "數據：exp1_h1_completion.csv（每輪一列）"]),
    ("子實驗 2（H2）  恢復延遲", BLUE, BLUE_BG,
     ["問題：恢復要多久？是否由 timeout 決定？",
      "指標：pickup_s、rerun_s、recovery_s",
      "　　　預測接手 ＝ timeout 減 被殺前已分析秒數",
      "預期：隨 timeout 增加；實測與預測相符（差約 0）",
      "數據：exp1_h2_recovery.csv（每輪一列）"]),
    ("子實驗 3（H3）  重複處理", PURPLE, PURPLE_BG,
     ["問題：timeout 太短會不會重複處理？結果仍只留一份？",
      "指標：dup_rejected、被重做的任務數（不含被殺那筆）",
      "預期：timeout < 約 40 秒時出現；60 秒以上為 0",
      "數據：exp1_h3_duplicates.csv（每輪一列）"]),
]
sy = 14.6
for t, ec, fc, ls_ in subs:
    h = 0.95 + 0.43 * len(ls_) + 0.15
    ax.add_patch(FancyBboxPatch((rx, sy - h), rw, h, boxstyle="round,pad=0,rounding_size=0.15", ec=ec, fc=fc, lw=2.2))
    ax.text(rx + 0.25, sy - 0.3, t, fontsize=14.5, fontweight="bold", va="top", color=ec)
    for i, s in enumerate(ls_):
        ax.text(rx + 0.25, sy - 0.88 - i * 0.43, s, fontsize=11.3, va="top", color=INK)
    sy -= h + 0.35

# 步驟 7 → 三個子實驗
box(rx, 0.8, rw, 2.4, "彙整（aggregate_exp1.py）",
    ["讀 results/exp1_t*_r* 的各輪輸出", "產生三份正式 CSV 與每個 timeout 的平均", "再拿去畫結果圖"],
    ec=GREEN, fc="#ffffff", tsize=13.5, lsize=11.3)
arrow((x0 + bw, ys[7] - bh / 2), (rx, 2.0), color=GREEN, lw=2, rad=0.05)
ax.text(11.9, 1.0, "每輪的 _summary.csv、_attempts.csv、_status.txt", fontsize=11.3, color=GRAY, ha="center")

fig.savefig(OUT, bbox_inches="tight", facecolor="white")
print("wrote", OUT)
