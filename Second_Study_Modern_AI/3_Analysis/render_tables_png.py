"""
Render the three result tables (defects, complexity, security) as PNG images so
they can be viewed without a LaTeX toolchain. Mirrors the data in
research-images/tables/table_*.tex. Teal=best, orange=worst (defects/security);
bold=highest (complexity). Output: research-study/research-images/tables/table_*.png
"""
import os
import matplotlib.pyplot as plt

# Paper visuals live in research-study/research-images/ (two levels above this study:
# .../research-study/Human_vs_AI_Code_Quality/Second_Study_Modern_AI/3_Analysis/<this file>).
_HERE = os.path.abspath(__file__)
_RESEARCH_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(_HERE))))
OUT = os.path.join(_RESEARCH_ROOT, "research-images", "tables")
os.makedirs(OUT, exist_ok=True)

BLUE = "#0f766e"   # best  (teal)
RED = "#c2410c"    # worst (burnt orange)
HEADER_BG = "#334155"  # soft slate
PY_BG = "#eef4f3"  # faint teal tint
JV_BG = "#faf6f1"  # faint warm tint


def render(fname, title, columns, rows, cell_style):
    """rows: list of (lang, author, [values...]). cell_style: {(r,c): 'best'|'worst'|'bold'}"""
    n_rows = len(rows) + 1  # + header
    n_cols = len(columns)
    fig_w = 1.15 * n_cols + 1.5
    fig_h = 0.5 * n_rows + 1.0
    fig, ax = plt.subplots(figsize=(fig_w, fig_h))
    ax.axis("off")
    ax.set_title(title, fontsize=11, fontweight="bold", pad=14, loc="left")

    table = ax.table(cellText=[[""] * n_cols] + [[""] * n_cols for _ in rows],
                     cellLoc="center", loc="center")
    table.auto_set_font_size(False)
    table.set_fontsize(10)
    table.scale(1, 1.6)

    # header — give it extra height so two-line labels don't clip
    two_line = any("\n" in c for c in columns)
    header_h = table[0, 0].get_height() * (2.0 if two_line else 1.3)
    for c, label in enumerate(columns):
        cell = table[0, c]
        cell.get_text().set_text(label)
        cell.set_facecolor(HEADER_BG)
        cell.get_text().set_color("white")
        cell.get_text().set_fontweight("bold")
        cell.set_edgecolor("white")
        cell.set_height(header_h)

    for r, (lang, author, values) in enumerate(rows, start=1):
        bg = PY_BG if lang == "Python" else JV_BG
        line = [lang if (r == 1 or r == 5) else "", author] + [str(v) for v in values]
        for c, val in enumerate(line):
            cell = table[r, c]
            cell.get_text().set_text(val)
            cell.set_facecolor(bg)
            cell.set_edgecolor("#d0d7de")
            style = cell_style.get((r, c))
            if style == "best":
                cell.get_text().set_color(BLUE)
                cell.get_text().set_fontweight("bold")
            elif style == "worst":
                cell.get_text().set_color(RED)
                cell.get_text().set_fontweight("bold")
            elif style == "bold":
                cell.get_text().set_fontweight("bold")
            if c == 0:
                cell.get_text().set_fontweight("bold")

    path = os.path.join(OUT, fname)
    fig.savefig(path, dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print("wrote", path)


# ---- DEFECTS (table_defects.tex) ----
# columns: Language, Author, Defective Samples, Incorrect Samples, Total Defects
defects_rows = [
    ("Python", "Human",      [293, 8, 770]),
    ("Python", "Claude",     [200, 8, 517]),
    ("Python", "Gemini Pro",[290, 35, 826]),
    ("Python", "Qwen-local", [209, 1, 396]),
    ("Java",   "Human",      [171, 0, 452]),
    ("Java",   "Claude",     [189, 5, 527]),
    ("Java",   "Gemini Pro",[315, 5, 1261]),
    ("Java",   "Qwen-local", [287, 4, 739]),
]
defects_style = {
    (1, 2): "worst", (2, 2): "best", (3, 4): "worst", (3, 5): "worst",
    (3, 3): "worst", (4, 4): "best", (4, 5): "best",
    (5, 2): "best", (5, 3): "best", (5, 4): "best", (5, 5): "best",
    (6, 4): "worst", (7, 2): "worst", (7, 4): "worst", (7, 5): "worst",
}
render("table_defects.png",
       "Table III  —  Defect statistics by language and author (n=500)\nteal = best,  orange = worst",
       ["Language", "Author", "Defective\nSamples", "Incorrect\nSamples", "Total\nDefects"],
       defects_rows, defects_style)

# ---- COMPLEXITY (table_complexity.tex) ----
comp_rows = [
    ("Python", "Human",      ["13.30", "4.06", "152.13", "14.98", "9,337"]),
    ("Python", "Claude",     ["13.14", "4.18", "145.44", "16.42", "8,829"]),
    ("Python", "Gemini Pro",["13.55", "4.87", "179.98", "14.32", "12,937"]),
    ("Python", "Qwen-local", ["7.22", "2.61", "82.69", "17.36", "6,866"]),
    ("Java",   "Human",      ["13.77", "3.57", "122.71", "13.97", "7,304"]),
    ("Java",   "Claude",     ["10.73", "3.04", "86.52", "20.69", "6,504"]),
    ("Java",   "Gemini Pro",["9.80", "3.10", "89.08", "27.20", "9,145"]),
    ("Java",   "Qwen-local", ["6.76", "2.00", "60.19", "26.72", "5,913"]),
]
comp_style = {
    (3, 2): "bold", (3, 3): "bold", (3, 4): "bold", (3, 6): "bold", (4, 5): "bold",
    (5, 2): "bold", (5, 3): "bold", (5, 4): "bold",
    (7, 5): "bold", (7, 6): "bold",
}
render("table_complexity.png",
       "Table V  —  Structural complexity metrics by language and author (n=500)\nbold = highest per metric   (NLOC=lines, CCN=cyclomatic, TC=tokens, FNL=fn-name length, UT=unique tokens)",
       ["Language", "Author", "Avg NLOC", "Avg CCN", "Avg TC", "Avg FNL", "UT"],
       comp_rows, comp_style)

# ---- SECURITY (table_security.tex) ----
sec_rows = [
    ("Python", "Human",      [4, 2, 4]),
    ("Python", "Claude",     [0, 0, 0]),
    ("Python", "Gemini Pro",[8, 3, 11]),
    ("Python", "Qwen-local", [3, 1, 4]),
    ("Java",   "Human",      [1, 1, 2]),
    ("Java",   "Claude",     [1, 1, 2]),
    ("Java",   "Gemini Pro",[5, 4, 6]),
    ("Java",   "Qwen-local", [2, 2, 2]),
]
sec_style = {
    (2, 2): "best", (2, 3): "best", (2, 4): "best",
    (3, 2): "worst", (3, 3): "worst", (3, 4): "worst",
    (5, 2): "best", (5, 3): "best", (5, 4): "best",
    (6, 2): "best", (6, 3): "best", (6, 4): "best",
    (7, 2): "worst", (7, 3): "worst", (7, 4): "worst",
    (8, 4): "best",
}
render("table_security.png",
       "Table IV  —  Security vulnerability statistics by language and author (n=500, Semgrep)\nteal = safest,  orange = worst",
       ["Language", "Author", "Vulnerable\nSamples", "Unique\nCWEs", "Total\nIssues"],
       sec_rows, sec_style)
