#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
baseline_experiment.py — "LLM vs 规则引擎" 外部基线批量实验

作用
----
给"五款模型互搏"加一个绝对标尺：让每个 LLM 分别与固定棋力的规则引擎
(Minimax Alpha-Beta 或 MCTS) 对弈，统计胜率/步数/耗时，汇总成一张表。

运行方式
--------
【快速演示(内置 Mock，验证脚本能跑)】
    GoBang-new\\.venv\\Scripts\\python.exe baseline_experiment.py --use-mock True --games 2 --latency 150

【正式实验(真实 Ollama 模型，需要 Ollama 已启动并有对应模型)】
    GoBang-new\\.venv\\Scripts\\python.exe baseline_experiment.py ^
        --use-mock False --llm-base http://localhost:11434 --llm-model gemma3:4b ^
        --games 10 --depth 3 --time-limit 0.5

说明
----
- 时间预算取决于 LLM 推理速度 与 引擎 time_limit。想快就把 --depth 调小、
  --time-limit 调小、--games 调少。
- 引擎棋力要"适中"：太浅全输、太深全赢都没有区分度，建议先用 --depth 3 试，
  观察不同模型胜率能否拉开。
"""

import argparse
import sys
import os
import time
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
GOBANG = os.path.join(HERE, "GoBang-new")
if not os.path.isdir(GOBANG):
    GOBANG = HERE  # 脚本位于仓库根目录时直接使用当前目录
sys.path.insert(0, GOBANG)

from gobang.core import (  # noqa: E402
    Game,
    Player,
    PlayerType,
    Stone,
    RuleMode,
    Position,
    GameState,
)
from gobang.ai import create_ai  # noqa: E402
from gobang.llm_player import create_llm_player  # noqa: E402

BOARD_SIZE = 15


# ---------------------------------------------------------------------------
# 可控 Mock Ollama（用于"快速演示"，验证脚本流程；正式实验请用真 Ollama）
# ---------------------------------------------------------------------------
_mock_state = {"latency_ms": 150, "counter": 0}


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.startswith("/api/tags") or self.path.startswith("/v1/models"):
            self._send(200, {"models": [{"name": "mock-gomoku"}], "object": "list"})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        if not self.path.startswith("/api/generate"):
            self._send(404, {"error": "not found"})
            return
        length = int(self.headers.get("Content-Length", 0))
        if length:
            self.rfile.read(length)
        if _mock_state["latency_ms"] > 0:
            time.sleep(_mock_state["latency_ms"] / 1000.0)
        c = _mock_state["counter"]
        _mock_state["counter"] += 1
        col = c % BOARD_SIZE
        row = (c // BOARD_SIZE) % BOARD_SIZE
        self._send(200, {"response": f"落子：{chr(ord('A') + col)}{row + 1}", "done": True})

    def _send(self, code, obj):
        body = json.dumps(obj).encode("utf-8")
        try:
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except Exception:
            pass


def start_mock(port, latency_ms):
    _mock_state["latency_ms"] = latency_ms
    _mock_state["counter"] = 0
    server = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


# ---------------------------------------------------------------------------
# 单场：引擎 vs LLM
# ---------------------------------------------------------------------------

def play_one_games(engine, llm_black, llm_white, engine_stone, max_moves=225):
    """engine_stone 为引擎执子的颜色；返回胜者(Stone or None)、步数、LLM总耗时ms。"""
    if engine_stone == Stone.BLACK:
        black = Player(Stone.BLACK, PlayerType.AI, {"algorithm": "minimax", "depth": 3})
        white = Player(Stone.WHITE, PlayerType.LLM, {})
    else:
        black = Player(Stone.BLACK, PlayerType.LLM, {})
        white = Player(Stone.WHITE, PlayerType.AI, {"algorithm": "minimax", "depth": 3})

    game = Game(board_size=BOARD_SIZE, rule_mode=RuleMode.FREE_STYLE,
                black_player=black, white_player=white)

    llm_total_ms = 0
    steps = 0

    while game.state == GameState.PLAYING and steps < max_moves:
        stone = game.current_stone
        if stone == engine_stone:
            pos = engine.get_best_move(game)
        else:
            llm = llm_black if stone == Stone.BLACK else llm_white
            # 记录该次 LLM 推理耗时
            t0 = time.time()
            pos = llm.get_move(game)
            llm_total_ms += (time.time() - t0) * 1000
        ok, _ = game.make_move(pos)
        if not ok:
            break
        steps += 1

    return game.winner, steps, llm_total_ms


# ---------------------------------------------------------------------------
# 批量 + 汇总
# ---------------------------------------------------------------------------

def run(model_name, engine, llm_black, llm_white, games_per_color, label=""):
    wins = 0
    total = 0
    steps_sum = 0
    llm_time_sum = 0
    for color in (Stone.BLACK, Stone.WHITE):
        for _ in range(games_per_color):
            winner, steps, t_ms = play_one_games(engine, llm_black, llm_white, color)
            total += 1
            steps_sum += steps
            llm_time_sum += t_ms
            # 模型胜 = 胜者是"非引擎"一方
            if winner is not None and winner != color:
                wins += 1
    win_rate = wins / total * 100 if total else 0
    avg_steps = steps_sum / total if total else 0
    # LLM 平均每步耗时 = 总LLM时间 / (总步数中 LLM 走的步数≈一半)
    llm_moves = total and (steps_sum / 2) or 0
    avg_llm_ms = (llm_time_sum / llm_moves) if llm_moves else 0
    print(f"  [{label}] {model_name:>18}: 胜率 {win_rate:6.2f}% ({wins}/{total})  "
          f"平均步数 {avg_steps:6.1f}  LLM每步耗时 {avg_llm_ms:7.0f}ms")
    return {
        "model": model_name,
        "win_rate": round(win_rate, 2),
        "wins": wins,
        "games": total,
        "avg_steps": round(avg_steps, 1),
        "avg_llm_ms": round(avg_llm_ms, 0),
    }


def print_table(rows):
    if not rows:
        print("（无数据）")
        return
    print("\n" + "=" * 70)
    print("  「LLM vs 规则引擎」外部基线结果")
    print("=" * 70)
    headers = ["模型", "胜率(%)", "胜/局数", "平均步数", "LLM每步耗时(ms)"]
    print(f"{headers[0]:>20}{headers[1]:>10}{headers[2]:>10}{headers[3]:>12}{headers[4]:>18}")
    print("-" * 70)
    for r in rows:
        print(f"{r['model']:>20}{r['win_rate']:>10.2f}{r['wins']}/{r['games']:>7}"
              f"{r['avg_steps']:>12.1f}{r['avg_llm_ms']:>18.0f}")
    print("=" * 70)


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description="LLM vs 规则引擎 外部基线")
    ap.add_argument("--models", default="gemma3:4b,qwen3:4b,llama3.2:3b,phi4-mini,ministral-3.3b",
                    help="Ollama 模型名，逗号分隔")
    ap.add_argument("--games", type=int, default=8, help="每模型每颜色的局数(黑白各 games 局)")
    ap.add_argument("--algorithm", default="minimax", choices=["minimax", "mcts"])
    ap.add_argument("--depth", type=int, default=3, help="引擎搜索深度(minimax)")
    ap.add_argument("--time-limit", type=float, default=0.5, help="引擎每步时间预算(秒)")
    ap.add_argument("--use-mock", default="False", choices=["True", "False"],
                    help="True 用内置 Mock(仅演示速度)；False 用真 Ollama(正式实验)")
    ap.add_argument("--llm-base", default="http://localhost:11434")
    ap.add_argument("--llm-model", default="gemma3:4b")  # mock 模式下忽略
    ap.add_argument("--latency", type=int, default=150, help="Mock 模式下LLM每步模拟耗时ms")
    ap.add_argument("--mock-port", type=int, default=11436)
    ap.add_argument("--temperature", type=float, default=0.1)
    args = ap.parse_args()

    use_mock = args.use_mock == "True"
    model_names = [m.strip() for m in args.models.split(",") if m.strip()]
    engine = create_ai(args.algorithm, depth=args.depth, time_limit=args.time_limit)
    print(f"规则引擎: {args.algorithm} (depth={args.depth}, time_limit={args.time_limit}s)")
    print(f"每模型对局: 黑/白各 {args.games} 局 × 引擎")

    mock_server = None
    llm_base = args.llm_base
    if use_mock:
        mock_server = start_mock(args.mock_port, args.latency)
        llm_base = f"http://127.0.0.1:{args.mock_port}"
        model_names = ["mock-gomoku"]  # 演示只用1个"模型"
        print(f"mock LLM @{llm_base}，每步延迟 {args.latency}ms")

    t_start = time.time()
    rows = []
    for mn in model_names:
        llm_black = create_llm_player(Stone.BLACK, provider="ollama", model=mn,
                                      base_url=llm_base, temperature=args.temperature)
        llm_white = create_llm_player(Stone.WHITE, provider="ollama", model=mn,
                                      base_url=llm_base, temperature=args.temperature)
        r = run(mn, engine, llm_black, llm_white, args.games, label="进行中")
        rows.append(r)

        # 每模型完成后即时落盘，供进度监控脚本读取
        log_path = os.path.join(HERE, "results_log.jsonl")
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": time.strftime("%Y-%m-%d %H:%M:%S"),
                                "result": r}, ensure_ascii=False) + "\n")
        print(f"  [已记录] {mn} -> {log_path}")

    print_table(rows)

    # 保存结果 JSON，供论文引用
    out_path = os.path.join(HERE, "baseline_result.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"algorithm": args.algorithm, "depth": args.depth,
                   "time_limit": args.time_limit, "games_per_color": args.games,
                   "use_mock": use_mock, "results": rows}, f, ensure_ascii=False, indent=2)
    print(f"结果已保存: {out_path}")

    elapsed = time.time() - t_start
    n_games_total = len(model_names) * 2 * args.games
    print(f"\n共运行 {n_games_total} 局，耗时 {elapsed/60:.1f} 分钟。")
    print(f"每局平均 {elapsed/max(1,n_games_total):.1f}s；"
          f"若要跑 {len(model_names)} 模型 × 第{args.games*2}局/模型 … 依此估算。")


if __name__ == "__main__":
    main()
