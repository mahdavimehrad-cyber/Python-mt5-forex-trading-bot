import socket
import time
from datetime import datetime

import MetaTrader5 as mt5
import numpy as np
import pandas as pd

# -------------------------------------------------------------
# Configuration
# -------------------------------------------------------------
SYMBOL = "EURUSD"
TIMEFRAME = mt5.TIMEFRAME_M15
VOLUME = 0.1  # Trading lot size
BB_PERIOD = 20  # Bollinger Bands period
BB_STD = 2.0  # Standard deviation
MAGIC_NUMBER = 123456  # Unique bot magic number


def check_internet(host="8.8.8.8", port=53, timeout=3):
    """Check internet connectivity."""
    try:
        socket.setdefaulttimeout(timeout)
        socket.socket(socket.AF_INET, socket.SOCK_STREAM).connect((host, port))
        return True
    except Exception:
        return False


def check_mt5_connection():
    """Check MetaTrader 5 trading server connection."""
    terminal_info = mt5.terminal_info()
    if terminal_info is None:
        return False
    return terminal_info.connected


def initialize_mt5():
    """Initialize the MetaTrader 5 connection."""
    if not mt5.initialize():
        print(
            f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] "
            f"MT5 Initialization Error: {mt5.last_error()}"
        )
        return False

    print(
        f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] "
        "Successfully connected to MetaTrader 5."
    )
    return True


def get_latest_data():
    """Fetch recent market data and calculate Bollinger Bands."""
    rates = mt5.copy_rates_from_pos(SYMBOL, TIMEFRAME, 0, BB_PERIOD + 10)
    if rates is None or len(rates) == 0:
        return None

    df = pd.DataFrame(rates)
    df["time"] = pd.to_datetime(df["time"], unit="s")

    df["sma"] = df["close"].rolling(window=BB_PERIOD).mean()
    df["std"] = df["close"].rolling(window=BB_PERIOD).std()
    df["upper"] = df["sma"] + (BB_STD * df["std"])
    df["lower"] = df["sma"] - (BB_STD * df["std"])
    return df


def get_open_positions():
    """Return positions for this bot and configured symbol."""
    positions = mt5.positions_get(symbol=SYMBOL)
    if positions is None:
        return []
    return [position for position in positions if position.magic == MAGIC_NUMBER]


def send_order(action_type):
    """Send a market buy or sell order."""
    tick = mt5.symbol_info_tick(SYMBOL)
    if tick is None:
        return

    price = tick.ask if action_type == mt5.ORDER_TYPE_BUY else tick.bid

    request = {
        "action": mt5.TRADE_ACTION_DEAL,
        "symbol": SYMBOL,
        "volume": VOLUME,
        "type": action_type,
        "price": price,
        "deviation": 20,
        "magic": MAGIC_NUMBER,
        "comment": "Bollinger_Bot_Live",
        "type_time": mt5.ORDER_TIME_GTC,
        "type_filling": mt5.ORDER_FILLING_IOC,
    }

    result = mt5.order_send(request)
    if result is None:
        print(
            f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] "
            f"Order submission failed: {mt5.last_error()}"
        )
        return

    if result.retcode != mt5.TRADE_RETCODE_DONE:
        print(
            f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] "
            f"Order Execution Error: {result.comment}"
        )
    else:
        order_str = "BUY" if action_type == mt5.ORDER_TYPE_BUY else "SELL"
        print(
            f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] "
            f"Position Opened Successfully: {order_str}"
        )


def close_position(position):
    """Close an existing position opened by this bot."""
    tick = mt5.symbol_info_tick(SYMBOL)
    if tick is None:
        return

    price = tick.bid if position.type == mt5.ORDER_TYPE_BUY else tick.ask

    request = {
        "action": mt5.TRADE_ACTION_DEAL,
        "symbol": SYMBOL,
        "volume": position.volume,
        "type": (
            mt5.ORDER_TYPE_SELL
            if position.type == mt5.ORDER_TYPE_BUY
            else mt5.ORDER_TYPE_BUY
        ),
        "position": position.ticket,
        "price": price,
        "deviation": 20,
        "magic": MAGIC_NUMBER,
        "comment": "Close_Bollinger_Bot",
        "type_time": mt5.ORDER_TIME_GTC,
        "type_filling": mt5.ORDER_FILLING_IOC,
    }

    result = mt5.order_send(request)
    if result is None:
        print(
            f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] "
            f"Position close request failed: {mt5.last_error()}"
        )
    elif result.retcode == mt5.TRADE_RETCODE_DONE:
        print(
            f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] "
            "Position Closed Successfully."
        )
    else:
        print(
            f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] "
            f"Position Close Error: {result.comment}"
        )


def run_bot():
    """Run the trading bot until interrupted."""
    if not initialize_mt5():
        return

    print(
        f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] "
        "Bot initialized and monitoring the market..."
    )

    last_candle_time = None
    last_status_time = time.time()
    was_disconnected = False

    while True:
        try:
            # 1. Check internet and MetaTrader 5 connection status.
            is_net_ok = check_internet()
            is_mt5_ok = check_mt5_connection()

            if not is_net_ok or not is_mt5_ok:
                was_disconnected = True
                net_str = "OK" if is_net_ok else "DISCONNECTED"
                mt5_str = "OK" if is_mt5_ok else "DISCONNECTED"

                timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                print(
                    f"[{timestamp}] CONNECTION ERROR | "
                    f"Internet: {net_str} | MetaTrader 5: {mt5_str}"
                )
                time.sleep(15)
                continue

            if was_disconnected:
                timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                print(
                    f"[{timestamp}] RECONNECTED: Both Internet and "
                    "MetaTrader 5 are connected."
                )
                was_disconnected = False

            current_time = time.time()

            # 2. Fetch data and evaluate the strategy.
            positions = get_open_positions()
            df = get_latest_data()

            if df is not None and len(df) > 1:
                current_candle_time = df.iloc[-1]["time"]

                if last_candle_time != current_candle_time:
                    last_candle_time = current_candle_time
                    last_closed = df.iloc[-2]

                    close_price = last_closed["close"]
                    upper_band = last_closed["upper"]
                    lower_band = last_closed["lower"]
                    sma = last_closed["sma"]

                    # Close open positions when price reaches the SMA.
                    for position in positions:
                        if (
                            position.type == mt5.ORDER_TYPE_BUY
                            and close_price >= sma
                        ):
                            close_position(position)
                        elif (
                            position.type == mt5.ORDER_TYPE_SELL
                            and close_price <= sma
                        ):
                            close_position(position)

                    # Open a new position only when no bot position exists.
                    if len(positions) == 0:
                        if close_price < lower_band:
                            print(
                                f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] "
                                "BUY SIGNAL DETECTED: Price below lower band."
                            )
                            send_order(mt5.ORDER_TYPE_BUY)
                        elif close_price > upper_band:
                            print(
                                f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] "
                                "SELL SIGNAL DETECTED: Price above upper band."
                            )
                            send_order(mt5.ORDER_TYPE_SELL)

            # 3. Print an activity report every five minutes.
            if current_time - last_status_time >= 300:
                timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                if len(positions) > 0:
                    pos_type = (
                        "BUY"
                        if positions[0].type == mt5.ORDER_TYPE_BUY
                        else "SELL"
                    )
                    print(
                        f"[{timestamp}] STATUS UPDATE | "
                        f"Active Position: {pos_type} | "
                        "Monitoring exit target (SMA)."
                    )
                else:
                    print(
                        f"[{timestamp}] STATUS UPDATE | Connections OK | "
                        "Waiting for entry signal..."
                    )

                last_status_time = current_time

            time.sleep(10)

        except KeyboardInterrupt:
            print(
                f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] "
                "Bot stopped by user."
            )
            mt5.shutdown()
            break
        except Exception as error:
            print(
                f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] "
                f"Unexpected Error: {error}"
            )
            time.sleep(15)


if __name__ == "__main__":
    run_bot()
