import sys
sys.path.insert(0, ".")  # 使 'gobang' 可导入（在 GoBang-new 目录下运行）

from gobang.core import Game, Position, Player, PlayerType, RuleMode, Stone
from gobang.pattern_engine import ForbiddenDetector


def make_board_game(rule_mode):
    """创建一个空局，双方为 HUMAN，给定规则模式。"""
    return Game(
        board_size=15,
        rule_mode=rule_mode,
        black_player=Player(Stone.BLACK, PlayerType.HUMAN),
        white_player=Player(Stone.WHITE, PlayerType.HUMAN),
    )


def place_black(g, coords_row_col):
    for (r, c) in coords_row_col:
        g.board.place_stone(Position(r, c), Stone.BLACK)


def show(name, allowed, forbidden_expected):
    status = "OK" if (allowed != forbidden_expected) else "FAIL"
    print(f"  [{status}] {name}: allowed={allowed} (期望 forbidden={forbidden_expected})")


print("=== 1) 三三禁手（renju 应拒绝，free_style 应放行）===")
# 黑在 (7,7) 落子后：横向 (7,7)(7,8)(7,9) 活三 + 纵向 (6,7)(7,7)(8,7) 活三
g = make_board_game(RuleMode.RENJU)
place_black(g, [(7, 8), (7, 9), (6, 7), (8, 7)])
ok, msg = g.make_move(Position(7, 7))
show("renju 三三", ok, True)
print("     message =", msg)

g = make_board_game(RuleMode.FREE_STYLE)
place_black(g, [(7, 8), (7, 9), (6, 7), (8, 7)])
ok, msg = g.make_move(Position(7, 7))
show("free_style 三三", ok, False)

print("=== 2) 四四禁手（renju 应拒绝）===")
# 黑在 (7,7)：横向 (7,6)(7,7)(7,8)(7,9) 四 + 纵向 (5,7)(6,7)(7,7)(8,7) 四
g = make_board_game(RuleMode.RENJU)
place_black(g, [(7, 6), (7, 8), (7, 9), (5, 7), (6, 7), (8, 7)])
ok, _ = g.make_move(Position(7, 7))
show("renju 四四", ok, True)

print("=== 3) 长连禁手（renju 应拒绝）===")
# 黑已有 (7,7)..(7,11) 五连，再在 (7,6) 落子则成六连
g = make_board_game(RuleMode.RENJU)
place_black(g, [(7, 7), (7, 8), (7, 9), (7, 10), (7, 11)])
ok, _ = g.make_move(Position(7, 6))
show("renju 长连(六连)", ok, True)

print("=== 4) 白方不受禁手限制 ===")
g = make_board_game(RuleMode.RENJU)
place_black(g, [(7, 8), (7, 9), (6, 7), (8, 7)])  # 双活三形状（黑子）
det = ForbiddenDetector(g.board)
print(f"  ForbiddenDetector.is_forbidden(pos, BLACK) = {det.is_forbidden(Position(7, 7), Stone.BLACK)} "
      f"(期望 True)")
print(f"  ForbiddenDetector.is_forbidden(pos, WHITE) = {det.is_forbidden(Position(7, 7), Stone.WHITE)} "
      f"(期望 False)")

print("\n全部测试完成。")
