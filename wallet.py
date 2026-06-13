import sys
import random
import os
import json
import requests
import time
from threading import Lock, Event
from mnemonic import Mnemonic
from bit import Key
from eth_account import Account
from tronpy import Tron
from tronpy.keys import PrivateKey
from PyQt6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QTextEdit, QLabel, 
                           QHBoxLayout, QPushButton, QGridLayout)
from PyQt6.QtCore import QThread, pyqtSignal
from PyQt6.QtGui import QFont

# ===================== SETTINGS =====================
NUM_THREADS = 12
CHECKED_SAVE_INTERVAL = 80
# ===================================================

# مسیرهای نسبی (در همان پوشه‌ای که برنامه اجرا می‌شود)
json_checked_path = "checked_wallets.json"
json_found_path = "found_wallets.json"
wordlist_path = "english.txt"

# اگر فایل wordlist پیدا نشد، پیام خطا بده
if not os.path.exists(wordlist_path):
    print("❌ فایل english.txt در پوشه فعلی پیدا نشد!")
    print("لطفاً فایل english.txt را کنار فایل wallet.py قرار دهید.")
    sys.exit(1)

# بارگیری والت‌های قبلی
if os.path.exists(json_checked_path):
    try:
        with open(json_checked_path, "r", encoding="utf-8") as f:
            checked_wallets = set(json.load(f))
    except:
        checked_wallets = set()
else:
    checked_wallets = set()

checked_lock = Lock()
save_counter = 0
pause_event = Event()
pause_event.set()

tron_client = Tron()

def check_btc_balance(address):
    try:
        r = requests.get(f"https://blockstream.info/api/address/{address}", timeout=6)
        if r.status_code == 200:
            return r.json()["chain_stats"]["funded_txo_sum"] / 100000000
    except:
        pass
    return 0

def check_eth_balance(address):
    try:
        r = requests.get(f"https://eth.blockscout.com/api/v2/addresses/{address}", timeout=6)
        if r.status_code == 200:
            return int(r.json().get("coin_balance", 0)) / 10**18
    except:
        pass
    return 0

def check_trx_balance(address):
    try:
        account = tron_client.get_account(address)
        return account.get("balance", 0) / 1000000
    except:
        pass
    return 0

class WalletCheckerThread(QThread):
    all_signal = pyqtSignal(str)
    found_signal = pyqtSignal(str)
    stats_signal = pyqtSignal(int, float, float, float)

    def __init__(self, thread_id):
        super().__init__()
        self.thread_id = thread_id
        self._is_running = True
        self.mnemo = Mnemonic("english")

    def run(self):
        global save_counter
        while self._is_running:
            pause_event.wait()

            mnemonic = self.mnemo.generate(strength=random.choice([128, 256]))

            with checked_lock:
                if mnemonic in checked_wallets:
                    continue
                checked_wallets.add(mnemonic)

            seed = self.mnemo.to_seed(mnemonic)

            # Bitcoin
            btc_key = Key.from_bytes(seed[:32])
            btc_addr = btc_key.address
            btc_bal = check_btc_balance(btc_addr)

            # Ethereum
            Account.enable_unaudited_hdwallet_features()
            eth_acct = Account.from_mnemonic(mnemonic)
            eth_addr = eth_acct.address
            eth_bal = check_eth_balance(eth_addr)

            # Tron
            try:
                priv = PrivateKey(bytes(seed[:32]))
                trx_addr = priv.public_key.to_base58check_address()
                trx_bal = check_trx_balance(trx_addr)
            except:
                trx_addr = "ERROR"
                trx_bal = 0

            self.stats_signal.emit(1, btc_bal, eth_bal, trx_bal)

            all_text = f"Mnemonic: {mnemonic}\n" \
                       f"BTC  → {btc_addr} | {btc_bal:.6f}\n" \
                       f"ETH  → {eth_addr} | {eth_bal:.6f}\n" \
                       f"TRX  → {trx_addr} | {trx_bal:.4f}\n" + "─" * 90 + "\n"
            self.all_signal.emit(all_text)

            if btc_bal > 0 or eth_bal > 0 or trx_bal > 0:
                found_text = f"🚨 FOUND BALANCE! 🚨\nMnemonic: {mnemonic}\n"
                if btc_bal > 0: found_text += f"BTC: {btc_addr} → {btc_bal:.8f} BTC\n"
                if eth_bal > 0: found_text += f"ETH: {eth_addr} → {eth_bal:.6f} ETH\n"
                if trx_bal > 0: found_text += f"TRX: {trx_addr} → {trx_bal:.4f} TRX\n"
                found_text += "=" * 90 + "\n"
                self.found_signal.emit(found_text)

                # ذخیره والت پیدا شده
                try:
                    data = []
                    if os.path.exists(json_found_path):
                        with open(json_found_path, "r", encoding="utf-8") as f:
                            data = json.load(f)
                    data.append({
                        "mnemonic": mnemonic,
                        "btc": {"addr": btc_addr, "bal": btc_bal},
                        "eth": {"addr": eth_addr, "bal": eth_bal},
                        "trx": {"addr": trx_addr, "bal": trx_bal},
                        "time": time.strftime("%Y-%m-%d %H:%M:%S")
                    })
                    with open(json_found_path, "w", encoding="utf-8") as f:
                        json.dump(data, f, indent=4, ensure_ascii=False)
                except:
                    pass

            with checked_lock:
                save_counter += 1
                if save_counter >= CHECKED_SAVE_INTERVAL:
                    save_counter = 0
                    try:
                        with open(json_checked_path, "w", encoding="utf-8") as f:
                            json.dump(list(checked_wallets), f, indent=4)
                    except:
                        pass

            time.sleep(0.035)

    def stop(self):
        self._is_running = False

class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("MULTI COIN WALLET CHECKER - BTC | ETH | TRX")
        self.setGeometry(50, 50, 1280, 820)
        
        self.setStyleSheet("""
            QWidget { background-color: white; color: black; }
            QTextEdit, QLabel, QPushButton { color: black; background-color: white; }
            QTextEdit { border: 1px solid #cccccc; }
        """)

        main_layout = QVBoxLayout()
        main_layout.setSpacing(8)

        # Top Bar
        top = QHBoxLayout()
        self.btn_start = QPushButton("▶ START")
        self.btn_pause = QPushButton("⏸ PAUSE")
        self.btn_stop = QPushButton("⏹ STOP ALL")
        
        for btn in (self.btn_start, self.btn_pause, self.btn_stop):
            btn.setMinimumHeight(45)
            top.addWidget(btn)

        self.status = QLabel("READY")
        self.status.setStyleSheet("font-weight: bold; color: black;")
        top.addWidget(self.status)
        top.addStretch()

        self.total_checked_lbl = QLabel("Checked: 0")
        self.speed_lbl = QLabel("Speed: 0/min")
        self.found_count_lbl = QLabel("Found: 0")
        
        for lbl in (self.total_checked_lbl, self.speed_lbl, self.found_count_lbl):
            lbl.setStyleSheet("font-weight: bold; padding: 5px; border: 1px solid #ddd; color: black;")
            top.addWidget(lbl)

        main_layout.addLayout(top)

        # Stats Grid
        stats_grid = QGridLayout()
        self.btc_total = QLabel("BTC Total: 0.000000")
        self.eth_total = QLabel("ETH Total: 0.000000")
        self.trx_total = QLabel("TRX Total: 0.000000")
        self.threads_active = QLabel(f"Threads: {NUM_THREADS}")

        for i, lbl in enumerate([self.btc_total, self.eth_total, self.trx_total, self.threads_active]):
            lbl.setStyleSheet("background-color: #f8f8f8; padding: 8px; font-weight: bold; color: black; border: 1px solid #ddd;")
            stats_grid.addWidget(lbl, 0, i)

        main_layout.addLayout(stats_grid)

        # Content
        content = QHBoxLayout()
        left = QVBoxLayout()
        left.addWidget(QLabel("📋 ALL CHECKED WALLETS (Live)"))
        self.text_all = QTextEdit()
        self.text_all.setReadOnly(True)
        self.text_all.setFont(QFont("Consolas", 10))
        left.addWidget(self.text_all)
        content.addLayout(left, 2)

        right = QVBoxLayout()
        right.addWidget(QLabel("💰 FOUND WALLETS WITH BALANCE"))
        self.text_found = QTextEdit()
        self.text_found.setReadOnly(True)
        self.text_found.setFont(QFont("Consolas", 11))
        self.text_found.setStyleSheet("background-color: white; color: black; border: 2px solid #00aa00;")
        right.addWidget(self.text_found)
        content.addLayout(right, 1)

        main_layout.addLayout(content)
        self.setLayout(main_layout)

        self.btn_start.clicked.connect(self.start_search)
        self.btn_pause.clicked.connect(self.toggle_pause)
        self.btn_stop.clicked.connect(self.stop_search)

        self.threads = []
        self.is_paused = False
        self.start_time = None
        self.total_checked = 0
        self.found_count = 0
        self.btc_sum = self.eth_sum = self.trx_sum = 0.0

        self.start_search()

    def start_search(self):
        if not self.threads:
            self.start_time = time.time()
            for i in range(NUM_THREADS):
                t = WalletCheckerThread(i+1)
                t.all_signal.connect(self.text_all.append)
                t.found_signal.connect(self.on_found)
                t.stats_signal.connect(self.update_live_stats)
                t.start()
                self.threads.append(t)

        self.btn_start.setEnabled(False)
        self.btn_pause.setEnabled(True)
        self.btn_stop.setEnabled(True)
        self.status.setText("RUNNING")

    def on_found(self, text):
        self.text_found.append(text)
        self.found_count += 1
        self.found_count_lbl.setText(f"Found: {self.found_count}")

    def update_live_stats(self, count, btc, eth, trx):
        self.total_checked += count
        self.btc_sum += btc
        self.eth_sum += eth
        self.trx_sum += trx

        if self.start_time and self.total_checked % 4 == 0:
            elapsed = time.time() - self.start_time
            speed = int(self.total_checked * 60 / elapsed) if elapsed > 3 else 0
            self.speed_lbl.setText(f"Speed: {speed}/min")
            self.total_checked_lbl.setText(f"Checked: {self.total_checked:,}")

        self.btc_total.setText(f"BTC Total: {self.btc_sum:.6f}")
        self.eth_total.setText(f"ETH Total: {self.eth_sum:.6f}")
        self.trx_total.setText(f"TRX Total: {self.trx_sum:.4f}")

    def toggle_pause(self):
        if self.is_paused:
            pause_event.set()
            self.btn_pause.setText("⏸ PAUSE")
            self.status.setText("RUNNING")
        else:
            pause_event.clear()
            self.btn_pause.setText("▶ RESUME")
            self.status.setText("PAUSED")
        self.is_paused = not self.is_paused

    def stop_search(self):
        for t in self.threads:
            t.stop()
        pause_event.set()
        self.btn_pause.setEnabled(False)
        self.btn_stop.setEnabled(False)
        self.status.setText("STOPPED")

    def closeEvent(self, event):
        try:
            with open(json_checked_path, "w", encoding="utf-8") as f:
                json.dump(list(checked_wallets), f, indent=4)
        except:
            pass
        self.stop_search()
        event.accept()

if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())