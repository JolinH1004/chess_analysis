"""Updated architecture diagram (same layout as the original slide, corrected content)."""
from xml.sax.saxutils import escape

W, H = 2400, 1580
FONT = "Noto Sans CJK TC, Noto Sans CJK, sans-serif"
out = []


def rect(x1, y1, x2, y2, fill="#ffffff", stroke="#333333", sw=3, dash=None, r=10):
    d = f' stroke-dasharray="{dash}"' if dash else ""
    out.append(f'<rect x="{x1}" y="{y1}" width="{x2-x1}" height="{y2-y1}" rx="{r}" '
               f'fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}/>')


def text(x, y, s, size=24, weight=400, anchor="start", color="#222222"):
    out.append(f'<text x="{x}" y="{y}" font-family="{FONT}" font-size="{size}" font-weight="{weight}" '
               f'text-anchor="{anchor}" fill="{color}">{escape(s)}</text>')


def box(x1, y1, x2, y2, title, sub=None, tsize=27, ssize=20, weight=500, **kw):
    rect(x1, y1, x2, y2, **kw)
    cx = (x1 + x2) / 2
    cy = (y1 + y2) / 2
    lines = sub if isinstance(sub, list) else ([sub] if sub else [])
    total = tsize + len(lines) * (ssize + 10)
    y = cy - total / 2 + tsize * 0.85
    text(cx, y, title, tsize, weight, "middle")
    for ln in lines:
        y += ssize + 12
        text(cx, y, ln, ssize, 400, "middle", "#444444")


def arrow(points, label=None, lx=None, ly=None, anchor="middle", color="#333333"):
    pts = " ".join(f"{x},{y}" for x, y in points)
    out.append(f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="2.5" '
               f'marker-end="url(#arr)"/>')
    if label:
        text(lx, ly, label, 21, 400, anchor, "#333333")


def line(points):
    pts = " ".join(f"{x},{y}" for x, y in points)
    out.append(f'<polyline points="{pts}" fill="none" stroke="#333333" stroke-width="2.5"/>')


# ---- frames
text(W / 2, 58, "AWS Stockfish 棋局分析架構（batch、可靠性與高可用）", 38, 700, "middle")
rect(240, 95, 2350, 1555, fill="none", stroke="#777777", sw=2.5, dash="14 10", r=14)
text(262, 133, "AWS Region（us-east-1）", 26, 400)
rect(270, 150, 1825, 1268, fill="#ffffff", stroke="#333333", sw=3, r=14)
text(293, 188, "VPC 10.0.0.0/16（無 NAT Gateway）", 26, 500)

for (y1, y2, az) in ((207, 713, "Availability Zone A"), (738, 1245, "Availability Zone B")):
    rect(478, y1, 1800, y2, fill="#fbfbfb", stroke="#999999", sw=2, dash="10 8")
    text(496, y1 + 32, az, 25, 400)

subnets = [
    (500, 258, 1190, 690, "Public Subnet A", "10.0.1.0/24", "start"),
    (1215, 258, 1777, 690, "Private Subnet A", "10.0.11.0/24", "end"),
    (500, 790, 1190, 1222, "Public Subnet B", "10.0.2.0/24", "start"),
    (1215, 790, 1777, 1222, "Private Subnet B", "10.0.12.0/24", "end"),
]
for x1, y1, x2, y2, name, cidr, anc in subnets:
    rect(x1, y1, x2, y2, fill="#f0f0f0", stroke="#aaaaaa", sw=2)
    tx = x1 + 19 if anc == "start" else x2 - 19
    text(tx, y1 + 30, name, 22, 400, anc)
    text(tx, y1 + 56, cidr, 19, 400, anc, "#555555")

# ---- outside
box(32, 635, 198, 730, "使用者", tsize=27, weight=400)
box(294, 640, 444, 725, "Internet", "Gateway", tsize=22, ssize=22, weight=400)
arrow([(198, 682), (292, 682)])

# ---- ALB + web
rect(745, 373, 912, 1103, fill="#ffffff", stroke="#111111", sw=4)
text(828, 700, "Application", 23, 500, "middle")
text(828, 730, "Load Balancer", 23, 500, "middle")
text(828, 770, "跨 2 個 AZ", 19, 400, "middle", "#444444")
text(828, 798, "Health Check", 19, 400, "middle", "#444444")
text(828, 822, "/health", 19, 400, "middle", "#444444")
arrow([(444, 682), (743, 682)], "HTTP :80", 618, 668)

box(968, 425, 1150, 510, "Web EC2", "固定 1 台", tsize=26, ssize=18)
box(968, 972, 1150, 1057, "Web EC2", "固定 1 台", tsize=26, ssize=18)
arrow([(912, 467), (966, 467)])
arrow([(912, 1014), (966, 1014)])
text(1059, 545, "AZ 故障時 ALB", 18, 400, "middle", "#555555")
text(1059, 568, "自動導向另一台", 18, 400, "middle", "#555555")

# ---- worker ASG
rect(1238, 300, 1515, 1213, fill="none", stroke="#333333", sw=2.5, dash="10 7")
text(1376, 335, "Worker ASG", 25, 500, "middle")
text(1376, 364, "min = max（固定台數）", 19, 400, "middle", "#444444")
text(1376, 390, "壞掉自動補回，不擴展", 19, 400, "middle", "#444444")
box(1257, 425, 1495, 510, "Worker #1", "EC2 + Stockfish", tsize=26, ssize=19)
box(1257, 972, 1495, 1057, "Worker #2", "EC2 + Stockfish", tsize=26, ssize=19)
text(1376, 1100, "圖為配置 C（每個 AZ 1 台）", 18, 400, "middle", "#555555")
text(1376, 1124, "A：只在 AZ A 1 台", 18, 400, "middle", "#555555")
text(1376, 1148, "B：可在兩個 AZ 啟動 1 台", 18, 400, "middle", "#555555")

box(1540, 425, 1758, 510, "Interface Endpoint", "SQS · CloudWatch Logs", tsize=22, ssize=18, weight=400)
box(1540, 972, 1758, 1057, "Interface Endpoint", "SQS · CloudWatch Logs", tsize=22, ssize=18, weight=400)
line([(1495, 467), (1540, 467)])
line([(1495, 1014), (1540, 1014)])

# ---- managed services
box(1968, 357, 2316, 535, "Amazon SQS",
    ["Standard queue · 長輪詢 20 秒", "Visibility Timeout 預設 60 秒", "DLQ（maxReceiveCount = 3）"],
    tsize=30, ssize=19)
box(1968, 937, 2316, 1095, "Amazon CloudWatch Logs", ["Web / Worker 日誌與監控"], tsize=27, ssize=20)
arrow([(1758, 467), (1966, 467)], "長輪詢取任務", 1895, 450)
arrow([(1758, 1014), (1966, 1014)], "Logs", 1895, 999)
# web -> SQS (through the VPC, drawn above as in the original)
arrow([(1059, 425), (1059, 227), (2142, 227), (2142, 355)], "送出任務（Job ID）", 2124, 290, "end")

rect(889, 1241, 1555, 1304, fill="#ffffff", stroke="#333333", sw=3)
text(1222, 1281, "Gateway Endpoint（S3 · DynamoDB）", 24, 400, "middle")
arrow([(1059, 1057), (1059, 1239)])
arrow([(1376, 1213), (1376, 1239)])
box(889, 1372, 1205, 1490, "Amazon S3", "PGN 棋譜", tsize=29, ssize=21)
box(1238, 1372, 1554, 1490, "Amazon DynamoDB", "Job 狀態 · 條件式寫入", tsize=29, ssize=21)
arrow([(1047, 1304), (1047, 1370)])
arrow([(1396, 1304), (1396, 1370)])

# ---- notes
rect(275, 1300, 860, 1535, fill="#f7f7f7", stroke="#999999", sw=2)
text(295, 1338, "設計重點", 24, 700)
notes = [
    "batch、非同步：提交後以 Job ID 查詢",
    "SQS + DLQ：任務不遺失；DynamoDB 條件式寫入防重複",
    "ASG 固定台數，只做自我修復，不做彈性擴展",
    "Worker 無 Public IP；套件與 Stockfish 預先放入 AMI",
    "IAM：所有 EC2 使用 LabInstanceProfile（Learner Lab）",
]
for i, n in enumerate(notes):
    text(297, 1375 + i * 33, "• " + n, 19, 400, "start", "#333333")

svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">'
       '<defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
       'orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#333333"/></marker></defs>'
       f'<rect width="{W}" height="{H}" fill="#ffffff"/>' + "".join(out) + "</svg>")
open("architecture_v2.svg", "w", encoding="utf-8").write(svg)
print("ok")
