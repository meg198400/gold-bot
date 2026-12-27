import os, io, json, re, threading
import telebot
import yfinance as yf
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.patches as patches
import pandas as pd
from google import genai
from PIL import Image
from flask import Flask

BOT_TOKEN = os.environ.get("BOT_TOKEN")
GEMINI_KEY = os.environ.get("GEMINI_API_KEY")
bot = telebot.TeleBot(BOT_TOKEN)
client = genai.Client(api_key=GEMINI_KEY) if GEMINI_KEY else None

def get_data():
    df = yf.download("GC=F", period="5d", interval="5m", progress=False)
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    return df.dropna()

def draw_chart(df, zones=None):
    df_plot = df.tail(120).copy().reset_index(drop=True)
    last_price = float(df_plot['Close'].iloc[-1])
    fig, ax = plt.subplots(figsize=(12, 6))
    fig.patch.set_facecolor('black')
    ax.set_facecolor('black')

    for i, row in df_plot.iterrows():
        color = '#26a69a' if row['Close'] >= row['Open'] else '#ef5350'
        ax.plot([i, i], [row['Low'], row['High']], color=color, linewidth=1)
        bottom = min(row['Open'], row['Close'])
        height = abs(row['Close'] - row['Open']) or 0.5
        ax.add_patch(patches.Rectangle((i-0.4, bottom), 0.8, height, facecolor=color, edgecolor=color))

    if zones:
        for z in zones:
            try:
                price = float(z['price'])
                start_idx = int(z.get('from_index', 0))
                start_idx = max(0, min(start_idx, len(df_plot)-1))
            except:
                continue
            h = last_price * 0.0015
            color = 'green' if z['type'] == 'support' else 'red'
            rect = patches.Rectangle(
                (start_idx - 0.5, price - h),
                (len(df_plot) + 20 - start_idx),
                h * 2,
                facecolor=color, edgecolor=color, alpha=0.28, linewidth=0, zorder=1
            )
            ax.add_patch(rect)
            ax.plot([start_idx, len(df_plot)+20], [price, price], color=color, linewidth=1.2, linestyle='--', alpha=0.9)
            ax.text(len(df_plot)+20.5, price, f" {price:.1f}", color=color, va='center', fontsize=10, fontweight='bold')

    ax.set_xlim(-2, len(df_plot) + 28)
    ax.set_title(f'XAU/USD 5m - {last_price:.1f}', color='white')
    ax.tick_params(colors='white')
    ax.grid(alpha=0.2)
    plt.tight_layout()
    buf = io.BytesIO()
    plt.savefig(buf, format='png', facecolor='black')
    plt.close()
    buf.seek(0)
    return buf, last_price

def get_zones(df, chart_buf, last_price):
    df_tail = df.tail(120).reset_index(drop=True)
    data_text = ""
    for i in range(70, 120):
        row = df_tail.iloc[i]
        data_text += f"idx:{i} O:{row['Open']:.1f} H:{row['High']:.1f} L:{row['Low']:.1f} C:{row['Close']:.1f}\n"
    prompt = f"""
    قیمت الان: {last_price:.1f}
    دیتای کندل‌ها (idx شماره کندل در چارت است):
    {data_text}
    2 حمایت و 2 مقاومت مهم که قیمت چند بار به آن خورده را پیدا کن.
    فقط این JSON را برگردان:
    {{"zones": [{{"type": "support", "price": 3642.0, "from_index": 80}}, {{"type": "resistance", "price": 3652.0, "from_index": 75}}]}}
    """
    chart_buf.seek(0)
    img = Image.open(chart_buf)
    for model in ["gemini-3.8-flash", "gemini-2.5-flash"]:
        try:
            res = client.models.generate_content(model=model, contents=[prompt, img])
            txt = res.text
            m = re.search(r'\{{.*\}}', txt, re.DOTALL)
            if m:
                data = json.loads(m.group(0))
                zones = data.get("zones", [])
                if len(zones) >= 2:
                    return zones
        except Exception as e:
            print(f"zone error: {e}")
            continue
    print("AI zone failed, using fallback")
    return [
        {"type": "support", "price": float(df_tail['Low'].tail(50).min()), "from_index": 70},
        {"type": "resistance", "price": float(df_tail['High'].tail(50).max()), "from_index": 70},
    ]

def ai_text_analysis(df, chart_buf, last_price):
    tail = df.tail(20)
    data_text = ""
    for idx, row in tail.iterrows():
        data_text += f"{idx.strftime('%H:%M')} O:{row['Open']:.1f} H:{row['High']:.1f} L:{row['Low']:.1f} C:{row['Close']:.1f}\n"
    prompt = f"""
    تو یک تحلیلگر حرفه‌ای طلا هستی.
    این عکس چارت 5 دقیقه‌ای طلاست. قیمت دقیق الان: {last_price:.1f}
    دیتای دقیق 20 کندل آخر:
    {data_text}
    کارت:
    1. از روی شکل چارت، الگوها، سقف و کف های مهم و خط روند رو پیدا کن
    2. برای هر حمایت/مقاومت، قیمت دقیق رو از روی جدول بالا بردار، نه از روی عکس
    3. به فارسی، کامل ولی کاربردی تحلیل کن: روند چیه؟ حمایت/مقاومت مهم کجاست؟ سناریو صعودی و نزولی چیه؟ چه کندلی تایید میده؟
    اخطار: قیمت ها رو حدس نزن. فقط از اعداد جدول استفاده کن.
    در آخر بنویس: این تحلیل مالی نیست.
    """
    chart_buf.seek(0)
    img = Image.open(chart_buf)
    for model in ["gemini-3.8-flash", "gemini-2.5-flash"]:
        try:
            res = client.models.generate_content(model=model, contents=[prompt, img])
            return res.text
        except:
            continue
    return "AI جواب نداد"

@bot.message_handler(commands=['start'])
def start(m):
    bot.reply_to(m, "سلام 👋\nبنویس: طلا\nبرای تحلیل بنویس: هوش مصنوعی")

@bot.message_handler(func=lambda m: m.text and "طلا" in m.text)
def gold(m):
    try:
        df = get_data()
        buf, last = draw_chart(df)
        bot.send_photo(m.chat.id, buf, caption=f"💰 قیمت الان: {last:.1f} $\nبرای تحلیل AI بنویس: هوش مصنوعی")
    except Exception as e:
        bot.reply_to(m, f"خطا: {e}")

@bot.message_handler(func=lambda m: m.text and "هوش مصنوعی" in m.text)
def ai_handler(m):
    try:
        bot.reply_to(m, "🤖 دارم محدوده‌ها رو از مبداشون رسم می‌کنم... 15 ثانیه صبر کن")
        df = get_data()
        buf1, last = draw_chart(df)
        zones = get_zones(df, io.BytesIO(buf1.getvalue()), last)
        buf2, _ = draw_chart(df, zones)
        text = ai_text_analysis(df, io.BytesIO(buf2.getvalue()), last)
        lvl_txt = ""
        if zones:
            sup = [f"{z['price']:.1f}" for z in zones if z['type']=='support']
            res = [f"{z['price']:.1f}" for z in zones if z['type']=='resistance']
            lvl_txt = f"\n🟢 حمایت: {', '.join(sup)}\n🔴 مقاومت: {', '.join(res)}"
        bot.send_photo(m.chat.id, buf2, caption=f"🤖 چارت با محدوده حمایت/مقاومت{lvl_txt}")
        bot.send_message(m.chat.id, text)
    except Exception as e:
        bot.reply_to(m, f"خطا: {e}")

app = Flask(__name__)
@app.route('/')
def home(): return "Bot is alive!"
def run_flask():
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))
threading.Thread(target=run_flask, daemon=True).start()
bot.infinity_polling()
