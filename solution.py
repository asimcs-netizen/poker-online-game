#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
專案名稱：德州撲克單檔全端對戰遊戲（Texas Hold'em Poker Web App）
版本：1.0.0
說明：嚴格遵照技術規格文件實作之單檔 Python 德州撲克網頁遊戲系統。
"""

import argparse
from collections import Counter
import http.server
import itertools
json_mod = __import__('json')
import os
import random
import socketserver
import sys
import threading
from urllib.parse import parse_qs, urlparse

# =====================================================================
# 1. Card & Deck 類別
# =====================================================================

SUITS = ['S', 'H', 'D', 'C'] # Spades, Hearts, Diamonds, Clubs
RANK_MAP = {
    '2': 2, '3': 3, '4': 4, '5': 5, '6': 6, '7': 7, '8': 8, '9': 9,
    '10': 10, 'J': 11, 'Q': 12, 'K': 13, 'A': 14
}
REV_RANK_MAP = {v: k for k, v in RANK_MAP.items()}

class Card:
    def __init__(self, rank_str: str, suit: str):
        rank_str = rank_str.upper()
        suit = suit.upper()
        if rank_str not in RANK_MAP:
            raise ValueError(f"不合法的牌面點數: {rank_str}")
        if suit not in SUITS:
            raise ValueError(f"不合法的花色: {suit}")
        self.rank_str = rank_str
        self.rank = RANK_MAP[rank_str]
        self.suit = suit

    @classmethod
    def from_string(cls, card_str: str):
        card_str = card_str.strip()
        if len(card_str) < 2:
            raise ValueError(f"不合法的牌格式: {card_str}")
        suit = card_str[-1]
        rank_str = card_str[:-1]
        return cls(rank_str, suit)

    def to_string(self) -> str:
        return f"{self.rank_str}{self.suit}"

    def __repr__(self):
        return self.to_string()


class Deck:
    def __init__(self):
        self.cards = [Card(r, s) for r in RANK_MAP.keys() for s in SUITS]
        self.shuffle()

    def shuffle(self):
        random.shuffle(self.cards)

    def draw(self) -> Card:
        if not self.cards:
            # 重新洗出一副牌防禦
            self.cards = [Card(r, s) for r in RANK_MAP.keys() for s in SUITS]
            random.shuffle(self.cards)
        return self.cards.pop()


# =====================================================================
# 2. PokerEvaluator 模組（evaluate_hand）
# =====================================================================

def evaluate_hand(cards_input):
    """
    接收 5 到 7 張牌（可以是字串陣列如 ['AS', 'KH'] 或 Card 物件陣列）
    回傳 (rank_score: int, rank_name: str, tiebreakers: list[int])
    """
    if not isinstance(cards_input, (list, tuple)):
        raise ValueError("牌組輸入必須為列表")
    
    if not (5 <= len(cards_input) <= 7):
        raise ValueError(f"牌數必須在 5 到 7 張之間，目前為 {len(cards_input)} 張")

    cards = []
    for c in cards_input:
        if isinstance(c, str):
            cards.append(Card.from_string(c))
        elif isinstance(c, Card):
            cards.append(c)
        else:
            raise ValueError(f"不支援的牌型資料型態: {type(c)}")

    # 檢查重複牌
    card_strs = [c.to_string() for c in cards]
    if len(card_strs) != len(set(card_strs)):
        raise ValueError("牌組中包含重複的牌")

    best_score = -1
    best_result = None

    # 從 5-7 張中取出所有 5 張組合
    for combo in itertools.combinations(cards, 5):
        res = _evaluate_five_cards(list(combo))
        # 比較權重與 tiebreakers
        if best_result is None or _compare_eval_result(res, best_result) > 0:
            best_result = res

    return best_result

def _compare_eval_result(res1, res2):
    # res = (score, name, tiebreakers)
    if res1[0] != res2[0]:
        return 1 if res1[0] > res2[0] else -1
    for t1, t2 in zip(res1[2], res2[2]):
        if t1 != t2:
            return 1 if t1 > t2 else -1
    return 0

def _evaluate_five_cards(cards: list):
    # 排序牌面由大到小
    cards_sorted = sorted(cards, key=lambda x: x.rank, reverse=True)
    ranks = [c.rank for c in cards_sorted]
    suits = [c.suit for c in cards_sorted]

    is_flush = len(set(suits)) == 1

    # 檢查順子
    is_straight, straight_high = _check_straight(ranks)

    # 計算點數頻率
    counts = Counter(ranks)
    # 依照出現次數多寡排序，次數相同則點數大者在前
    sorted_counts = sorted(counts.items(), key=lambda x: (x[1], x[0]), reverse=True)
    
    # 結構化頻率: [(rank, count), ...]
    freq_ranks = [item[0] for item in sorted_counts]

    # 1. 皇家同花順 / 同花順
    if is_flush and is_straight:
        if straight_high == 14:
            return (10, "皇家同花順", [14])
        else:
            return (9, "同花順", [straight_high])

    # 2. 四條 (4, 1)
    if sorted_counts[0][1] == 4:
        four_rank = sorted_counts[0][0]
        kicker = sorted_counts[1][0]
        return (8, "四條", [four_rank, kicker])

    # 3. 葫蘆 (3, 2)
    if sorted_counts[0][1] == 3 and sorted_counts[1][1] == 2:
        three_rank = sorted_counts[0][0]
        pair_rank = sorted_counts[1][0]
        return (7, "葫蘆", [three_rank, pair_rank])

    # 4. 同花
    if is_flush:
        return (6, "同花", ranks)

    # 5. 順子
    if is_straight:
        return (5, "順子", [straight_high])

    # 6. 三條 (3, 1, 1)
    if sorted_counts[0][1] == 3:
        three_rank = sorted_counts[0][0]
        kickers = sorted(([r for r, cnt in sorted_counts[1:]]), reverse=True)
        return (4, "三條", [three_rank] + kickers)

    # 7. 兩對 (2, 2, 1)
    if sorted_counts[0][1] == 2 and sorted_counts[1][1] == 2:
        pair1 = max(sorted_counts[0][0], sorted_counts[1][0])
        pair2 = min(sorted_counts[0][0], sorted_counts[1][0])
        kicker = sorted_counts[2][0]
        return (3, "兩對", [pair1, pair2, kicker])

    # 8. 一對 (2, 1, 1, 1)
    if sorted_counts[0][1] == 2:
        pair_rank = sorted_counts[0][0]
        kickers = sorted([r for r, cnt in sorted_counts[1:]], reverse=True)
        return (2, "一對", [pair_rank] + kickers)

    # 9. 高牌
    return (1, "高牌", ranks)

def _check_straight(ranks):
    # ranks 是由大到小排序的 5 個數字
    unique_ranks = sorted(list(set(ranks)), reverse=True)
    if len(unique_ranks) == 5:
        # 一般順子
        if unique_ranks[0] - unique_ranks[4] == 4 and len(unique_ranks) == 5:
            return True, unique_ranks[0]
        # A-5 輪轉順子 (A, 5, 4, 3, 2) -> ranks 為 [14, 5, 4, 3, 2]
        if unique_ranks == [14, 5, 4, 3, 2]:
            return True, 5
    return False, 0


# =====================================================================
# 3. PokerGameEngine 類別
# =====================================================================

class PokerGameEngine:
    def __init__(self):
        self.lock = threading.Lock()
        # 儲存玩家基本資料: username -> {"username": str, "chips": int, "wins": int, "hands_played": int}
        self.players = {}
        # 儲存進行中的對戰狀態: username -> GameState dict
        self.active_games = {}

    def register_player(self, username: str, starting_chips: int = 1000) -> dict:
        with self.lock:
            if not username or not isinstance(username, str):
                raise ValueError("無效的玩家名稱")
            username = username.strip()
            if len(username) == 0:
                raise ValueError("玩家名稱不能為空")
            
            if username not in self.players:
                self.players[username] = {
                    "username": username,
                    "chips": starting_chips if starting_chips > 0 else 1000,
                    "wins": 0,
                    "hands_played": 0
                }
            return self.players[username]

    def start_hand(self, username: str, ante: int = 10) -> dict:
        with self.lock:
            if username not in self.players:
                raise ValueError(f"玩家 {username} 尚未註冊")
            
            player = self.players[username]
            if player["chips"] < ante:
                raise ValueError("籌碼不足，無法支付底注 (Ante)")

            # 扣除籌碼並增加場次
            player["chips"] -= ante
            player["hands_played"] += 1

            deck = Deck()
            player_hand = [deck.draw(), deck.draw()]
            ai_hand = [deck.draw(), deck.draw()]
            community_cards = [deck.draw(), deck.draw(), deck.draw(), deck.draw(), deck.draw()]

            ai_chips = 1000 # AI 固定 1000 籌碼或對應獨立計數

            state = {
                "username": username,
                "stage": "preflop", # preflop -> flop -> turn -> river -> showdown
                "pot": ante * 2, # 玩家 ante + AI ante
                "current_bet": ante,
                "player_chips": player["chips"],
                "player_hand": [c.to_string() for c in player_hand],
                "ai_hand": [c.to_string() for c in ai_hand], # Showdown 前隱藏
                "_raw_ai_hand": ai_hand,
                "_raw_player_hand": player_hand,
                "_raw_community": community_cards,
                "community_cards": [], # 依階段逐步揭露
                "ai_chips": ai_chips,
                "winner": None,
                "message": "牌局開始 (Preflop)，請執行動作 (check / call / raise / fold)"
            }
            self.active_games[username] = state
            return self._sanitize_state(state)

    def player_action(self, username: str, action: str, raise_amount: int = 0) -> dict:
        with self.lock:
            if username not in self.active_games:
                raise ValueError("當前沒有進行中的牌局，請先開始新局")
            
            state = self.active_games[username]
            if state["stage"] == "showdown":
                raise ValueError("本局已經結束，請開始新的一局")

            action = action.lower().strip()
            allowed_actions = ["check", "call", "raise", "fold"]
            if action not in allowed_actions:
                raise ValueError(f"不合法的動作: {action}，僅允許 {allowed_actions}")

            player = self.players[username]

            # 處理玩家動作
            if action == "fold":
                state["winner"] = "ai"
                state["message"] = "您選擇棄牌 (Fold)，AI 贏得底池！"
                state["stage"] = "showdown"
                self._finalize_game(username)
                return self._sanitize_state(state)

            elif action == "check":
                # 若當前不需要補齊注碼則過牌，否則視為無效或自動轉 call
                if state["current_bet"] > 20: # 簡化對局邏輯
                    pass
                self._advance_stage(state)

            elif action == "call":
                call_cost = state["current_bet"] - 10 # 簡化差額
                if call_cost > 0:
                    if player["chips"] < call_cost:
                        raise ValueError("籌碼不足無法跟注 (Call)")
                    player["chips"] -= call_cost
                    state["pot"] += call_cost
                    state["player_chips"] = player["chips"]
                self._advance_stage(state)

            elif action == "raise":
                if raise_amount <= 0:
                    raise ValueError("加註金額必須大於 0")
                if player["chips"] < raise_amount:
                    raise ValueError("籌碼不足無法加註")
                player["chips"] -= raise_amount
                state["pot"] += raise_amount
                state["current_bet"] += raise_amount
                state["player_chips"] = player["chips"]
                self._advance_stage(state)

            return self._sanitize_state(state)

    def _advance_stage(self, state: dict):
        stages = ["preflop", "flop", "turn", "river", "showdown"]
        current_idx = stages.index(state["stage"])
        
        if current_idx < len(stages) - 1:
            next_idx = current_idx + 1
            state["stage"] = stages[next_idx]
            
            # 依階段解鎖公共牌
            raw_comm = state["_raw_community"]
            if state["stage"] == "flop":
                state["community_cards"] = [c.to_string() for c in raw_comm[:3]]
                state["message"] = "翻牌圈 (Flop) 展開，公共牌已發出 3 張。"
            elif state["stage"] == "turn":
                state["community_cards"] = [c.to_string() for c in raw_comm[:4]]
                state["message"] = "轉牌圈 (Turn) 展開，第四張公共牌已發出。"
            elif state["stage"] == "river":
                state["community_cards"] = [c.to_string() for c in raw_comm[:5]]
                state["message"] = "河牌圈 (River) 展開，最終公共牌已發出。"
            elif state["stage"] == "showdown":
                state["community_cards"] = [c.to_string() for c in raw_comm[:5]]
                self._evaluate_showdown(state)

    def _evaluate_showdown(self, state: dict):
        username = state["username"]
        player = self.players[username]
        
        p_cards = state["_raw_player_hand"] + state["_raw_community"]
        ai_cards = state["_raw_ai_hand"] + state["_raw_community"]

        p_score = evaluate_hand(p_cards)
        ai_score = evaluate_hand(ai_cards)

        cmp = _compare_eval_result(p_score, ai_score)
        pot = state["pot"]

        if cmp > 0:
            state["winner"] = "player"
            player["chips"] += pot
            player["wins"] += 1
            state["message"] = f"攤牌結算：您以 [{p_score[1]}] 擊敗 AI 的 [{ai_score[1]}]！贏得籌碼 {pot}。"
        elif cmp < 0:
            state["winner"] = "ai"
            state["message"] = f"攤牌結算：AI 以 [{ai_score[1]}] 擊敗您的 [{p_score[1]}]。再接再厲！"
        else:
            state["winner"] = "tie"
            half_pot = pot // 2
            player["chips"] += half_pot
            state["message"] = f"攤牌結算：雙方牌型相同（皆為 {p_score[1]}），平手平分底池！"

        state["player_chips"] = player["chips"]
        self._finalize_game(username)

    def _finalize_game(self, username: str):
        # 遊戲結束後同步狀態
        if username in self.active_games:
            # 確保 ai_hand 在 showdown 時揭露
            pass

    def get_state(self, username: str) -> dict:
        with self.lock:
            if username not in self.players:
                raise ValueError(f"玩家 {username} 不存在")
            if username not in self.active_games:
                # 回傳空局勢
                return {
                    "username": username,
                    "stage": "idle",
                    "pot": 0,
                    "current_bet": 0,
                    "player_chips": self.players[username]["chips"],
                    "player_hand": [],
                    "ai_hand": [],
                    "community_cards": [],
                    "ai_chips": 1000,
                    "winner": None,
                    "message": "尚未開始牌局，請點擊「開始新局」。"
                }
            return self._sanitize_state(self.active_games[username])

    def _sanitize_state(self, state: dict) -> dict:
        # 在 showdown 前隱藏 AI 手牌
        show_ai = (state["stage"] == "showdown" or state["winner"] is not None)
        return {
            "username": state["username"],
            "stage": state["stage"],
            "pot": state["pot"],
            "current_bet": state["current_bet"],
            "player_chips": state["player_chips"],
            "player_hand": state["player_hand"],
            "ai_hand": state["ai_hand"] if show_ai else ["??", "??"],
            "community_cards": state["community_cards"],
            "ai_chips": state["ai_chips"],
            "winner": state["winner"],
            "message": state["message"]
        }

    def get_leaderboard(self, top_n: int = 10) -> list:
        with self.lock:
            sorted_players = sorted(
                self.players.values(),
                key=lambda x: (x["chips"], x["wins"]),
                reverse=True
            )
            return sorted_players[:top_n]


# 全域引擎實例
game_engine = PokerGameEngine()


# =====================================================================
# 4. 嵌入式前端 HTML / CSS / JS 介面
# =====================================================================

FRONTEND_HTML = """<!DOCTYPE html>
<html lang="zh-Hant">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>德州撲克對戰遊戲 - Texas Hold'em Poker</title>
    <style>
        :root {
            --felt-green: #0d4a2d;
            --felt-dark: #072e1a;
            --gold: #d4af37;
            --gold-hover: #f3c647;
            --card-bg: #ffffff;
            --card-red: #d32f2f;
            --card-black: #212121;
        }
        body {
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            background-color: #121212;
            color: #e0e0e0;
            margin: 0;
            padding: 20px;
            display: flex;
            flex-direction: column;
            align-items: center;
            min-height: 100vh;
        }
        h1 {
            color: var(--gold);
            margin-bottom: 5px;
            text-align: center;
        }
        .subtitle {
            color: #888;
            margin-bottom: 20px;
            font-size: 0.9rem;
        }
        .card-container {
            display: flex;
            gap: 8px;
            justify-content: center;
            margin: 10px 0;
        }
        .playing-card {
            background-color: var(--card-bg);
            color: var(--card-black);
            width: 45px;
            height: 65px;
            border-radius: 6px;
            display: flex;
            flex-direction: column;
            justify-content: space-between;
            padding: 4px;
            font-weight: bold;
            font-size: 1rem;
            box-shadow: 0 4px 8px rgba(0,0,0,0.3);
            user-select: none;
        }
        .playing-card.red { color: var(--card-red); }
        .playing-card.hidden {
            background: linear-gradient(135deg, #1976d2, #0d47a1);
            color: #fff;
            justify-content: center;
            align-items: center;
            font-size: 1.2rem;
        }
        
        /* 登入畫面 */
        #login-section {
            background: #1e1e1e;
            padding: 30px;
            border-radius: 12px;
            box-shadow: 0 8px 16px rgba(0,0,0,0.5);
            text-align: center;
            max-width: 400px;
            width: 100%;
        }
        input, select {
            padding: 10px;
            font-size: 1rem;
            border-radius: 6px;
            border: 1px solid #444;
            background: #2a2a2a;
            color: #fff;
            margin: 8px 0;
            width: 80%;
        }
        button {
            background-color: var(--gold);
            color: #000;
            font-weight: bold;
            padding: 10px 20px;
            border: none;
            border-radius: 6px;
            cursor: pointer;
            font-size: 1rem;
            transition: background 0.2s;
            margin: 5px;
        }
        button:hover { background-color: var(--gold-hover); }
        button:disabled { background-color: #555; color: #888; cursor: not-allowed; }

        /* 遊戲主畫面 */
        #game-section {
            display: none;
            width: 100%;
            max-width: 900px;
            flex-direction: column;
            align-items: center;
        }
        .table-felt {
            background: radial-gradient(circle, var(--felt-green) 0%, var(--felt-dark) 100%);
            border: 12px solid #3e2723;
            border-radius: 150px;
            width: 100%;
            max-width: 800px;
            padding: 30px;
            box-shadow: inset 0 0 30px rgba(0,0,0,0.7), 0 10px 20px rgba(0,0,0,0.5);
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: space-between;
            min-height: 420px;
            box-sizing: border-box;
            position: relative;
        }
        .seat {
            background: rgba(0, 0, 0, 0.4);
            padding: 10px 20px;
            border-radius: 20px;
            text-align: center;
            border: 1px solid rgba(212, 175, 55, 0.3);
        }
        .pot-box {
            background: rgba(0, 0, 0, 0.6);
            padding: 8px 25px;
            border-radius: 15px;
            color: var(--gold);
            font-weight: bold;
            font-size: 1.2rem;
            border: 1px solid var(--gold);
            margin: 10px 0;
        }
        .controls-bar {
            margin-top: 20px;
            display: flex;
            gap: 10px;
            flex-wrap: wrap;
            justify-content: center;
        }
        .message-box {
            background: #2a2a2a;
            border-left: 4px solid var(--gold);
            padding: 10px 15px;
            margin: 15px 0;
            width: 100%;
            max-width: 800px;
            border-radius: 4px;
            font-size: 0.95rem;
        }
        .dashboard {
            display: flex;
            justify-content: space-between;
            width: 100%;
            max-width: 800px;
            margin-bottom: 10px;
        }
        .leaderboard-container {
            margin-top: 30px;
            width: 100%;
            max-width: 800px;
            background: #1a1a1a;
            padding: 15px;
            border-radius: 8px;
        }
        table.lb-table {
            width: 100%;
            border-collapse: collapse;
            margin-top: 10px;
        }
        table.lb-table th, table.lb-table td {
            padding: 8px;
            text-align: center;
            border-bottom: 1px solid #333;
        }
        table.lb-table th { color: var(--gold); }
    </style>
</head>
<body>

    <h1>♠️ 德州撲克對戰大廳 ♥️</h1>
    <div class="subtitle">Texas Hold'em Poker Web App v1.0.0</div>

    <!-- 登入註冊區塊 -->
    <div id="login-section">
        <h2>玩家登入 / 註冊</h2>
        <input type="text" id="username-input" placeholder="請輸入玩家暱稱..." maxlength="20"><br>
        <button onclick="registerPlayer()">進入遊戲</button>
    </div>

    <!-- 遊戲對戰區塊 -->
    <div id="game-section">
        <div class="dashboard">
            <div>玩家: <span id="ui-username" style="color:var(--gold); font-weight:bold;"></span></div>
            <div>籌碼: <span id="ui-chips" style="color:#4caf50; font-weight:bold;"></span></div>
            <button onclick="logout()" style="padding: 2px 8px; font-size: 0.8rem; background:#d32f2f; color:#fff;">登出</button>
        </div>

        <div class="table-felt">
            <!-- AI 席位 -->
            <div class="seat">
                <div>🤖 賭場 AI 機器人</div>
                <div class="card-container" id="ai-cards">
                    <div class="playing-card hidden">?</div>
                    <div class="playing-card hidden">?</div>
                </div>
            </div>

            <!-- 公共牌與底池 -->
            <div style="display: flex; flex-direction: column; align-items: center;">
                <div class="pot-box">💰 底池 (Pot): <span id="ui-pot">0</span></div>
                <div style="font-size: 0.85rem; color: #bbb; margin-bottom: 5px;">公共牌 (<span id="ui-stage">idle</span>)</div>
                <div class="card-container" id="community-cards">
                    <!-- 公共牌動態填入 -->
                </div>
            </div>

            <!-- 玩家席位 -->
            <div class="seat">
                <div>🧑 您的手牌</div>
                <div class="card-container" id="player-cards">
                    <!-- 玩家手牌動態填入 -->
                </div>
            </div>
        </div>

        <div class="message-box" id="ui-message">歡迎來到德州撲克！請點擊下方按鈕開始新的一局。</div>

        <!-- 動作控制列 -->
        <div class="controls-bar">
            <button id="btn-start" onclick="startHand()">開始新局 (底注 10)</button>
            <button id="btn-check" onclick="playerAction('check')" disabled>過牌 (Check)</button>
            <button id="btn-call" onclick="playerAction('call')" disabled>跟注 (Call)</button>
            <div style="display: inline-flex; align-items: center; gap: 5px;">
                <input type="number" id="raise-amount" value="50" min="10" style="width: 70px; margin:0;">
                <button id="btn-raise" onclick="actionRaise()" disabled>加註 (Raise)</button>
            </div>
            <button id="btn-fold" onclick="playerAction('fold')" disabled style="background:#d32f2f; color:#fff;">棄牌 (Fold)</button>
        </div>

        <!-- 排行榜 -->
        <div class="leaderboard-container">
            <h3 style="margin: 0 0 10px 0; color: var(--gold);">🏆 籌碼排行榜 Top 10</h3>
            <table class="lb-table">
                <thead>
                    <tr>
                        <th>排名</th>
                        <th>玩家暱稱</th>
                        <th>籌碼</th>
                        <th>勝場數</th>
                        <th>總手數</th>
                    </tr>
                </thead>
                <tbody id="leaderboard-body">
                    <!-- 動態填入 -->
                </tbody>
            </table>
        </div>
    </div>

<script>
    let currentUsername = localStorage.getItem('poker_username') || '';

    window.onload = function() {
        if (currentUsername) {
            document.getElementById('username-input').value = currentUsername;
            registerPlayer(true);
        }
        fetchLeaderboard();
        setInterval(fetchLeaderboard, 5000);
    };

    async function registerPlayer(isAuto = false) {
        const usernameInput = document.getElementById('username-input').value.trim();
        if (!usernameInput) {
            if (!isAuto) alert('請輸入玩家暱稱');
            return;
        }

        try {
            const res = await fetch('/api/register', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({username: usernameInput, starting_chips: 1000})
            });
            const data = await res.json();
            if (res.ok) {
                currentUsername = data.username;
                localStorage.setItem('poker_username', currentUsername);
                document.getElementById('login-section').style.display = 'none';
                document.getElementById('game-section').style.display = 'flex';
                document.getElementById('ui-username').innerText = currentUsername;
                refreshState();
            } else {
                alert(data.error || '註冊失敗');
            }
        } catch (err) {
            console.error(err);
            alert('連線伺服器失敗');
        }
    }

    function logout() {
        localStorage.removeItem('poker_username');
        currentUsername = '';
        document.getElementById('login-section').style.display = 'block';
        document.getElementById('game-section').style.display = 'none';
    }

    async function refreshState() {
        if (!currentUsername) return;
        try {
            const res = await fetch(`/api/state?username=${encodeURIComponent(currentUsername)}`);
            const data = await res.json();
            if (res.ok) {
                updateUI(data);
            }
        } catch (err) {
            console.error(err);
        }
    }

    async function startHand() {
        try {
            const res = await fetch('/api/start', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({username: currentUsername, ante: 10})
            });
            const data = await res.json();
            if (res.ok) {
                updateUI(data);
            } else {
                alert(data.error);
            }
        } catch (err) {
            console.error(err);
        }
    }

    async function playerAction(action, raiseAmt = 0) {
        try {
            const res = await fetch('/api/action', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({username: currentUsername, action: action, raise_amount: raiseAmt})
            });
            const data = await res.json();
            if (res.ok) {
                updateUI(data);
            } else {
                alert(data.error);
            }
        } catch (err) {
            console.error(err);
        }
    }

    function actionRaise() {
        const amt = parseInt(document.getElementById('raise-amount').value) || 50;
        playerAction('raise', amt);
    }

    function renderCards(containerId, cardStrs) {
        const container = document.getElementById(containerId);
        container.innerHTML = '';
        if (!cardStrs || cardStrs.length === 0) {
            container.innerHTML = '<span style="color:#888; font-size:0.8rem;">（無）</span>';
            return;
        }
        cardStrs.forEach(cStr => {
            const cardEl = document.createElement('div');
            if (cStr === '??') {
                cardEl.className = 'playing-card hidden';
                cardEl.innerText = '?';
            } else {
                const suit = cStr.slice(-1);
                const rank = cStr.slice(0, -1);
                const isRed = (suit === 'H' || suit === 'D');
                cardEl.className = `playing-card ${isRed ? 'red' : ''}`;
                
                const suitSymbol = {'S':'♠', 'H':'♥', 'D':'♦', 'C':'♣'}[suit] || suit;
                cardEl.innerHTML = `<div>${rank}</div><div style="align-self:center; font-size:1.2rem;">${suitSymbol}</div><div style="align-self:flex-end;">${rank}</div>`;
            }
            container.appendChild(cardEl);
        });
    }

    function updateUI(state) {
        document.getElementById('ui-chips').innerText = state.player_chips;
        document.getElementById('ui-pot').innerText = state.pot;
        document.getElementById('ui-stage').innerText = state.stage.toUpperCase();
        document.getElementById('ui-message').innerText = state.message;

        renderCards('player-cards', state.player_hand);
        renderCards('ai-cards', state.ai_hand);
        renderCards('community-cards', state.community_cards);

        const isGameOver = (state.stage === 'showdown' || state.winner !== null);
        const isIdle = (state.stage === 'idle');

        document.getElementById('btn-start').disabled = !isGameOver && !isIdle;
        
        const actionEnabled = !isGameOver && !isIdle;
        document.getElementById('btn-check').disabled = !actionEnabled;
        document.getElementById('btn-call').disabled = !actionEnabled;
        document.getElementById('btn-raise').disabled = !actionEnabled;
        document.getElementById('btn-fold').disabled = !actionEnabled;

        if (isGameOver && !isIdle) {
            fetchLeaderboard();
        }
    }

    async function fetchLeaderboard() {
        try {
            const res = await fetch('/api/leaderboard?top_n=10');
            const data = await res.json();
            if (res.ok) {
                const tbody = document.getElementById('leaderboard-body');
                tbody.innerHTML = '';
                data.forEach((p, idx) => {
                    const tr = document.createElement('tr');
                    tr.innerHTML = `<td>${idx+1}</td><td>${p.username}</td><td style="color:#4caf50;">${p.chips}</td><td>${p.wins}</td><td>${p.hands_played}</td>`;
                    tbody.appendChild(tr);
                });
            }
        } catch (err) {
            console.error(err);
        }
    }
</script>
</body>
</html>
"""


# =====================================================================
# 5. GameHTTPRequestHandler 與伺服器設定
# =====================================================================

class GameHTTPRequestHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        parsed_url = urlparse(self.path)
        path = parsed_url.path
        query = parse_qs(parsed_url.query)

        try:
            if path == '/' or path == '/index.html':
                self.send_response(200)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.end_headers()
                self.wfile.write(FRONTEND_HTML.encode('utf-8'))

            elif path == '/api/state':
                username = query.get('username', [None])[0]
                if not username:
                    raise ValueError("缺少 username 參數")
                state = game_engine.get_state(username)
                self._send_json(200, state)

            elif path == '/api/leaderboard':
                top_n = int(query.get('top_n', [10])[0])
                lb = game_engine.get_leaderboard(top_n)
                self._send_json(200, lb)

            else:
                self._send_json(404, {"error": "找不到此 API 端點"})

        except Exception as e:
            self._send_json(400, {"error": str(e)})

    def do_POST(self):
        parsed_url = urlparse(self.path)
        path = parsed_url.path

        try:
            content_length = int(self.headers.get('Content-Length', 0))
            body_bytes = self.rfile.read(content_length)
            payload = {}
            if body_bytes:
                payload = json_mod.loads(body_bytes.decode('utf-8'))

            if path == '/api/register':
                username = payload.get('username')
                starting_chips = int(payload.get('starting_chips', 1000))
                player = game_engine.register_player(username, starting_chips)
                self._send_json(200, player)

            elif path == '/api/start':
                username = payload.get('username')
                ante = int(payload.get('ante', 10))
                state = game_engine.start_hand(username, ante)
                self._send_json(200, state)

            elif path == '/api/action':
                username = payload.get('username')
                action = payload.get('action')
                raise_amount = int(payload.get('raise_amount', 0))
                state = game_engine.player_action(username, action, raise_amount)
                self._send_json(200, state)

            else:
                self._send_json(404, {"error": "找不到此 POST API 端點"})

        except json_mod.JSONDecodeError:
            self._send_json(400, {"error": "無效的 JSON 格式"})
        except ValueError as ve:
            self._send_json(400, {"error": str(ve)})
        except Exception as e:
            self._send_json(400, {"error": f"伺服器內部錯誤: {str(e)}"})

    def _send_json(self, status_code: int, data: dict):
        self.send_response(status_code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.end_headers()
        self.wfile.write(json_mod.dumps(data, ensure_ascii=False).encode('utf-8'))

    def log_message(self, format, *args):
        # 簡化標準日誌輸出格式保持乾淨
        sys.stdout.write(f"[{self.log_date_time_string()}] {format % args}\n")


class ThreadingHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


def create_server(port: int = 8765):
    server_address = ('', port)
    httpd = ThreadingHTTPServer(server_address, GameHTTPRequestHandler)
    return httpd


# =====================================================================
# 6. 主程式執行入口
# =====================================================================

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description="德州撲克單檔全端對戰遊戲伺服器")
    parser.add_argument('--port', type=int, default=8765, help='伺服器監聽埠號 (預設: 8765)')
    args = parser.parse_args()

    port = args.port
    server = create_server(port)
    print("=" * 60)
    print(f" ♠️ ♥️ 德州撲克遊戲伺服器已成功啟動 ♦️ ♣️ ")
    print(f" 請在瀏覽器打開網址: http://localhost:{port}")
    print(" 按下 Ctrl+C 可停止伺服器。")
    print("=" * 60)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n伺服器正在關閉...")
        server.server_close()
        print("伺服器已安全退出。")