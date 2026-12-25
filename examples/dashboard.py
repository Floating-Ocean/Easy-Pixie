"""从本地示例数据生成分时统计图"""

from pathlib import Path

from easy_pixie import inflate

totals = [12, 4, 0, 0, 0, 1, 1, 6, 18, 61, 14, 48, 32, 65, 48, 50, 74, 104, 53, 51, 54, 49, 44, 40]
accepted = [4, 1, 0, 0, 0, 0, 1, 2, 7, 26, 6, 15, 13, 24, 19, 15, 21, 29, 20, 22, 26, 16, 17, 12]
data = {
    "total": sum(totals),
    "passed": sum(accepted),
    "rate": f"{sum(accepted)/sum(totals):.2%}",
    "hourly": {"总提交": totals, "通过": accepted},
    "name": "李华 / Li Hua",
    "score": "15 AC",
}
template = Path(__file__).with_suffix(".xml").read_text(encoding="utf-8")
inflate(template, data).render().write_file("dashboard.png")
