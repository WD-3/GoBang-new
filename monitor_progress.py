# -*- coding: utf-8 -*-
"""
monitor_progress.py — 基线实验进度自动监控

每 30 分钟把实验进度写入「进度.docx」：
- 读取 results_log.jsonl（每个模型完成时由 baseline_experiment.py 落盘）
- 查询 Ollama /api/ps 判断当前正在推理的模型
- 全部完成后（baseline_result.json 存在）写最终汇报并退出
"""
import json
import os
import sys
import time

import requests
from docx import Document
from docx.shared import Pt, RGBColor

HERE = r"c:\Users\WD\Desktop\五子棋论文提交全部材料\五子棋"
DOCX_PATH = r"c:\Users\WD\Desktop\五子棋论文提交全部材料\进度.docx"
LOG_PATH = os.path.join(HERE, "results_log.jsonl")
FINAL_PATH = os.path.join(HERE, "baseline_result.json")
OLLAMA_PS = "http://localhost:11434/api/ps"

MODELS = [
    "gemma3:4b",
    "qwen3:4b-instruct-2507-q4_K_M",
    "llama3.2:3b",
    "phi4-mini:3.8b",
    "ministral-3:3b",
]
EXPERIMENT_START = "22:22"  # 修复后正式重启时刻（2026-09-25）

KEY_EVENTS = [
    ("14:10", "首次启动正式实验（100 局，5 模型 × 黑白各 10 局）"),
    ("14:35", "gemma3:4b 完成：胜率 70%（14/20）"),
    ("14:35–22:13", "卡在 qwen3:4b 无进展（约 7.5 小时）"),
    ("22:13", "诊断根因：qwen3:4b 默认思考模式，思考 token 吃光输出配额，坐标解析永远失败"),
    ("22:13", "修复：qwen3 系列调用加 think=false + system 输出约束"),
    ("22:15", "对比测试三个 qwen3 tag，选定 qwen3:4b-instruct-2507-q4_K_M（0.6–2.8 秒/步，输出规范）"),
    ("22:22", "重启正式实验（修复后版本，含每模型落盘日志与进度监控）"),
    ("09-26 00:49", "全部 100 局完成（历时 147 分钟）：phi4-mini 100%、qwen3/llama 90%、gemma 85%、ministral 75%",),
    ("09-26 06:47", "论文修改完成：新增基线小节与表格、删除 Limitations 第(v)条、摘要/结论更新、Table A2 模型 tag 修正，已重新编译并同步上交材料 01/02/09",),
]


def read_log():
    """读每模型完成日志，返回 {模型: {ts, result}}"""
    out = {}
    if os.path.exists(LOG_PATH):
        with open(LOG_PATH, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    d = json.loads(line)
                    out[d["result"]["model"]] = d
                except Exception:
                    pass
    return out


def ollama_active_model():
    """当前 Ollama 正在推理的模型名（可能多个），无则返回 []。"""
    try:
        r = requests.get(OLLAMA_PS, timeout=5)
        return [m.get("name", "") for m in r.json().get("models", [])]
    except Exception:
        return []


def gen_docx(completed, running_guess, done_all, note=""):
    now = time.strftime("%Y-%m-%d %H:%M")
    doc = Document()

    style = doc.styles["Normal"]
    style.font.name = "Microsoft YaHei"
    style.font.size = Pt(10.5)
    from docx.oxml.ns import qn
    style.element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")

    doc.add_heading("五子棋论文 · Alpha-Beta 基线实验进度报告", level=0)

    p = doc.add_paragraph()
    p.add_run(f"最后更新：{now}（每 30 分钟自动更新一次）\n").bold = True
    p.add_run(
        "实验内容：5 个本地 LLM 分别与规则引擎（Minimax + Alpha-Beta，depth=3，"
        "每步 0.5 秒）对弈，黑白各 10 局，共 100 局。\n"
    )
    p.add_run(f"正式实验开始：2026-09-25 {EXPERIMENT_START}。")

    doc.add_heading("一、当前进度", level=1)
    table = doc.add_table(rows=1, cols=6)
    table.style = "Table Grid"
    hdr = table.rows[0].cells
    for i, h in enumerate(["模型", "状态", "胜率", "平均步数", "LLM 每步耗时", "完成时刻"]):
        hdr[i].text = h
        hdr[i].paragraphs[0].runs[0].bold = True

    done_count = 0
    for m in MODELS:
        row = table.add_row().cells
        row[0].text = m
        if m in completed:
            r = completed[m]["result"]
            row[1].text = "完成"
            row[2].text = f"{r['win_rate']}%（{r['wins']}/{r['games']}）"
            row[3].text = str(r["avg_steps"])
            row[4].text = f"{r['avg_llm_ms']} ms"
            row[5].text = completed[m]["ts"]
            done_count += 1
        elif done_all and m not in completed:
            row[1].text = "异常缺失"
        elif m == running_guess:
            row[1].text = "进行中"
        else:
            row[1].text = "排队中"

    doc.add_paragraph()
    p = doc.add_paragraph()
    if done_all:
        p.add_run("状态：全部 100 局已完成 ✅").bold = True
    else:
        total_done = done_count * 20
        p.add_run(
            f"状态：已完成 {done_count}/5 个模型（{total_done}/100 局），"
            f"当前进行中：{running_guess or '（判断中）'}。"
        ).bold = True
    p.add_run(note)

    # 预计剩余时间：用已完成模型的平均耗时估算
    if completed and not done_all:
        ts_list = [time.mktime(time.strptime(v["ts"], "%Y-%m-%d %H:%M:%S")) for v in completed.values()]
        span = (time.time() - min(ts_list)) / 60.0
        per_model = span / len(completed)
        remain = per_model * (5 - len(completed))
        doc.add_paragraph(f"预计剩余时间：约 {remain:.0f} 分钟（按已完成模型平均耗时 {per_model:.0f} 分钟/模型估算）。")

    doc.add_heading("二、重要事件时间线", level=1)
    for ts, ev in KEY_EVENTS:
        doc.add_paragraph(f"{ts} — {ev}", style="List Bullet")

    doc.add_heading("三、说明", level=1)
    doc.add_paragraph(
        "1. 引擎参数：Minimax + Alpha-Beta 剪枝，depth=3，time_limit=0.5 秒/步；\n"
        "2. 模型调用：temperature=0.1、seed=-1、num_predict=300、max_retries=3；"
        "qwen3 系列额外设置 think=false 并加 system 输出约束；\n"
        "3. 结果文件：五子棋\\results_log.jsonl（逐模型日志）、"
        "五子棋\\baseline_result.json（全部完成后生成）。"
    )
    doc.save(DOCX_PATH)


def main():
    while True:
        completed = read_log()
        done_all = os.path.exists(FINAL_PATH)
        active = ollama_active_model()

        running_guess = None
        if not done_all:
            for m in MODELS:
                if m not in completed:
                    running_guess = m
                    break
        # Ollama 实际活跃模型优先（能反映真实进行中的模型）
        if active:
            for a in active:
                if a in MODELS:
                    running_guess = a

        active_str = ", ".join(active) if active else "无"
        note = "\n（Ollama 当前活跃模型：" + active_str + "，说明可能处于对局间隙）"
        gen_docx(completed, running_guess, done_all, note)

        if done_all:
            print(f"[{time.strftime('%H:%M:%S')}] 实验全部完成，最终汇报已写入 进度.docx，监控结束。")
            break
        print(f"[{time.strftime('%H:%M:%S')}] 进度已更新：{len(completed)}/5 模型完成，30 分钟后再更新。")
        time.sleep(1800)


if __name__ == "__main__":
    main()
