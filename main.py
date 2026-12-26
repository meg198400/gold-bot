import yfinance as yf
import pandas as pd
import telebot
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
import os
import threading
from flask import Flask

BOT_TOKEN = os.environ.get("9053452234:AAEqTjDerF5FT4r6E0JrvrQoDo4Vpa8XvrE")
bot = telebot.TeleBot(BOT_TOKEN)

app = Flask(__name__)
@app.route('/')
def home():
    return "Bot is alive!"

def get_gold_chart():
    df = yf.download("GC=F", period="2d", interval="5m", progress=False)
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df = df.dropna().sort_index().tail(80)
    last_price = float(df['Close'].iloc[-1])
    highs = df['High'].rolling(10, center=True).max() == df['High']
    lows = df['Low'].rolling(10, center=True).min() == df['Low']
    res_list = sorted([x for x in df[highs]['High'].tolist() if x > last_price])
    sup_list = sorted([x for x in df[lows]['Low'].tolist() if x < last_price], reverse=True)
    res1 = res_list[0] if res_list else last_price + 10
    sup1 = sup_list[0] if sup_list else last_price - 10
    res2 = res_list[1] if len(res_list) > 1 else res1 + 10
    sup2 = sup_list[1] if len(sup_list) > 1 else sup1 - 10

    fig, ax = plt.subplots(figsize=(14, 7))
    fig.patch.set_facecolor('black')
    ax.set_facecolor('black')
    plt.style.use('dark_background')
    for i in range(len(df)):
        o = float(df['Open'].iloc[i]); c = float(df['Close'].iloc[i])
        h = float(df['High'].iloc[i]); l = float(df['Low'].iloc[i])
        color = '#00ff88' if c >= o else '#ff4444'
        ax.plot([i, i], [l, h], color=color, linewidth=1)
        bottom = min(o, c); height = abs(c - o) or 0.5
        ax.add_patch(Rectangle((i-0.35, bottom), 0.7, height, facecolor=color, edgecolor=color))
    ema = df['Close'].ewm(span=20).mean()
    ax.plot(range(len(df)), ema, color='yellow', linewidth=1.5, label='EMA20')
    ax.axhline(sup1, color='#00ff88', linestyle='--', linewidth=1.5, label=f'Support 1: {sup1:.1f}')
    ax.axhline(sup2, color='#00ff88', linestyle='--', linewidth=1, alpha=0.6, label=f'Support 2: {sup2:.1f}')
    ax.axhline(res1, color='#ff4444', linestyle='--', linewidth=1.5, label=f'Resistance 1: {res1:.1f}')
    ax.axhline(res2, color='#ff4444', linestyle='--', linewidth=1, alpha=0.6, label=f'Resistance 2: {res2:.1f}')
    ax.set_title(f'XAU/USD 5m - Price: {last_price:.1f}$', fontsize=14, fontweight='bold', color='white')
    ax.grid(alpha=0.2); ax.legend(loc='upper left'); ax.set_xlim(-1, len(df))
    plt.tight_layout(); plt.savefig('gold_chart.png', dpi=150); plt.close()
    trend = "📈 صعودی" if last_price > float(ema.iloc[-1]) else "📉 نزولی"
    return f"""🏆 تحلیل طلا - 5 دقیقه\n\n💰 قیمت الان: {last_price:.2f} $\n{trend}\n\n🟢 حمایت 1: {sup1:.1f} $\n🟢 حمایت 2: {sup2:.1f} $\n🔴 مقاومت 1: {res1:.1f} $\n🔴 مقاومت 2: {res2:.1f} $\n\n⚠️ تحلیل خودکار است"""

@bot.message_handler(commands=['start'])
def start(msg):
    bot.reply_to(msg, "سلام! 👋\nبنویس: طلا")

@bot.message_handler(func=lambda m: True)
def handle(msg):
    if "طلا" in msg.text.lower() or "gold" in msg.text.lower():
        bot.reply_to(msg, "⏳ دارم چارت رو می‌کشم...")
        try:
            text = get_gold_chart()
            with open('gold_chart.png', 'rb') as photo:
                bot.send_photo(msg.chat.id, photo, caption=text)
        except Exception as e:
            bot.reply_to(msg, f"خطا: {e}")
    else:
        bot.reply_to(msg, "بنویس: طلا")

def run_bot():
    bot.polling(none_stop=True)

if __name__ == "__main__":
    threading.Thread(target=run_bot).start()
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)
