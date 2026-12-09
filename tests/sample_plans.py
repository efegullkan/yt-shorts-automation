"""Sample plans used in tests and visual checks (all 13 templates, 3 languages, 3 backgrounds)."""

SPACE_TR = {
    "theme": {"brand": "EVREN ÖLÇEĞİ", "accent": "#ffd24a", "source": "Source: NASA", "bg": "space", "lang": "tr"},
    "scenes": [
        {"type": "hook_title", "dur": 3.0, "say": "Güneş'in içine kaç Dünya sığar?",
         "data": {"lines": ["GÜNEŞ'İN İÇİNE", "KAÇ DÜNYA", "SIĞAR?"], "highlight": 1, "emoji": "☀️"}},
        {"type": "scale_compare", "dur": 5.5, "say": "Önce boyutlara bakalım: Güneş, Jüpiter ve Dünya yan yana.",
         "data": {"title": "Gerçek oranlarla", "items": [
             {"label": "Güneş", "size": 109, "color": "#ffb238"},
             {"label": "Jüpiter", "size": 11.2, "texture": "jupiter"},
             {"label": "Dünya", "size": 1, "texture": "earth"}], "note": "Güneş'in çapı Dünya'nın 109 katı"}},
        {"type": "big_number", "dur": 5.0, "say": "Hacim olarak Güneş'e yaklaşık 1,3 milyon Dünya sığar.",
         "data": {"label": "Güneş'e sığan Dünya", "value": 1300000, "decimals": 0, "suffix": "count",
                  "caption": "Hacimce yaklaşık 1,3 milyon"}},
        {"type": "bar_compare", "dur": 6.0, "say": "Kütlede ise Güneş, Güneş Sistemi'nin neredeyse tamamı.",
         "data": {"title": "Güneş Sistemi'nin kütlesi", "unit": "%", "items": [
             {"label": "Güneş", "value": 99.86, "highlight": True, "emoji": "☀️"},
             {"label": "Jüpiter", "value": 0.095, "emoji": "🪐"},
             {"label": "Geri kalan her şey", "value": 0.045}]}},
        {"type": "percent_ring", "dur": 4.5, "say": "Yani tüm kütlenin yüzde 99,86'sı tek bir yıldızda.",
         "data": {"value": 99.86, "label": "Kütlenin Güneş'teki payı", "caption": "Gezegenlerin hepsi kalan %0,14"}},
        {"type": "fact_card", "dur": 6.0, "say": "Peki neden bu kadar büyük? Çünkü Güneş, çekirdeğinde hidrojeni helyuma çevirerek kendi ağırlığına karşı direniyor.",
         "data": {"kicker": "NEDEN?", "title": "Kendi ağırlığıyla savaşan yıldız",
                  "body": "Çekirdekteki füzyon dışa doğru basınç üretir; bu basınç, Güneş'in kendi kütlesinin içe çeken çekimini dengeler.",
                  "emoji": "🔥"}},
        {"type": "timeline", "dur": 6.5, "say": "Ve bu denge sonsuza kadar sürmeyecek.",
         "data": {"title": "Güneş'in hayat hikâyesi", "events": [
             {"when": "4,6 mr yıl", "label": "Gaz bulutundan doğdu"},
             {"when": "Bugün", "label": "Ömrünün yaklaşık yarısında"},
             {"when": "+5 mr yıl", "label": "Kırmızı deve dönüşecek"},
             {"when": "Sonra", "label": "Beyaz cüce olarak sönecek"}]}},
        {"type": "question_cta", "dur": 4.0, "say": "Sence en büyük yıldız Güneş'in kaç katı? Yorumlara yaz!",
         "data": {"lines": ["EN BÜYÜK YILDIZ", "GÜNEŞ'İN KAÇ KATI?"], "button": "TAHMİNİNİ YORUMA YAZ", "emoji": "🤔"}},
    ],
}

LANG_DE = {
    "theme": {"brand": "DEUTSCH KOMPAKT", "accent": "#4ade80", "source": "Quelle: Duden", "bg": "dark", "lang": "de"},
    "scenes": [
        {"type": "hook_title", "dur": 2.8, "say": "Dieses türkische Wort benutzt jeder – kennst du es?",
         "data": {"lines": ["DIESES WORT", "KENNT JEDER", "IN DER TÜRKEI"], "highlight": 1, "emoji": "🇹🇷"}},
        {"type": "word_card", "dur": 6.5, "say": "Inşallah heißt wörtlich: so Gott will. Man sagt es aber auch für hoffentlich.",
         "data": {"word": "İnşallah", "pronunciation": "in-schal-lah", "meaning": "hoffentlich / so Gott will",
                  "example": "Yarın görüşürüz, inşallah!", "example_translation": "Wir sehen uns morgen, hoffentlich!",
                  "language_tag": "TÜRKISCH"}},
        {"type": "chat", "dur": 7.0, "say": "So klingt es im Alltag: Kommst du morgen? Inşallah!",
         "data": {"messages": [
             {"side": "left", "name": "Ayşe", "text": "Yarın partiye geliyor musun? 🎉"},
             {"side": "right", "text": "İnşallah! 😄"},
             {"side": "left", "name": "Ayşe", "text": "Bu 'evet' mi, 'hayır' mı? 😅"}]}},
        {"type": "versus", "dur": 5.5, "say": "Aber Vorsicht: Inşallah ist nicht dasselbe wie ein sicheres Ja.",
         "data": {"title": "Was es wirklich bedeutet", "left": {"label": "Kesinlikle", "value": "100% Ja", "emoji": "✅"},
                  "right": {"label": "İnşallah", "value": "Mal sehen…", "emoji": "🤷"}, "verdict": "Oft eher ein höfliches Vielleicht"}},
        {"type": "ranking", "dur": 7.0, "say": "Drei weitere Wörter, die du genauso oft hörst.",
         "data": {"title": "Genauso wichtig", "items": [
             {"label": "Maşallah", "detail": "wie schön / toll", "emoji": "✨"},
             {"label": "Kolay gelsin", "detail": "frohes Schaffen", "emoji": "💪"},
             {"label": "Afiyet olsun", "detail": "guten Appetit", "emoji": "🍽️"}]}},
        {"type": "question_cta", "dur": 4.0, "say": "Welches türkische Wort soll als Nächstes kommen? Schreib es in die Kommentare!",
         "data": {"lines": ["WELCHES WORT", "ALS NÄCHSTES?"], "button": "SCHREIB ES UNTEN", "emoji": "👇"}},
    ],
}

TECH_EN = {
    "theme": {"brand": "CHIP DAILY", "accent": "#60a5fa", "source": "Sources: company reports", "bg": "gradient", "lang": "en"},
    "scenes": [
        {"type": "hook_title", "dur": 2.8, "say": "Your next phone battery might last a whole week.",
         "data": {"lines": ["A PHONE BATTERY", "THAT LASTS", "A WHOLE WEEK?"], "highlight": 2, "emoji": "🔋"}},
        {"type": "news_brief", "dur": 7.0, "say": "Here is what happened: a new silicon-carbon battery design is moving into real phones.",
         "data": {"tag": "TECH NEWS", "headline": "Silicon-carbon batteries are going mainstream in phones",
                  "date": "Nov 2026", "points": ["More energy in the same size", "Already shipping in some flagship models",
                                                 "Charging speed stays the same"]}},
        {"type": "big_number", "dur": 5.0, "say": "Compared with classic lithium-ion cells, capacity can jump by around 20 percent.",
         "data": {"label": "Capacity gain vs. lithium-ion", "value": 20, "decimals": 0, "prefix": "+", "suffix": "%",
                  "caption": "Same size, more charge"}},
        {"type": "bar_compare", "dur": 6.0, "say": "In practice that means roughly one extra day between charges.",
         "data": {"title": "Days per charge (typical use)", "items": [
             {"label": "Lithium-ion", "value": 1.5, "emoji": "📱"},
             {"label": "Silicon-carbon", "value": 2.5, "highlight": True, "emoji": "⚡"}]}},
        {"type": "question_cta", "dur": 4.0, "say": "Would you switch phones just for battery life? Tell me below.",
         "data": {"lines": ["WOULD YOU SWITCH", "FOR BATTERY LIFE?"], "button": "COMMENT YES OR NO", "emoji": "💬"}},
    ],
}

ALL = {"space_tr": SPACE_TR, "lang_de": LANG_DE, "tech_en": TECH_EN}
