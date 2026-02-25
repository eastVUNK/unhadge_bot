import requests
import time
import os
import sys
import re
import threading
from datetime import datetime, timezone

# --- CONFIG ---
API_KEY = ""
BASE_URL = "https://api.unhedged.gg/api/v1"
ORDERED_TOKENS = ["BTC", "ETH", "SOL", "CANTON"]
TARGET_MAP = {
    "BTC": ["BTC", "BITCOIN"],
    "ETH": ["ETH", "ETHEREUM"],
    "SOL": ["SOL", "SOLANA"],
    "CANTON": ["CANTON", "CC"]
}

found_data = {}
last_sync = 0
is_running = True
input_lock = threading.Lock()

def get_headers():
    return {
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json",
        "Origin": "https://unhedged.gg",
        "Referer": "https://unhedged.gg/"
    }

def extract_target_info(question):
    # FIX BTC: Mencari angka harga ribuan dan abaikan angka jam (18:00)
    # Mencari pola angka yang memiliki koma atau titik desimal (harga)
    prices = re.findall(r'\$?[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?|\$[0-9]+(?:\.[0-9]+)?', question)
    
    # Jika tidak ketemu pola ribuan, cari angka biasa yang bukan bagian dari jam
    if not prices:
        prices = re.findall(r'(?<![:\d])\b\d{4,}\b(?!\d|:)', question)

    target = prices[0] if prices else "N/A"
    condition = "BELOW" if "below" in question.lower() else "ABOVE"
    return target, condition

def fetch_active_markets():
    url = f"{BASE_URL}/markets?limit=100&status=ACTIVE&orderBy=endTime&orderDirection=asc"
    try:
        r = requests.get(url, headers=get_headers(), timeout=5)
        return r.json().get("markets", []) if r.status_code == 200 else []
    except: return []

def parse_market_data(market):
    stats = market.get("outcomeStats", [])
    outcomes = market.get("outcomes", [])
    
    # FIX PERCENTAGE: Paksa float dan ambil dari totalAmount atau totalBets
    total_bets = sum(float(s.get("totalBets", 0)) for s in stats)
    
    q = market.get("question", "")
    target, cond = extract_target_info(q)
    
    data = {"id": market.get("id"), "end_time": market.get("endTime"), 
            "target": f"{target} ({cond})", "question": q, "stats": {}}
    for s in stats:
        idx = s.get("outcomeIndex")
        bets = float(s.get("totalBets", 0))
        label = next((o["label"].lower() for o in outcomes if o.get("index") == idx), "unknown")
        pct = (bets / total_bets * 100) if total_bets > 0 else 0.0
        data["stats"][label] = {"index": idx, "pct": pct, "bets": int(bets)}
    return data

def update_monitor():
    global found_data, last_sync, is_running
    while is_running:
        current_ts = time.time()
        if current_ts - last_sync >= 10:
            markets = fetch_active_markets()
            new_data = {}
            for m in markets:
                q_up = m.get("question", "").upper()
                for token, keywords in TARGET_MAP.items():
                    if any(kw in q_up for kw in keywords):
                        if token not in new_data:
                            new_data[token] = parse_market_data(m)
            found_data = new_data
            last_sync = current_ts

        if input_lock.locked():
            time.sleep(1)
            continue

        os.system('cls' if os.name == 'nt' else 'clear')
        print(f"╔══════════╦══════════════════════╦══════════════╦══════════════╦══════════════╦═══════╗")
        print(f"║  TOKEN   ║    TARGET (COND)     ║    YES %     ║     NO %     ║  SISA WAKTU  ║ BETS  ║")
        print(f"╠══════════╬══════════════════════╬══════════════╬══════════════╬══════════════╬═══════╣")
        for token in ORDERED_TOKENS:
            if token in found_data:
                d = found_data[token]
                y, n = d["stats"].get("yes", {}).get("pct", 0.0), d["stats"].get("no", {}).get("pct", 0.0)
                tb = sum(s.get("bets", 0) for s in d["stats"].values() if isinstance(s, dict))
                try:
                    end_dt = datetime.fromisoformat(d["end_time"].replace("Z", "+00:00"))
                    rem = str(end_dt - datetime.now(timezone.utc)).split(".")[0]
                except: rem = "--:--:--"
                print(f"║ {token:<8} ║ {d['target']:<20} ║ {y:>10.1f}% ║ {n:>10.1f}% ║ {rem:>12} ║ {tb:>5} ║")
            else:
                print(f"║ {token:<8} ║ {'-':<20} ║ {'-':>11} ║ {'-':>11} ║ {'Offline':>12} ║ {'-':>5} ║")
        print(f"╚══════════╩══════════════════════╩══════════════╩══════════════╩══════════════╩═══════╝")
        print(f" [ MONITOR ]: Timer Aktif | Refresh Data Otomatis | Vote Berurutan Langsung")
        print("─" * 88)
        time.sleep(1)

def main():
    global is_running
    threading.Thread(target=update_monitor, daemon=True).start()

    try:
        while is_running:
            if not found_data:
                time.sleep(2)
                continue

            for token in ORDERED_TOKENS:
                if token in found_data:
                    d = found_data[token]
                    with input_lock:
                        print(f"\r >> VOTE {token}: {d['question']}")
                        choice = input(f"    Pilih (y/n/skip): ").strip().lower()
                    
                    if choice == 'q': 
                        is_running = False
                        return

                    side = "yes" if choice == 'y' else "no" if choice == 'n' else None
                    if side:
                        payload = {"marketId": d["id"], "outcomeIndex": d["stats"][side]["index"], "amount": 5}
                        r = requests.post(f"{BASE_URL}/bets", headers=get_headers(), json=payload)
                        print(f"    Hasil: {'✅ BERHASIL' if r.status_code in [200, 201] else '❌ GAGAL'}")
            
            print("\n[ Putaran Selesai. Menunggu update data baru... ]")
            time.sleep(10)
    except KeyboardInterrupt: is_running = False

if __name__ == "__main__":
    main()
