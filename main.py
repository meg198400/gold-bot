import os
import io
import threading
import telebot
import yfinance as yf
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import pandas as pd
from google import genai
from PIL import Image
from flask import Flask
import mplfinance as mpf

BOT_TOKEN = os.environ.get("BOT_TOKEN")
GEMINI_KEY = os.environ.get("GEMINI_API_KEY")

bot = telebot.TeleBot(BOT_TOKEN)
client = genai.Client(api_key=GEMINI_KEY) if GEMINI_KEY else None

def get_data():
    # 5 روز می‌گیریم که یکشنبه هم دیتای جمعه رو داشته باشیم
    df = yf.download("GC=F", period="5d", interval="5m", progress=False)
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df = df.dropna()
    return df

def draw_chart(df):
    # فقط 120 کندل آخر = 10 ساعت آخر، که مثل یاهو تمیز دیده بشه
    df = df.tail(120).copy()
    last_price = float(df['Close'].iloc[-1])
    # کندل سبز = صعودی، کندل قرمز = نزولی
    mc = mpf.make_marketcolors(up='green', down='red', wick='white', edge='white', volume='gray')
    s = mpf.make_mpf_style(base_mpf_style='nightclouds', marketcolors=mc)
    buf = io.BytesIO()
    mpf.plot(df, type='candle', style=s, title=f'XAU/USD 5m - Price: {last_price:.1f}', ylabel='Price', figsize=(12, 6), savefig=buf)
    buf.seek(0)
    return buf, last_price

def ai_vision_analysis(df, chart_buf, last_price):
    tail = df.tail(20).copy()
    data_text = ""
    for idx, row in tail.iterrows():
        data_text += f"{idx.strftime('%H:%M')} O:{row['Open']:.1f} H:{row['High']:.1f} L:{row['Low']:.1f} C:{row['Close']:.1f}\n"

    prompt = f"""
    تو یک تحلیلگر حرفه‌ای طلا هستی.
    این عکس چارت 5 دقیقه‌ای طلاست. قیمت دقیق الان: {last_price:.1f}
    دیتای دقیق 20 کندل آخر (بهش اعتماد کن، از روی عکس قیمت حدس نزن):
    {data_text}
    کارت:
    1. از روی شکل چارت، الگوها، سقف و کف های مهم و خط روند رو پیدا کن
    2. برای هر حمایت/مقاومت، قیمت دقیق رو از روی جدول بالا بردار، نه از روی عکس
    3. به فارسی، کوتاه و کاربردی تحلیل کن: روند چیه؟ حمایت/مقاومت مهم کجاست؟ سناریو صعودی و نزولی چیه؟
    اخطار: قیمت ها رو حدس نزن. فقط از اعداد جدول استفاده کن.
    در آخر بنویس: این تحلیل مالی نیست.
    """
    chart_buf.seek(0)
    img = Image.open(chart_buf)
    # اگه یه مدل شلوغ بود، خودش میره سراغ مدل بعدی
    models_to_try = ["gemini-3.8-flash", "gemini-2.5-flash", "gemini-3.5-flash-lite"]
    last_error = None
    for model_name in models_to_try:
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=[prompt, img]
            )
            return response.text
        except Exception as e:
            last_error = e
            continue
    raise last_error

@bot.message_handler(commands=['start'])
def start(m):
    bot.reply_to(m, "سلام 👋\nبنویس: طلا\nبرای تحلیل هوش مصنوعی بنویس: هوش مصنوعی")

@bot.message_handler(func=lambda m: m.text and "طلا" in m.text)
def gold(m):
    try:
        df = get_data()
        buf, last = draw_chart(df)
        bot.send_photo(m.chat.id, buf, caption=f"💰 قیمت الان: {last:.1f} $\n\nبرای تحلیل AI بنویس: هوش مصنوعی")
    except Exception as e:
        bot.reply_to(m, f"خطا: {e}")

@bot.message_handler(func=lambda m: m.text and "هوش مصنوعی" in m.text)
def ai_handler(m):
    try:
        bot.reply_to(m, "🤖 دارم چارت رو با چشم AI نگاه می‌کنم... 10 ثانیه صبر کن")
        df = get_data()
        buf, last = draw_chart(df)
        buf2 = io.BytesIO(buf.getvalue())
        text = ai_vision_analysis(df, buf2, last)
        buf.seek(0)
        # عکس و متن جدا فرستاده میشن که ارور caption طولانی نده
        bot.send_photo(m.chat.id, buf, caption="🤖 تحلیل هوش مصنوعی 👇")
        bot.send_message(m.chat.id, text)
    except Exception as e:
        bot.reply_to(m, f"AI جواب نداد. خطا: {e}")

# سرور کوچیک برای اینکه Render ما رو زنده ببینه
app = Flask(__name__)

@app.route('/')
def home():
    return "Bot is alive!"

def run_flask():
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)

threading.Thread(target=run_flask, daemon=True).start()
bot.infinity_polling()
