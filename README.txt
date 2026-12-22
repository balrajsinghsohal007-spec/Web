चलाने का तरीका (Android Termux, free):
1. config.py में API_ID और API_HASH भरें
2. pkg update && pkg install python ffmpeg unzip
3. unzip videosite.zip && cd videosite
4. pip install -r requirements.txt
5. python app.py
6. Browser में: http://localhost:5000/admin
   Owner password और Owner key config.py में लिखे हैं।
7. "Telegram account" में नंबर डालें > OTP > (हो तो) 2-step password
8. Channel जोड़ें > Import New Videos > चुनें > publish

बाहर वालों को दिखाने के लिए (दूसरी Termux window में):
   pkg install cloudflared
   cloudflared tunnel --url http://localhost:5000
मिलने वाला https link हर बार बदलता है, और phone चालू रहना चाहिए।

Netlify / Vercel: यह app वहाँ नहीं चलता, क्योंकि data disk पर save होता है।

Key bot (वैकल्पिक): bot.py में ऊपर TOKEN भरें, फिर python bot.py

config.py, bot.py, tg.session, secret.key किसी को न दें।
