#!/usr/bin/env python3
"""
Cartoon Story Bot (Hindi + Bengali, alternating)
-----------------------
Every run makes ONE brand-new, original Hindi or Bengali kids' cartoon story video and posts it to
a Facebook Page:

  1. Google Gemini          -> story with dialogue, title, description, hashtags
  2. tvtoon (our own engine) -> the TV cartoon: every scene animated, the same characters every day
  3. Gemini voices          -> sweet narrator + a different voice for every character (ALWAYS Gemini; Chirp 3 HD of
                               the same name only when Gemini's free day is used up; never a Microsoft voice)
  4. Sound engine           -> real sound effects from freesound.org (CC0) timed to the story,
                               nature ambience and soft cheerful music
  5. FFmpeg + OpenCV        -> moving picture layers, close-ups, subtitles
  6. Facebook Graph API

Secrets: GEMINI_API_KEY, CF_ACCOUNT_ID, CF_API_TOKEN, FB_PAGE_ID, FB_PAGE_TOKEN
Optional: PAGE_NAME, FREESOUND_API_KEY, MAX_IMAGES, DRY_RUN=1, MOCK=1
"""
import asyncio
import base64
import contextlib
import datetime as dt
import glob
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import time
import wave

import requests
import extras
try:
    import puppet                    # TV-style cut-out cartoon with our ready-made characters
except Exception:                     # (never stops the bot - the old way still works)
    puppet = None
from PIL import Image, ImageDraw, ImageFilter, ImageFont

# ----------------------------------------------------------------- settings
W, H, FPS, SR = 1280, 720, 25, 44100
os.environ.setdefault("FEED_EXTRA", "3")      # v109: the cartoon page may carry 3 extra posts a day (horror 1)
HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, "work")
HISTORY = os.path.join(HERE, "history.json")
SFX_DIR = os.path.join(HERE, "sfx")          # optional: your own sounds, e.g. sfx/rain.mp3

MOCK = os.getenv("MOCK") == "1"
DRY_RUN = MOCK or os.getenv("DRY_RUN") == "1"

LANGS = {
    "hi": {
        "name": "Hindi", "script": "Devanagari",
        "font_family": "Noto Sans Devanagari", "font_glob": "NotoSansDevanagari",
        "male": ["hi-IN-MadhurNeural"], "female": ["hi-IN-SwaraNeural"],
        "narrator": ("hi-IN-SwaraNeural", "-4%", "+2Hz"), "gtts": "hi",
        "intro": "नमस्ते बच्चों! आज की कहानी... {title}।",
        "outro": "कहानी कैसी लगी, कमेंट में बताइए। और ऐसी ही प्यारी कहानियों के लिए {page} को फॉलो कीजिए!",
        "page_default": "हमारे पेज",
        "share_cta": "📌 रोज़ नई मज़ेदार कहानी - पेज फ़ॉलो करके रखिए!",
        "ai_note": "🎨 यह कहानी और तस्वीरें AI की मदद से बनाई गई हैं।",
        "moral_intro": "तो बच्चों, इस कहानी से हमें यह सीख मिलती है:",
        "labels": {"moral": "नैतिक कहानी", "animal": "जानवरों की कहानी", "funny": "मज़ेदार कहानी",
                   "folk": "दादी माँ की कहानी", "panchatantra": "पंचतंत्र की कहानी", "life": "जीवन की सीख",
                   "witty": "चतुराई की कहानी", "fairy": "परी की कहानी", "adventure": "साहसिक कहानी",
                   "festival": "त्योहार की कहानी", "bedtime": "सोने से पहले की कहानी", "school": "स्कूल की कहानी",
                   "nature": "प्रकृति की कहानी", "divine": "भगवान की लीला", "gopal": "गोपाल भांड की कहानी",
                   "birbal": "अकबर-बीरबल", "betal": "विक्रम-बेताल", "jataka": "जातक कथा", "para": "मोहल्ले की कहानी",
                   "detective": "जासूसी कहानी", "lok": "लोककथा", "ramayan": "रामायण", "mahabharat": "महाभारत",
                   "gita": "गीता ज्ञान", "rhyme": "कविता कहानी"},
        "series_titles": {"gopal": "गोपाल भांड", "folk": "दादी माँ की कहानी", "panchatantra": "पंचतंत्र",
                          "divine": "भगवान की लीला", "birbal": "अकबर-बीरबल", "betal": "विक्रम-बेताल",
                          "ramayan": "रामायण", "mahabharat": "महाभारत", "gita": "गीता ज्ञान"},
        "part": "भाग {n}", "episode": "{name} भाग {n}",
        "outro_part1": "कहानी का अगला भाग कल शाम... मिस मत कीजिए, अभी {page} को फॉलो कीजिए!",
        "vote_line": "कल शाम कौन सी कहानी सुनना चाहेंगे - {o1}, या {o2}? कमेंट में अपनी राय बताइए, आपकी बात सुनकर ही चुनेंगे।",
        "vote_thanks": "आज की कहानी आपने ही वोट देकर चुनी थी। धन्यवाद!",
        "viewer_chars": "आज की कहानी के कुछ किरदारों के नाम हमारे दर्शक {names} के नाम से हैं। धन्यवाद!",
        "reel_comment": "🎬 पूरी कहानी यहाँ देखें 👉 {link}",
        "riddle_title": "आज की पहेली", "riddle_msg": "🧩 आज की पहेली:\n\n{q}\n\nजवाब कमेंट में लिखिए! सही जवाब कल बताएँगे 😉",
        "riddle_prev": "✅ कल की पहेली का जवाब: {a}",
        "example_tags": "#HindiKahani #MoralStories #CartoonStory",
        "badge": "रोज़ नई कहानी • फॉलो", "ch_intro": "शुरुआत", "ch_end": "सीख", "chapters": "⏱️ अध्याय",
        "cta": "पूरी कहानी देखने के लिए नीचे लिखे लिंक पर क्लिक करें 👇", "playlist_tail": "Hindi Kids Stories", "full_link": "👉 पूरी कहानी सुनने के लिए इस लिंक पर क्लिक करें:",
        "quiz_title": "क्विज़ टाइम!", "quiz_labels": ["क", "ख", "ग"],
        "quiz_intro": "अब एक छोटा सा सवाल, बच्चों!", "quiz_count": "सोचो... तीन... दो... एक...",
        "quiz_answer": "सही जवाब है... {lab}: {ans}! क्या तुमने सही बताया? कमेंट में लिखो!",
        "ann1": "नई प्यारी कहानी", "ann_msg": "🧸 {when} आ रही है लूमी दीदी की नई कहानी! बच्चों को ज़रूर दिखाइए 🔔",
        "comp_title": "{m} मिनट की प्यारी कहानियाँ 🧸 | हफ्ते की {n} कहानियाँ एक साथ", "comp_thumb": "{m} मिनट की कहानियाँ",
        "how_to_join": "कहानी का कौन सा पल आपको सबसे अच्छा लगा, और क्विज़ का जवाब क्या सोचा था - कमेंट में बताएँगे तो हमें बहुत अच्छा लगेगा।",
        "shout_line": "पिछली कहानी के क्विज़ का सही जवाब दिया था {names} ने। शाबाश! तालियाँ!",
        "join_comment": "👇 आपकी बात सुनना चाहते हैं:\n✅ क्विज़ का जवाब क्या सोचा? (क / ख / ग)\n💬 कहानी का कौन सा किरदार सबसे अच्छा लगा, और क्यों?\n🔔 नई कहानी आते ही पता चले, इसलिए पेज फॉलो कर लीजिए",
        "shout_comment": "🏆 पिछली कहानी के क्विज़ के सही जवाब: {names} - शाबाश!",
        "congrats_reply": "🏆 शाबाश! आपका जवाब सही था, आज की कहानी में लूमी दीदी ने आपका नाम लिया है 👉 {link}",
        "words_title": "आज के 3 अंग्रेज़ी शब्द", "words_line": "अब सीखते हैं आज की कहानी के तीन अंग्रेज़ी शब्द! {items}",
        "word_item": "{en} मतलब {m}।", "color_title": "रंग भरो!",
        "color_msg": "🖍️ आज का रंग भरने वाला पन्ना! प्रिंट कीजिए और बच्चों के साथ रंग भरिए 🌈",
    },
    "bn": {
        "name": "Bengali", "script": "Bengali",
        "font_family": "Noto Sans Bengali", "font_glob": "NotoSansBengali",
        "male": ["bn-IN-BashkarNeural", "bn-IN-BashkarNeural"],
        "female": ["bn-IN-TanishaaNeural", "bn-IN-TanishaaNeural"],
        "narrator": ("bn-IN-TanishaaNeural", "-4%", "+2Hz"), "gtts": "bn",
        "intro": "নমস্কার বন্ধুরা! আজকের গল্প... {title}।",
        "outro": "গল্পটা কেমন লাগল কমেন্টে জানাবেন। আর এমন আরও মিষ্টি গল্পের জন্য {page} ফলো করে রাখুন!",
        "page_default": "আমাদের পেজ",
        "share_cta": "📌 রোজ নতুন মজার গল্প - পেজটা ফলো করে রাখুন!",
        "ai_note": "🎨 এই গল্প ও ছবি AI-এর সাহায্যে তৈরি।",
        "moral_intro": "তাহলে বন্ধুরা, এই গল্প থেকে আমরা শিখলাম:",
        "labels": {"moral": "নীতিকথার গল্প", "animal": "পশুপাখির গল্প", "funny": "মজার গল্প",
                   "folk": "ঠাকুমার ঝুলি", "panchatantra": "পঞ্চতন্ত্রের গল্প", "life": "জীবনের শিক্ষা",
                   "witty": "বুদ্ধির গল্প", "fairy": "পরীর গল্প", "adventure": "অ্যাডভেঞ্চারের গল্প",
                   "festival": "উৎসবের গল্প", "bedtime": "ঘুমপাড়ানি গল্প", "school": "স্কুলের গল্প",
                   "nature": "প্রকৃতির গল্প", "divine": "ঠাকুরের লীলা", "gopal": "গোপাল ভাঁড়ের গল্প",
                   "birbal": "আকবর-বীরবল", "betal": "বিক্রম-বেতাল", "jataka": "জাতকের গল্প", "para": "পাড়ার মজার গল্প",
                   "detective": "গোয়েন্দা গল্প", "lok": "বাংলার লোককথা", "ramayan": "রামায়ণ", "mahabharat": "মহাভারত",
                   "gita": "গীতার জ্ঞান", "rhyme": "ছড়ার গল্প"},
        "series_titles": {"gopal": "গোপাল ভাঁড়", "folk": "ঠাকুমার ঝুলি", "panchatantra": "পঞ্চতন্ত্র",
                          "divine": "ঠাকুরের লীলা", "birbal": "আকবর-বীরবল", "betal": "বিক্রম-বেতাল",
                          "jataka": "জাতকের গল্প", "para": "পাড়ার মজা", "detective": "ঝন্টু-মিনির রহস্য",
                          "lok": "বাংলার লোককথা", "ramayan": "রামায়ণ", "mahabharat": "মহাভারত", "gita": "গীতার জ্ঞান",
                          "rhyme": "ছড়ার দেশে"},
        "part": "পর্ব {n}", "episode": "{name} পর্ব {n}",
        "outro_part1": "গল্পের পরের পর্ব আসছে কাল সন্ধ্যায়... মিস করতে না চাইলে এখনই {page} ফলো করে রাখুন!",
        "vote_line": "কাল সন্ধ্যায় কোন গল্পটা শুনতে মন চাইছে - {o1}, নাকি {o2}? কমেন্টে আপনার মত জানাবেন, আপনাদের কথা শুনেই বেছে নেব।",
        "vote_thanks": "আজকের গল্পটা আপনারাই ভোট দিয়ে বেছে নিয়েছিলেন। ধন্যবাদ বন্ধুরা!",
        "viewer_chars": "আজকের গল্পের কয়েকটা চরিত্রের নাম এসেছে আমাদের দর্শক বন্ধু {names}-এর নাম থেকে। ধন্যবাদ!",
        "reel_comment": "🎬 পুরো গল্পটা এখানে দেখুন 👉 {link}",
        "riddle_title": "আজকের ধাঁধা", "riddle_msg": "🧩 আজকের ধাঁধা:\n\n{q}\n\nউত্তর কমেন্টে লিখুন! ঠিক উত্তর জানাব কাল 😉",
        "riddle_prev": "✅ গতকালের ধাঁধার উত্তর: {a}",
        "example_tags": "#বাংলাগল্প #RupkotharGolpo #CartoonStory",
        "badge": "রোজ নতুন গল্প • ফলো", "ch_intro": "শুরু", "ch_end": "শিক্ষা", "chapters": "⏱️ অধ্যায়",
        "cta": "পুরো গল্প দেখতে নিচের লেখার লিংকে ক্লিক করুন 👇", "playlist_tail": "Bangla Kids Stories", "full_link": "👉 পুরো গল্প শুনতে ক্লিক করুন এই লিংকে:",
        "quiz_title": "কুইজ টাইম!", "quiz_labels": ["ক", "খ", "গ"],
        "quiz_intro": "এবার একটা ছোট্ট প্রশ্ন, বন্ধুরা!", "quiz_count": "ভাবুন... তিন... দুই... এক...",
        "quiz_answer": "ঠিক উত্তর হলো... {lab}: {ans}! আপনি কি ঠিক বলেছিলেন? কমেন্টে লিখুন!",
        "ann1": "নতুন মিষ্টি গল্প", "ann_msg": "🎬 {when} আসছে লুমি দিদির নতুন গল্প! পরিবারের সবাইকে নিয়ে দেখুন 🔔",
        "comp_title": "{m} মিনিটের সেরা গল্প 🎬 | সপ্তাহের {n}টি গল্প একসাথে", "comp_thumb": "{m} মিনিটের গল্প",
        "how_to_join": "গল্পের কোন মুহূর্তটা আপনার সবচেয়ে ভালো লাগল, আর কুইজের উত্তরটা কী মনে হয়েছিল - কমেন্টে জানালে আমাদের খুব ভালো লাগবে।",
        "shout_line": "আগের গল্পের কুইজে ঠিক উত্তর দিয়েছিল {names}। দারুণ! হাততালি!",
        "join_comment": "👇 আপনার কথা শুনতে চাই:\n✅ কুইজের উত্তর কী ভেবেছিলেন? (ক / খ / গ)\n💬 গল্পের কোন চরিত্রটা সবচেয়ে ভালো লাগল, কেন?\n🔔 নতুন গল্প এলেই যেন জানতে পারেন, পেজটা ফলো করে রাখুন",
        "shout_comment": "🏆 আগের গল্পের কুইজে ঠিক উত্তর: {names} - দারুণ!",
        "congrats_reply": "🏆 দারুণ! আপনার উত্তর ঠিক ছিল, আজকের গল্পে লুমি দিদি আপনার নাম বলেছে 👉 {link}",
        "words_title": "আজকের ৩টে ইংরেজি শব্দ", "words_line": "এবার শিখি আজকের গল্পের তিনটে ইংরেজি শব্দ! {items}",
        "word_item": "{en} মানে {m}।", "color_title": "রং করো!",
        "color_msg": "🖍️ আজকের রং করার পাতা! প্রিন্ট করে ছোটদের সঙ্গে রং করুন 🌈",
    },
}

CATEGORIES = {
    # devotional stories of the gods and their devotees (Puranas, bhakti legends - ancient, public domain)
    "divine": ["little Krishna the butter thief (Makhan Chor) and Mother Yashoda",
               "Yashoda sees the whole universe in baby Krishna's mouth", "Krishna lifts Govardhan hill to save Vrindavan",
               "Krishna and his poor friend Sudama's handful of rice", "Krishna calms the serpent Kaliya in the Yamuna",
               "Meera Bai's love for Krishna", "Lord Shiva becomes Neelkanth to save the world from poison",
               "Shiva protects the child devotee Markandeya", "the hunter Kannappa's devotion to Shiva",
               "Shiva brings the river Ganga down to earth", "Ma Kali comes as a little girl to help Ramprasad mend his fence",
               "Sri Ramakrishna and Ma Kali at Dakshineswar", "Lord Jagannath eats Karma Bai's morning khichdi",
               "the devotee Salabega and Lord Jagannath's chariot", "King Indradyumna and the making of Jagannath",
               "Ganesha goes around his parents to win the race", "Ganesha and Kubera's grand feast",
               "Ganesha writes the Mahabharata with his broken tusk", "baby Hanuman tries to eat the sun",
               "Hanuman carries the Sanjeevani mountain", "Shabari's sweet berries for Lord Rama",
               "the little squirrel who helped build Rama's bridge", "young Prahlad's faith in Lord Vishnu",
               "child Dhruva's prayer becomes the pole star", "Ma Durga comes home for Durga Puja",
               "Ma Lakshmi visits the house that stays awake on Kojagari Purnima",
               "Ma Saraswati blesses a poor student", "Behula's devotion and Ma Manasa",
               "Chaitanya Mahaprabhu's kirtan in Nabadwip", "Lord Vishnu as Vamana and King Bali"],
    # clever-wit folk anecdotes (centuries-old, public domain) - retold in our own words
    # Gopal Bhar of Krishnanagar - centuries-old Bengali folk anecdotes (public domain), told in our own words
    "gopal": ["the king's impossible challenge: bring milk from a bull", "Gopal outsmarts a greedy moneylender",
              "Gopal counts all the crows of Krishnanagar", "how many stars are in the sky? Gopal's clever answer",
              "Gopal and the jealous courtiers' trap", "Gopal sells 'magic' sweets to a boastful merchant",
              "Gopal teaches the miser zamindar to share", "the king's elephant that would not eat",
              "Gopal wins the riddle contest against a proud visiting pandit", "Gopal finds the middle of the earth",
              "Gopal saves a poor farmer's land", "the hot rasgulla eating race at court",
              "Gopal and the king's lost golden ring", "Gopal cures the king's laziness",
              "Gopal and the 'talking' parrot that told the truth", "Gopal's wife and the missing fish curry",
              "Gopal and the king's dream of a golden mango tree", "Gopal turns the king's punishment into a reward"],
    "witty": ["Birbal and the emperor's tricky question", "Birbal finds the real thief with sticks",
              "Tenali Raman and the boastful scholar", "Tenali Raman saves the royal garden",
              "a clever village girl solves the minister's riddle", "the wise judge and two mothers"],
    "fairy": ["a little fairy who lost her wings", "the fairy of the lotus pond grants three wishes",
              "a magic paintbrush that makes drawings real", "the moon fairy visits a poor girl",
              "a rainbow bridge to the land of clouds", "the star that fell into a village garden",
              "a talking tree that grants wishes only to kind children", "the fairy queen's lost crown"],
    "adventure": ["two friends find a secret cave map", "a brave girl crosses the river to bring medicine",
                  "the lost elephant calf and the search party", "a kite that flies to a strange island",
                  "the treasure hidden under the old banyan tree", "a little boat's journey down the Ganga",
                  "lost in the Sundarbans with a friendly tiger cub", "the mountain goat who climbed the highest peak"],
    "festival": ["Durga Puja and the little drummer boy", "a Diwali lamp for the lonely grandmother",
                 "Holi colours and a sad friend", "Eid sweets shared with the whole street",
                 "Christmas gift for the poor shoeshine boy", "Raksha Bandhan and the brother far away",
                 "Poila Baishakh new year at the village fair", "Makar Sankranti kite festival friendship"],
    "bedtime": ["a sleepy little owl who could not sleep at night", "the moon tells a story to a child",
                "a teddy bear's night adventure", "the cloud that wanted to be a pillow",
                "counting stars with grandfather", "the lullaby of the river"],
    "school": ["the new student who could not speak the language", "a lost tiffin box mystery",
               "the class monitor learns fairness", "a sports day race where helping wins",
               "a homework copied and the honest confession", "the school garden project"],
    "nature": ["the last tree in the city", "a sparrow family and the plastic bag", "the river that got sick",
               "saving rainwater in the village", "a bee teaches why flowers matter", "the honest woodcutter and the forest"],
    # old Bengali/Indian fairy tales (Thakurmar Jhuli style - public domain folk tales, retold in our own words)
    "folk": ["a brave prince and the demon (rakkhosh) kingdom", "Lalkamal and Neelkamal, two brother princes",
             "the magic birds Byangoma and Byangomi who give advice", "the flying horse Pakkhiraj",
             "seven brothers turned into champa flowers and their sister", "Kiranmala, the brave princess",
             "a poor farmer's son and the sleeping princess", "a magic golden stick and silver stick",
             "the clever youngest daughter-in-law", "a kind girl and the witch of the forest",
             "the king's lost ring and the honest fisherman", "a talking golden fish in the village pond",
             "the giant's garden and the little shepherd", "a magic pitcher that never empties"],
    # Panchatantra / Jataka / Hitopadesha fables (ancient, public domain, retold in our own words)
    "panchatantra": ["the monkey and the crocodile", "the clever rabbit and the proud lion",
                     "the blue jackal", "the talkative tortoise and the two geese", "the crows and the cobra",
                     "the brahmin and the three thieves", "the mice that saved the elephants",
                     "the lion, the mouse and the net", "the foolish lion and the jackal's cave",
                     "the four friends: deer, crow, mouse and tortoise", "the heron and the crab",
                     "the monkey king who saved his tribe (Jataka)", "the golden swan (Jataka)",
                     "the loyal mongoose", "the greedy cat who judged two birds"],
    # everyday stories about people that teach a life lesson
    "life": ["a boy who wasted food learns where rice comes from", "a girl who helps a lonely old neighbour",
             "the honest rickshaw puller who returns a lost bag", "a child too busy with the mobile phone",
             "respecting the school teacher", "a piggy bank and the value of saving money",
             "a rich boy and a poor boy become best friends", "telling the truth to mother after breaking a vase",
             "keeping the village clean", "sharing lunch with a new classmate",
             "a father's quiet sacrifice", "a grandmother's lesson about patience",
             "a boy who made fun of others learns kindness", "never giving up after failing an exam",
             "thanking the farmer, the postman and the sweeper"],
    "moral": ["honesty", "greed and its result", "kindness to others", "hard work", "true friendship", "patience",
              "sharing", "respecting elders", "telling lies", "helping the weak", "pride and humility",
              "saving water", "obeying parents", "courage", "gratitude"],
    "animal": ["jungle animals", "a clever fox", "a brave little rabbit", "an elephant family", "birds in a big tree",
               "a lazy lion", "a monkey and a crocodile", "farm animals", "a thirsty crow", "ants and a grasshopper",
               "a peacock and a crow", "sea creatures", "a lost puppy", "a wise owl"],
    "funny": ["a forgetful village man", "a silly king and a clever minister", "a greedy shopkeeper tricked",
              "a lazy servant", "a talking parrot", "a funny school day", "a mix-up at a wedding", "a clumsy thief",
              "a boastful wrestler", "a naughty goat", "a magical cooking pot gone wrong"],
}

# ---- v15: stories for ALL ages ----
CATEGORIES.update({
    # Akbar-Birbal: centuries-old folk anecdotes (public domain), retold in our own words
    "birbal": ["Birbal and the line that became shorter without touching it", "Birbal counts the crows of Agra",
               "Birbal's khichdi that cooked far from the fire", "who is the biggest fool? Birbal's list",
               "Birbal and the mango tree's real owner", "Birbal finds the thief with magic sticks",
               "the emperor's question: what is the best weapon?", "Birbal and the well that was sold, not its water",
               "Birbal brings the emperor 'nothing' as a gift", "Birbal and the jealous courtier's trap",
               "Birbal's answer: how many bangles in your wife's hand?", "Birbal and the donkey's wisdom"],
    # Vikram-Betal (Baital Pachisi, ancient, public domain): every tale ends with Betal's riddle
    "betal": ["the three suitors who brought the princess back to life", "the switched heads of husband and brother",
              "the most sensitive of three queens", "the four brothers who made a lion alive",
              "the thief who laughed and then cried", "who is the real father of the child?",
              "the generous merchant and the sacrifice", "the king's servant who gave everything"],
    "jataka": ["the golden goose that gave one feather at a time", "the monkey bridge: the monkey king saves his tribe",
               "the quail who led his flock to freedom", "the elephant who saved travellers in the desert",
               "the honest woodcutter's choice", "the parrot who would not leave the burning tree",
               "the deer king who offered himself", "the tortoise who could not keep quiet"],
    # our own recurring Bengali para (neighbourhood) family comedy - original characters
    "para": ["Bhombol-da's new bicycle and the whole para chasing it", "the cricket match on the para field",
             "Dadu's lost glasses that were on his head", "the power cut during the big football final",
             "Mashima's secret pickle recipe goes missing", "the para Durga Puja committee's crazy meeting",
             "the new neighbour who says he is a famous singer", "the family wedding where everyone got the date wrong",
             "the morning walk club and the runaway goat", "Kaku's mobile phone that only talks in English"],
    # our own detective duo Jhontu and Mini - original characters, small clever mysteries
    "detective": ["the missing rosogolla from the sweet shop", "the mystery of the midnight bell in the old school",
                  "who took Thakuma's gold locket?", "the footprints that walked backwards",
                  "the secret of the locked attic", "the vanished prize cup of the para club",
                  "the parrot that spoke the thief's name", "the coded letter in the library book"],
    # folk tales from the districts of Bengal (public domain), retold in our own words
    "lok": ["Purulia's Chhau dancer and the forest spirit", "the Bankura terracotta horse that came alive",
            "Coochbehar's clever potter", "the boatman of the Padma and the river goddess's test",
            "Bishnupur's music and the proud king", "the honey collector of Sundarbans and Bonbibi",
            "the Teesta and the shepherd girl", "the weaver of Shantipur's magic sari"],
    # original rhyme-stories (ছড়া) told in verse
    "rhyme": ["the cat who wanted to go to the fair", "the rain that came to a village wedding",
              "the moon who came down to eat pithe", "the clever little ant and the big elephant",
              "the river's song to the sea", "Dadu's umbrella that flew away"],
})
CATEGORIES["life"] += ["an old father waiting at the railway station", "a mother's torn sari and her son's first salary",
                       "the rickshaw puller who paid his daughter's college fees", "two old friends meet after fifty years",
                       "the teacher who never forgot a poor student", "a grandmother's last letter"]
# ---- the great epics and the Gita: told IN ORDER, one episode each week (faithful to the scriptures)
EPIC = {
    "ramayan": ["Ratnakar the robber becomes the sage Valmiki and the first verse is born",
                "King Dasharatha's yajna and the birth of Rama, Lakshmana, Bharata and Shatrughna",
                "Sage Vishwamitra takes young Rama and Lakshmana to protect the yajna (Tadaka is defeated)",
                "Rama frees Ahalya from the curse", "Rama breaks Shiva's bow and marries Sita in Mithila",
                "Queen Kaikeyi asks for her two boons", "Rama, Sita and Lakshmana leave Ayodhya for the forest",
                "Guhak the boatman washes Rama's feet and takes them across the Ganga",
                "Bharata brings Rama's sandals (paduka) back to rule Ayodhya", "life in the Panchavati forest",
                "Surpanakha comes to Panchavati", "the golden deer (Maricha)",
                "Ravana carries Sita away and brave Jatayu fights for her", "Shabari's sweet berries for Rama",
                "Rama meets Hanuman and Sugriva", "Hanuman's great leap across the ocean",
                "Hanuman meets Sita in the Ashoka garden with Rama's ring", "Hanuman's burning tail and Lanka",
                "Vibhishana comes to Rama", "the bridge to Lanka (Ram Setu) and the little squirrel",
                "Angad's foot in Ravana's court", "Lakshmana falls and Hanuman brings the Sanjeevani mountain",
                "Kumbhakarna wakes up", "Rama's Akal Bodhan - the untimely worship of Ma Durga (Krittivasi Ramayan)",
                "Rama's victory over Ravana", "Sita's agni pariksha", "the return to Ayodhya - the first Diwali lamps",
                "Rama's coronation and Ram Rajya"],
    "mahabharat": ["Devavrata's terrible vow - he becomes Bhishma", "the birth of the Pandavas and the Kauravas",
                   "Guru Drona's test - Arjuna sees only the bird's eye", "Ekalavya's devotion to his guru",
                   "Karna comes to the tournament", "the house of lac (Lakshagriha) and the escape",
                   "Bhima saves the village from Bakasura", "Draupadi's swayamvar - Arjuna hits the fish's eye",
                   "Indraprastha and Maya's wonderful palace", "the Rajasuya yajna",
                   "the game of dice", "Krishna protects Draupadi's honour",
                   "the Akshaya Patra and Sage Durvasa's visit", "the Yaksha's questions to Yudhishthira",
                   "the secret year in King Virata's palace", "Krishna's peace mission and his universal form in the court",
                   "Kunti meets Karna", "Arjuna chooses Krishna, Duryodhana chooses the army",
                   "Krishna's Gita on the battlefield of Kurukshetra", "Bhishma on the bed of arrows",
                   "brave Abhimanyu and the Chakravyuha", "Karna gives away his armour and earrings",
                   "the end of the war and Yudhishthira's crowning", "the last journey of the Pandavas and the faithful dog"],
    "gita": ["Chapter 1 - Arjuna's sorrow on the battlefield", "Chapter 2 - the soul never dies; do your duty without "
             "worrying about the result (2.47)", "Chapter 3 - Karma Yoga: selfless work",
             "Chapter 4 - whenever dharma declines, I come (4.7-4.8)", "Chapter 5 - working without attachment",
             "Chapter 6 - the restless mind and meditation", "Chapter 7 - knowing God in everything",
             "Chapter 8 - remembering God at every moment", "Chapter 9 - a leaf, a flower, a fruit or water offered "
             "with love (9.26)", "Chapter 10 - God's glories in the world", "Chapter 11 - the universal form (Vishwarupa)",
             "Chapter 12 - the qualities of a true devotee", "Chapter 13 - the body and the knower of the body",
             "Chapter 14 - the three gunas", "Chapter 15 - the eternal tree", "Chapter 16 - divine and demonic qualities",
             "Chapter 17 - three kinds of faith", "Chapter 18 - surrender to Me (18.66)"],
}
MYTH = ("ramayan", "mahabharat", "gita")
STYLE_3D = os.getenv("CARTOON_STYLE", "3d").lower() != "2d"     # v80: every cartoon in a bright 3D film look
MYTH_STYLE = ("majestic, reverent, high quality 2D Indian devotional animation still for all ages, rich traditional "
              "Indian painting colours (gold, saffron, deep blue, red), divine soft golden light, graceful dignified "
              "faces, traditional iconography, cinematic composition, no text, no letters, no watermark")
if STYLE_3D:
    MYTH_STYLE = ("majestic, reverent, high quality 3D animated Indian devotional feature-film still for all ages, "
                  "smooth stylized 3D characters with graceful dignified faces and gentle expressions, traditional "
                  "iconography and costumes, rich gold, saffron, deep blue and red, divine soft golden light, warm glow, "
                  "cinematic composition, clean and bright, no text, no letters, no watermark")
MYTH_LOOKS = {
    "rama": "Lord Rama: divine young prince with a calm, compassionate face, soft dark-blue (shyam) complexion, long black "
            "hair, tall golden crown (mukut), tilak on the forehead, yellow silk dhoti and saffron-gold angavastram, "
            "gold ornaments, holding a great bow (Kodanda) with a quiver on his back, soft golden halo",
    "sita": "Mother Sita: graceful young princess with a gentle serene face, long black braid with flowers, red-and-gold "
            "silk sari, gold jewellery, red sindoor, soft divine glow",
    "lakshmana": "Lakshmana: loyal young prince, fair complexion, golden crown, saffron dhoti, bow and quiver, alert "
                 "devoted expression",
    "hanuman": "Lord Hanuman: mighty, devoted vanara with a reddish-orange face and body, golden crown, red dhoti, "
               "golden gada (mace) on his shoulder, long tail, eyes full of devotion, folded hands when near Rama",
    "ravana": "Ravana: proud ten-headed king of Lanka, ten golden crowns, dark royal robes with gold, thick moustache, "
              "fierce but not gory",
    "dasharatha": "King Dasharatha: elderly kind king, white beard, golden crown, royal red robes",
    "krishna": "Lord Krishna: divine young man with blue skin, peacock feather in a golden crown, yellow silk dhoti "
               "(pitambar), flower garland (vaijayanti), gentle smile, gold ornaments, soft golden halo",
    "arjuna": "Arjuna: brave warrior prince, fair complexion, golden crown, white-and-gold armour, the Gandiva bow",
    "bhishma": "Bhishma: very old dignified warrior, long white hair and beard, white robes, calm strong eyes",
    "yudhishthira": "Yudhishthira: calm righteous king, short beard, golden crown, white and gold royal robes",
    "bhima": "Bhima: huge strong warrior, broad chest, golden crown, orange dhoti, a big gada (mace)",
    "draupadi": "Draupadi: dignified queen with dark complexion and bright eyes, long open black hair, red and gold sari",
    "karna": "Karna: noble warrior with shining golden armour (kavacha) and golden earrings (kundala), fair face, bow",
    "duryodhana": "Duryodhana: proud prince, thick moustache, dark purple and gold robes, golden crown, mace",
    "kunti": "Mother Kunti: graceful elderly queen, white sari with a thin gold border, kind sad eyes",
}
MYTH_ALIASES = {"ram": "rama", "sri ram": "rama", "shri ram": "rama", "lakshman": "lakshmana", "laxman": "lakshmana",
                "hanuman": "hanuman", "ravan": "ravana", "dasharath": "dasharatha", "dashrath": "dasharatha",
                "arjun": "arjuna", "bhishma": "bhishma", "yudhishthir": "yudhishthira", "bheem": "bhima",
                "bhim": "bhima", "duryodhan": "duryodhana", "sri krishna": "krishna", "shri krishna": "krishna"}
# the weekly routine: the 1 PM story of each day is always this series (Mon=0 ... Sun=6)
DAY_SPECIAL = {0: "gopal", 1: "folk", 2: "birbal", 3: "ramayan", 4: "betal", 5: "mahabharat", 6: "gita"}
# the weekly programme (0 = Monday) - every day and time has its own kind of story, like a children's TV channel
MORNING_GRID = {0: "learn", 1: "cnotun", 2: "keno", 3: "learn", 4: "jataka", 5: "animal", 6: "gita"}
# v100: Wednesday 8 AM = 'সায়নের কেন?' (Sayan asks one 'why?', his father Sumon answers with a little adventure)
# v83 ('learn', Monday and Thursday 8 AM): little learning videos for small children, in order (see LEARN)
EVENING_GRID = {0: "cnotun", 1: "detective", 2: "birbal", 3: "ramayan", 4: "betal", 5: "cnotun", 6: "mahabharat"}
# v80 ('cnotun'): our five NEW cartoon series take turns there (see CARTOON_SERIES)
SERIES_CATS = ("adventure", "detective", "folk", "para")      # big stories told in 2-3 parts at 7 PM
# ---- v118 (your wish, 19 Nov 2026): EVERY NIGHT (7 PM) a devotional series - the leelas, the birth stories and the
# folk tales of the best-loved gods, each series IN ORDER, one episode on its own night of the week. Every episode is
# first looked up on Google (scriptures and well-known traditional tellings) and told FAITHFULLY - nothing invented.
GOD_SERIES = {
    "krishna": {"bn": "শ্রীকৃষ্ণের লীলা", "hi": "श्रीकृष्ण लीला", "source": "the Bhagavata Purana (10th canto), the Harivamsha and the Vishnu Purana",
                "eps": ["the birth of Krishna in Kamsa's prison and Vasudeva carrying him across the Yamuna to Gokul",
                        "baby Krishna and the demoness Putana", "Shakatasura and Trinavarta - the cart and the whirlwind",
                        "Sage Garga names Krishna and Balarama", "Krishna the butter thief (Makhan Chor) of Gokul",
                        "Yashoda sees the whole universe in Krishna's mouth",
                        "Damodar leela - Yashoda ties Krishna to the mortar and the two Yamalarjuna trees",
                        "the move to Vrindavan; Vatsasura and Bakasura", "Aghasura, the giant python",
                        "Brahma hides the calves and the cowherd boys", "Krishna and the serpent Kaliya in the Yamuna",
                        "Dhenukasura in the palm forest", "Krishna swallows the forest fire",
                        "Krishna lifts the Govardhan hill and Indra bows", "the magic of Krishna's flute in Vrindavan",
                        "Akrura comes to take Krishna and Balarama to Mathura", "Kamsa's end and the freeing of Devaki and Vasudeva",
                        "Sandipani's ashram: Krishna, Balarama and Sudama study together", "the building of Dwarka",
                        "Rukmini's letter and her marriage to Krishna", "the Syamantaka jewel",
                        "Sudama's handful of rice in Dwarka", "Krishna and Draupadi's endless sari"]},
    "hanuman": {"bn": "হনুমানের কথা", "hi": "हनुमान कथा", "source": "the Valmiki Ramayana, Krittivas's Bengali Ramayana and the well-known Puranic tellings",
                "eps": ["the birth of Hanuman - Anjana, Kesari and Pavan Dev", "baby Hanuman leaps to eat the sun",
                        "the gods' boons to Hanuman", "the sages' curse: Hanuman forgets his own strength",
                        "Hanuman learns from Surya Dev", "Hanuman meets Rama and Lakshmana in the forest",
                        "Hanuman makes Rama and Sugriva friends", "Jambavan reminds Hanuman of his strength",
                        "the great leap: Mainaka, Surasa and Simhika", "Hanuman and Lankini at the gate of Lanka",
                        "Hanuman finds Mother Sita in the Ashoka garden", "Hanuman in Ravana's court",
                        "Lanka burns - Hanuman's tail", "Hanuman brings the news to Rama",
                        "Hanuman carries the Sanjeevani mountain", "Hanuman rescues Rama and Lakshmana from Ahiravana",
                        "Hanuman shows Rama and Sita in his heart (the pearl necklace)",
                        "Hanuman and Bhima - the old monkey's tail", "Hanuman on Arjuna's chariot flag"]},
    "mahadev": {"bn": "মহাদেবের কথা", "hi": "महादेव कथा", "source": "the Shiva Purana, the Linga Purana, the Skanda Purana and Bengali Shiva-mangal tradition",
                "eps": ["the endless pillar of light - Brahma, Vishnu and the first Shiva Linga",
                        "Sati, daughter of Daksha, marries Shiva", "Daksha's yajna and Sati's sacrifice",
                        "the Shakti Peethas", "Parvati's tapasya for Shiva", "Kamadeva and Shiva's third eye",
                        "the marriage of Shiva and Parvati", "the birth of Ganesha and his elephant head",
                        "Kartikeya and Tarakasura", "the churning of the ocean - Shiva becomes Neelkanth",
                        "Bhagiratha brings Ganga down to earth on Shiva's hair",
                        "child Markandeya and Yama - Shiva protects his devotee", "the hunter Kannappa's devotion",
                        "Ravana lifts Kailash and sings the Shiva Tandava", "Bhasmasura's boon",
                        "Shiva as the hunter (Kirata) and Arjuna", "the hunter's night of Shivaratri",
                        "Nandi, Shiva's devoted bull", "Ardhanarishvara - half Shiva, half Parvati",
                        "Shiva and Annapurna - the begging bowl"]},
    "jagannath": {"bn": "জগন্নাথের কথা", "hi": "जगन्नाथ कथा", "source": "the Skanda Purana (Utkala Khanda), Odia and Bengali Jagannath tradition",
                  "eps": ["King Indradyumna's dream and the search for Nila Madhava",
                          "Vidyapati, Lalita and Vishvavasu - the hidden Nila Madhava",
                          "the holy log (daru) comes from the sea",
                          "the old carpenter and the closed door - why the deities are unfinished",
                          "Jagannath, Balabhadra and Subhadra - who they are", "Snana Yatra and the fortnight of rest (Anasara)",
                          "the first Rath Yatra - three chariots", "Gundicha, the aunt's house",
                          "Hera Panchami - Ma Lakshmi's anger", "Karma Bai's morning khichdi",
                          "Salabega - the chariot that waited for its devotee", "Dasia Bauri's coconut",
                          "Bandhu Mohanty's hungry family", "Manika the milkmaid and the two riders",
                          "the 56 bhog (Chhappan Bhog) of Jagannath", "Sri Chaitanya Mahaprabhu at Puri",
                          "Nabakalebara - the new bodies of the Lord", "the Mahesh Rath Yatra of Serampore, Bengal"]},
    "devdevi": {"bn": "দেবদেবীর জন্মকথা", "hi": "देवी-देवताओं की कथा", "source": "the Puranas (Markandeya, Vishnu, Bhagavata, Devi Bhagavata) and Bengali Mangal-kavya tradition",
                "eps": ["the birth of Ma Durga and Mahishasura", "Ma Kali and Raktabija (told gently)",
                        "Ma Lakshmi rises from the churning ocean", "Ma Saraswati, goddess of learning",
                        "Ganesha and the curse of the moon", "Kartik, the warrior god",
                        "Ma Manasa, Chand Saudagar and Behula", "Vishnu's first avatar - Matsya, the fish",
                        "Kurma - the tortoise under the mountain", "Varaha lifts the earth",
                        "Prahlad and Narasimha", "Vamana and King Bali", "child Dhruva becomes the pole star",
                        "Savitri wins back Satyavan from Yama", "Ma Lakshmi on Kojagari Purnima",
                        "Ma Annapurna of Kashi", "Ma Shitala (told as tradition tells it)", "Shashthi Ma and the children"]},
}
try:                                                 # (owner, 16 Dec 2026) the life of Sadhak Bamakhepa, every night
    import sadhak_series as SADHAK
    if SADHAK.on():
        GOD_SERIES[SADHAK.SID] = {"bn": "সাধক বামাক্ষ্যাপা", "hi": "साधक बामाखेपा", "en": "Sadhak Bamakhepa",
                                  "source": "the saved life of Sadhak Bamakhepa (assets/series/bamakhepa.json: Wikipedia "
                                            "and the sources listed there)", "eps": SADHAK.topics()}
except Exception as _e:
    SADHAK = None
EPIC.update({k: v["eps"] for k, v in GOD_SERIES.items()})
MYTH = MYTH + tuple(GOD_SERIES)
for _k, _g in GOD_SERIES.items():
    LANGS["bn"]["labels"][_k] = LANGS["bn"]["series_titles"][_k] = _g["bn"]
    LANGS["hi"]["labels"][_k] = LANGS["hi"]["series_titles"][_k] = _g["hi"]
    CATEGORIES[_k] = list(_g["eps"])
# the nights: Mon Mahadev (Somvar), Tue Hanuman, Wed Krishna, Thu Ramayan, Fri Jagannath, Sat Mahabharat, Sun the gods' births
GOD_NIGHT_GRID = {0: "mahadev", 1: "hanuman", 2: "krishna", 3: "ramayan", 4: "jagannath", 5: "mahabharat", 6: "devdevi"}
if os.getenv("GOD_NIGHT", "1") != "0":
    EVENING_GRID = dict(GOD_NIGHT_GRID)

# ---- owner 28-29 Nov 2026: MANY MORE KINDS of story - what Indian families watch most on YouTube now (magic stories,
# Tenali Raman, Sheikh Chilli, Mulla Nasruddin, the Arabian Nights, Aesop, funny friendly ghosts, science
# adventures). All are public-domain folk material or our own new stories. They take the 7 AM place every second
# week (NEW_KIDS_KINDS=0 turns this off); the old programme runs in the other weeks, so nothing old is lost.
NEW_KIDS = {
    "jadu": {"bn": "জাদুর গল্প", "hi": "जादुई कहानी",
             "rule": "This is a MAGIC STORY (জাদুর গল্প / जादुई कहानी) - our own new fairy-tale: one magic object or "
                     "power (a pot that never empties, a brush whose pictures come alive, shoes that walk by "
                     "themselves) given to a poor but kind child; greed misuses it and fails, kindness uses it well. "
                     "Wonder, colour and a clear, gentle lesson. Never copy a known channel's story or characters.",
             "ideas": ["a magic paint brush whose pictures come alive", "a cooking pot that never empties for a kind girl",
                       "a talking mirror that only tells the truth", "magic slippers that walk to whoever needs help",
                       "a seed that grows a tree of sweets overnight", "a magic flute that makes the rain come",
                       "a lamp that grants one wish - but only an unselfish one", "a flying mat of an old weaver",
                       "a magic school bag that answers homework questions with riddles", "a golden fish in the village pond"]},
    "tenali": {"bn": "তেনালি রামের বুদ্ধি", "hi": "तेनाली रामा",
               "rule": "This is a TENALI RAMA story (folk anecdotes of King Krishnadevaraya's court, Vijayanagara, "
                       "public domain) - retell it in your OWN words with new dialogue; Tenali's wit solves the "
                       "problem, the proud courtier is gently embarrassed, the king laughs. Looks: Tenali - thin, "
                       "lively eyes, tuft of hair, white dhoti and angavastram, a sandal-paste mark; King "
                       "Krishnadevaraya - tall, moustache, jewelled turban, royal silk.",
               "ideas": ["Tenali Rama and the thieves who watered his garden", "Tenali and the cat that hated milk",
                         "Tenali Rama and the wrestler from far away", "Tenali and the golden mangoes",
                         "the king's dream palace and Tenali", "Tenali Rama and the clever horse trade",
                         "Tenali and the brinjals of the royal garden", "Tenali Rama and the proud scholar"]},
    "sheikh": {"bn": "শেখচিল্লির মজা", "hi": "शेखचिल्ली",
               "rule": "This is a SHEIKH CHILLI story (old North-Indian folk humour, public domain): the lovable "
                       "day-dreamer whose big dreams make him drop what he is carrying. Retell in your OWN words, warm "
                       "and funny, never mocking - at the end he learns one small thing. Looks: young man, round "
                       "cheerful face, small cap, long kurta, always a basket or a pot.",
               "ideas": ["Sheikh Chilli's pot of oil and the dream of riches", "Sheikh Chilli rides the wrong horse",
                         "Sheikh Chilli is sure he is dead", "Sheikh Chilli goes to buy a cow",
                         "Sheikh Chilli cuts the branch he sits on", "Sheikh Chilli's first job at the market"]},
    "mulla": {"bn": "মোল্লা নাসিরুদ্দিনের গল্প", "hi": "मुल्ला नसरुद्दीन",
              "rule": "This is a MULLA NASRUDDIN tale (centuries-old folk wisdom of Asia, public domain), retold in "
                      "your OWN words: a funny, upside-down answer that hides a wise lesson. Gentle, for all ages. "
                      "Looks: old man, white beard, big turban, long coat, his donkey.",
              "ideas": ["Mulla looks for his key under the lamp", "Mulla's donkey and the people who always complain",
                        "Mulla's coat goes to the feast", "the pot that gave birth", "Mulla teaches the village",
                        "Mulla and the smell of the soup"]},
    "arabian": {"bn": "আরব্য রজনীর গল্প", "hi": "अलिफ लैला की कहानी",
                "rule": "This is a tale from the ARABIAN NIGHTS (One Thousand and One Nights, public domain), retold "
                        "gently for children in your OWN words: desert towns, bazaars, a brave ordinary hero. Draw "
                        "the characters freshly from the old tale - never like any film's or studio's version.",
                "ideas": ["Ali Baba and the forty thieves - Marjina's cleverness", "Sindbad's first voyage: the island that was a whale",
                          "the fisherman and the genie in the bottle", "the magic horse of ebony wood",
                          "Sindbad and the giant roc bird", "the merchant and the date stone"]},
    "aesop": {"bn": "ঈশপের গল্প", "hi": "ईसप की कहानियाँ",
              "rule": "This is one of AESOP'S FABLES (ancient Greece, public domain), retold in your OWN words with an "
                      "Indian village setting, lively animal voices and the classic lesson said clearly at the end.",
              "ideas": ["the hare and the tortoise", "the lion and the mouse", "the fox and the grapes",
                        "the boy who cried wolf", "the ant and the dove", "the north wind and the sun",
                        "the dog and his reflection", "the goose with the golden eggs", "the town mouse and the country mouse"]},
    "bhootmoja": {"bn": "মজার ভূতের গল্প", "hi": "मज़ेदार भूत की कहानी",
                  "rule": "This is a FUNNY FRIENDLY GHOST story for children (never frightening): a shy, kind little "
                          "ghost who is more scared of people than they of him, a village mix-up, lots of laughter, "
                          "and friendship at the end. No horror, no blood, nothing dark for small children.",
                  "ideas": ["the little ghost who was afraid of the dark", "the ghost who wanted to go to school",
                            "a ghost in the sweet shop who loves rasgullas", "the ghost who lost his 'boo'",
                            "the banyan-tree ghost helps a lost child home", "a ghost's first birthday party"]},
    "bigyan": {"bn": "বিজ্ঞানের মজার গল্প", "hi": "विज्ञान की मज़ेदार कहानी",
               "rule": "This is a SCIENCE ADVENTURE for children: two curious kids and a friendly robot or grandpa "
                       "scientist discover ONE true science fact on a small adventure (space, dinosaurs, the body, "
                       "weather, plants). Every fact must be correct and simply explained; a little experiment the "
                       "child can try safely at home with an adult.",
               "ideas": ["a trip to the Moon - why the Moon changes its shape", "the dinosaurs - how we know they lived",
                         "where the rain comes from", "why the sky is blue", "how a seed becomes a tree",
                         "the journey of food in our tummy", "magnets - the invisible pull", "why we have day and night"]},
    # ---- for the WHOLE family, grown-ups too (owner 29 Nov 2026: "not only for kids")
    "poribar": {"bn": "পরিবারের গল্প", "hi": "परिवार की कहानी",
                "rule": "This is a FAMILY DRAMA for all ages (the kind of emotional family cartoon story Indian families "
                        "watch most): our own new story of one family - a son and his old parents, two brothers and "
                        "their shares, a daughter-in-law and her mother-in-law, a poor and a rich relative. Real adult "
                        "feelings and worries, misunderstanding, pride, sacrifice; a warm, honest ending without a "
                        "sermon. Nobody is a cartoon villain; nothing vulgar or cruel.",
                "ideas": ["the old father who was sent to the city's old-age home", "two brothers divide the house - and the mango tree",
                          "the daughter-in-law who secretly saved for her mother-in-law's operation",
                          "the son who forgot his mother's birthday for the first job", "a poor uncle at a rich nephew's wedding",
                          "the grandmother's recipe book that brings the family back", "the sister who gave up her studies for her brother",
                          "the proud father and the daughter who wants to be a bus driver"]},
    "gram": {"bn": "গ্রামের গল্প", "hi": "गाँव की कहानी",
             "rule": "This is a VILLAGE LIFE story for all ages: our own new story of a Bengal / North-India village - "
                     "farmers, the haat, the pond, the panchayat, the monsoon, the harvest; real village problems "
                     "(a dry well, a moneylender, a flood, a road) solved by the people themselves, with humour and heart.",
             "ideas": ["the village that dug its own pond in the drought", "the honest milkman and the clever moneylender",
                       "the girl who brought electricity to her village", "the haat-day quarrel over a goat",
                       "the old boatman and the new bridge", "the village drama troupe's last show"]},
    "itihas": {"bn": "ইতিহাসের সত্যি গল্প", "hi": "इतिहास की सच्ची कहानी",
               "rule": "This is a TRUE HISTORY story for all ages: one real, well-documented event or episode from "
                       "Indian history, told faithfully as a story with dialogue. Every name, date and fact must be "
                       "historically correct and widely recorded; invented dialogue only for small everyday moments; "
                       "nothing political today, nothing disrespectful to any community.",
               "ideas": ["young Ishwar Chandra Vidyasagar reads by the streetlamp", "Netaji's great escape from his Kolkata house (1941)",
                         "Kadambini Ganguly, one of India's first women doctors", "Jagadish Chandra Bose shows that plants feel",
                         "the building of the Howrah Bridge", "Rani Rashmoni and the fishermen of the Ganga",
                         "young Rabindranath's first school days", "Satyendra Nath Bose's letter to Einstein"]},
    "prerona": {"bn": "অনুপ্রেরণার গল্প", "hi": "प्रेरणा की कहानी",
                "rule": "This is an INSPIRING story for all ages: our own new story (not a real living person) of an "
                        "ordinary person who does not give up - a tea-seller's son, a girl from a fishing village, an old "
                        "man who learns to read. Real struggle, real setbacks, an earned, believable success.",
                "ideas": ["the tea-seller's son who became a doctor", "the 60-year-old grandmother who learns to read",
                          "a fisherman's daughter who becomes a swimmer", "the school peon who saved one rupee a day for a library",
                          "the boy without a cricket bat", "the rickshaw puller who taught street children every evening"]},
    "rohosyo": {"bn": "রহস্যের গল্প", "hi": "रहस्य की कहानी",
                "rule": "This is a MYSTERY for all ages (not scary): our own new case - a theft at a wedding, a lost "
                        "will, a strange letter, a missing painting - solved by a sharp, ordinary person (a retired "
                        "schoolteacher, a young postman) with fair clues shown early; grown-ups can play along.",
                "ideas": ["the missing necklace at the wedding house", "the will hidden in the old clock",
                          "the stranger who came to the village every Thursday", "the painting that changed overnight",
                          "the letter with no stamp", "who ate the zamindar's sweets?"]},
}
for _k, _v in NEW_KIDS.items():
    CATEGORIES[_k] = list(_v["ideas"])
    LANGS["bn"]["labels"][_k] = _v["bn"]
    LANGS["hi"]["labels"][_k] = _v["hi"]
# the 7 AM programme of every second week (each day takes its kinds in turn, week after week) (Wednesday 'keno', Thursday 'learn' and Sunday 'gita' stay every week)
MORNING_GRID_B = {0: ("jadu", "poribar"), 1: ("tenali", "gram", "sheikh", "mulla"), 2: ("keno",), 3: ("learn",),
                  4: ("arabian", "itihas", "aesop"), 5: ("rohosyo", "bhootmoja", "prerona", "bigyan"), 6: ("gita",)}


def morning_cat(day=None):
    """the 7 AM kind of story of that date (the old grid in odd ISO weeks, the new kinds in even ones)"""
    day = day or dt.datetime.now(extras.IST).date()
    wk = day.isocalendar()[1]
    if os.getenv("NEW_KIDS_KINDS", "1") == "0" or wk % 2:
        return MORNING_GRID[day.weekday()]
    opts = MORNING_GRID_B[day.weekday()]
    return opts[(wk // 2) % len(opts)]
MYTH_LOOKS.update({
    "shiva": "Lord Shiva (Mahadev): calm, serene, compassionate face, soft blue-grey skin, matted hair in a top-knot with "
             "the crescent moon and the river Ganga flowing from it, third eye closed as a soft mark, blue throat, a "
             "snake around the neck, rudraksha beads, tiger-skin cloth, holding the trishul with a small damaru, ash marks",
    "parvati": "Mother Parvati: graceful, gentle goddess, fair glowing skin, red-and-gold sari, gold crown, sindoor, "
               "kind loving eyes, lotus in hand",
    "ganesha": "Lord Ganesha: elephant head with one broken tusk, kind smiling eyes, round belly, four arms (a modak, a "
               "lotus, an axe, blessing hand), red-and-gold dhoti, golden crown, his little mouse (Mushika) beside him",
    "jagannath": "Lord Jagannath: the traditional Puri wooden deity - dark (black) round face, huge round white eyes with "
                 "black centres, a wide red smile, short arms without hands, decorated with flowers and gold ornaments",
    "balabhadra": "Lord Balabhadra: the traditional Puri wooden deity - white face, big round eyes, short arms, flowers",
    "subhadra": "Mother Subhadra: the traditional Puri wooden deity - yellow face, big round eyes, no arms, between "
                "her two brothers",
    "yashoda": "Mother Yashoda: loving village mother of Gokul, wheat skin, simple red-bordered sari, hair in a bun, "
               "gold nose ring, kind laughing eyes",
    "balarama": "Balarama: Krishna's fair elder brother, white-golden skin, blue clothes, a plough (hala) on his shoulder",
    "vishnu": "Lord Vishnu: four-armed, blue skin, golden crown, yellow silk, holding the conch, the discus (chakra), "
              "the mace and the lotus, peaceful face, resting on the serpent Shesha or standing in golden light",
    "lakshmi": "Mother Lakshmi: radiant goddess on a pink lotus, red-and-gold sari, gold crown, gold coins flowing "
               "from one hand, white owl nearby",
    "durga": "Ma Durga: ten-armed radiant goddess on a lion, red-and-gold sari, golden crown, calm powerful face, "
             "divine weapons held gracefully, no blood",
    "saraswati": "Ma Saraswati: serene goddess in a white sari on a white swan, playing the veena, a book in hand",
    "kali": "Ma Kali: the loving mother form - dark blue skin, gentle eyes, protective blessing hand raised, red "
            "flowers, golden glow; no weapons, no heads, no blood (told gently for families)",
    "radha": "Radha: graceful young cowherd girl of Vrindavan, fair skin, pink-and-gold lehenga, flowers in her hair",
    "nanda": "Nanda Baba: kind elderly cowherd chief of Gokul, white beard, white turban, simple yellow clothes",
    "kamsa": "Kamsa: proud cruel king of Mathura, dark royal robes, golden crown, thick moustache (fierce, not gory)",
    "sudama": "Sudama: thin poor Brahmin friend, kind face, tattered white dhoti, a small cloth bundle of rice",
})
MYTH_ALIASES.update({"shiv": "shiva", "mahadev": "shiva", "lord shiva": "shiva", "shib": "shiva", "parboti": "parvati",
                     "ganesh": "ganesha", "gonesh": "ganesha", "jagannatha": "jagannath", "balaram": "balarama",
                     "balabhadra": "balabhadra", "yashoda maa": "yashoda", "lokkhi": "lakshmi", "laxmi": "lakshmi",
                     "kali maa": "kali", "ma kali": "kali", "ma durga": "durga", "saraswati maa": "saraswati",
                     "radhe": "radha", "kansa": "kamsa"})
if SADHAK is not None and SADHAK.SID in GOD_SERIES:
    MYTH_LOOKS.update(SADHAK.data()["looks"])
    MYTH_ALIASES.update({"bamakhyapa": "bamakhepa", "bama khepa": "bamakhepa", "bamdev": "bamakhepa",
                         "bamacharan": "bamakhepa", "little bama": "bama_balak", "young bama": "bama_balak",
                         "bama": "bama_balak", "kailashpati baba": "kailashpati", "kailaspati baba": "kailashpati",
                         "kailashpati": "kailashpati", "ma tara": "tara", "mother tara": "tara",
                         "rajkumari devi": "rajkumari", "sarbananda": "sarbananda", "sarvananda": "sarbananda"})
GOD_RULE = (
    "This is an episode of our nightly devotional series '{name}', told IN ORDER - episode {ep}: {topic}. Follow "
    "{source} FAITHFULLY. Never invent an event, a miracle, a person, a boon, a curse or a dialogue's meaning that the "
    "tradition does not have - people's faith must never be hurt. If tellings differ, follow the best-known Bengali "
    "telling and the narrator may say 'কোনো কোনো মতে...'. Every name, relationship and place correct. The god is "
    "shown with deep devotion, dignity and glory (bhakti) - never a joke, never silly or cute, never disrespectful; "
    "use respectful Bengali for the gods (আপনি-forms: 'বললেন', 'গেলেন', 'শ্রীকৃষ্ণ', 'মহাদেব', 'প্রভু জগন্নাথ'). "
    "Fights and demons with grandeur but no blood, no gore, nothing that frightens children. Make it gripping and "
    "moving like a great devotional film: the FIRST line opens on this episode's most striking moment (a question - "
    "e.g. the yajna fire blazing and a divine figure rising), then the leela step by step in order, its turning point, "
    "its divine moment, then its meaning (the bhakti lesson) and one line that makes viewers wait for the next "
    "episode. No modern people, no Sumon or Sayan inside the scripture story.")


# v80: five ORIGINAL cartoon series with their own recurring children and friends, shaped after the kinds of
# cartoons Indian families watch most on YouTube now (friendly-ghost cartoons, magic objects, kid detectives,
# grandma's tales, a funny robot) - our own characters and stories only, never a copy of any show.
CARTOON_SERIES = {
    "bhutu": {"bn": "ভুতুর কাণ্ড", "hi": "भूतू के कारनामे",
              "rule": ("OUR OWN SERIES 'BHUTU' (one complete episode): BHUTU is a tiny, round, friendly little ghost who "
                       "lives in the old banyan tree of a Bengal village - funny, kind, never scary; he can float, turn "
                       "invisible and get into silly trouble. His two human friends TUBLU and MINI keep his secret. Every "
                       "episode Bhutu tries to help, makes a funny mess, and the friends fix it together with a lesson "
                       "(kindness, honesty, courage). Absolutely nothing frightening for small children. Use EXACTLY "
                       "these looks: [{\"name\": \"Bhutu\", \"gender\": \"male\", \"age\": \"child\", \"kind\": \"magic friend\", "
                       "\"look\": \"a tiny round soft white friendly little ghost, glowing gently, big shiny black eyes, "
                       "rosy cheeks, a happy wide smile, a tiny curl on top, a small orange scarf\"}, {\"name\": \"Tublu\", "
                       "\"gender\": \"male\", \"age\": \"child\", \"kind\": \"human\", \"look\": \"a cheerful Bengali boy "
                       "of about nine, messy black hair, a yellow T-shirt, blue shorts, a band-aid on one knee\"}, "
                       "{\"name\": \"Mini\", \"gender\": \"female\", \"age\": \"child\", \"kind\": \"human\", \"look\": "
                       "\"a clever Bengali girl of about eight, two pigtails with red ribbons, a pink frock with white dots, "
                       "big round glasses\"}]. The TITLE starts with 'ভুতুর কাণ্ড: ' (Hindi: 'भूतू के कारनामे: ')."),
              "ideas": ["Bhutu helps at the village fair", "Bhutu and the lost goat", "Bhutu learns to say sorry",
                        "Bhutu and the school sports day", "Bhutu's first rainy day"],
              "q": {"bn": ["ভূতের কার্টুন", "bhuter cartoon", "মজার ভূতের কার্টুন"], "hi": ["bhoot wala cartoon", "funny bhoot cartoon"]}},
    "jadu": {"bn": "জাদু পেন্সিল", "hi": "जादुई पेंसिल",
             "rule": ("OUR OWN SERIES 'THE MAGIC PENCIL' (one complete episode; the magic-brush idea is an old folk "
                      "motif, our story and people are new): RIMLI, a kind village girl, has a magic pencil - whatever she "
                      "draws becomes real for one day. Every episode she draws something to help someone, it goes "
                      "funnily or a little wrong, and she learns to use it wisely; greedy people never get the pencil. "
                      "Use EXACTLY these looks: [{\"name\": \"Rimli\", \"gender\": \"female\", \"age\": \"child\", "
                      "\"kind\": \"human\", \"look\": \"a bright Bengali girl of about ten, long black braid with a yellow "
                      "ribbon, a sky-blue frock, a small cloth school bag, holding a glowing golden pencil\"}, {\"name\": "
                      "\"Bhola\", \"gender\": \"male\", \"age\": \"child\", \"kind\": \"animal\", \"look\": \"Rimli's "
                      "fluffy brown-and-white puppy with floppy ears and a red collar\"}]. The TITLE starts with "
                      "'জাদু পেন্সিল: ' (Hindi: 'जादुई पेंसिल: ')."),
             "ideas": ["Rimli draws a bridge over the river", "Rimli draws rain for the dry village", "Rimli draws a friend for a lonely boy"],
             "q": {"bn": ["জাদুর গল্প কার্টুন", "jadu pencil cartoon bangla"], "hi": ["jadui pencil cartoon", "जादुई पेंसिल"]}},
    "tukai": {"bn": "টুকাই গোয়েন্দা", "hi": "टुकाई जासूस",
              "rule": ("OUR OWN SERIES 'TUKAI THE DETECTIVE' (one complete case): TUKAI, a ten-year-old boy detective with a "
                       "magnifying glass, and his clever dog BHULU solve a small mystery in their Kolkata para (a missing "
                       "cricket ball, the sweet shop's vanished rasgullas ...). Fair clues the viewers can follow, no "
                       "crime, nobody hurt, the culprit is forgiven. Use EXACTLY these looks: [{\"name\": \"Tukai\", "
                       "\"gender\": \"male\", \"age\": \"child\", \"kind\": \"human\", \"look\": \"a smart Bengali boy of "
                       "about ten, short neat hair, a brown checked cap, an orange half-sleeve shirt, khaki shorts, a big "
                       "magnifying glass\"}, {\"name\": \"Bhulu\", \"gender\": \"male\", \"age\": \"young\", \"kind\": "
                       "\"animal\", \"look\": \"a clever golden-brown street dog with one white ear and a blue collar\"}]. "
                       "The TITLE starts with 'টুকাই গোয়েন্দা: ' (Hindi: 'टुकाई जासूस: ')."),
              "ideas": ["the case of the missing cricket ball", "who ate the sweet shop's rasgullas", "the mystery of the midnight bell"],
              "q": {"bn": ["গোয়েন্দা কার্টুন", "detective cartoon bangla"], "hi": ["jasoos cartoon hindi", "detective cartoon kids"]}},
    "didima": {"bn": "দিদিমার ঝুলি", "hi": "नानी की पोटली",
               "rule": ("OUR OWN SERIES 'GRANDMA'S BAG OF TALES' (one complete episode): at night grandma DIDIMA tells her "
                        "grandchildren PUPU and TATAI a NEW fairy tale (রূপকথা - kings, queens, talking birds, magic, an "
                        "old public-domain style but your own new story), and the children ask little questions in between; "
                        "it ends with a warm lesson and the children falling asleep. Use EXACTLY these looks: [{\"name\": "
                        "\"Didima\", \"gender\": \"female\", \"age\": \"old\", \"kind\": \"human\", \"look\": \"a sweet "
                        "Bengali grandmother of about seventy, white hair in a bun, round glasses, a white saree with a thin "
                        "red border, a warm shawl, a cloth bag of stories\"}, {\"name\": \"Pupu\", \"gender\": \"female\", "
                        "\"age\": \"child\", \"kind\": \"human\", \"look\": \"a little Bengali girl of about seven, short bob "
                        "hair, a purple night frock\"}, {\"name\": \"Tatai\", \"gender\": \"male\", \"age\": \"child\", "
                        "\"kind\": \"human\", \"look\": \"a little Bengali boy of about nine, curly hair, green striped "
                        "pyjamas\"}]. The TITLE starts with 'দিদিমার ঝুলি: ' (Hindi: 'नानी की पोटली: ')."),
               "ideas": ["the princess who talked to the moon", "the seven-coloured bird of the king's garden", "the poor boy and the golden fish"],
               "q": {"bn": ["ঠাকুরমার ঝুলি কার্টুন", "rupkothar golpo cartoon"], "hi": ["nani ki kahani cartoon", "dadi maa ki kahaniyan"]}},
    "robi": {"bn": "রোবট রবি", "hi": "रोबोट रवि",
             "rule": ("OUR OWN SERIES 'ROBOT ROBI' (one complete episode): ROBI, a small friendly home robot, lives with "
                      "the Sen family in Kolkata and their girl JHILIK. Robi is clever with machines but does not understand "
                      "people's feelings - every episode he gets something funny wrong and Jhilik teaches him a human "
                      "value (sharing, patience, respect for elders); light science facts, lots of laughs. Use EXACTLY "
                      "these looks: [{\"name\": \"Robi\", \"gender\": \"male\", \"age\": \"child\", \"kind\": \"robot\", "
                      "\"look\": \"a small round friendly white-and-sky-blue robot with a screen face showing two big blue "
                      "LED eyes and a smile, a little antenna with a red light, small wheels instead of feet\"}, {\"name\": "
                      "\"Jhilik\", \"gender\": \"female\", \"age\": \"child\", \"kind\": \"human\", \"look\": \"a lively "
                      "Bengali girl of about ten, ponytail, a yellow T-shirt with a star, denim dungarees\"}]. The TITLE "
                      "starts with 'রোবট রবি: ' (Hindi: 'रोबोट रवि: ')."),
             "ideas": ["Robi tries to cook luchi", "Robi and Grandpa's old radio", "Robi learns to share"],
             "q": {"bn": ["রোবট কার্টুন বাংলা", "robot cartoon bangla"], "hi": ["robot cartoon hindi", "रोबोट कार्टून"]}},
}
# v83: what the little ones learn, one lesson each Monday and Thursday morning, in this order (then from the start)
LEARN = ["the first 6 vowels of the alphabet of the story language (Bengali: অ আ ই ঈ উ ঊ / Hindi: अ आ इ ई उ ऊ)",
         "the next vowels of the alphabet (Bengali: ঋ এ ঐ ও ঔ / Hindi: ऋ ए ऐ ओ औ)",
         "consonants 1-5 (Bengali: ক খ গ ঘ ঙ / Hindi: क ख ग घ ङ)", "consonants 6-10 (Bengali: চ ছ জ ঝ ঞ / Hindi: च छ ज झ ञ)",
         "consonants 11-15 (Bengali: ট ঠ ড ঢ ণ / Hindi: ट ठ ड ढ ण)", "consonants 16-20 (Bengali: ত থ দ ধ ন / Hindi: त थ द ध न)",
         "consonants 21-25 (Bengali: প ফ ব ভ ম / Hindi: प फ ब भ म)", "the last consonants (Bengali: য র ল শ ষ স হ / Hindi: य र ल व श ष स ह)",
         "the special letters (Bengali: ড় ঢ় য় ৎ ং ঃ ঁ / Hindi: क्ष त्र ज्ञ श्र)",
         "numbers 1 to 5 (counting things)", "numbers 6 to 10 (counting things)", "the colours (red, blue, yellow, green, white, black)",
         "the fruits (mango, banana, jackfruit, guava, litchi, coconut)", "the animals of the village (cow, goat, dog, cat, duck, hen)",
         "the animals of the forest (tiger, elephant, monkey, deer, bear, lion)", "the birds (crow, sparrow, parrot, peacock, owl, kingfisher)",
         "the vegetables (potato, brinjal, pumpkin, tomato, cauliflower, carrot)", "our body (eyes, ears, nose, mouth, hands, feet)",
         "the shapes (circle, square, triangle, star, heart, moon)", "the days of the week", "good habits (brushing teeth, washing hands, "
         "saying thank you, sharing, sleeping early, helping at home)"]
EPIC["learn"] = LEARN
LEARN_RULE = ("This is a LEARNING video for small children (2 to 6 years old) with Lumi Didi and the parrot Mithu - today they "
              "learn: {theme}. One short, bright scene for EACH item: Lumi Didi shows it, says the letter / number / word "
              "slowly and clearly, says one easy word that starts with it (a picture of that thing fills the screen), "
              "and asks the children to say it with her; Mithu repeats it in a funny way. Warm, happy, slow, simple words. "
              "At the end a tiny rhyme of all the items together. No story conflict, nothing scary. The TITLE starts with "
              "'শিখি মজায়: ' (Hindi: 'सीखो मज़े से: ').")

# v118 (your wish: the letters must be SAID right and WRITTEN right): every Bengali letter with the name a teacher
# says, how the voice says it, and a correctly spelt example word (a word that STARTS with it, or - for the letters
# no word starts with - a word that HAS it)
BN_ABC = [  # letter, the name said in class, roman sound for the voice, example word, starts (True) / has it (False)
    ("অ", "স্বরে অ", "shore o", "অজগর", True), ("আ", "স্বরে আ", "shore a", "আম", True),
    ("ই", "হ্রস্ব ই", "rosho i", "ইঁদুর", True), ("ঈ", "দীর্ঘ ঈ", "dirgho i", "ঈগল", True),
    ("উ", "হ্রস্ব উ", "rosho u", "উট", True), ("ঊ", "দীর্ঘ ঊ", "dirgho u", "ঊষা", True),
    ("ঋ", "ঋ", "ri", "ঋষি", True), ("এ", "এ", "e", "একতারা", True), ("ঐ", "ঐ", "oi", "ঐরাবত", True),
    ("ও", "ও", "o", "ওল", True), ("ঔ", "ঔ", "ou", "ঔষধ", True),
    ("ক", "ক", "ko", "কলা", True), ("খ", "খ", "kho", "খরগোশ", True), ("গ", "গ", "go", "গরু", True),
    ("ঘ", "ঘ", "gho", "ঘড়ি", True), ("ঙ", "উঙ", "ung-o", "ব্যাঙ", False),
    ("চ", "চ", "cho", "চাঁদ", True), ("ছ", "ছ", "chho", "ছাতা", True), ("জ", "বর্গীয় জ", "borgiyo jo", "জাহাজ", True),
    ("ঝ", "ঝ", "jho", "ঝুড়ি", True), ("ঞ", "ইঞ", "iyo", "চঞ্চল", False),
    ("ট", "ট", "to (hard, tongue back)", "টিয়া", True), ("ঠ", "ঠ", "tho (hard)", "ঠেলাগাড়ি", True),
    ("ড", "ড", "do (hard)", "ডিম", True), ("ঢ", "ঢ", "dho (hard)", "ঢাক", True),
    ("ণ", "মূর্ধন্য ণ", "murdhonno no", "হরিণ", False),
    ("ত", "ত", "to (soft, tongue on teeth)", "তরমুজ", True), ("থ", "থ", "tho (soft)", "থালা", True),
    ("দ", "দ", "do (soft)", "দোলনা", True), ("ধ", "ধ", "dho (soft)", "ধান", True),
    ("ন", "দন্ত্য ন", "dontto no", "নৌকা", True),
    ("প", "প", "po", "পাখি", True), ("ফ", "ফ", "pho", "ফুল", True), ("ব", "ব", "bo", "বই", True),
    ("ভ", "ভ", "bho", "ভালুক", True), ("ম", "ম", "mo", "মাছ", True),
    ("য", "অন্তঃস্থ য", "ontostho jo", "যমজ", True), ("র", "র", "ro", "রথ", True), ("ল", "ল", "lo", "লাটিম", True),
    ("শ", "তালব্য শ", "talobbo sho", "শাপলা", True), ("ষ", "মূর্ধন্য ষ", "murdhonno sho", "ষাঁড়", True),
    ("স", "দন্ত্য স", "dontto sho", "সূর্য", True), ("হ", "হ", "ho", "হাতি", True),
    ("ড়", "ড-এ শূন্য ড়", "doye shunno ro", "পাহাড়", False), ("ঢ়", "ঢ-এ শূন্য ঢ়", "dhoye shunno rho", "আষাঢ়", False),
    ("য়", "অন্তঃস্থ অ", "ontostho o", "ময়ূর", False), ("ৎ", "খণ্ড ত", "khondo to", "উৎসব", False),
    ("ং", "অনুস্বার", "onushshar", "রং", False), ("ঃ", "বিসর্গ", "bishorgo", "দুঃখ", False),
    ("ঁ", "চন্দ্রবিন্দু", "chondrobindu", "চাঁদ", False),
]
BN_ABC_MAP = {x[0]: x for x in BN_ABC}
BN_NUM = [("১", "এক", "ek"), ("২", "দুই", "dui"), ("৩", "তিন", "tin"), ("৪", "চার", "char"), ("৫", "পাঁচ", "panch"),
          ("৬", "ছয়", "chhoy"), ("৭", "সাত", "saat"), ("৮", "আট", "aat"), ("৯", "নয়", "noy"), ("১০", "দশ", "dosh")]


def learn_items(idea):
    """the letters (or Bengali numbers) this learning episode teaches, in order"""
    m = re.search(r"Bengali:\s*([^/)]+)", str(idea))
    if m:
        return [c for c in m.group(1).split() if c in BN_ABC_MAP]
    m = re.search(r"numbers\s+(\d+)\s+to\s+(\d+)", str(idea))
    if m:
        return [BN_NUM[i - 1][0] for i in range(int(m.group(1)), int(m.group(2)) + 1) if 1 <= i <= 10]
    return []


def learn_letters_rule(idea):
    items = learn_items(idea)
    if not items:
        return ""
    rows = []
    for it in items:
        if it in BN_ABC_MAP:
            l_, name, snd, word, starts = BN_ABC_MAP[it]
            rows.append(f"- {l_}: its name is '{name}' (said '{snd}'); example word '{word}' "
                        + ("(starts with it)" if starts else f"(no Bengali word starts with {l_} - say that the letter "
                                                             f"is INSIDE '{word}')"))
        else:
            n_ = next(x for x in BN_NUM if x[0] == it)
            rows.append(f"- {n_[0]}: said '{n_[1]}' ({n_[2]})")
    return ("\nTHE LETTERS MUST BE SAID AND WRITTEN EXACTLY RIGHT (a teacher will check every one). Teach exactly these, "
            "in this order - ONE scene each, and put the item in that scene's \"item\" field (exactly as below, one "
            "letter / number):\n" + "\n".join(rows) + "\nIn the lines write the letter itself together with its name "
            "as given (e.g. 'এটা হল হ্রস্ব ই - ই'), the example word spelt EXACTLY as given (standard spelling, no "
            "other word for the letter), Bengali numerals (১, ২, ৩) never English digits. Never draw or describe "
            "written letters inside the PICTURES (no text in images) - the video puts the correct letter on screen "
            "itself.\n")


def learn_pron():
    """the letter names / numbers as the voice must say them"""
    out = {}
    for l_, name, snd, word, _s in BN_ABC:
        if len(name) > 1:
            out[name] = snd
    for d_, w_, r_ in BN_NUM:
        out[w_] = r_
    return out


def stamp_item(src, item, dst):
    """the correct letter / number (and its example word) drawn by the bot itself on the picture - AI pictures
    cannot write Bengali letters correctly"""
    from PIL import ImageDraw, ImageFont
    img = Image.open(src).convert("RGB")
    W_, H_ = img.size
    d = ImageDraw.Draw(img)
    big = ImageFont.truetype(find_font("bn"), int(H_ * 0.26))
    small = ImageFont.truetype(find_font("bn"), int(H_ * 0.075))
    word = BN_ABC_MAP[item][3] if item in BN_ABC_MAP else ""
    bw = d.textbbox((0, 0), item, font=big)
    ww = d.textbbox((0, 0), word, font=small) if word else (0, 0, 0, 0)
    box_w = max(bw[2] - bw[0], ww[2] - ww[0]) + int(H_ * 0.08)
    box_h = (bw[3] - bw[1]) + (ww[3] - ww[1]) + int(H_ * 0.12)
    x0, y0 = int(W_ * 0.62), int(H_ * 0.12)            # inside the frame even when the camera moves in a little
    d.rounded_rectangle([x0, y0, x0 + box_w, y0 + box_h], radius=int(H_ * 0.04), fill=(255, 250, 235),
                        outline=(255, 140, 0), width=max(4, H_ // 120))
    d.text((x0 + (box_w - (bw[2] - bw[0])) // 2 - bw[0], y0 + int(H_ * 0.03) - bw[1]), item, font=big,
           fill=(200, 30, 30))
    if word:
        d.text((x0 + (box_w - (ww[2] - ww[0])) // 2 - ww[0], y0 + (bw[3] - bw[1]) + int(H_ * 0.07) - ww[1]), word,
               font=small, fill=(30, 60, 160))
    img.save(dst, quality=93)
    return dst

for _k, _s in CARTOON_SERIES.items():
    CATEGORIES[_k] = list(_s["ideas"])
    LANGS["bn"]["labels"][_k] = _s["bn"]
    LANGS["hi"]["labels"][_k] = _s["hi"]
    extras.CAT_QUERIES[("cartoon", _k)] = _s["q"]
LANGS["bn"]["labels"]["learn"] = "শিখি মজায়"
LANGS["bn"]["series_titles"].setdefault("learn", "শিখি মজায়")     # v118 (the title said only ' পর্ব ৩')
LANGS["hi"]["series_titles"].setdefault("learn", "सीखो मज़े से")
LANGS["bn"]["series_titles"].setdefault("keno", "সায়নের কেন?")
LANGS["hi"]["series_titles"].setdefault("keno", "सायन का क्यों?")
LANGS["hi"]["labels"]["learn"] = "सीखो मज़े से"
CATEGORIES["learn"] = list(LEARN)


KENO = ["why the sky is blue", "why the moon changes its shape", "why it rains", "why we see a rainbow",
        "why leaves are green", "why we must brush our teeth", "why the sea is salty", "why we get a fever",
        "why birds can fly", "why there is thunder before rain", "why the sun sets", "why we sleep at night",
        "why ice floats on water", "why plants need sunlight", "why we have day and night", "why the stars twinkle",
        "why we should not waste water", "why cats see in the dark", "why honey is sweet - how bees make it",
        "why the wind blows", "why fireflies glow", "why we must wash our hands", "why boats float",
        "why we hear an echo", "why the clouds are white and sometimes black", "why a seed grows into a tree"]
KENO_RULE = ("\nOUR SERIES 'সায়নের কেন?' (Hindi 'सायन का क्यों?') - TODAY'S QUESTION: {q}.\nSAYAN (8) suddenly asks this "
             "'why' (a real child's question, in his own funny words, in the first scene). His FATHER SUMON (Sayan calls him 'বাবা') does not give a "
             "lecture: he turns the answer into a small, funny everyday adventure that SHOWS it (an experiment at home, "
             "a walk, a game) - Sayan tries, gets it a little wrong, laughs, then understands. The science must be "
             "CORRECT but told so a 5-8 year old understands, with one simple example to remember. Sayan says the "
             "answer in his own words at the end. The TITLE starts with 'সায়নের কেন?: ' (Hindi: 'सायन का क्यों?: ').\n")


EPIC["keno"] = KENO                   # (in order, one question a week)
CATEGORIES["keno"] = list(KENO)
try:                                                 # (owner, 15 Dec 2026) the reference-script style (kahani_style.py)
    import kahani_style as _KS
    CATEGORIES["kahani"] = list(_KS.FALLBACK)
except Exception:
    pass
LANGS["bn"]["labels"]["keno"] = "সায়নের কেন?"
LANGS["hi"]["labels"]["keno"] = "सायन का क्यों?"
extras.CAT_QUERIES[("cartoon", "keno")] = {"bn": ["বাচ্চাদের প্রশ্ন কেন", "ছোটদের বিজ্ঞান কার্টুন", "kids why questions bangla"],
                                          "hi": ["bachon ke kyun sawal", "kids science cartoon hindi"]}


def pick_cartoon_series(history):
    """the next of our new cartoon series: the one not shown for the longest time"""
    last = {k: "" for k in CARTOON_SERIES}
    for h in history:
        if h.get("category") in CARTOON_SERIES:
            last[h["category"]] = max(last[h["category"]], str(h.get("date", "")))
    return sorted(CARTOON_SERIES, key=lambda k: last[k])[0]
NEXT_PART = os.path.join(HERE, "next_part.json")

SOUND_TAGS = ["wind", "rain", "thunder", "crickets", "birds", "water", "footsteps", "creak", "knock",
              "boing", "whoosh", "pop", "bell", "splash"]
MOODS = ["happy", "calm", "funny", "adventure", "sad"]
EMOTIONS = ["normal", "happy", "excited", "laughing", "sad", "crying", "scared", "angry", "whisper", "calm", "proud"]

ART_STYLE = ("high quality 2D hand-drawn animated feature-film still for all ages (a modern Indian animated film), "
             "Bengali storybook world, clean confident line art, richly painted detailed background with soft warm "
             "light and depth, appealing expressive characters with natural proportions and clear faces, the SAME "
             "character design in every picture, bright cheerful colours, full bodies with hands and feet visible, "
             "no text, no letters, no watermark, no distorted faces, no extra fingers")
if STYLE_3D:
    # (13 Nov 2026) a bright, polished 3D animated-film look: rounded friendly characters, clean faces with big eyes,
    # soft global light - the faces stay simple and clean, so they never look strange or 'uncanny'
    ART_STYLE = ("high quality 3D animated family feature-film still for all ages, Indian storybook world, cute stylized "
                 "3D characters with soft rounded shapes, big expressive eyes, clean simple faces and friendly smiles, "
                 "smooth clean surfaces, bright vivid cheerful colours, soft warm global illumination, gentle rim light, "
                 "soft shadows, shallow depth of field, cinematic composition, crisp and sharp, no text, no letters, "
                 "no watermark, no distorted faces, no extra fingers")


def log(*a):
    print(f"[{dt.datetime.now().strftime('%H:%M:%S')}]", *a, flush=True)
    msg = " ".join(str(x) for x in a)
    if any(k in msg for k in ("skipped", "FAILED", "STOPPED", "failed")):
        extras.note_issue(msg.strip())


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"Command failed: {' '.join(cmd[:3])}...\n{r.stderr[-2000:]}")
    return r.stdout


def env(name):
    return (os.getenv(name) or "").strip()


def need_env(name):
    v = env(name)
    if not v:
        sys.exit(f"ERROR: secret {name} is missing. Add it in GitHub > Settings > Secrets > Actions.")
    return v


def duration(path):
    return float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                      "-of", "default=nw=1:nk=1", path]).strip())


def ascii_text(s):
    return re.sub(r"\s+", " ", re.sub(r"[^\x20-\x7E]", " ", str(s))).strip()


# ----------------------------------------------------------------- history
def load_history():
    try:
        with open(HISTORY, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


# cron-job.org starts each video about 1 hour before it should be online (India time):
# (start hour, start minute, the hour the video should be out)
# three videos a day: 8 AM, 1 PM, 7 PM. The free voice model is slow (~2 minutes a line), so each run starts
# about 4.5 hours before its post time (cron-job.org: 3:30, 8:30, 14:30 India time)
# 23 Nov 2026 (your new programme): the stories are written the night before (11 PM, mode=write), their new
# characters made at 2 AM (mode=assets); each video run starts about 4.5 hours before its post time, because the
# voices and then the cartoon (which is drawn to the voices' timing) need that long: 2:30 -> 7 AM, 8:30 -> 1 PM,
# 14:30 -> 7 PM. MORNING_HOUR (repo variable) moves the morning video (default 7).
MORNING_HOUR = int(os.environ.get("MORNING_HOUR") or 7)
# (owner, 19 Dec 2026: "je time er jonno 6 ghonta agey theke action run hoi") every video run starts 6 hours before
# its video goes online (cron-job.org: 01:00, 07:00, 13:00 India time; the write run 21:00, the assets run 23:00)
TRIGGERS = [(MORNING_HOUR - 6 if MORNING_HOUR >= 6 else 0, 0, MORNING_HOUR), (7, 0, 13), (13, 0, 19)]
JOB_START = time.time()                          # GitHub stops a job after 6 hours


def job_minutes_left():
    return (float(env("JOB_LIMIT_MINUTES") or 350) * 60 - (time.time() - JOB_START)) / 60
SLOT = None
STATE = {}                    # v100: small notes shared by the steps of one run


def recently_posted(history, hours):
    """True if a video was posted in the last few hours (so a backup run must not post a second one)."""
    for h in history[-3:]:
        if h.get("kind") == "compilation":
            continue
        try:
            t = dt.datetime.fromisoformat(str(h.get("date", "")))
            if t.tzinfo is None:
                t = t.replace(tzinfo=dt.timezone.utc)
            if dt.datetime.now(dt.timezone.utc) - t < dt.timedelta(hours=hours):
                return True
        except Exception:
            pass
    return False


def save_history(items):
    with open(HISTORY, "w", encoding="utf-8") as f:
        json.dump(items[-200:], f, ensure_ascii=False, indent=1)


def pick_language(history):
    """One language per page/channel (default Bengali) - a mixed-language channel splits its audience.
    Set the secret CHANNEL_LANG to "hi" for Hindi; "both" brings back one Hindi, one Bengali."""
    forced = env("LANGUAGE").lower()
    if forced in LANGS:
        return forced
    chan = (env("CHANNEL_LANG") or "bn").lower()
    if chan in LANGS:
        return chan
    last = history[-1].get("lang", "hi") if history else "bn"
    return "bn" if last == "hi" else "hi"


DIVINE_FESTIVALS = {"Durga Puja", "Kojagari Lakshmi Puja", "Kali Puja / Diwali", "Saraswati Puja", "Maha Shivaratri",
                    "Sri Ramakrishna's birthday", "Holi / Dol Purnima", "Ram Navami", "Bhoot Chaturdashi"}
MASCOT = os.path.join(HERE, "assets", "lumi_mithu_3d.jpg" if os.getenv("CARTOON_STYLE", "3d").lower() != "2d"
                      else "lumi_mithu.jpg")   # (the 3D Lumi Didi is made once, then kept)
MASCOT_PROMPT = ("Lumi Didi, a warm friendly young Indian storyteller woman in high quality 2D cartoon style, big kind "
                 "sparkling eyes, gentle smile, long black braid with a small yellow flower, sky-blue saree with a "
                 "golden border, small star-shaped bindi, holding an open glowing storybook in one hand and waving "
                 "hello with the other, a small cheeky bright-green parrot with a red beak (Mithu) sitting on her "
                 "shoulder, sitting on a cozy colorful cushion, soft magical sparkles, bright cheerful "
                 "storybook background, Pixar-like charm, no text, no letters, no watermark")
if os.getenv("CARTOON_STYLE", "3d").lower() != "2d":
    MASCOT_PROMPT = MASCOT_PROMPT.replace("in high quality 2D cartoon style", "as a high quality stylized 3D animated "
                                          "film character with soft rounded shapes and a clean friendly face, bright soft light")


MITHU = {"name": "Mithu", "gender": "male", "age": "child", "kind": "animal", "host": True,
         "look": "a small cheeky bright-green parrot with a red beak and a tiny yellow cap"}


def moral_card(bg, moral, lang, out):
    """v70 'আজকের শিক্ষা': the story's lesson on a card (the last picture soft behind it) while it is told"""
    from PIL import ImageEnhance, ImageFilter
    base = Image.open(bg).convert("RGB").resize((W, H)) if bg and os.path.exists(bg) else Image.new("RGB", (W, H), (40, 60, 110))
    base = ImageEnhance.Brightness(base.filter(ImageFilter.GaussianBlur(14))).enhance(0.55)
    img = base.convert("RGBA")
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    x0, y0, x1, y1 = 150, 110, W - 150, H - 190
    d.rounded_rectangle([x0 + 8, y0 + 10, x1 + 8, y1 + 10], radius=36, fill=(0, 0, 0, 110))        # soft shadow
    d.rounded_rectangle([x0, y0, x1, y1], radius=36, fill=(255, 248, 225, 245), outline=(214, 150, 40, 255), width=6)
    title = "আজকের শিক্ষা" if lang == "bn" else "आज की सीख"
    ft = extras._font(FONT, 58)
    tt = extras.fit_glyphs(title, FONT)
    tw = d.textlength(tt, font=ft)
    cx = (x0 + x1) // 2
    for sx in (cx - tw / 2 - 52, cx + tw / 2 + 52):       # a little star on each side of the heading
        pts = []
        for k in range(10):
            r_ = 22 if k % 2 == 0 else 9
            a_ = -math.pi / 2 + k * math.pi / 5
            pts.append((sx + r_ * math.cos(a_), y0 + 70 + r_ * math.sin(a_)))
        d.polygon(pts, fill=(240, 170, 30, 255))
    d.text((cx - tw / 2, y0 + 30), tt, font=ft, fill=(170, 50, 30, 255))
    d.line([(x0 + 70, y0 + 122), (x1 - 70, y0 + 122)], fill=(214, 150, 40, 255), width=3)
    rows, f, sz = extras._fit_text(d, extras.fit_glyphs(str(moral).strip(), FONT), FONT, x1 - x0 - 120, 54, lines_max=4)
    y = y0 + 122 + ((y1 - y0 - 122) - len(rows) * sz * 1.4) / 2
    for r in rows:
        rw = d.textlength(r, font=f)
        d.text((cx - rw / 2, y), r, font=f, fill=(45, 35, 30, 255))
        y += sz * 1.4
    Image.alpha_composite(img, lay).convert("RGB").save(out, quality=92)
    return out


def ensure_mascot():
    """Our host 'Lumi Didi' - made once, saved in the repo, the same in every video."""
    if os.path.exists(MASCOT):
        return MASCOT
    if MOCK:
        os.makedirs(os.path.dirname(MASCOT), exist_ok=True)
        return mock_image(MASCOT, 7) and MASCOT
    try:
        os.makedirs(os.path.dirname(MASCOT), exist_ok=True)
        save_picture(cf_request(CF_MODEL, MASCOT_PROMPT, seed=2024), MASCOT)
        log("Lumi Didi picture created (saved for all future videos)")
        return MASCOT
    except Exception as e:
        log("  Lumi Didi picture not made now:", str(e)[:150])
        return None


def pick_theme(history):
    """Rotate story types so posts in a day are usually different kinds."""
    recent = [h.get("category") for h in history[-2:]]
    options = [c for c in CATEGORIES if c not in recent] or list(CATEGORIES)
    cat = extras.weighted_choice(options, extras.weights(history, "category", options))
    return cat, random.choice(CATEGORIES[cat])


# ----------------------------------------------------------------- 1. story (Gemini)
GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"


TEXT_DAY_OUT = set()          # writing models whose free DAILY limit is used up (not tried again this run)
_post = requests.post


KEY_DAY_OUT = set()           # (key tail, model): that key's free DAILY limit for that model is used up


def _gem_text_keys():
    """All configured Gemini text keys (GEMINI_API_KEY + GEMINI_API_KEY_2..4)."""
    return list(dict.fromkeys(
        k for k in (
            env("GEMINI_API_KEY"), env("GEMINI_API_KEY_2"),
            env("GEMINI_API_KEY_3"), env("GEMINI_API_KEY_4"),
        ) if k
    ))


def _ktag(k):
    return str(k or "")[-6:]


def _post_watch(url, *a, **k):
    """Every Gemini writing request: (owner, 12 Dec 2026, cartoon: "2nd key laganor bebostha korun ... quota ses hole logic change") when
    one key's free limit for a model is used up, the SAME request goes to the owner's other key at once - the story
    keeps the strong model instead of falling to a weaker one. A model is skipped for the rest of the run only when
    EVERY key has used it up (each refused request also counts, so no more wasted requests on it)."""
    text_call = ":generateContent" in str(url) and "tts" not in str(url)
    hdr = k.get("headers") if isinstance(k.get("headers"), dict) else None
    if not (text_call and hdr and hdr.get("x-goog-api-key")):
        return _post(url, *a, **k)
    mdl = str(url).split("/models/")[1].split(":")[0]
    keys = _gem_text_keys()
    first = hdr["x-goog-api-key"]
    order = [first] + [x for x in keys if x != first]
    fresh = [x for x in order if (_ktag(x), mdl) not in KEY_DAY_OUT] or [first]
    r = None
    r429 = None
    for i, key in enumerate(fresh[:4]):
        kk = dict(k)
        kk["headers"] = dict(hdr, **{"x-goog-api-key": key})
        r = _post(url, *a, **kk)
        if i and r.status_code in (400, 401, 403, 404):  # (6 Dec 2026) that other key cannot use this model: it is
            KEY_DAY_OUT.add((_ktag(key), mdl))           # not asked again, and the caller gets the limit answer
            log(f"  {mdl}: the other key is not allowed this model ({r.status_code}) - the next model is used")
            r = r429 or r
            continue
        if r.status_code != 429:
            if i:
                log(f"  {mdl}: the other Gemini key wrote it")
            return r
        r429 = r
        try:
            daily = bool(re.search(r"PerDay|per_day|daily", r.text, re.I))
        except Exception:
            daily = False
        if daily:
            KEY_DAY_OUT.add((_ktag(key), mdl))
        if i + 1 < len(fresh[:4]):
            log(f"  {mdl}: {'today' if daily else 'this minute'}'s limit on key {i + 1} - the other key is asked")
    r = r429 or r
    try:
        if all((_ktag(x), mdl) in KEY_DAY_OUT for x in keys) and mdl not in TEXT_DAY_OUT:
            TEXT_DAY_OUT.add(mdl)
            log(f"  {mdl}: today's free limit is used up on every key - the next model writes")
    except Exception:
        pass
    return r


requests.post = _post_watch


def gemini_models(key):
    tries = [env("GEMINI_MODEL")] if env("GEMINI_MODEL") else []
    tries.append("gemini-flash-latest")
    try:
        r = requests.get(f"{GEMINI_BASE}/models", headers={"x-goog-api-key": key},
                         params={"pageSize": 200}, timeout=30)
        names = []
        for m in r.json().get("models", []):
            n = m.get("name", "").replace("models/", "")
            if ("generateContent" in m.get("supportedGenerationMethods", []) and "flash" in n
                    and not any(x in n for x in ("image", "tts", "audio", "live", "embed", "exp"))):
                names.append(n)

        def ver(n):
            nums = re.findall(r"\d+(?:\.\d+)?", n)
            return (float(nums[0]) if nums else 0, "lite" not in n, "preview" not in n)
        tries += sorted(names, key=ver, reverse=True)
    except Exception as e:
        log("Could not list Gemini models:", e)
    tries += ["gemini-flash-lite-latest"]           # ('gemini-2.5-flash' was retired by Google: 404)
    out = []
    for t in tries:
        if t and t not in out and t not in TEXT_DAY_OUT:
            out.append(t)
    return out or tries[-1:]


# ---- SUMON (was 'Saheb' until 16 Nov 2026): the channel's own hero, in (almost) every story. Never inside the scriptures (Ramayan, Mahabharat,
# divine leelas) - those stay faithful; in the Gita he is the person in the modern-life example.
SAHEB_FACE = ("friendly calm clever Bengali young man about 32, soft oval face with slightly full cheeks, gentle "
              "confident smile, brown eyes behind rectangular black-framed glasses, thick straight black eyebrows, "
              "short thick black hair brushed forward with a soft fringe, clean-shaven (no moustache, no beard), "
              "wheat-brown skin")
SAHEB_CLASSIC = SAHEB_FACE + ", maroon kurta with small gold buttons, cream dhoti, cream shawl with a thin gold " \
                             "border over the left shoulder, small brown cloth shoulder bag, brown nagra shoes"
SAHEB_MODERN = SAHEB_FACE + ", teal half-sleeve shirt, dark-blue jeans, brown belt, black wristwatch, white sneakers"
SAHEB_MODERN_CATS = ("keno", "para", "detective", "school", "life", "festival", "adventure", "nature", "bedtime", "gita")
SAHEB_ROLE = {
    "gopal": "Gopal's young friend from the village (NEVER in the royal court): Gopal meets him on the village lane, at "
             "the market or the riverside; they talk the problem over, Sumon asks the questions the viewers would "
             "ask, sometimes shows the way or gives a small hint, and is amazed by Gopal's wit (Gopal stays the hero)",
    "birbal": "a young scholar from Bengal visiting Emperor Akbar's court who becomes Birbal's admiring helper "
              "(Birbal stays the hero)",
    "witty": "a clever young man who helps the hero and sees through the trick",
    "betal": "a brave young traveller inside Betal's tale (or someone Vikram meets on the way)",
    "folk": "a brave, kind young villager who helps the hero or heroine on the journey",
    "fairy": "a kind young man from the village who helps the little hero or heroine",
    "lok": "a curious young traveller from Kolkata who hears or sees this district's tale",
    "funny": "the sensible young man in the middle of the comedy who tries to calm everyone down",
    "keno": "Sayan's father Sumon (Sayan calls him 'বাবা'), who answers Sayan's 'why?' by showing it with a small funny adventure",
    "para": "the friendly young neighbour Sumon-da whom the whole para trusts",
    "detective": "Jhontu and Mini's friendly elder cousin Sumon-da who helps them get around - but the KIDS solve "
                 "the case, never Sumon",
    "school": "a kind young teacher or a visiting elder brother at the school",
    "life": "a kind young man of the family or the neighbourhood",
    "festival": "a cheerful young man of the family who joins the festival",
    "adventure": "the kids' brave elder cousin who joins the adventure (the kids are still the heroes)",
    "nature": "a young nature lover who helps the children understand",
    "bedtime": "the gentle elder brother who tucks the child in",
    "gita": "the young man in the modern-life example who learns the Gita's lesson",
}
SAHEB_SKIP = ("ramayan", "mahabharat", "divine") + tuple(GOD_SERIES)
SAYAN_LOOK = ("a slim, sweet Bengali boy of 8 in a cartoon style, short thick dark-brown hair neatly swept to one side "
              "with a soft fringe, big round dark-brown eyes, thick dark eyebrows, a small gentle smile, light wheat-brown "
              "skin, a light-pink polo T-shirt with a short zip at the collar and darker pink collar and sleeve edges, "
              "black cargo trousers with side pockets, grey-and-white sneakers, a thin red thread on his right wrist")
SAYAN_SKIP = SAHEB_SKIP + ("gopal",)        # (Gopal's episodes use our ready-made TV characters - Sayan has none yet)
# v114 (18 Nov 2026): Sayan's FAMILY - the same people with the same looks in every story they appear in.
# name -> (Bengali name, Hindi name, gender, age group, who she / he is, what Sayan calls her / him, look)
SAYAN_FAMILY = {
    "Trisha": ("ত্রিশা", "तृषा", "female", "young", "Sayan's cousin, 15 - the daughter of his pishimoni Priya; clever, "
               "a little bossy, loves books", "ত্রিশাদি", "a tall, slim Bengali girl of 15 in a cartoon style, fair "
               "skin, long straight black hair in a single plait, black rectangular power glasses, bright clever eyes, "
               "a sky-blue salwar kameez with a white dupatta, a small black wristwatch, flat brown sandals"),
    "Chhanda": ("ছন্দা", "छंदा", "female", "adult", "Sayan's mother and SUMON'S WIFE, 30; gentle, beautiful, the calm "
                "heart of the house", "মা", "a beautiful Bengali married woman of 30 in a cartoon style, fair skin, long black hair "
                "in a loose bun, a line of red sindoor in the hair parting, a small red bindi, white shankha and red "
                "pola bangles, a soft yellow cotton saree with a red border, a warm kind smile"),
    "Tapati": ("তপতী", "तपती", "female", "adult", "Sayan's thakuma (his father's mother), 50; loving but strict "
               "about food and homework", "ঠাকুমা", "a Bengali woman of 50 in a cartoon style, wheat skin, black hair "
               "with a few grey streaks in a bun, sindoor and a red bindi, shankha-pola bangles, reading glasses on a "
               "thin chain, a maroon-and-cream cotton tant saree, a warm strict-but-loving face"),
    "Ajoy": ("অজয়", "अजय", "male", "old", "Sayan's dadu (his father's father), 62; fat and jolly, loves sweets, "
             "old stories and his afternoon nap", "দাদু", "a plump, round-bellied Bengali man of 62 in a cartoon style, "
             "bald on top with grey hair on the sides, a thick grey moustache, round gold-rimmed glasses, a white "
             "kurta and pyjama with a brown shawl, cheerful laugh lines"),
    "Priya": ("প্রিয়া", "प्रिया", "female", "adult", "Sayan's pishimoni (his father's sister), 38, Trisha's mother; "
              "lively, talkative, always bringing news", "পিসিমণি", "a Bengali woman of 38 in a cartoon style, wheat-fair "
              "skin, shoulder-length wavy black hair, sindoor and a small bindi, a green printed cotton saree, a cloth "
              "tote bag on her shoulder, a lively smart face"),
    "Reba": ("রেবা", "रेबा", "female", "old", "Sayan's boroma (his great-grandmother), 80, a widow; bent with age, "
             "sharp-eyed, full of old sayings and secret recipes", "বড়মা", "a very old Bengali widow of 80 in a "
             "cartoon style, small and bent forward with a hunched back, a wrinkled kind face, thin white hair in a tiny "
             "bun, a plain white widow's saree (thaan) without a border, a wooden walking stick, a string of tulsi "
             "beads, no bindi and no sindoor"),
}
FAMILY_CATS = ("keno", "para", "life", "festival", "bedtime", "school", "adventure", "nature", "funny", "learn",
               "detective", "cnotun")


def family_rule(category, lang="bn"):
    """v114: Sayan's family may come into the stories set in his own life - 1 to 3 of them, the ones the story
    needs, never all at once; the same names, relations and looks every time (and women always a woman's voice)"""
    if env("FAMILY") == "0" or category not in FAMILY_CATS:
        return ""
    rows = []
    for name, (bn, hi, g, age, who, call, look) in SAYAN_FAMILY.items():
        rows.append(f"- \"{name}\" ({'Bengali ' + chr(39) + bn + chr(39) if lang == 'bn' else 'Hindi ' + chr(39) + hi + chr(39)}"
                    f"), gender {g}, age {age}: {who}. Sayan calls her/him '{call}'. EXACT look: \"{look}\"")
    return ("SAYAN'S FAMILY (use 1-3 of them ONLY when the story happens at home, in the para or on a family outing - "
            "never all of them at once, never forced in): SUMON IS SAYAN'S FATHER and CHHANDA IS SUMON'S WIFE "
            "(Sayan's mother) - Sumon and Chhanda are husband and wife (Chhanda calls him by his name or 'শুনছ', he "
            "calls her 'ছন্দা'); Ajoy and Tapati are Sumon's parents (he calls them 'বাবা' and 'মা'; Chhanda calls them "
            "'বাবা' and 'মা' too), Priya is Sumon's elder sister ('দিদি' to Sumon, 'দিদি' to Chhanda), Reba is Sumon's "
            "thakuma, and Trisha calls Sumon 'মামা' and Chhanda 'মামি'. Sayan calls Sumon 'বাবা' - NEVER 'কাকু'.\n" + "\n".join(rows) +
            "\nWhoever of them appears: exactly this name, gender and look in the characters list; each has a clear "
            "way of speaking (Reba slow with old sayings, Ajoy jolly, Tapati firm, Priya chatty, Chhanda gentle, "
            "Trisha smart-teenager).\n")


def saheb_rule(category):
    if env("SAHEB") == "0" or category in SAHEB_SKIP:
        return ""
    look = SAHEB_MODERN if category in SAHEB_MODERN_CATS else SAHEB_CLASSIC
    role = SAHEB_ROLE.get(category, "if the story has human characters, he plays a kind, helpful human in it "
                                    "(a traveller, farmer, woodcutter or villager - he never harms animals); if it "
                                    "is only animals, he is the young man who finds them at the end and says the "
                                    "lesson")
    out = ("\nOUR OWN HERO: include SUMON in this story - name \"Sumon\" (in Bengali 'সুমন', Hindi 'सुमन'), "
           "gender male, age adult, kind human, EXACTLY this look every time: \"" + look + "\". His role: " + role +
           ". Give him 2-5 natural lines; he is warm, curious and funny, never rude. Put him in the characters "
           "list with this exact look.\n")
    if category not in SAYAN_SKIP and env("SAYAN") != "0":       # v118: Sumon's SON Sayan (8) is always with him
        out += ("OUR OWN CHILD HERO: SAYAN goes everywhere with Sumon - name \"Sayan\" (Bengali 'সায়ন', Hindi "
                "'सायन'), gender male, age child (8 years old), kind human, SUMON'S SON - Sumon is his father and "
                "Chhanda his mother (he calls Sumon 'বাবা' / Hindi 'पापा' - never kaku or chacha), EXACTLY this look "
                "every time: \"" + SAYAN_LOOK + "\". He is curious (asks "
                "'কেন?' a lot), brave, a little naughty and very funny; he notices small things the grown-ups miss and "
                "often gives the idea that helps - children watching should feel he is one of them. Give him 3-6 natural "
                "lines. Put him in the characters list with this exact look.\n")
        out += family_rule(category)
    return out


# ----------------------------------------------------------------- TV-style cartoon with our own characters
# The ready-made characters live in characters/<id>/ (made once, same in every video). A series uses them when
# its characters are there; every scene whose people are all available is acted out like a TV cartoon
# (lip-sync, blinks, poses, walk-ins, camera cuts) on an empty background "set" - otherwise the old way.
PUPPET_SERIES = {"gopal"}
PUPPET_CAST = {   # id -> (name to use in the story, gender, age, look)
    "gopal": ("Gopal", "male", "adult", "round, plump, cheerful Bengali man, clean-shaven round face, big bright eyes, "
              "small black tuft of hair (tiki) on a fully shaved head, a sandalwood tilak line on the forehead, short "
              "leaf-green kurta with a small white collar, white dhoti, maroon-and-white checked gamchha on the left "
              "shoulder, barefoot"),
    "raja": ("Raja", "male", "adult", "tall dignified kind king about 50, neat black moustache with curled tips, "
             "cream-white turban with a red ruby and a white feather plume, royal-blue silk robe with a gold border, "
             "maroon shawl over one shoulder, pearl necklace, gold embroidered shoes"),
    "mantri": ("Mantri", "male", "adult", "tall very thin jealous royal minister, long narrow face, thin pointed "
               "moustache and small pointed beard, grey streaks in his hair, small orange turban, purple robe with a "
               "silver border"),
    "rani": ("Rani", "female", "adult", "kind graceful queen, hair in a neat bun, small gold tiara, sindoor, red "
             "bindi, red Banarasi saree with a gold border, gold jewellery"),
    "gopal_bou": ("Gopal's wife", "female", "adult", "plump cheerful Bengali village wife, hair in a bun, sindoor, red "
                  "bindi, white saree with a red border, red and white bangles, a bunch of keys tucked at the waist"),
    "saheb": ("Sumon", "male", "adult", SAHEB_CLASSIC),
    "paharadar": ("Palace guard", "male", "adult", "tall broad palace guard, big curled black moustache, small red "
                  "turban, brown leather vest over a white kurta, red waist sash, white dhoti, a long spear"),
    "senapati": ("Senapati", "male", "adult", "proud boastful army chief, thick black beard, huge upturned moustache, "
                 "tall saffron turban, silver-grey chest armour over a dark red tunic, a curved sword at the belt"),
    "rajvaidya": ("Rajvaidya", "male", "old", "short round fussy royal physician, neat white beard, small round "
                  "spectacles, small green turban, long teal-green robe, a cloth medicine bag, a brass bowl"),
    "pandit": ("Pandit", "male", "old", "thin proud Brahmin scholar, small round spectacles, shaved head with a small "
               "white tiki, thin white moustache, white dhoti, cream shawl, a palm-leaf manuscript"),
    "mahajan": ("Mahajan", "male", "old", "greedy pot-bellied village moneylender, bald head with grey sides, thin "
                "curled moustache, cream kurta with a brown waistcoat, white dhoti, red account book under his arm"),
    "moyra": ("Moyra", "male", "adult", "cheerful round Bengali sweet-maker, black moustache, white cloth band on a bald "
              "head, white vest, white dhoti, green checked gamchha on the shoulder"),
    "bonik": ("Bonik", "male", "adult", "rich boastful merchant, curled black moustache and short beard, big magenta "
              "turban, long magenta-pink jama with gold embroidery, gold waist sash, gold chain"),
    "zamindar": ("Zamindar", "male", "old", "tall skinny miser landlord, long sour face, thin grey moustache, old grey "
                 "shawl wrapped tightly, patched cream kurta, white dhoti, a big iron key on a string round his neck"),
    "chashi": ("Chashi", "male", "adult", "thin honest village farmer, sun-darkened skin, thin moustache, short brown "
               "kurta, knee-length off-white dhoti, red gamchha tied on his head, barefoot"),
    "gramer_bou": ("Village woman", "female", "adult", "slim kind village woman, hair in a bun, sindoor, small red "
                   "bindi, yellow cotton saree with a green border, brass water pot on her hip, barefoot"),
}
SETS = {   # the same set looks the same in every episode (made once, saved in assets/sets/)
    "court": "the grand royal court hall of an 18th-century Bengali king: carved white-and-gold pillars, red and gold "
             "drapes, brass lamps, a red carpet on a marble floor, a raised EMPTY platform at the back (no throne)",
    "palace_garden": "the royal palace garden: marble path, a fountain, flower beds, mango trees, palace walls behind",
    "gopal_home": "the earthen courtyard of a poor Bengali village mud hut (kancha bari): brown mud walls, a thick "
                  "thatched straw roof, a small low wooden door, a tulsi plant on a little mud platform, clay pots "
                  "and a broom by the wall, a bamboo fence, banana trees behind, soft morning light",
    "village_path": "a Bengali village lane: mud path, banana and coconut trees, thatched mud houses, a pond at the side",
    "market": "a village market street with EMPTY stalls: baskets of vegetables, sacks of rice, cloth awnings",
    "sweet_shop": "the front of an old Bengali sweet shop: wooden counter with big trays of rasgullas and sandesh, "
                  "glass jars, a big brass pan, a cloth awning",
    "riverside": "a river ghat with stone steps, a big banyan tree, a small boat tied at the bank, afternoon light",
    "farm": "green rice fields with a mud path, a haystack, a small hut and palm trees, sunny",
    "rich_house": "inside a rich old Bengali house: a big iron money chest, wooden cupboards, a carpet, arched window",
    "temple": "a village temple courtyard: terracotta temple, a bell, marigold garlands, stone floor",
    "forest": "a forest clearing with big trees, bushes and beams of sunlight",
    "room": "a simple room in a village house: mud walls, a wooden cot at the side, a window, a lantern, a clay pot",
    "night_village": "a Bengali village lane at night: moonlight, a lantern hanging at a hut door, stars",
    "host": "a cheerful storytelling corner in a Bengali village courtyard: a big mango tree, a thatched hut, marigold "
            "flowers in clay pots, soft clouds, bright morning sun",
}
SET_DIR = os.path.join(HERE, "assets", "sets")
SET_VER = {"gopal_home": 2}      # a new number = that set is painted again (once) with its new description
SET_RULE = ("EMPTY place, nobody in the picture: no people, no animals, no throne, no chairs in the middle. "
            "Eye-level wide view, the floor or ground clearly visible in the lower third, open space in front. " +
            "Detailed 2D cartoon background painting like an Indian TV cartoon series, bright soft colours, " +
            "no text, no letters, no watermark")


def puppet_ready(category=None):
    """the character packs this video can use (empty = the old way)"""
    if puppet is None or env("PUPPET") == "0":      # v84: Gopal always uses his own ready-made TV characters
        return set()
    av = puppet.available()
    if category is not None and (category not in PUPPET_SERIES or "gopal" not in av):
        return set()
    return av


def puppet_rules(category):
    av = puppet_ready(category)
    if not av:
        return ""
    people = [{"name": n, "gender": g, "age": a, "kind": "human", "look": lk, "rig": cid}
              for cid, (n, g, a, lk) in PUPPET_CAST.items() if cid in av]
    return ("\nANIMATED CAST (very important - this story is animated with our ready-made cartoon characters): use "
            "ONLY characters from this list, with EXACTLY these names, genders, ages and looks, and copy the key "
            "\"rig\" into each of them in the characters list: " + json.dumps(people, ensure_ascii=False) +
            ". Nobody else may appear or speak (no crowds, no children, no animals on screen - they may only be "
            "talked about). Up to 5 of them in one scene. Every scene gets the key \"set\": the place where it "
            "happens, one of " + json.dumps([k for k in SETS if k != "host"]) + ".\n"
            "WRITE IT LIKE AN EPISODE OF THE GOPAL BHAR TV CARTOON SERIES (a real film script, not a summary):\n"
            "- NO NARRATOR inside the story: Lumi Didi introduces it before and says the lesson after (added "
            "automatically). Every line is spoken by a character; what happens is shown through what they say and "
            "do. 10-14 scenes, 6-12 short lines each, quick back-and-forth dialogue full of emotion, comic timing, "
            "expressions and reactions.\n"
            "- The places change like a TV episode: the royal court ('court'), Gopal's poor mud hut with his wife "
            "('gopal_home'), village lanes ('village_path'), the market, the sweet shop, the riverside... Gopal "
            "walks between places: a short scene of him walking home on the village lane, talking (to himself, or "
            "with Sumon who joins him).\n"
            "- THE COURT is full and alive: the Raja sits on his throne; courtiers sit at the sides and a guard "
            "stands (they are drawn automatically). The Raja ASKS FOR OPINIONS: Mantri, Senapati, Pandit and "
            "Rajvaidya each give their own (proud, wrong or funny) opinion in their own style, they argue a little, "
            "the Mantri schemes against Gopal - then Gopal's clever answer wins and the Raja laughs and rewards him.\n"
            "- SUMON is NEVER in the royal court: he is Gopal's friend in the village. Gopal meets him standing on "
            "the village lane (or the market / riverside); they talk the problem over, Sumon asks the questions the "
            "viewers would ask, sometimes he shows the way or gives a small hint - Gopal always finds the answer.\n"
            "- Gopal's wife at home: real, funny husband-and-wife talk (she scolds, worries, laughs).\n"
            "- In EVERY line: \"to\" = the name of the character the speaker talks to (the speaker turns to them, "
            "they look back); and image.people lists EVERY character who is in that scene with their REACTION to "
            "this line in 'feeling'/'doing' (listening, nodding, laughing, shocked, angry, worried, scheming, "
            "thinking, embarrassed...). Nobody vanishes: a character stays in the scene until you write 'walks "
            "out'; somebody arriving 'walks in'.\n"
            "- Acting words the animation understands: standing / sitting (only the Raja on his throne and the Rani) "
            "/ walks in / walks out, and talking, laughing, angry, sad, surprised, worried, thinking, idea (one finger "
            "raised), namaste, bowing, pointing, scheming (Mantri), embarrassed, blessing (Raja), salute (guard), "
            "scolding (Gopal's wife).\n")


def get_set(key, place, seed):
    """the background picture for a scene: a fixed set (made once and kept) or this story's own place"""
    key = re.sub(r"[^a-z_]", "", str(key or "").lower())
    if key in SETS:
        path, desc, sd = os.path.join(SET_DIR, f"{key}_{SET_VER.get(key, 1)}.jpg"), SETS[key], \
            7000 + sorted(SETS).index(key) + 100 * SET_VER.get(key, 1)
        if os.path.exists(path):
            return path
    else:
        path, desc, sd = os.path.join(WORK, f"set_{abs(hash(place)) % 10 ** 8}.jpg"), ascii_text(place), seed
        if os.path.exists(path):
            return path
        if not desc.strip():
            return None
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if MOCK:
        test = os.path.join(env("MOCK_SETS") or "-", f"{key}.png")
        if os.path.exists(test):
            fit(Image.open(test), 1920, 1080).save(path, quality=93)
            return path
        return path if mock_image(path, sd) else None
    for model, size in ((CF_MODEL, (1536, 864)), (CF_MODEL, (PIC_W, PIC_H)), (CF_BACKUP, (PIC_W, PIC_H))):
        try:
            data = cf_request(model, f"{desc}. {SET_RULE}. Style: {ART_STYLE}", w=size[0], h=size[1], seed=sd)
            with open(path + ".raw", "wb") as f:
                f.write(data)
            fit(Image.open(path + ".raw"), 1920, 1080).save(path, quality=93)
            os.remove(path + ".raw")
            log(f"  background set '{key or place[:40]}' made" + (" (kept for all future videos)" if key in SETS else ""))
            return path
        except Exception as e:
            log(f"  set picture attempt failed ({model.split('/')[-1]} {size[0]}x{size[1]}): {str(e)[:150]}")
    return None


class RigMap:
    """story character names -> character packs"""

    def __init__(self, story, av):
        self.av, self.m, self.g = av, {}, {}
        for c in story.get("characters", []):
            if c.get("name"):
                self.g[ascii_text(c["name"]).lower().strip()] = str(c.get("gender", "male")).lower()
            rid = re.sub(r"[^a-z_0-9]", "", str(c.get("rig") or "").lower())
            if rid not in av:
                rid = puppet.rig_for(c.get("name", ""), c.get("look", ""), av)
            if rid and c.get("name"):
                self.m[ascii_text(c["name"]).lower().strip()] = rid

    def fallback(self, name, used=()):
        """a side character the story invented (a courtier, a guard, a village woman ...): played by one of our
        extra characters of the same kind, so the scene still gets our animated cast instead of plain pictures"""
        k = ascii_text(str(name or "")).lower().strip()
        fem = self.g.get(k, "").startswith("f") or bool(re.search(r"\b(woman|wife|girl|lady|mother|bou|didi|rani|queen)\b", k))
        pool = (["gramer_bou", "rani"] if fem else ["sabhasad_1", "sabhasad_2", "paharadar", "chashi", "bonik", "pandit"])
        for r in pool:
            if r in self.av and r not in used:
                self.m[k] = r
                return r
        return None

    def __call__(self, name):
        k = ascii_text(str(name or "")).lower().strip()
        if not k or k.startswith("narrat"):
            return None
        if k in self.m:
            return self.m[k]
        for kk, v in self.m.items():
            if kk and (kk in k or k in kk):
                return v
        return puppet.rig_for(k, "", self.av)


PUPPET_MISS = set()          # speaking characters we have no animated character for (for the log)


def puppet_scene(s, rig):
    """which characters stand where in this scene - or None if somebody in it has no ready-made character"""
    names, where, speakers = [], {}, set()
    for n in s.get("characters") or []:
        names.append(n)
    for ln in s.get("lines") or []:
        sp = str(ln.get("speaker", ""))
        if sp and not sp.lower().startswith("narrat"):
            names.append(sp)
            speakers.add(sp)
        pic = ln.get("image") if isinstance(ln.get("image"), dict) else {}
        for x in pic.get("people") or []:
            if isinstance(x, dict) and x.get("name"):
                names.append(x["name"])
                w = str(x.get("where", "")).lower()
                pos = 0 if "left" in w else 2 if "right" in w else 1
                where.setdefault(str(x["name"]), []).append(pos)
    order = []
    for n in names:
        r = rig(n)
        if not r and n in speakers and hasattr(rig, "fallback"):
            r = rig.fallback(n, order)                 # a speaking side character: one of our extra characters
        if not r:
            if n in speakers:
                PUPPET_MISS.add(str(n))
                return None
            continue                                   # only seen in the picture: simply not shown
        if r not in order:
            order.append(r)
    if not order or len(order) > 5:
        return None
    score = {}
    for n, ps in where.items():
        r = rig(n)
        if r:
            score.setdefault(r, []).extend(ps)
    first = {r: k for k, r in enumerate(order)}
    order.sort(key=lambda r: (sum(score.get(r, [1])) / len(score.get(r, [1])), first[r]))
    return {"cast": order, "set": s.get("set"), "place": s.get("place", "")}


def pick_hook(scenes):
    """Facebook: most viewers leave in 2-3 seconds. So the video opens with ONE funny / exciting moment from
    the middle of the story (a funny reply, a shout, a surprise) - never the ending. (scene index, lines) or None."""
    n = len(scenes)
    if n < 4:
        return None
    best, bs = None, -9
    for i in range(max(1, n // 4), max(2, int(n * 0.7))):
        lines = scenes[i].get("lines") or []
        for j, ln in enumerate(lines):
            tx = extras.strip_tags(str(ln.get("text", ""))).strip()
            if not 10 <= len(tx) <= 100:
                continue
            spk = str(ln.get("speaker", "narrator")).lower()
            sc = ((0 if spk.startswith("narrat") or spk.startswith("lumi") else 3)
                  + (1 if any(ch in tx for ch in "!?") else 0) + (1 if ln.get("sfx") else 0)
                  + (2 if str(ln.get("emotion", "")).lower() in ("laughing", "excited", "shocked", "surprised",
                                                                    "angry", "scared", "funny", "mischievous") else 0))
            if sc > bs:
                best, bs = (i, j), sc
    if not best or bs < 4:
        return None
    i, j = best
    lines = scenes[i]["lines"]
    take = [dict(lines[j])]
    if j + 1 < len(lines) and len(str(lines[j + 1].get("text", ""))) <= 70 and \
            not str(lines[j + 1].get("speaker", "narrator")).lower().startswith(("narrat", "lumi")):
        take.append(dict(lines[j + 1]))                 # the funny answer that follows it
    return i, take


def _said_key(s):
    return re.sub(r"[^\wঀ-৿ऀ-ॿ]", "", extras.strip_tags(str(s)))


def _sents(text):
    return [x.strip() for x in re.split(r"(?<=[।!?])\s+(?=\S)", str(text).strip()) if x.strip()] or [str(text)]


def same_said(a, b):
    """v102: two sentences a listener hears as the SAME thing"""
    from difflib import SequenceMatcher
    ka, kb = _said_key(a), _said_key(b)
    if len(ka) < 14 or len(kb) < 14:
        return False
    short, long_ = sorted((ka, kb), key=len)
    return (len(short) >= 18 and short in long_) or SequenceMatcher(None, ka, kb).ratio() >= 0.8


def new_hook_line(scenes, story, lang, hk):
    """v102: the opening is NEVER a copy of a story line (it was heard twice). The funny moment is chosen as before,
    but the line heard at the start is a NEW one in the same voice; without one the story simply starts."""
    key = env("GEMINI_API_KEY")
    if MOCK or not key or not hk:
        return None
    hi, take = hk
    said = [x for sc in scenes for ln in sc.get("lines") or [] for x in _sents(ln.get("text", ""))]
    prompt = (f"A {LANGS[lang]['name']} children's cartoon story. Its funniest / most exciting moment is this line by "
              f"{take[0].get('speaker', 'narrator')}: \"{extras.strip_tags(str(take[0].get('text', '')))}\"\n"
              f"Story: {str(story.get('summary') or story.get('description') or '')[:800]}\n"
              + ("This is a DEVOTIONAL story of the gods: write ONE NEW reverent line for the first 5 seconds that shows "
                 "its most awe-inspiring moment as a question (e.g. 'যজ্ঞের আগুন থেকে কে উঠে এলেন?') - never a joke. "
                 if YT_KIDS[0] in MYTH else
                 "Write ONE NEW line for the first seconds of the video, said by the SAME character, that makes people "
                 "stay (funny, surprising, a question). ") + "Max 12 words. It must NOT repeat or copy any line of the story "
              "and must not tell the ending. Answer ONLY JSON: {\"text\": \"the line\"}")
    for model in extras.helper_models(key)[:3] + gemini_models(key)[:2]:
        try:
            r = requests.post(f"{GEMINI_BASE}/models/{model}:generateContent", headers={"x-goog-api-key": key},
                              json={"contents": [{"parts": [{"text": prompt}]}],
                                    "generationConfig": {"temperature": 0.8, "responseMimeType": "application/json"}},
                              timeout=90)
            if not r.ok:
                continue
            ans = extras.load_json_loose(r.json()["candidates"][0]["content"]["parts"][0]["text"])
            tx = str((ans or {}).get("text", "")).strip() if isinstance(ans, dict) else ""
            if 6 <= len(_said_key(tx)) and len(tx) <= 110 and not any(same_said(a, b) for a in _sents(tx) for b in said):
                base = dict(take[0])
                for k in ("voice_text", "sfx", "en"):
                    base.pop(k, None)
                base["text"] = tx
                return hi, [base]
        except Exception:
            continue
    return None


def no_line_twice(parts):
    """v102: over the WHOLE video, a sentence already heard is taken out (a line left empty goes, with its picture)"""
    heard, removed = [], 0
    for p in parts:
        lines, shots = p.get("lines") or [], p.get("shots")
        keep_l, keep_s = [], []
        for k, ln in enumerate(lines):
            tx = str(ln.get("text", ""))
            sents = _sents(tx)
            keep = []
            for s_ in sents:
                if len(_said_key(s_)) >= 14 and any(same_said(s_, h) for h in heard):
                    removed += 1
                    continue
                keep.append(s_)
                heard.append(s_)
            if len(keep) != len(sents):
                ln["text"] = " ".join(keep).strip()
                ln.pop("voice_text", None)
            if str(ln.get("text", "")).strip() or not tx.strip():
                keep_l.append(ln)
                if shots is not None:
                    keep_s.append(shots[k] if k < len(shots) else None)
        if len(keep_l) != len(lines) and keep_l:
            p["lines"] = keep_l
            if shots is not None:
                p["shots"] = keep_s
    if removed:
        log(f"  {removed} sentence(s) heard earlier in the video taken out (no line is said twice)")
    return removed


def puppet_lines(sp, pz):
    """the spoken lines of a part, in the renderer's words"""
    rig = pz.get("rig")
    out = []
    for ln in sp["lines"]:
        if not str(ln.get("text", "")).strip():
            continue
        name = str(ln.get("speaker", "narrator"))
        if pz.get("host"):
            who = "mithu" if name.lower().startswith("mithu") else "lumi_didi"
        else:
            who = rig(name) if rig else None
        pic = ln.get("image") if isinstance(ln.get("image"), dict) else {}
        people = {}
        for x in pic.get("people") or []:
            if isinstance(x, dict) and x.get("name") and rig:
                r = rig(x["name"])
                if r:
                    people[r] = f"{x.get('pose', '')}. {x.get('doing', '')} || {x.get('feeling', '')}"
        to = rig(ln.get("to")) if rig and ln.get("to") else None
        out.append({"speaker": who, "to": to, "emotion": ln.get("emotion", ""), "people": people})
    return out


def host_puppet(fly_in):
    av = puppet_ready()
    if env("PUPPET_HOST") == "0" or not {"lumi_didi", "mithu"} <= av:
        return None
    bg = get_set("host", "", 0)
    return {"host": {"fly_in": fly_in}, "bg": bg, "place": "village courtyard"} if bg else None



STORY_STRENGTH = """
STORY STRENGTH (the owner's rule, 23 Nov 2026 - read it before writing a single line):
1. A clear wish or problem in the first minute (the hero wants something / something goes wrong) - children must
   want to know how it ends.
2. EVERY scene changes something: a new try, a new obstacle, a funny surprise, a clever idea. No scene that only
   repeats what we already know.
3. The trouble grows in steps (try 1 fails, try 2 fails worse, then the clever / kind solution) and the ending is
   a real payoff of something set up earlier.
4. The characters ACT - run, hide, climb, share, help, trick, laugh - the lesson is SHOWN by what they do, never
   preached for long.
5. Real fun: a running joke, a funny sound, a cheeky line from the side character - but never silly for nothing.
6. NEVER say anything twice: no sentence, idea or explanation the children have already heard, no recap, no line
   repeated by another character. Every line is NEW.
7. Say plainly what the body does IN THE NARRATION, in the story's own language (comes running, jumps, sits
   under the tree, claps, bows, flies away). The spoken words are ONLY what is said aloud: NEVER put an English
   word, a stage direction or a note in quotes / brackets inside "text" - the voice would read it out. (A line's
   own JSON key "action" may say in English what the speaker does.)
8. The plot holds together from the first line to the last: every event follows from the one before, the same
   character keeps the same name, the same place stays the same place, nothing is forgotten or contradicted,
   and the ending answers the problem of the beginning.
9. COMPACT, NO PADDING (owner, 6 Dec 2026): every line moves the story, sets up / pays off a joke or a clue, or
   shows a feeling - nothing is named that does not matter later; length comes only from more EVENTS.
10. EVERY LINE CONNECTS TO THE LINE BEFORE IT: a question is answered, a sound is reacted to, a try is followed.
11. WHO SPEAKS: every word a character says aloud is THAT character's own line in their own voice - the narrator
   never quotes a character; and each character's line carries its feeling (the voice acts it).
"""

# owner 29 Nov 2026: "no story may be of the same kind as another" - every story gets its own PLOT SHAPE, the one
# used least lately (kept in the story as _shape and in history as "shape")
CARTOON_SHAPES = {
    "quest": "a journey to find or fetch one thing, three obstacles on the way, each solved differently",
    "trickster": "a clever underdog outwits a proud or greedy person with one brilliant trick",
    "mixup": "a comedy of a misunderstanding / mistaken identity that grows bigger and bigger until one truth clears it",
    "mystery": "a small mystery: a thing lost or a strange happening, clues shown fairly, the viewer can guess",
    "rescue": "someone is in trouble against the clock and an unlikely helper saves the day",
    "contest": "a contest or challenge (a race, a cooking match, a riddle duel) won in an unexpected way",
    "change": "a person with one flaw (pride, laziness, greed, fear) slowly changes through what happens",
    "rivals": "two rivals forced to work together become friends",
    "secret": "a secret (a letter, a hidden box, an old promise) comes out and changes the family",
    "reversal": "a lucky person loses everything and a poor person gains - and what each learns",
    "letter": "told through a letter, a diary or a grandparent's memory, then lived in the present",
}


def cartoon_shape(history, category=""):
    if os.getenv("STORY_SHAPES") == "0" or category in MYTH:
        return None
    recent = [h.get("shape") for h in history[-25:] if h.get("shape")]
    cnt = {k: recent.count(k) for k in CARTOON_SHAPES}
    last = {k: max([i for i, x in enumerate(recent) if x == k] or [-1]) for k in CARTOON_SHAPES}
    return sorted(CARTOON_SHAPES, key=lambda k: (cnt[k], last[k], random.random()))[0]


def make_story(lang, theme, history, extra_rules="", part=0, prev=None, total=2, prompt_only=False):
    if MOCK and not prompt_only:
        return mock_story(lang)
    shape_ = cartoon_shape(history, theme[0] if isinstance(theme, (list, tuple)) else "") if not part or part < 2 else None
    if shape_:
        extra_rules = (extra_rules or "") + (
            f"\nPLOT SHAPE OF THIS STORY (our last stories used other shapes - it must not feel like them): "
            f"{CARTOON_SHAPES[shape_]}. Its kind, its people, its place and its ending must be different from our "
            "earlier stories listed below.\n")
    key = env("GEMINI_API_KEY") if prompt_only else need_env("GEMINI_API_KEY")
    category, idea = theme
    L = LANGS[lang]
    old_titles = [h["title"] for h in history[-60:] if h.get("lang", "hi") == lang]
    kind_rules = {
        "folk": "This is a classic Indian/Bengali fairy tale in the style of Thakurmar Jhuli (grandmother's tales): "
                "kings, princes, princesses, rakkhosh/demons, magic birds, flying horses, a village and a palace. "
                "Retell the public-domain folk tale idea in your OWN words with new dialogue, vivid scenes and a "
                "small fresh twist. Keep the magic gentle and child friendly (the demon is defeated by cleverness, "
                "not violence).",
        "panchatantra": "This is a Panchatantra / Jataka / Hitopadesha fable (ancient, public domain). Retell it in "
                        "your OWN words with lively new dialogue, fun character voices and a fresh small twist, "
                        "keeping the classic lesson.",
        "divine": "This is a devotional story (leela) of the gods and their devotees from the Puranas and bhakti "
                  "tradition. Tell it faithfully and with deep respect and devotion - do NOT change the meaning of "
                  "the traditional story or add silly jokes about the gods. Warm, loving, child friendly; show the "
                  "god's love for the devotee and end with the devotional lesson (faith, love, humility, kindness). "
                  "If the original has fights or demons, tell those parts gently, without violence or fear. "
                  "In every picture and character 'look', show the gods in their traditional, beautiful, auspicious "
                  "form (e.g. Krishna: blue skin, peacock feather, yellow dhoti, flute; Shiva: calm, blue throat, "
                  "crescent moon, Ganga in his hair; Ma Kali: gentle loving mother form, no weapons, no heads; "
                  "Jagannath: the traditional big round eyes and dark face) with a soft divine golden glow.",
        "gopal": "This is a Gopal Bhar story: the witty, kind-hearted jester at the 18th-century court of Raja "
                 "Krishnachandra of Krishnanagar, Bengal (a centuries-old folk character - retell the anecdote idea "
                 "in your OWN words with new dialogue and a fresh twist). Clean, clever, laugh-out-loud humour; "
                 "Gopal wins with wit, never by being mean; the poor and the honest are never mocked; the king "
                 "laughs and rewards him in the end. Use EXACTLY these two characters (same names and looks every "
                 "time) plus 1-2 others if needed: {\"name\": \"Gopal\", \"gender\": \"male\", \"age\": \"adult\", "
                 "\"kind\": \"human\", \"look\": \"round, plump, cheerful Bengali man, clean-shaven round face, big "
                 "bright eyes, small black tuft of hair (tiki) on a fully shaved head, a sandalwood tilak line on the "
                 "forehead, short leaf-green kurta with a small white collar, white dhoti, maroon-and-white checked "
                 "gamchha on the left shoulder, barefoot\"} and {\"name\": \"Raja\", \"gender\": \"male\", "
                 "\"age\": \"adult\", \"kind\": \"human\", \"look\": \"tall dignified kind king about 50, neat black moustache with curled tips, cream-white turban with a red ruby and a "
                 "white feather plume, royal-blue silk robe with a gold border, maroon shawl over one shoulder, pearl "
                 "necklace, gold embroidered shoes\"}. "
                 "If the story needs them, use EXACTLY these looks too: {\"name\": \"Mantri\", \"gender\": \"male\", "
                 "\"age\": \"adult\", \"kind\": \"human\", \"look\": \"tall very thin jealous royal minister, long "
                 "narrow face, thin pointed moustache and small pointed beard, grey streaks in his hair, small "
                 "orange turban, purple robe with a silver border\"}, {\"name\": \"Rani\", \"gender\": \"female\", "
                 "\"age\": \"adult\", \"kind\": \"human\", \"look\": \"kind graceful queen, hair in a neat bun, "
                 "small gold tiara, sindoor, red bindi, red Banarasi saree with a gold border, gold jewellery\"}, "
                 "{\"name\": \"Gopal's wife\", \"gender\": \"female\", \"age\": \"adult\", \"kind\": \"human\", "
                 "\"look\": \"plump cheerful Bengali village wife, hair in a bun, sindoor, red bindi, white saree "
                 "with a red border, red and white bangles, a bunch of keys tucked at the waist\"}. "
                 "Not the TV cartoon design - our own look as described. Gopal walks into the court or the village "
                 "2-3 times (write 'walks in' for him in that line's people).",
        "life": "This is a heart-touching everyday story about real people (children, parents, grandparents, "
                "teachers, neighbours) in an Indian town or village. Realistic situations families relate to. "
                "It must teach a clear life lesson and touch the heart so deeply that grown-ups feel a lump in "
                "the throat and want to share it.",
        "birbal": "This is an Akbar-Birbal story (centuries-old folk anecdote, public domain) - retell it in your OWN "
                  "words with new dialogue and a fresh twist. Clean, clever humour for all ages; Birbal wins with "
                  "wit, the emperor laughs and rewards him. Use EXACTLY these looks: {\"name\": \"Birbal\", "
                  "\"gender\": \"male\", \"age\": \"adult\", \"kind\": \"human\", \"look\": \"slim witty "
                  "Mughal-court minister, neat short black beard, sharp smiling eyes, white turban with a small red "
                  "plume, long cream jama with gold buttons, red sash\"} and {\"name\": \"Akbar\", \"gender\": "
                  "\"male\", \"age\": \"adult\", \"kind\": \"human\", \"look\": \"grand Mughal emperor, full "
                  "black moustache, jewelled golden turban with a feather, rich green and gold royal robe, pearl "
                  "necklaces\"}.",
        "betal": "This is a Vikram-Betal tale (Baital Pachisi, ancient, public domain), retold in your OWN words. "
                 "Frame: brave King Vikramaditya carries the ghost Betal on his shoulder through a dark cremation "
                 "forest; Betal tells a story and at the end asks a clever riddle. Betal is spooky-funny, not "
                 "frightening. Do NOT give the king's answer: Betal asks the VIEWERS to comment the answer, and "
                 "says the answer will come next time. Looks: King Vikram - tall brave king, short black beard, "
                 "golden crown, red royal robe, sword at the waist; Betal - a pale, thin, mischievous ghost with "
                 "long white hair, glowing eyes, hanging upside down or sitting on Vikram's shoulder.",
        "jataka": "This is a Jataka tale (ancient Buddhist fable, public domain), retold in your OWN words with lively "
                  "dialogue; the wise animal or person shows compassion and courage; a clear lesson for all ages.",
        "para": "This is our own Bengali para (neighbourhood) comedy - original characters, warm family humour for "
                "all ages, everyday Kolkata/town life. Recurring characters (use the ones who fit, same looks every "
                "time): Bhombol-da (plump cheerful young man, curly hair, red t-shirt and lungi), Dadu (thin old "
                "grandfather, round glasses, white dhoti-kurta, walking stick), Mashima (plump kind aunt, red-bordered "
                "white sari, big bindi), Kaku (bald middle-aged uncle, moustache, checked shirt, always on his phone). "
                "Gentle comedy of misunderstandings, never mocking anyone's body, religion or caste.",
        "detective": "This is a case of our own young detective duo JHONTU (sharp 12-year-old boy, messy hair, round "
                     "glasses, blue striped t-shirt, magnifying glass) and MINI (brave 11-year-old girl, two plaits, "
                     "yellow frock, notebook and pencil). A small clever mystery in a Bengal town: real clues shown "
                     "early, two suspects, a fair twist; viewers can guess. Nobody is hurt; the culprit is forgiven.",
        "lok": "This is a folk tale from the districts of Bengal (public domain), retold in your OWN words with local "
               "colour - the place, the crafts, the songs, the food of that district.",
        "rhyme": "Tell this story in rhyming {lang} verse (ছড়া style, like old Bengali rhymes): every line rhymes "
                 "with the next, a bouncy rhythm, funny and sweet, easy to sing along. Dialogue lines also rhyme.",
        "ramayan": "This is an episode of the RAMAYANA, told IN ORDER as a weekly series. Follow the Valmiki Ramayana "
                   "and Krittivas Ojha's Bengali Ramayana faithfully - do NOT invent events, do NOT change who did what, "
                   "keep every name and relationship correct. Lord Rama, Mother Sita and Lord Hanuman are shown with "
                   "deep devotion, dignity and glory (bhakti) - never as jokes, never silly, never cute caricatures. "
                   "Battles are shown with grandeur but no blood or gore. Make it gripping and emotional like a great "
                   "film; end with the spiritual lesson of this episode and one line that makes viewers wait for next "
                   "week's episode.",
        "mahabharat": "This is an episode of the MAHABHARATA, told IN ORDER as a weekly series. Follow Vyasa's Mahabharata "
                      "and Kashiram Das's Bengali Mahabharata faithfully - do NOT invent events, do NOT change who did "
                      "what, keep every name and relationship correct. Lord Krishna is shown with deep devotion, dignity "
                      "and divine glory - never as a joke. Battles have grandeur but no blood or gore. Gripping, "
                      "emotional, with the dharma lesson of this episode, ending with a line that makes viewers wait "
                      "for next week.",
        "gita": "This is an episode of GITA GYAN - one chapter of the Srimad Bhagavad Gita, in order. Frame: on the "
                "chariot at Kurukshetra, Lord Krishna (the charioteer) teaches Arjuna. Explain the chapter's main "
                "teaching faithfully and simply; quote ONLY a famous verse you are certain of (Sanskrit, with its "
                "chapter and verse number) and explain its meaning in simple {lang}; never invent verses. Then show "
                "the same teaching in a short, touching modern Bengali family example (a student before an exam, a "
                "father who lost his job...). Deep reverence for Lord Krishna; uplifting and practical for all ages.",
    }.get(category, (LEARN_RULE.replace("{theme}", str(theme[1] if isinstance(theme, (list, tuple)) else theme))
                     if category == "learn" else
                     KENO_RULE.replace("{q}", str(theme[1] if isinstance(theme, (list, tuple)) else theme))
                     if category == "keno" else None) or (CARTOON_SERIES.get(category) or {}).get("rule") or
          (NEW_KIDS.get(category) or {}).get("rule") or
          "Do NOT retell famous copyrighted stories or use known cartoon characters. Invent new names.")
    if category in GOD_SERIES:                       # v118: the nightly devotional series
        g_ = GOD_SERIES[category]
        ep_ = (g_["eps"].index(idea) + 1) if idea in g_["eps"] else ""
        kind_rules = GOD_RULE.format(name=g_["en"] if "en" in g_ else g_["bn"], ep=ep_, topic=idea, source=g_["source"])
        if SADHAK is not None and category == SADHAK.SID and ep_:
            kind_rules += SADHAK.rule(SADHAK.parts()[ep_ - 1], len(g_["eps"]))
    if category == "learn" and lang == "bn":
        kind_rules += learn_letters_rule(idea)
    kind_rules = kind_rules.replace("{lang}", L["name"])
    if part == 1:
        kind_rules += ("\nSERIES: this is PART 1 of a bigger story told in parts on following days. Introduce the "
                       "people and the world, build curiosity and STOP at an exciting cliffhanger (unresolved). Add "
                       "JSON keys: \"total_parts\": 2 or 3 (3 only if the plot is truly big), \"summary\" (ENGLISH, "
                       "5-8 sentences: everything that happened so far) and \"part2_plan\" (ENGLISH, 4-6 sentences: how "
                       "the next part continues).\n")
    elif part >= 2 and prev:
        kind_rules += (f"\nSERIES: this is PART {part} of {total}. Title of part 1: {prev.get('title')}. What happened so far: "
                       f"{prev.get('summary')} Planned continuation: {prev.get('part2_plan')} Use EXACTLY these characters "
                       f"(same names, same looks): {json.dumps(prev.get('characters'), ensure_ascii=False)} and this "
                       f"setting: {prev.get('setting')}. Begin with a short recap by the narrator (2-3 lines: 'গত পর্বে আমরা "
                       f"দেখেছিলাম...') of exactly where the last part ended - its last lines were: {prev.get('last_lines', '')} - "
                       "then continue from that very moment: the same story, never a new one. ")
        kind_rules += ("This is a MIDDLE part: a new surprise, and STOP again at a bigger cliffhanger. Add JSON keys "
                       "\"summary\" (ENGLISH, everything so far) and \"part2_plan\" (ENGLISH, how the next part goes).\n"
                       if part < total else "This is the FINAL part: a satisfying, surprising ending that answers "
                       "everything.\n")
    if category in MYTH:
        kind_rules += (" Use these EXACT looks for the holy and epic characters who appear (same every time): "
                       + "; ".join(MYTH_LOOKS.values()) + ". Use 'Rama', 'Sita', 'Krishna', 'Arjuna' etc. as names.")
    if category == "gopal" and part < 2 and env("GOPAL_RIDDLE") != "0" and \
            dt.datetime.now(extras.IST).weekday() == int(env("GOPAL_RIDDLE_DAY") or 2):   # v70: every Wednesday
        kind_rules += ("\nTODAY IS GOPAL'S RIDDLE DAY: in the MIDDLE of the story someone at the court (the king, a proud "
                       "visiting pandit, or Gopal himself) asks ONE clever folk riddle (dhadha) out loud. Nobody can "
                       "answer it and the story goes on. Near the END Gopal gives the answer with a funny explanation, "
                       "and everybody laughs. The riddle must be fair (a child can understand the answer) and it is "
                       "part of the plot. Put this SAME riddle and its answer in the \"riddle\" field.\n")
        log("Gopal's riddle day: the riddle is asked in the story and answered at its end")
    kind_rules += saheb_rule(category)
    kind_rules += puppet_rules(category)
    prompt = f"""
You are India's best {L['name']} storyteller for a family cartoon story page that people of ALL AGES watch -
children, teenagers, parents and grandparents.
Write ONE {L['name']} story ({L['script']} script, natural everyday {L['name']} that the whole family
understands). Type: {category} story. Theme: {idea}.
{kind_rules}{extra_rules}{STORY_STRENGTH}
Never use modern copyrighted characters (no Disney, Chhota Bheem, Motu Patlu etc.).
Must be different from these earlier stories: {json.dumps(old_titles, ensure_ascii=False)}
Our channel host is "Lumi Didi", a warm storyteller; the narrator speaks like her (friendly, to the whole family).

Story rules:
- LENGTH: 14 to 18 scenes, 5-6 minutes when spoken - at least 750 spoken words in total. Never rush the
  ending; the story must feel complete. THE FIRST 15 SECONDS DECIDE EVERYTHING (Facebook: most people left
  in the first 15 s): the FIRST line starts INSIDE the action or the most striking moment, with a question
  or a surprise - never a greeting, never 'আজ আমরা শুনব...', never a slow 'অনেক দিন আগে...' description;
  the first scene moves fast, the background comes later in small pieces. Then a problem, rising curiosity, a twist, and a happy, funny or touching ending.
- Make it emotional and memorable so families want to share it: smart humour grown-ups also laugh at, a warm
  heart, real feelings, a clear lesson.
- Clean family entertainment for ALL AGES (owner, 29 Nov 2026: "not only for kids - for everyone"): a story an adult
  also finds gripping and real - true-to-life people, adult worries (money, work, family, ageing parents, pride),
  wit and feelings grown-ups recognise - told so a child can still follow it. No vulgarity, no graphic violence,
  nothing that frightens small children.
- 2 to 4 characters (people or animals) plus a narrator, with real, lively dialogue between characters.
- IT IS A CONVERSATION FILM (owner, 30 Nov 2026: "too little conversation"): each scene has 6 to 9 lines and at least
  2 of every 3 lines are CHARACTERS SPEAKING TO EACH OTHER - real back-and-forth (a question, the answer, a
  reaction, a joke, an argument). Whatever a character feels, plans or finds out, he SAYS it to someone; the
  narrator does not tell it for him. The narrator speaks at most 2 lines in a scene (only to set the place / time or
  to bridge a jump). Narrator lines 12-30 words, dialogue lines 4-22 words.
- SMOOTH, COMPLETE STORYTELLING: every scene follows from the one before; when time or place changes the narrator
  says so; every character is introduced before acting; nothing is skipped or jumped over; every question is
  answered (unless it is deliberately left for the next part).
- Think like a cartoon film director: every line gets its own PICTURE that shows exactly what that line says
  (who, doing what, where). The picture must match the words - if the line says the crow drops a stone in the
  pot, the picture shows the crow dropping a stone in the pot.
  When a character arrives somewhere, say it in that line's picture prompt, e.g. "Gopal walks in from the left"
  (the video then shows them walking in). Do this 2-4 times in the story, at natural moments.
- PICTURES MUST BE AUTHENTIC AND LOGICAL, frame by frame, like a real film storyboard. For every line imagine the
  exact frame: who is in it (count them), where each one is, the BODY POSITION of each (lying / sitting /
  standing / kneeling / walking / running / bending), what their HANDS are doing, where they LOOK, and the
  FEELING on each face. Follow real life: a mother putting her child to sleep = the child LIES in bed under a
  blanket with eyes closed, the mother SITS on the edge of the bed beside him, gently patting his head with a
  loving smile, a small lamp glowing. Never add people who are not in the line, never show the same character
  twice, a child never holds another child unless the story says so, sizes and ages stay true (a child is small,
  an adult is tall), animals look like the real animal. Day/night and the place must match the story.
- SOUND DESIGN like a family audio drama: when a line mentions an action or a thing that makes a sound
  (door, footsteps, birds, splash, laughing, a bell, wind, an elephant trumpeting, a cuckoo, clapping),
  put that real sound in the line's "sfx" with the right timing. 0-2 sfx per line, only real story events.
- SOUNDS ARE HEARD, NEVER SPOKEN (owner's strict rule): no line - narrator or character - imitates a noise
  (never 'ঢং ঢং', 'ঠক ঠক', 'খটখট', 'ক্যাঁচ', 'খ্রিং খ্রিং', 'দুম', 'ধপাস', 'হা হা হা', 'ঝনঝন', 'টুং', 'शोर' words,
  'खट-खट', 'टन-टन'), and the narrator NEVER describes what is heard ('একটা শব্দ ভেসে এল', 'আওয়াজ হল', 'ফোন বেজে
  উঠল খ্রিং খ্রিং করে'). The noise itself goes into that line's "sfx" (an English sound name, "when": before /
  during / after) and the listener HEARS it. The voices say only the story's words: the characters' dialogue and,
  where needed, short narration of what is SEEN and DONE - never of what is heard.
- THE STORYTELLER STAYS, BUT A CONVERSATION IS SPOKEN BY THE CHARACTERS (owner, 19 Dec 2026): whenever people
  talk to each other, every sentence they say is THEIR OWN line (speaker = that character) - the narrator never
  reports what someone said ('সে বলল যে...', 'মা জানালেন...'), he only bridges the scenes and tells what is seen.
  Nobody turns up from nowhere: a character who is not yet in the scene first ARRIVES in the story's words (walks
  in through the door, comes along the path, calls from the gate) before he speaks or acts.
- Give every line an emotion so the voice acts it.
{extras.STORY_CRAFT}{extras.HOOK_RULES}{extras.WRITING_RULES.get(lang, "")}{extras.VOICE_ACTING}{ANIMATION_DETAIL}
Return ONLY JSON with exactly these keys:
{{
 "title": "catchy {L['name']} title (max 60 characters) with 1 emoji",
 "quiz": {{"q": "ONE short, easy {L['name']} question about this story for small children (max 10 words)", "options": ["three short {L['name']} answers, max 5 words each - only one is right"], "answer": "0, 1 or 2 = which option is right"}},
 "tagline": "{L['name']} tag line for the thumbnail and Reel, max 8 words, under the title: a fun promise or question (e.g. 'শেষে কে জিতল, জানেন?')",
 "title_b": "a SECOND, different {L['name']} title for the same story (another hook, e.g. a question), max 60 characters, 1 emoji",
 "thumbnail_text": "2-4 BIG {L['name']} words that make people curious to click - a surprising question, a funny shock or a promise (e.g. 'লোভের শাস্তি?', 'বোকা সিংহ!', 'শেষে কী হল?') - never just the title",
 "description": "3-4 line engaging {L['name']} description, ending with a question to the viewer",
 "hashtags": ["10 to 14 popular hashtags mixing {L['name']} and English, e.g. {L['example_tags']}"],
 "setting": "ENGLISH: the ONE main place of the story (landscape, buildings, plants, colors, time of day). Reused in every picture",
 "characters": [{{"name": "name in English letters", "gender": "male or female",
                  "age": "child, young, adult or old", "kind": "human or animal",
                  "look": "ENGLISH, very specific never-changing look: species/age, body size, exact colors of fur/skin/hair, clothes with exact colors, one special accessory. 20-35 words",
                  "behaviour": "ENGLISH, how this character MOVES and ACTS on screen (for the animators): walk (quick small steps / slow with a stick / bouncy), habits and gestures (scratches his head when thinking, hands on hips when cross), how the face shows feelings. 15-30 words"}}],
 "source": "ENGLISH: e.g. 'Inspired by Panchatantra' / 'Inspired by Thakurmar Jhuli' / 'From the Bhagavata Purana' / 'Original story'",
 "episode_name": "2-3 word {L['name']} episode name for the thumbnail, catchy and exact (e.g. 'রাজার ধাঁধা', 'নদীর গান', 'লোভী শেয়াল')",
 "thumbnail_image": {{"hero": "the main character's name (big in the foreground, right side)", "hero_action": "ENGLISH: the hero's pose, hand gesture and very expressive face at the story's most exciting moment, e.g. 'raising one finger with a clever smile as he answers the riddle'", "second": "the second most important character's name (or '' if none)", "second_action": "ENGLISH: how the second character reacts in the middle ground, e.g. 'the king sits on his ornate throne, astonished, hand on chin'", "place": "ENGLISH: the exact place with rich authentic details and light", "moment": "ENGLISH: one sentence - the visual story of the thumbnail (what just happened)"}},
 "scenes": [{{
    "characters": ["names VISIBLE in the picture"],
    "action": "ENGLISH: what happens in this scene",
    "place": "ENGLISH: where in the setting + light",
    "nature": {{"time": "morning / noon / afternoon / evening / night", "weather": "sunny / cloudy / rain / storm / fog / clear night", "wind": "calm / breeze / strong / storm", "sky": "ENGLISH: what the sky does - 'the sun comes out', 'the moon rises', 'clouds race past', 'lightning flashes' or 'none (indoors)'", "water": "pond / river / sea / well / none - and how it moves", "trees": "which trees or plants are there (banyan, palms, bamboo, mango, paddy) and how they move", "moving": ["1-3 ENGLISH things that move by themselves in this place, e.g. 'smoke from the kitchen', 'a flag', 'clothes on a line', 'a boat rocking', 'birds flying'"]}},
    "blocking": "ENGLISH, for the animators: where each character starts, where they move during the scene (enters from the left, walks to the pond, sits under the tree, gets into the car and it drives off) and who faces whom",
    "mood": "one of {MOODS}",
    "ambience": ["1-2 ENGLISH background sounds that fit this place, e.g. 'birds chirping in forest', 'village morning roosters', 'river stream', 'gentle wind in trees', 'busy village market'"],
    "lines": [{{"speaker": "narrator or a character name", "text": "{L['name']} text",
                "en": "the same line translated to natural English (for subtitles)",
                "emotion": "one of {EMOTIONS}",
                "delivery": "ENGLISH acting direction for the voice (pitch, speed, loudness, feeling)",
                "voice_text": "same words as text, with 0-2 sound tags like <giggle> or <gasp> where they fit",
                "action": "ENGLISH 2-8 words, ONLY here (never inside text): what the SPEAKER's body does while saying this line (walks in / sits down / points at the door / runs away / looks back / claps / bows) or ''",
                "sfx": [{{"sound": "ENGLISH short name of what HAPPENS in this line, e.g. 'wooden door opens', 'small footsteps running on grass', 'water splash', 'children laughing', 'elephant trumpet', 'crow cawing', 'clapping'",
                          "when": "before (sound first, then the line), during, or after (line first, then the sound)"}}],
                "image": {{"prompt": "ENGLISH storyboard frame for THIS line, 35-60 words, like a cartoon film still: the exact moment of this line - who does what to whom, WHERE (which part of the setting, objects around), camera (close-up / medium / wide / over-the-shoulder / top view), time of day and light, the mood. Only things that can be SEEN",
                           "people": [{{"name": "a character name exactly as in characters", "pose": "lying / sitting / standing / kneeling / walking / running / bending / sleeping ...", "doing": "exactly what the body and HANDS do, e.g. 'gently patting the boy's head with her right hand'", "where": "left / middle / right of the frame, and on what (on the bed, on the boat, under the tree)", "feeling": "facial expression and emotion, e.g. 'loving tired smile', 'eyes closed, peaceful'"}}],
                           "characters": ["names VISIBLE in this picture, in order from LEFT to RIGHT as they stand; [] if only a place or object is shown"]}}}}]
 }}],
 "moral": "one short {L['name']} line: the lesson (or the punchline for funny stories)",
 "ending_line": "one short sweet {L['name']} closing line from the narrator",
 "comment_question": "one short friendly {L['name']} question to viewers that makes them comment (e.g. 'तुम होते तो क्या करते?'), with 1 emoji",
 "teaser_scene": "number: the scene (1 = first) where the most fun/exciting 50 seconds START - used for the Reel/Short teaser",
 "mithu_intro": "Mithu the cheeky parrot (Lumi Didi's friend) says ONE short funny {L['name']} line at the start, about today's story (max 15 words)",
 "mithu_outro": "Mithu's ONE short funny {L['name']} goodbye line (max 15 words)",
 "english_words": [{{"en": "3 simple English words from this story (e.g. Crow, Water, Stone)", "meaning": "meaning in {L['name']}"}}],
 "riddle": {{"q": "one short fun {L['name']} riddle (dhadha) for the whole family, NOT about this story, max 25 words", "a": "its short answer"}},
 "quiz": {{"question": "one easy {L['name']} question for viewers about THIS story (max 12 words)",
           "options": ["3 short {L['name']} answers (2-4 words each), only one correct"], "answer": "0, 1 or 2: index of the correct option"}}
}}
Every scene object also has "chapter": "2-4 word {L['name']} chapter name for YouTube chapters".
"""
    if prompt_only:
        return prompt
    body = {"contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 1.0, "responseMimeType": "application/json",
                                 "maxOutputTokens": 60000}}
    last_err = None
    best, min_words = None, int(env("MIN_WORDS") or 650)       # ~650+ spoken words = 5+ minutes
    models = gemini_models(key)
    waits = [0, 90, 180, 300, 300, 420]           # Google's servers are sometimes busy for a while: be patient
    for round_no, wait in enumerate(waits):
        if wait and round_no <= 2:                # Gemini busy: try the backup writer before waiting
            try:
                text = extras.freemodel_text(body["contents"][0]["parts"][0]["text"])
                if text:
                    story = extras.load_json_loose(text)
                    if isinstance(story, dict) and shape_:
                        story["_shape"] = shape_
                    assert story.get("title") and len(story.get("scenes", [])) >= 6
                    assert all(s.get("lines") for s in story["scenes"])
                    words = sum(len(str(ln.get("text", "")).split()) for sc in story["scenes"] for ln in sc["lines"])
                    log(f"  backup story: {len(story['scenes'])} scenes, {words} spoken words")
                    if words >= min_words * 0.8:
                        return story
                    if not best or words > best[0]:
                        best = (words, story)
            except Exception as e:
                log("  backup writer failed:", (str(e) or type(e).__name__)[:150])
        if wait:
            log(f"All Gemini models busy - waiting {wait} s (round {round_no + 1}/{len(waits)})")
            time.sleep(wait)
        for model in list(models):
            if model in TEXT_DAY_OUT:
                continue                              # its free limit is over for today
            try:
                log(f"Writing story with {model} ...")
                r = requests.post(f"{GEMINI_BASE}/models/{model}:generateContent",
                                  headers={"x-goog-api-key": key}, json=body, timeout=300)
                if r.status_code in (404, 400):
                    raise LookupError(r.text[:300])
                if r.status_code in (429, 500, 502, 503, 504):
                    raise RuntimeError(f"busy ({r.status_code})")
                r.raise_for_status()
                cand = r.json()["candidates"][0]
                text = cand["content"]["parts"][0]["text"]
                text = re.sub(r"^```(?:json)?|```$", "", text.strip()).strip()
                story = extras.load_json_loose(text)     # small JSON mistakes are repaired, not thrown away
                if isinstance(story, dict) and shape_:
                    story["_shape"] = shape_
                assert story.get("title") and len(story.get("scenes", [])) >= 6
                assert all(s.get("lines") for s in story["scenes"])
                words = sum(len(str(ln.get("text", "")).split()) for sc in story["scenes"] for ln in sc["lines"])
                log(f"  story: {len(story['scenes'])} scenes, {words} spoken words")
                if not best or words > best[0]:
                    best = (words, story)
                if words < min_words:
                    body["contents"][0]["parts"][0]["text"] = prompt + (
                        f"\n\nIMPORTANT: your last story had only {words} spoken words - far too short. "
                        f"Write at least {min_words + 150} spoken words: more scenes and more lines per scene.")
                    raise ValueError("story too short - asking for a longer one")
                return story
            except LookupError as e:
                last_err = e
                models.remove(model)
            except Exception as e:
                last_err = e
                log("  trying next model:", (str(e) or type(e).__name__)[:200])
                time.sleep(5)
    if best:
        log(f"  using the longest story written ({best[0]} words)")
        return best[1]
    raise RuntimeError(f"Gemini failed: {last_err}")


# ----------------------------------------------------------------- v118: the STORY TEAM (each one has ONE job)
# 19 Nov 2026 (your wish): 'use assistants, each with one role; better stories, right plotting, like the horror bot'.
# Before, ONE request wrote the story AND every picture, sound and voice field in one big JSON - the story drowned in
# it. Now: researcher (Google, only for the gods' series) -> plotter (step-by-step plan) -> writer (the whole story in
# one go, as a plain script) -> editor (reads it all once: flow, repeats, ending, names, relations) -> faith checker
# (the gods' series: every event against the researched facts, respect) -> director (pictures, sounds, voices - the
# words stay exactly the writer's). Anything that fails: the old one-step writer, nothing is lost.
TEAM = {}


def _gcall(prompt, json_mode=False, temp=0.8, max_tokens=40000, tools=None, who="team"):
    key = env("GEMINI_API_KEY")
    if MOCK or not key:
        return None
    gen = {"temperature": temp, "maxOutputTokens": max_tokens}
    if json_mode and not tools:
        gen["responseMimeType"] = "application/json"
    body = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": gen}
    if tools:
        body["tools"] = tools
    for rnd in range(2):
        for model in gemini_models(key)[:4]:
            if model in TEXT_DAY_OUT:
                continue
            try:
                r = requests.post(f"{GEMINI_BASE}/models/{model}:generateContent", headers={"x-goog-api-key": key},
                                  json=body, timeout=420)
                if not r.ok:
                    log(f"  {who}: {model} {r.status_code}")
                    continue
                c = r.json()["candidates"][0]
                txt = "".join(p_.get("text", "") for p_ in c["content"]["parts"] if not p_.get("thought"))
                if txt.strip():
                    if tools:
                        return txt, c.get("groundingMetadata") or {}
                    return txt
            except Exception as e:
                log(f"  {who}: {model} {str(e)[:100]}")
        if rnd == 0:
            time.sleep(45)
    return None


def god_research(category, topic):
    """the RESEARCHER: Google (Gemini with Google Search) finds how the scriptures and the best-known tellings tell
    this episode - the events in order, the people, places and meaning. Only answers backed by Google results."""
    g = GOD_SERIES.get(category) or {"source": "the Valmiki Ramayana / Krittivas" if category == "ramayan" else
                                     "Vyasa's Mahabharata / Kashiram Das"}
    today = dt.datetime.now(extras.IST).date().isoformat()
    prompt = (f"Search Google and find how {g['source']} tell this episode: '{topic}'. Today is {today}: also say if a "
              "festival of this god is within the next 7 days (with its date) and which part of this story is linked "
              "to it. Answer in English, ONLY JSON: {\"scripture\": \"which text(s) tell it (book / canto / chapter if "
              "known)\", \"events\": [\"the events IN ORDER, one short sentence each, 8-16 of them - only what the "
              "texts say\"], \"people\": [\"each person / god in it: who they are, their relationships\"], "
              "\"places\": [\"\"], \"meaning\": \"the lesson / bhakti meaning tradition gives\", \"variants\": "
              "\"where tellings differ, and which one is best known in Bengal\", \"never_say\": [\"common mistakes or "
              "inventions to avoid\"], \"festival\": \"\" }")
    out = _gcall(prompt, tools=[{"google_search": {}}], temp=0.2, max_tokens=8000, who="researcher")
    if not out:
        return None
    txt, gm = out
    j = extras.load_json_loose(txt)
    chunks = gm.get("groundingChunks") or []
    if not (isinstance(j, dict) and j.get("events")) or not chunks:
        log("  researcher: no Google-backed answer - the writer follows the scripture from its own knowledge")
        return None
    srcs = []
    for c in chunks[:6]:
        w = c.get("web") or {}
        u = w.get("uri", "")
        try:
            if "vertexaisearch" in u or "grounding-api-redirect" in u:
                u = requests.head(u, allow_redirects=True, timeout=15).url
        except Exception:
            pass
        if u:
            srcs.append({"title": w.get("title", ""), "url": u})
    j["sources"] = srcs
    log(f"  researcher: {len(j['events'])} events from {j.get('scripture', '')[:80]} ({len(srcs)} Google sources)")
    return j


def _facts_text(f):
    return ("\nTHE FACTS OF THIS EPISODE (researched on Google - tell ONLY these events, in this order; no new events, "
            f"miracles or people):\nScripture: {f.get('scripture', '')}\nEvents:\n"
            + "\n".join(f"{k + 1}. {e}" for k, e in enumerate(f.get("events") or []))
            + "\nPeople: " + "; ".join(map(str, f.get("people") or []))
            + "\nPlaces: " + "; ".join(map(str, f.get("places") or []))
            + f"\nMeaning: {f.get('meaning', '')}\nWhere tellings differ: {f.get('variants', '')}"
            + ("\nNever: " + "; ".join(map(str, f.get("never_say") or [])) if f.get("never_say") else "")
            + (f"\nFestival soon: {f['festival']}" if f.get("festival") else "") + "\n")


def talk_share(scenes):
    """(share of lines spoken by characters, share of the words, scenes with fewer than 2 character lines)"""
    lines = [ln for s in scenes for ln in s["lines"]]
    talk = [ln for ln in lines if not str(ln.get("speaker", "")).lower().startswith("narrat")]
    w = lambda ls: sum(len(str(ln["text"]).split()) for ln in ls)
    thin = sum(1 for s in scenes if sum(1 for ln in s["lines"]
                                        if not str(ln.get("speaker", "")).lower().startswith("narrat")) < 2)
    return (len(talk) / max(1, len(lines)), w(talk) / max(1, w(lines)), thin)


def talk_doctor(story_rules, title, chars, scenes, sc, lang_name):
    """owner, 30 Nov 2026 ('conversation is too little'): when under 60% of the lines (or under half of the words)
    are characters speaking, the script is given back once to turn the narrator's telling into the characters' own
    back-and-forth - the same events, order and ending. Kept only if it really talks more and is not shorter."""
    share, wshare, thin = talk_share(scenes)
    log(f"  conversation: {share:.0%} of the lines and {wshare:.0%} of the words are characters talking "
        f"({thin} scene(s) with almost no talk)")
    if env("TALK_DOCTOR") == "0" or MOCK or (share >= 0.6 and wshare >= 0.5 and thin <= 1):
        return title, chars, scenes
    words = sum(len(ln["text"].split()) for s in scenes for ln in s["lines"])
    txt = _gcall(story_rules + "\nYOU ARE THE DIALOGUE DOCTOR. Here is the whole script:\n"
                 + _script_text(title, chars, scenes)
                 + f"\nOnly {share:.0%} of its lines are characters speaking - too much is TOLD by the narrator. Give "
                 "it back as a real conversation film: turn the narrator's telling into the characters' own words to "
                 "each other (questions, answers, reactions, jokes, arguments), at least 2 of every 3 lines spoken by "
                 "characters, the narrator at most 2 short lines a scene. Keep exactly the same events, order, names, "
                 "twist and ending, and about the same length or longer. Natural, warm, everyday " + lang_name
                 + ". Answer with the WHOLE script in the SAME form." + sc, temp=0.6, max_tokens=30000, who="editor")
    t2, c2, s2 = _parse_cartoon_script(txt)
    if not s2:
        return title, chars, scenes
    n2, nw2, _t2 = talk_share(s2)
    w2 = sum(len(ln["text"].split()) for s in s2 for ln in s["lines"])
    if n2 > share + 0.08 and w2 >= words * 0.9 and len(s2) >= max(8, len(scenes) - 3):
        log(f"  conversation doctor: characters now speak {n2:.0%} of the lines ({nw2:.0%} of the words)")
        TEAM["dialogue"] = f"কথোপকথন {share:.0%} -> {n2:.0%}"
        return t2 or title, c2 or chars, s2
    log("  conversation doctor: the new version did not talk more - the script stays")
    return title, chars, scenes


CARTOON_SCRIPT = """
WRITE THE WHOLE STORY NOW, in ONE go, as a plain script (NOT JSON), exactly in this form:
TITLE: <the {lang} title>
CHARACTERS: <every person / animal / god in it, comma separated, names in English letters>
### SCENE 1 | <where, in English> | <one mood word>
narrator: <{lang} words>
<Name>: <{lang} words>
### SCENE 2 | ...
Rules: {scenes} scenes, 6-9 lines each, at least {words} spoken words in all; at least 2 of every 3 lines are
characters talking to each other (back-and-forth), the narrator at most 2 lines a scene; narrator lines 12-30 words,
dialogue 4-22 words; ONE speaker per line; nothing else in the script (no notes, no stage directions in brackets, no English
in the lines). Every line is said ONCE - never repeat a sentence or an idea already said.
"""


def _parse_cartoon_script(txt):
    title, chars, scenes = "", [], []
    for raw in str(txt or "").splitlines():
        ln = raw.strip().strip("*")
        if not ln:
            continue
        if ln.upper().startswith("TITLE:"):
            title = ln.split(":", 1)[1].strip()
        elif ln.upper().startswith("CHARACTERS:"):
            chars = [c.strip() for c in ln.split(":", 1)[1].split(",") if c.strip()]
        elif ln.startswith("###"):
            bits = [b.strip() for b in ln.lstrip("#").split("|")]
            scenes.append({"place": bits[1] if len(bits) > 1 else "", "mood": bits[2] if len(bits) > 2 else "",
                           "lines": []})
        elif re.match(r"(CHANGES|NOTES?|EDITOR)\s*:", ln, re.I):
            continue
        elif ":" in ln and scenes:
            spk, text = ln.split(":", 1)
            spk, text = spk.strip().strip("*- "), text.strip()
            if spk and text and len(spk) < 40:
                scenes[-1]["lines"].append({"speaker": spk, "text": text})
    scenes = [s for s in scenes if s["lines"]]
    return title, chars, scenes


def _script_text(title, chars, scenes):
    out = [f"TITLE: {title}", "CHARACTERS: " + ", ".join(chars)]
    for k, s in enumerate(scenes):
        out.append(f"### SCENE {k + 1} | {s.get('place', '')} | {s.get('mood', '')}")
        out += [f"{ln['speaker']}: {ln['text']}" for ln in s["lines"]]
    return "\n".join(out)


def team_story(lang, theme, history, extra_rules="", part=0, prev=None, total=2):
    """v118: the story made by the team (see TEAM above); falls back to make_story()"""
    TEAM.clear()
    category = theme[0]
    if MOCK or env("STORY_TEAM") == "0" or CREATOR.get("story"):
        return make_story(lang, theme, history, extra_rules=extra_rules, part=part, prev=prev, total=total)
    L = LANGS[lang]
    try:
        facts = None
        if category in MYTH and category != "gita":
            facts = (SADHAK.facts(SADHAK.parts()[SADHAK.topics().index(theme[1])])
                     if SADHAK is not None and category == SADHAK.SID and theme[1] in SADHAK.topics()
                     else god_research(category, theme[1]))
            TEAM["research"] = facts
            if facts:
                extra_rules += _facts_text(facts)
        full = make_story(lang, theme, history, extra_rules=extra_rules, part=part, prev=prev, total=total,
                          prompt_only=True)
        rules, schema = full.split("Return ONLY JSON with exactly these keys:", 1)
        story_rules = rules.split("- Think like a cartoon film director")[0]   # (the writer needs no picture rules)
        # 1) PLOTTER
        plan = _gcall(story_rules + "\nYOUR JOB NOW: you are the PLOTTER - before anyone writes, plan this story "
                      "STEP BY STEP as a great children's-film writer would. Answer ONLY JSON: {\"premise\": \"\", "
                      "\"hook\": \"what the first 10 seconds do\", \"beats\": [{\"scene\": 1, \"what happens\": \"\", "
                      "\"why it matters\": \"what the viewer feels / wants to know now\"}], \"turn\": \"the twist or "
                      "turning point\", \"climax\": \"\", \"ending\": \"how every thread is closed\", \"lesson\": \"\"}. "
                      "14-18 beats; every beat follows from the one before; set-ups pay off; nothing repeats; the "
                      "ending is complete." + (" Every beat must come from THE FACTS above, in their order."
                                               if facts else ""),
                      json_mode=True, temp=0.9, max_tokens=8000, who="plotter")
        plan_j = extras.load_json_loose(plan or "")
        if not (isinstance(plan_j, dict) and plan_j.get("beats")):
            raise RuntimeError("no plan")
        TEAM["beats"] = len(plan_j["beats"])
        plan_txt = json.dumps(plan_j, ensure_ascii=False)
        # 2) WRITER
        sc = CARTOON_SCRIPT.format(lang=L["name"], scenes="14 to 18", words=int(env("MIN_WORDS") or 650) + 100)
        script = _gcall(story_rules + "\nTHE PLAN (follow it beat by beat, one scene per beat):\n" + plan_txt + sc,
                        temp=1.0, max_tokens=30000, who="writer")
        title, chars, scenes = _parse_cartoon_script(script)
        words = sum(len(ln["text"].split()) for s in scenes for ln in s["lines"])
        if len(scenes) < 8 or words < 400:
            raise RuntimeError(f"script too thin ({len(scenes)} scenes, {words} words)")
        TEAM["writer"] = f"{len(scenes)} দৃশ্য, {words} শব্দ"
        # 3) EDITOR (+ 4) FAITH CHECKER for the gods)
        faith = ("\nYOU ARE ALSO THE FAITH CHECKER: check EVERY event against THE FACTS above - remove or correct "
                 "anything invented, wrong names or relations, anything that could hurt a devotee's faith, any joke "
                 "about a god; the gods speak and are spoken of with respect." if category in MYTH else "")
        ed = _gcall(story_rules + "\nYOU ARE THE EDITOR. Here is the whole script:\n" + _script_text(title, chars, scenes)
                    + "\nRead ALL of it once, like a great editor, and give it back better: every scene must follow "
                    "from the one before (no jumps, no patched-in bits); cut every sentence or idea that is said twice "
                    "(even in other words); the hook works in the first line; the plan's twist and ending land; the "
                    "ending is complete and comes ONCE (nothing added after it); names, ages and family relations are "
                    "right (Sumon is Sayan's FATHER, Chhanda Sumon's WIFE); natural, warm, everyday " + L["name"] +
                    " for all ages; correct spelling." + faith + "\nKeep the length (do not shorten it by more than "
                    "10%). Answer with the WHOLE corrected script in the SAME form, and after it one line "
                    "'CHANGES: <how many things you changed, and the 3 biggest, in English>'." + sc,
                    temp=0.4, max_tokens=30000, who="editor")
        t2, c2, s2 = _parse_cartoon_script(ed)
        w2 = sum(len(ln["text"].split()) for s in s2 for ln in s["lines"])
        if len(s2) >= max(8, len(scenes) - 3) and w2 >= words * 0.8:
            title, chars, scenes, words = t2 or title, c2 or chars, s2, w2
            m = re.search(r"CHANGES:\s*(.+)", ed or "")
            TEAM["editor"] = (m.group(1).strip()[:200] if m else "পড়ে ঠিক করেছে")
        else:
            TEAM["editor"] = "সম্পাদকের লেখা নেওয়া হয়নি (ছোট হয়ে গিয়েছিল)"
        try:                                          # owner 30 Nov: more conversation
            title, chars, scenes = talk_doctor(story_rules, title, chars, scenes, sc, L["name"])
        except Exception as e:
            log("  conversation check skipped:", str(e)[:120])
        if not MOCK and scenes:
            try:                                      # owner 30 Nov: the continuity checker (recurring characters, series)
                import autopilot as _AP
                spk_ = {str(ln_.get("speaker", "")) for s_ in scenes for ln_ in s_["lines"]}
                if (part and part >= 2) or any(n_ in spk_ for n_ in CHAR_DAY_STARS):
                    key_ = env("GEMINI_API_KEY")
                    st_ = {"title": title, "scenes": scenes}
                    n_c = _AP.continuity_check(st_, _AP.bible_text(ASSETS), "family cartoon", L["name"], key_,
                                               extras.helper_models(key_) if key_ else [], log=log)
                    if n_c:
                        TEAM["continuity"] = f"{n_c}টা লাইন আগের গল্পের সঙ্গে মেলানো হলো"
                    _AP.bible_add(ASSETS, st_, "family cartoon", key_, extras.helper_models(key_) if key_ else [], log=log)
            except Exception as e:
                log("  continuity check skipped:", str(e)[:120])
        if not MOCK and scenes:
            try:                                      # owner 30 Nov: the test audience + the music director
                import studio_house as SH
                key_ = env("GEMINI_API_KEY")
                import copy as _cp
                import studio_crew as CRW          # the script department: every pass guarded by the coordinator
                st_ = {"scenes": scenes}
                strong_ = extras.text_models(key_)[:2] if key_ else []
                co_ = CRW.Coordinator(ASSETS, str(SLOT or dt.datetime.now(extras.IST).date().isoformat()), st_, log=log)
                for name_, fn_ in (
                        ("subject consultant", lambda s_: CRW.consultant(s_, "family cartoon story", L["name"], ASSETS, key_, strong_, log=log)),
                        ("clearance reader", lambda s_: CRW.clearance(s_, "family cartoon story", L["name"], ASSETS, key_, strong_, log=log)),
                        ("censor board", lambda s_: CRW.censor_board(s_, "a family cartoon channel", L["name"], ASSETS,
                                                                     bool(made_for_kids()), key_, strong_, log=log)),
                        ("dialogue coach", lambda s_: CRW.dialogue_coach(s_, "family cartoon story", L["name"], ASSETS, key_, strong_, log=log))):
                    before_ = _cp.deepcopy(st_)
                    try:
                        TEAM[name_] = fn_(st_)
                    except Exception as e_:
                        log(f"  {name_} skipped:", str(e_)[:100])
                        continue
                    if co_.guard(name_, before_, st_) is before_:
                        scenes[:] = before_["scenes"]
                        st_["scenes"] = scenes
                CRW.prune_drafts(ASSETS)
                pv_ = SH.audience_panel({"scenes": scenes}, "family cartoon story (all ages)", L["name"], ASSETS, key_,
                                        extras.helper_models(key_) if key_ else [], log=log)
                if pv_:
                    TEAM["panel"] = f"দর্শক-প্যানেল {pv_}/১০"
                SH.leitmotifs({"scenes": scenes}, ASSETS, mood="happy")
            except Exception as e:
                log("  test audience skipped:", str(e)[:120])
        if category not in MYTH and not MOCK and scenes:
            try:                                      # owner 30 Nov: 'today's word' - said by the hero at the end
                import channel_plus
                cnt_ = {}
                for s_ in scenes:
                    for ln_ in s_["lines"]:
                        if not str(ln_.get("speaker", "")).lower().startswith("narrat"):
                            cnt_[ln_["speaker"]] = cnt_.get(ln_["speaker"], 0) + 1
                if cnt_:
                    hero_ = max(cnt_, key=cnt_.get)
                    key_ = env("GEMINI_API_KEY")
                    wl_ = channel_plus.word_line(title, scenes, hero_, L["name"], key_,
                                                 extras.helper_models(key_) if key_ else [], log=log)
                    if dt.datetime.now(extras.IST).weekday() == 4 and env("COMPOSER") != "0":
                        # (Friday) the lyricist's rhyme is said over the composer's own tune: the hero's last lines
                        hl_ = [ln_ for ln_ in scenes[-1]["lines"] if ln_.get("speaker") == hero_][-4:]
                        if hl_:
                            hl_[0]["sfx"] = [x for x in (hl_[0].get("sfx") or []) if isinstance(x, dict)] + \
                                [{"sound": f"tune:{hero_}|happy", "when": "during"}]
                    if wl_:
                        scenes[-1]["lines"].append(wl_[1])
                        TEAM["word"] = f"আজকের শব্দ: {wl_[0]}"
                        log(f"  today's word: {wl_[0]} ({hero_} says it at the end)")
            except Exception as e:
                log("  today's word skipped:", str(e)[:100])
        if category in MYTH:
            TEAM["faith"] = "প্রতিটা ঘটনা শাস্ত্রের সঙ্গে মিলিয়েছে" if facts else "শাস्त्र অনুযায়ী দেখেছে (Google-এ খোঁজ পাওয়া যায়নি)"
        # 5) DIRECTOR: pictures, sounds, voices, the page's words - the story's words stay the writer's
        ids = []
        lines_txt = []
        for i, s in enumerate(scenes):
            lines_txt.append(f"### SCENE {i + 1} | {s['place']} | {s['mood']}")
            for j, ln in enumerate(s["lines"]):
                ids.append((i, j))
                lines_txt.append(f"[S{i + 1}L{j + 1}] {ln['speaker']}: {ln['text']}")
        dj = _gcall(rules + "\nYOU ARE THE DIRECTOR. The story is WRITTEN and FINAL - here it is, every line with its id:\n"
                    + f"TITLE: {title}\nCHARACTERS: {', '.join(chars)}\n" + "\n".join(lines_txt)
                    + "\nMake the film of it: fill the JSON below for THIS story. The scenes and lines must be EXACTLY "
                    "these, in this order, same speakers and the SAME words in \"text\" (copy them - do not change, add "
                    "or drop a word); every line object also gets \"id\" (e.g. \"S3L2\"). You may improve the title "
                    "only if it is weak.\nReturn ONLY JSON with exactly these keys:" + schema
                    + "\nEvery line object has \"id\". Every scene object of a learning video also has \"item\".",
                    json_mode=True, temp=0.6, max_tokens=60000, who="director")
        story = extras.load_json_loose(dj or "")
        if not (isinstance(story, dict) and story.get("scenes")):
            raise RuntimeError("director gave no JSON")
        by_id = {}
        for sc_ in story.get("scenes") or []:
            for ln in sc_.get("lines") or []:
                if isinstance(ln, dict) and ln.get("id"):
                    by_id[str(ln["id"]).strip("[] ").upper()] = ln
        dsc = story.get("scenes") or []
        out_scenes, kept = [], 0
        for i, s in enumerate(scenes):
            base = dict(dsc[i]) if i < len(dsc) and isinstance(dsc[i], dict) else {}
            base.setdefault("action", s["place"])
            base.setdefault("place", s["place"])
            base.setdefault("mood", s["mood"] or "happy")
            base.setdefault("characters", [])
            new_lines = []
            for j, ln in enumerate(s["lines"]):
                d = dict(by_id.get(f"S{i + 1}L{j + 1}") or {})
                kept += bool(d)
                d.update(speaker=ln["speaker"], text=ln["text"])      # the writer's words, always
                d.setdefault("emotion", "normal")
                d.setdefault("en", "")
                if not isinstance(d.get("image"), dict):
                    d["image"] = {"prompt": base.get("action", ""), "characters": base.get("characters", [])}
                d.pop("id", None)
                new_lines.append(d)
            base["lines"] = new_lines
            out_scenes.append(base)
        story["scenes"] = out_scenes
        story["title"] = story.get("title") or title
        if not story.get("characters"):
            raise RuntimeError("director gave no characters")
        TEAM["director"] = f"{kept} of {len(ids)} lines got pictures/sounds"
        TEAM["ok"] = True
        log(f"  STORY TEAM: {len(out_scenes)} scenes, {words} words - plotter {TEAM['beats']} beats, editor: "
            f"{TEAM.get('editor', '')[:80]}, director {kept}/{len(ids)}")
        if facts and facts.get("sources"):
            story["sources"] = facts["sources"]
        return story
    except Exception as e:
        log("  story team failed (", str(e)[:150], ") - the one-step writer writes it")
        TEAM.clear()
        return make_story(lang, theme, history, extra_rules=extra_rules, part=part, prev=prev, total=total)


def team_report(story, title):
    """the team's work on Telegram, after every story is written"""
    if not TEAM.get("ok") or MOCK or env("TEAM_REPORT") == "0":
        return
    f = TEAM.get("research")
    rows = [f"📋 কার্টুন গল্পের দল: {title}"]
    if f is not None or "research" in TEAM:
        rows.append("🔎 গবেষক: " + (f"Google-এ {len(f.get('sources') or [])}টা সূত্র, {len(f.get('events') or [])}টা ঘটনা "
                                   f"({str(f.get('scripture', ''))[:70]})" if f else "Google-এ ভরসার সূত্র পায়নি"))
    rows.append(f"🗺️ প্লট-লেখক: {TEAM.get('beats', '?')} ধাপের পরিকল্পনা")
    rows.append(f"✍️ লেখক: {TEAM.get('writer', '')}")
    rows.append(f"✂️ সম্পাদক: {TEAM.get('editor', '')}")
    if TEAM.get("faith"):
        rows.append(f"🙏 ধর্ম-পাহারাদার: {TEAM['faith']}")
    rows.append(f"🎬 পরিচালক: {TEAM.get('director', '')}")
    if TEAM.get("pron"):
        rows.append(f"🗣️ উচ্চারণ-শিক্ষক: {TEAM['pron']}টা কঠিন শব্দের উচ্চারণ গলাকে বলে দিয়েছে")
    extras.telegram("\n".join(rows))


DEV_PRON = {"লক্ষ্মণ": "lokkhon", "লক্ষ্মী": "lokkhi", "যজ্ঞ": "jog-go", "কৃষ্ণ": "krish-no", "শ্রীকৃষ্ণ": "shri-krish-no",
            "বিষ্ণু": "bish-nu", "ব্রহ্মা": "brom-ha", "ব্রাহ্মণ": "bram-hon", "শত্রুঘ্ন": "shotrugh-no",
            "বিশ্বামিত্র": "bish-sha-mit-tro", "অশ্বত্থ": "osh-shot-tho", "সুগ্রীব": "shu-greeb", "বাল্মীকি": "bal-miki",
            "দুর্গা": "dur-ga", "জগন্নাথ": "jo-gon-nath", "সুভদ্রা": "shu-bhod-dra", "বলভদ্র": "bo-lo-bhod-dro",
            "মহাদেব": "mo-ha-deb", "পার্বতী": "par-bo-ti", "ভীষ্ম": "bhish-sho", "অর্জুন": "or-jun", "যুধিষ্ঠির": "ju-dhish-thir",
            "দ্রৌপদী": "drou-po-di", "অভিমন্যু": "o-bhi-mon-nu", "আত্মা": "atta", "পদ্ম": "poddo", "স্বর্গ": "shor-go",
            "বিশ্বাস": "bish-shash", "হনুমান": "ho-nu-man", "রাবণ": "ra-bon", "কৌশল্যা": "kou-shol-la", "শিব": "shib",
            "গণেশ": "go-nesh", "সরস্বতী": "sho-rosh-shoti", "যশোদা": "jo-sho-da", "শ্মশান": "shoshan"}


def pron_guide(story, lang):
    """v118 'the words are not said right': the PRONUNCIATION TEACHER - the hard words of THIS story (names of gods
    and sages, Sanskrit words, conjuncts, English words, letters) and how a Kolkata speaker says them; the voice gets
    only the ones in the lines it is reading (extras.pron_for)"""
    words = dict(DEV_PRON)
    words.update(learn_pron())
    if lang == "bn" and not MOCK and env("PRON_GUIDE") != "0":
        text = "\n".join(str(ln.get("text", "")) for s in story.get("scenes", []) for ln in s.get("lines", []))
        out = _gcall("You are a Bengali speech teacher from Kolkata. Below is a Bengali script that a computer voice will "
                     "read. List the 15-35 words in it that a computer voice is likely to SAY WRONG: names of gods, "
                     "sages and places, Sanskrit / tatsama words, words with hard conjuncts (ক্ষ, জ্ঞ, হ্ম, ত্ম, দ্ম, "
                     "শ্ব, স্ব...), English words, single letters, numbers. For each give how it is said in standard "
                     "Kolkata Bengali, in simple roman syllables with hyphens (e.g. লক্ষ্মণ = 'lokkhon', যজ্ঞ = "
                     "'jog-go', ব্রহ্মা = 'brom-ha'). Copy each word EXACTLY as written in the script. Answer ONLY "
                     "JSON: {\"word\": \"pronunciation\"}.\nSCRIPT:\n" + text[:20000],
                     json_mode=True, temp=0.1, max_tokens=4000, who="pronunciation teacher")
        j = extras.load_json_loose(out or "")
        if isinstance(j, dict):
            for w, p_ in j.items():
                if isinstance(w, str) and isinstance(p_, str) and 1 <= len(w) <= 30 and w in text and len(p_) <= 40:
                    words[w] = p_
    extras.PRON_WORDS.clear()
    extras.PRON_WORDS.update(words)
    TEAM["pron"] = len(words)
    log(f"  pronunciation guide: {len(words)} words")


# ----------------------------------------------------------------- 2. pictures (Cloudflare)
CF_MODEL = "@cf/black-forest-labs/flux-2-klein-4b"
CF_BACKUP = "@cf/black-forest-labs/flux-1-schnell"


def fit(img, w=W, h=H):
    """Whole picture in a w x h frame, nothing cut; empty sides filled with a dark blurred copy."""
    img = img.convert("RGB")
    if abs(img.width / img.height - w / h) < 0.03:
        return img.resize((w, h), Image.LANCZOS)
    s = max(w / img.width, h / img.height)
    bg = img.resize((round(img.width * s), round(img.height * s)), Image.LANCZOS)
    l, t = (bg.width - w) // 2, (bg.height - h) // 2
    bg = bg.crop((l, t, l + w, t + h)).filter(ImageFilter.GaussianBlur(28))
    bg = Image.blend(bg, Image.new("RGB", (w, h), (0, 0, 0)), 0.45)
    s = min(w / img.width, h / img.height)
    fg = img.resize((round(img.width * s), round(img.height * s)), Image.LANCZOS)
    bg.paste(fg, ((w - fg.width) // 2, (h - fg.height) // 2))
    return bg


# (11 Nov 2026) a woman or girl ALWAYS gets a woman's voice, whatever gender the writer wrote
FEMALE_STRONG = ("পিশাচিনী", "পেত্নী", "পেতনি", "শাকচুন্নি", "শাঁকচুন্নি", "ডাইনি", "ডাকিনী", "যোগিনী", "ভৈরবী", "চুড়েল",
                 "সুন্দরী", "মহিলা", "নারী", "বুড়ি", "বৃদ্ধা", "কন্যা", "মেয়ে", "বউ", "বৌ", "বৌদি", "পিসি", "মাসি", "দিদি",
                 "ঠাকুমা", "দিদিমা", "কাকিমা", "জেঠিমা", "রানি", "রাণী", "দেবী", "ঠাকরুন", "গিন্নি", "মা ",
                 "pishachini", "pisachini", "pishachi", "petni", "petni", "shakchunni", "shankchunni", "daini", "dakini",
                 "yogini", "jogini", "bhairavi", "chudail", "churel", "witch", "sundari", "woman", "women", "girl", "lady",
                 "wife", "widow", "mother", "grandmother", "grandma", "daughter", "sister", "aunt", "queen", "bride",
                 "nun", "she-", "female", "mrs", "miss ", "didi", "boudi", "pishi", "mashi", "thakuma", "didima",
                 "kakima", "jethima", "rani", "devi", "thakrun", "ginni", "kanya", "nari", "mahila", "buri",
                 "पिशाचिनी", "चुड़ैल", "डायन", "योगिनी", "औरत", "लड़की", "माँ", "दादी", "नानी", "चाची", "भाभी", "दीदी",
                 "मौसी", "बुआ", "देवी", "रानी")
FEMALE_SERIES = {"karna pishachini", "the karna pishachini", "pishachini", "madhusundari", "matu pagli"}


def is_woman(c):
    """The ONE rule for a character's voice gender: the words about the person decide before the gender field."""
    name = f" {c.get('name', '')} {c.get('name_local', '')} ".lower()
    key = re.sub(r"\s+", " ", re.sub(r"[^a-z ]", " ", name)).strip()
    if key in FEMALE_SERIES or key.replace("the ", "", 1) in FEMALE_SERIES or "pishachini" in key:
        return True
    if any(w in name for w in FEMALE_STRONG):
        return True
    g = str(c.get("gender", "")).lower().strip()
    if g.startswith("f") or g in ("woman", "girl", "she"):
        return True
    if any(w in name for w in ("dada", "chacha", "mama", "baba", "uncle", "king", "raja", "दादा", "चाचा", "राजा", "बाबा")):
        return False
    about = f" {c.get('look', '')} {c.get('intro_en', '')} {c.get('intro', '')} ".lower()
    she = len(re.findall(r"\b(?:she|her|hers|woman|girl|lady)\b", about))
    he = len(re.findall(r"\b(?:he|him|his|man|boy)\b", about))
    return bool(she >= 2 and she > 2 * he)


class Cast:
    def __init__(self, story):
        self.setting = ascii_text(story.get("setting", ""))
        self.chars = {}        # key -> dict(name, look, gender, age, kind)
        for c in story.get("characters", []) or []:
            if isinstance(c, dict) and c.get("name"):
                k = ascii_text(c["name"]).lower()
                self.chars[k] = {"name": ascii_text(c["name"]), "look": ascii_text(c.get("look", "")),
                                 "gender": "female" if is_woman(c) else "male",
                                 "age": str(c.get("age", "adult")).lower(),
                                 "kind": str(c.get("kind", "human")).lower()}
        self.ref = None

    def find(self, name):
        k = ascii_text(name).lower()
        if not k:
            return None
        return self.chars.get(k) or next((v for kk, v in self.chars.items() if k in kk or kk in k), None)

    def pick(self, names):
        out = []
        for n in names or []:
            c = self.find(n)
            if c and c not in out:
                out.append(c)
        return out or list(self.chars.values())

    def describe(self, chosen):
        return " ".join(f"{c['name']}: {c['look']}." for c in chosen)

    def scene_prompt(self, action, place, names, use_ref):
        """Picture prompt. The exact moment of the story comes FIRST (the picture model follows the start
        of the prompt most), then who is in it, then the place, then the art style."""
        low = ascii_text(action).lower()
        empty = isinstance(names, list) and not names           # [] = a shot with nobody in it
        names = list(names or []) + [c["name"] for c in self.chars.values() if c["name"].lower() in low]
        chosen = []
        for n in names:
            c = self.find(n)
            if c and c not in chosen:
                chosen.append(c)
        if not chosen and not empty:
            chosen = [c for c in self.chars.values() if not c.get("host")]
        who = (f"Characters in the picture (ONLY these, each exactly as described): {self.describe(chosen)} "
               if chosen else "No people in this picture, only the place and the objects described. ")
        if len(chosen) >= 2:                  # fixed positions so the video knows whose mouth to move
            spots = ["on the LEFT", "in the MIDDLE", "on the RIGHT"] if len(chosen) == 3 else ["on the LEFT", "on the RIGHT"]
            who += ("Places in the frame, a little apart, each keeping the pose described above, faces visible: " +
                    ", ".join(f"{c['name']} {spots[min(k, len(spots) - 1)]}" for k, c in enumerate(chosen[:3])) + ". ")
        p = (f"{ascii_text(action)}. {who}"
             f"Location: {ascii_text(place)}. {self.setting}. Style: {ART_STYLE}.")
        if use_ref and chosen:
            p = ("Use image 0 ONLY for how the characters look (same faces, hair, body, clothes). Do NOT copy their "
                 "poses or positions from image 0. Draw this NEW scene with a full background, each character in the "
                 "exact pose and action written here: " + p)
        return p


CF_QUOTA_OUT = False
PIC_W, PIC_H = 1024, 576        # 16:9; scaled up to 1280x720 for the video


def cf_accounts():
    """The one Cloudflare account (CF_ACCOUNT_ID / CF_API_TOKEN) - one free account, no extra accounts."""
    out = []
    for suf in ("",):
        a, t = env("CF_ACCOUNT_ID" + suf), env("CF_API_TOKEN" + suf)
        if a and t:
            out.append((a, t))
    if not out:
        need_env("CF_ACCOUNT_ID")
    return out


CF_ACTIVE = 0


AGNES_SAID = False


def cf_request(model, prompt, ref_path=None, w=PIC_W, h=PIC_H, seed=None):
    """A picture: Cloudflare first (account 1, then 2); when their free daily limit is used up,
    the free Agnes AI pictures (if AGNES_API_KEY is set)."""
    global AGNES_SAID
    if not CF_QUOTA_OUT:
        try:
            return _cf_request_all(model, prompt, ref_path, w, h, seed)
        except RuntimeError:
            if not CF_QUOTA_OUT:
                raise
    if extras.agnes_ok():
        if not AGNES_SAID:
            log("  Cloudflare limit used up - making the rest of the pictures with Agnes AI")
            AGNES_SAID = True
        if "exact pose and action written here: " in prompt:          # no reference picture on Agnes
            prompt = prompt.split("exact pose and action written here: ", 1)[1]
        return extras.agnes_image(prompt)
    raise RuntimeError("all Cloudflare accounts used up their daily free allocation (4006)")


def _cf_request_all(model, prompt, ref_path=None, w=PIC_W, h=PIC_H, seed=None):
    """Ask Cloudflare for a picture. When one account's free daily limit is used up,
    move on to the next account automatically."""
    global CF_ACTIVE, CF_QUOTA_OUT
    accounts = cf_accounts()
    while CF_ACTIVE < len(accounts):
        try:
            return _cf_request_one(accounts[CF_ACTIVE], model, prompt, ref_path, w, h, seed)
        except RuntimeError as e:
            if any(k in str(e).lower() for k in ("4006", "daily free allocation", "neurons")):
                CF_ACTIVE += 1
                if CF_ACTIVE < len(accounts):
                    log(f"  Cloudflare account {CF_ACTIVE} free limit used up - switching to account {CF_ACTIVE + 1}")
                    continue
                CF_QUOTA_OUT = True
            raise
    CF_QUOTA_OUT = True
    raise RuntimeError("all Cloudflare accounts used up their daily free allocation (4006)")


def _cf_request_one(account, model, prompt, ref_path, w, h, seed):
    acct, token = account
    url = f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/{model}"
    hdr = {"Authorization": f"Bearer {token}"}
    if model == CF_MODEL:
        fields = {"prompt": (None, prompt[:2000]), "width": (None, str(w)), "height": (None, str(h))}
        if seed is not None:
            fields["seed"] = (None, str(seed))
        if ref_path:
            fields["input_image_0"] = ("ref.jpg", open(ref_path, "rb"), "image/jpeg")
        r = requests.post(url, headers=hdr, files=fields, timeout=150)
    else:
        r = requests.post(url, headers=hdr, json={"prompt": prompt[:2000], "steps": 6}, timeout=150)
    if not r.ok:
        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:300]}")
    js = r.json()
    img = (js.get("result") or {}).get("image") or js.get("image")
    if not img:
        raise RuntimeError("no image in reply: " + r.text[:200])
    return base64.b64decode(img)


def save_picture(data, path):
    with open(path + ".raw", "wb") as f:
        f.write(data)
    fit(Image.open(path + ".raw")).save(path, quality=93)


def make_cast_sheet(cast, path, seed):
    if MOCK:
        return mock_image(path, seed)
    humans = [c for c in cast.chars.values()]
    prompt = (f"{ART_STYLE}. Cast reference photo: all these people standing side by side, full body, "
              f"facing the camera, neutral grey studio background, even soft light. {cast.describe(humans)}")
    for attempt in range(3):
        try:
            data = cf_request(CF_MODEL, prompt, w=1024, h=576, seed=seed)
            with open(path + ".raw", "wb") as f:
                f.write(data)
            im = Image.open(path + ".raw").convert("RGB")
            im.thumbnail((508, 508))
            im.save(path, quality=92)
            cast.ref = path
            return True
        except Exception as e:
            log(f"  cast sheet attempt {attempt + 1} failed: {str(e)[:200]}")
            if CF_QUOTA_OUT:
                return False
            time.sleep(6 * (attempt + 1))
    return False


def make_image(cast, action, place, names, path, seed):
    global CF_QUOTA_OUT
    if MOCK:
        return mock_image(path, seed)
    if CF_QUOTA_OUT and not extras.agnes_ok():
        return False
    tries = []
    if cast.ref:
        tries.append((CF_MODEL, cast.scene_prompt(action, place, names, True), cast.ref))
    tries.append((CF_MODEL, cast.scene_prompt(action, place, names, False), None))
    tries.append((CF_BACKUP, cast.scene_prompt(action, place, names, False)[:1500], None))
    soft = False
    for attempt, (model, prompt, ref) in enumerate(tries):
        try:
            if soft:
                prompt = soften(prompt)
            save_picture(cf_request(model, prompt, ref, seed=seed), path)
            return True
        except Exception as e:
            if "flagged" in str(e).lower() or "3030" in str(e):
                soft = True                       # safety filter: next try uses gentler words
            if any(k in str(e).lower() for k in ("allocation", "4006", "quota", "neurons")) and not extras.agnes_ok():
                CF_QUOTA_OUT = True               # free daily limit used up: reuse earlier pictures
                log("  Cloudflare daily free limit reached - reusing earlier pictures with new camera moves")
                return False
            log(f"  picture attempt {attempt + 1} ({model.split('/')[-1]}) failed: {str(e)[:200]}")
            time.sleep(6 * (attempt + 1))
    return False


SOFT_WORDS = {
    "corpse": "still figure", "dead body": "figure lying still", "dead": "lifeless-looking", "blood": "red paint",
    "bloody": "stained", "kill": "chase", "killed": "gone", "murder": "mystery", "knife": "old key",
    "skull": "old stone", "demon": "shadowy figure", "possessed": "strange-eyed", "hanging": "standing",
    "terrified": "worried", "screaming": "calling out", "horror movie": "mystery movie", "ghost": "pale figure",
    "witch": "old woman", "grave": "old stone", "coffin": "old wooden box", "attack": "approach",
}


def soften(prompt):
    out = prompt
    for k, v in SOFT_WORDS.items():
        out = re.sub(rf"\b{k}\b", v, out, flags=re.I)
    return out.replace("eerie but not gory", "mysterious, suspenseful, family friendly")


# ----------------------------------------------------------------- 3. voices
# Voice "set" for every kind of character: (pitch change in Hz, speed change in %)
AGE_VOICE = {"child": (30, 8), "young": (10, 4), "adult": (0, 0), "old": (-16, -14)}


def age_group(a):
    a = str(a).lower()
    if any(k in a for k in ("child", "kid", "boy", "girl", "baby")):
        return "child"
    if any(k in a for k in ("young", "teen", "youth")):
        return "young"
    if any(k in a for k in ("old", "elder", "aged", "grand")):
        return "old"
    return "adult"


class Voices:
    """Gives every character their own voice: different speaker, pitch and speed.
    Ghosts get a deep voice (never an echo)."""

    def __init__(self, lang, cast):
        self.L = LANGS[lang]
        self.map = {}
        used = {"male": 0, "female": 0}
        dup = {}
        nar_voice = self.L["narrator"][0]
        for c in cast.chars.values():
            g = "female" if c["gender"].startswith("f") else "male"
            ag = age_group(c["age"])
            pool = [v for v in self.L[g] if v != nar_voice] or self.L[g]
            voice = pool[used[g] % len(pool)]
            used[g] += 1
            k = (voice, ag)
            n = dup.get(k, 0)                 # same voice + same age twice -> nudge pitch
            dup[k] = n + 1
            pitch, rate = AGE_VOICE[ag]
            pitch += [0, -8, 8, -14, 14][n % 5]
            if voice == nar_voice and ag in ("adult", "young"):
                pitch += 9                     # keep characters clearly different from the narrator
            ghost = False
            if ghost:
                rate -= 10
            self.map[c["name"].lower()] = (voice, f"{rate:+d}%", f"{pitch:+d}Hz", ghost)
        # expressive Gemini voices: never the same voice for two characters
        self.gemini_map, taken = {"mithu": MITHU_GEMINI[0]}, {NARRATOR_GEMINI[0], MITHU_GEMINI[0]}
        try:                                          # owner 30 Nov: the casting director - the same voice every story
            import studio_house as SH
            SH.cast_preload(ASSETS, [c for c in cast.chars.values() if c["name"].lower() != "mithu"], self.gemini_map,
                            taken, {v for k_, vs in GEMINI_POOL.items() if k_[0] == "female" for v in vs})
        except Exception:
            pass
        for c in cast.chars.values():
            if c["name"].lower() == "mithu" or c["name"].lower() in self.gemini_map:
                continue
            g = "female" if c["gender"].startswith("f") else "male"
            ag = age_group(c["age"])
            pool = GEMINI_POOL[(g, ag)] + [v for k, vs in GEMINI_POOL.items() if k[0] == g for v in vs]
            self.gemini_map[c["name"].lower()] = next((v for v in pool if v not in taken), pool[0])
            taken.add(self.gemini_map[c["name"].lower()])
        try:
            import studio_house as SH
            if not MOCK:
                SH.cast_save(ASSETS, {k: v for k, v in self.gemini_map.items() if k != "mithu"})
        except Exception:
            pass
        # free voice model (Indic Parler-TTS)
        self.parler_map = extras.parler_cast(
            [(c["name"], c["gender"], age_group(c["age"]), False) for c in cast.chars.values()
             if c["name"].lower() != "mithu"], lang, "female")
        spk = extras.PARLER_SPK.get(lang, extras.PARLER_SPK["bn"])
        self.parler_map["mithu"] = (spk["male"][-1], "a very high-pitched, squeaky, playful", "fast")
        self.cast = cast

    def for_speaker(self, speaker):
        s = ascii_text(speaker).lower()
        if not s or s.startswith("narrat"):
            v, r, p = self.L["narrator"]
            return v, r, p, False
        c = self.cast.find(s)
        if c:
            return self.map[c["name"].lower()]
        v, r, p = self.L["narrator"]
        return v, r, p, False


# ---------- expressive voices (Gemini, free keys) - real human acting instead of a robotic voice
NARRATOR_GEMINI = ("Sulafat", "Lumi Didi, a warm, mature Indian woman telling a story to the whole family - natural, "
                              "conversational and real, gentle feeling, steady pace; NOT theatrical, NOT sing-song, no "
                              "exaggerated voices or baby talk")
if os.getenv("REAL_VOICE") == "0":                   # (the old lively children's-storyteller voice)
    NARRATOR_GEMINI = ("Sulafat", "Lumi Didi, a warm, loving young Indian woman telling a story to small children - "
                                  "lively, smiling, full of feeling, changing her voice with the story like a real storyteller")
MITHU_GEMINI = ("Puck", "Mithu, a cheeky, funny little green parrot - a bright, squeaky, playful cartoon voice, "
                        "always excited and giggly")
GEMINI_POOL = {
    ("male", "child"): ["Achird", "Puck"], ("male", "young"): ["Fenrir", "Zubenelgenubi", "Sadachbia"],
    ("male", "adult"): ["Orus", "Iapetus", "Alnilam", "Schedar", "Umbriel"],
    ("male", "old"): ["Algenib", "Rasalgethi", "Sadaltager"],
    ("female", "child"): ["Leda", "Laomedeia"], ("female", "young"): ["Zephyr", "Aoede", "Despina"],
    ("female", "adult"): ["Kore", "Callirrhoe", "Erinome", "Achernar"],
    ("female", "old"): ["Gacrux", "Pulcherrima", "Autonoe"],
}
AGE_WORDS = {"child": "a small child of about seven, with a sweet, innocent child's voice",
             "young": "a young person in their early twenties", "adult": "an adult of about forty",
             "old": "a very old, kind grandparent in their late seventies, with a slow, slightly shaky voice"}
EMOTION_WORDS = {
    "normal": "naturally, with feeling", "calm": "calmly and gently", "whisper": "in a soft whisper",
    "scared": "worried and a little scared", "angry": "angrily, sharply", "sad": "sadly, slowly, with a heavy heart",
    "crying": "while crying and sobbing", "happy": "happily, smiling", "excited": "very excitedly",
    "laughing": "laughing", "proud": "proudly",
}
if os.getenv("REAL_VOICE") != "0":                   # owner 29 Nov: real people, not stage acting
    EMOTION_WORDS = {k: v.replace("very excitedly", "excitedly") + ", like a real person, not stage acting"
                     for k, v in EMOTION_WORDS.items()}
GEMINI_CACHE = {}
GEMINI_READY = False
TTS_USAGE = os.path.join(HERE, "assets", "tts_usage.json")        # v85: Gemini requests today + Chirp letters this month
os.environ.setdefault("TITLE_SEARCH_SUFFIX", "Bangla Cartoon | Bengali Cartoon Story")   # (19 Dec 2026) searched words at the end of the YouTube title
os.environ.setdefault("CHIRP_RATE", "1.0")                         # cartoons: a lively, normal speed (horror: 0.9)


def gemini_persona(voices, speaker):
    s = ascii_text(speaker).lower()
    c = voices.cast.find(s) if s and not s.startswith("narrat") else None
    if not c:
        return NARRATOR_GEMINI
    if c["name"].lower() == "mithu":
        return MITHU_GEMINI
    g = "female" if c["gender"].startswith("f") else "male"
    ag = age_group(c["age"])
    voice = voices.gemini_map.get(c["name"].lower(), GEMINI_POOL[(g, ag)][0])
    what = "a cute talking animal in a cartoon" if c.get("kind") == "animal" else ("a girl" if g == "female" and ag == "child" else
           "a boy" if ag == "child" else "a woman" if g == "female" else "a man")
    return voice, f"{c['name']}, {what}: {AGE_WORDS[ag]}. A lively cartoon character with real, warm human feelings"


def parler_persona(voices, speaker, lang):
    s = ascii_text(speaker).lower()
    c = voices.cast.find(s) if s and not s.startswith("narrat") else None
    if not c:   # Lumi Didi
        return (extras.PARLER_SPK.get(lang, extras.PARLER_SPK["bn"])["female"][0], "a warm, moderate-pitched", "moderate")
    return voices.parler_map.get(c["name"].lower(), ("Aditi", "a moderate-pitched", "moderate"))


def gemini_line(text, persona, emotion, lang, out_wav, delivery=""):
    if MOCK or extras.TTS_STATE["off"]:
        return False
    voice, who = persona
    how = EMOTION_WORDS.get(str(emotion).lower(), "naturally, with feeling")
    style = (f"Character: {who}. Emotion: {how}. " + (f"Delivery: {delivery}. " if delivery else "") +
             "This is a children's cartoon story: expressive, clear, never flat or robotic. " + extras.PRONOUNCE[lang])
    return extras.tts_gemini(text, voice, style, LANGS[lang]["name"], out_wav, SR)


def _voice_all(todo, make, label, max_minutes):
    global GEMINI_READY
    t0 = time.time()
    for k, (i, j, ln) in enumerate(todo):
        if time.time() - t0 > max_minutes * 60:
            log(f"  {label} too slow today")
            break
        p = os.path.join(WORK, f"g_{i:02d}_{j:02d}.wav")
        if not make(ln, p):
            log(f"  {label} stopped at line {k + 1}/{len(todo)}")
            break
        GEMINI_CACHE[(i, j)] = p
        if k == 0 or (k + 1) % 5 == 0:
            log(f"  {label}: {k + 1}/{len(todo)} lines done ({(time.time() - t0) / 60:.1f} min)")
        if k >= 5 and (time.time() - t0) / (k + 1) * len(todo) > max_minutes * 60 * 1.1:   # (the first line also loads the model)
            log(f"  {label} too slow to finish the whole video today")
            break
    else:
        GEMINI_READY = True
        log(f"  all {len(todo)} lines voiced by {label} in {(time.time() - t0) / 60:.1f} min")
        return True
    GEMINI_CACHE.clear()
    return False


def prepare_voices(parts_lines, voices, lang):
    """Voice the WHOLE video before it is made, all lines or none (so a voice never changes mid-video): the Gemini
    voices (this repo's one free key), Chirp 3 HD of the same name only when Gemini's day is used up."""
    if MOCK:
        return False
    todo = [(i, j, ln) for i, lines in enumerate(parts_lines) for j, ln in enumerate(lines or [])
            if str(ln.get("text", "")).strip()]
    global GEMINI_READY

    def gemini_all():
        """v85: GEMINI voices for the cartoons (your choice, 13 Nov 2026) - character by character inside today's free
        share (GEMINI_TTS_KEY of THIS repo, TTS_DAY_BUDGET a day); a character that does not fit gets the Google
        Chirp 3 HD voice of the SAME name (GOOGLE_TTS_KEY); only if that also fails, the free voice for the whole video."""
        if not (extras.tts_keys() or extras.chirp_ok(TTS_USAGE)) or env("CARTOON_GEMINI") == "0":
            return False
        extras.TTS_STATE["off"] = not extras.tts_keys()
        items, who_of = [], []
        for (i, j, ln) in todo:
            voice, who = gemini_persona(voices, ln.get("speaker", "narrator"))
            feel = f"{EMOTION_WORDS.get(str(ln.get('emotion', 'normal')).lower(), 'naturally')}" + (
                f", {ln.get('delivery')}" if ln.get("delivery") else "")
            items.append({"text": extras.performed(ln), "plain": extras.strip_tags(str(ln["text"])), "voice": voice,
                          "who": who + ". This is a children's cartoon story: expressive, never flat or robotic",
                          "feel": feel, "spk": voice, "out": os.path.join(WORK, f"g_{i:02d}_{j:02d}.wav"),
                          "lang": lang})
            who_of.append(voice)                      # one voice = one character
        made = lambda it: os.path.exists(it["out"]) and os.path.getsize(it["out"]) > 2000
        order = sorted(set(who_of), key=lambda v: (v != NARRATOR_GEMINI[0], -who_of.count(v)))
        mine = lambda v: [it for it, w in zip(items, who_of) if w == v]
        left = extras.tts_budget_left(TTS_USAGE) if extras.tts_keys() else 0
        log(f"Gemini voices for all {len(todo)} lines ({len(order)} characters) - today's free requests left: {left}")
        # (owner, 6 Dec 2026: "cartoon 1 tar video asche na") Google's voice day runs 13:30 -> 13:30 India time and
        # holds the 7 PM, the 7 AM and the 1 PM video - the first two used it all and the 1 PM run always stopped.
        # Now every video keeps to its FAIR SHARE (what is left / the videos still to come in this voice day) and its
        # requests are made fuller until the whole cast fits in that share.
        try:
            hr_ = int(str(SLOT or "").split("@")[1]) if SLOT and "@" in str(SLOT) else None
        except (ValueError, IndexError):
            hr_ = None
        win_ = [h_ for h_ in (19, 7, 13) if h_ in {t_[2] for t_ in TRIGGERS}]
        if left and hr_ in win_ and env("VOICE_FAIR_SHARE") != "0":
            # (19 Dec 2026: the runs start 6 h before their videos now, so the order inside Google's voice day is
            # worked out from the clock) this video + the runs that still START before the next 13:30 reset
            now_ = dt.datetime.now(extras.IST)
            reset_ = now_.replace(hour=13, minute=30, second=0, microsecond=0)
            if reset_ <= now_:
                reset_ += dt.timedelta(days=1)
            rest_ = 1
            for _hh, _mm, _post in TRIGGERS:
                if _post == hr_:
                    continue
                st_ = now_.replace(hour=_hh, minute=_mm, second=0, microsecond=0)
                if st_ <= now_:
                    st_ += dt.timedelta(days=1)
                if st_ < reset_:
                    rest_ += 1
            share_ = max(1, -(-left // rest_))
            for pieces_, chars_ in ((20, 1700), (28, 2300), (36, 2900), (44, 3400)):
                extras.TTS_PLAN.update({"pieces": pieces_, "chars": chars_})
                if sum(len(extras.tts_groups(mine(v))) for v in order) <= share_:
                    break
            if share_ < left:
                log(f"  fair share: this video uses at most {share_} of the {left} voice requests "
                    f"({rest_} video(s) still to come before Google's reset), requests of up to "
                    f"{extras.TTS_PLAN['pieces']} sentences / {extras.TTS_PLAN['chars']} letters")
                left = share_
        # (owner, 10 Dec 2026: "dupur 1 tai video toiri hochhe na") every speaking character costs at least ONE voice
        # request; the 1 PM story had 12 characters for 7 requests -> STOPPED. Now, when the cast does not fit, the
        # smallest parts (<= 3 lines, never the narrator) speak with a voice of the same gender and age-group that is
        # already in the video, until it fits - a small part in a borrowed voice is better than no video at all.
        if left and env("VOICE_MERGE") != "0":
            gender_of = {v_: g_ for (g_, a_), vs_ in GEMINI_POOL.items() for v_ in vs_}
            age_of = {v_: a_ for (g_, a_), vs_ in GEMINI_POOL.items() for v_ in vs_}
            need_ = lambda: sum(len(extras.tts_groups(mine(v_))) for v_ in set(who_of))
            merged_ = []
            while need_() > left:
                cnt_ = {v_: who_of.count(v_) for v_ in set(who_of)}
                small_ = [v_ for v_ in cnt_ if v_ != NARRATOR_GEMINI[0] and cnt_[v_] <= 3 and v_ in gender_of]
                small_.sort(key=lambda v_: cnt_[v_])
                moved_ = False
                for v_ in small_:
                    host_ = [h_ for h_ in cnt_ if h_ != v_ and h_ != NARRATOR_GEMINI[0] and gender_of.get(h_) ==
                             gender_of[v_] and (age_of.get(h_) == age_of[v_] or {age_of.get(h_), age_of[v_]} <=
                                                {"young", "adult"} or {age_of.get(h_), age_of[v_]} <= {"adult", "old"})]
                    if not host_:
                        continue
                    h_ = max(host_, key=lambda x_: cnt_[x_])
                    for k_, w_ in enumerate(who_of):
                        if w_ == v_:
                            who_of[k_] = h_
                            items[k_]["voice"] = items[k_]["spk"] = h_
                    merged_.append(f"{v_}->{h_}")
                    moved_ = True
                    break
                if not moved_:
                    break
            if merged_:
                order = sorted(set(who_of), key=lambda v: (v != NARRATOR_GEMINI[0], -who_of.count(v)))
                log(f"  small parts share a voice so the whole cast fits in {left} requests: {', '.join(merged_)}"
                    f" (now {need_()} requests)")
        share_cap = left
        done = set()
        extras.TTS_USED[0] = 0
        for v in order:
            if extras.TTS_STATE["off"] or extras.TTS_USED[0] >= left:
                break
            its = mine(v)
            need = len(extras.tts_groups(its))
            if extras.TTS_USED[0] + need > left:
                continue                              # (a character is only begun when it can also be finished)
            try:
                extras.tts_gemini_batch(its, LANGS[lang]["name"], SR, extras.voice_minutes(45), max_requests=left)
            except Exception as e:
                log("  Gemini voices stopped:", str(e)[:150])
            for it in [it for it in its if not made(it)]:     # a line still open: alone, while the share lasts
                if extras.TTS_USED[0] >= left or extras.TTS_STATE["off"]:
                    break
                extras.TTS_USED[0] += 1
                extras.tts_gemini(it["text"], it["voice"], f"{it['who']}. {it['feel']}. " + extras.PRONOUNCE.get(lang, ""),
                                  LANGS[lang]["name"], it["out"], SR)
            if all(made(it) for it in its):
                done.add(v)
        try:
            extras.tts_budget_use(TTS_USAGE)
        except Exception as e:
            log("  voice usage not saved:", str(e)[:100])
        log(f"  Gemini voiced {len(done)} of {len(order)} characters completely")
        extras.TTS_STATE["off"] = True
        waiting = [v for v in order if v not in done]
        if waiting and extras.chirp_ok(TTS_USAGE) and env("CARTOON_CHIRP") != "0":   # Chirp 3 HD of the SAME name
            used0 = extras.chirp_used(TTS_USAGE)
            for v in waiting:
                its = mine(v)
                if all(made(it) or extras.chirp_tts(it["plain"], it["voice"], it["out"], SR, TTS_USAGE, lang) for it in its):
                    done.add(v)
                else:
                    break
            spent = extras.chirp_used(TTS_USAGE) - used0
            if spent:
                log(f"  Chirp 3 HD voice for {len(waiting)} character(s): {spent} letters")
                extras.note(f"কার্টুন: Gemini-র দিনের গলা শেষ, Chirp গলা নিল {spent} অক্ষর "
                            f"(এই মাসে দুই bot মিলিয়ে সীমা {env('CHIRP_MONTH_CAP') or 900000})")
        if any(v not in done for v in order):
            log("  not every character could get the Gemini voice today")
            for it in items:
                if os.path.exists(it["out"]):
                    os.remove(it["out"])
            GEMINI_CACHE.clear()
            return False
        if env("VOICE_CHECK") != "0":                 # v109: what is heard must be what the subtitle shows
            try:
                lines_ = [{"out": it["out"], "plain": it["plain"], "voice": it["voice"]} for it in items]
                gem_n = [0]

                def remake_(k):
                    it = items[k]
                    tmp_ = it["out"] + ".again.wav"
                    ok_ = False
                    try:
                        if (extras.tts_keys() and extras.gemini_quota_left() and gem_n[0] < int(env("VOICE_REMAKES") or 8)
                                and extras.tts_budget_left(TTS_USAGE) > 0
                                and extras.TTS_USED[0] < share_cap + 2):   # (10 Dec) remakes stay in the fair share
                            gem_n[0] += 1
                            extras.TTS_STATE["off"] = False
                            extras.TTS_USED[0] += 1
                            ok_ = extras.tts_gemini(it["text"], it["voice"], f"{it['who']}. {it['feel']}. "
                                                    + extras.PRONOUNCE.get(lang, ""), LANGS[lang]["name"], tmp_, SR,
                                                    max_tries=1)
                            extras.TTS_STATE["off"] = True
                        if not ok_ and extras.chirp_ok(TTS_USAGE):
                            ok_ = extras.chirp_tts(it["plain"], it["voice"], tmp_, SR, TTS_USAGE, lang)
                        if ok_ and os.path.exists(tmp_) and os.path.getsize(tmp_) > 2000:
                            os.replace(tmp_, it["out"])
                            return True
                        return False
                    finally:
                        if os.path.exists(tmp_):
                            os.remove(tmp_)
                extras.voice_verify(lines_, LANGS[lang]["name"], remake_)
                if extras.TTS_USED[0]:
                    extras.tts_budget_use(TTS_USAGE)
            except Exception as e:
                log("  voice check skipped:", str(e)[:120])
        for (i, j, ln), it in zip(todo, items):
            GEMINI_CACHE[(i, j)] = it["out"]
        log("  all lines voiced (Gemini" + (" + Chirp)" if extras.chirp_used(TTS_USAGE) else ")"))
        return True

    # 23 Nov 2026 (your rule): the cartoon ALWAYS speaks with the Gemini voices. Only when Gemini's free share of
    # the day is used up, a character gets the Google Chirp 3 HD voice of the SAME name (your approved fallback;
    # repo variable CARTOON_CHIRP = 0 switches even that off). Never the free on-GitHub model, never a Microsoft
    # voice: without a Gemini voice the video waits for the next run.
    extras.TTS_STATE["off"] = True
    if gemini_all():
        GEMINI_READY = True
        return True
    extras.TTS_STATE["off"] = True
    no_voice_stop()


def no_voice_stop():
    """No Gemini voice today (the free share is used up): never another voice - skip this video."""
    log("STOPPED: no Gemini voice left today. Nothing was posted - the next run will try again.")
    extras.telegram("⚠️ Little Lumi: আজ Gemini-র ভয়েস শেষ, তাই এই ভিডিওটা হল না (অন্য কোনো ভয়েস ব্যবহার করা হয় না)। "
                    "পরের run আবার চেষ্টা করবে।")
    sys.exit(0)


def one_gemini_line(ln, voices, lang, out_wav):
    """one line that is not voiced yet (e.g. a line added at the end): the Gemini voice of its speaker, inside the
    day's share; Chirp 3 HD of the same name only when Gemini's day is over (CARTOON_CHIRP=0: not even that)"""
    voice, who = gemini_persona(voices, ln.get("speaker", "narrator"))
    feel = EMOTION_WORDS.get(str(ln.get("emotion", "normal")).lower(), "naturally")
    ok = False
    if extras.tts_keys() and extras.tts_budget_left(TTS_USAGE) > 0:
        extras.TTS_STATE["off"] = False
        extras.TTS_USED[0] = 1
        try:
            ok = extras.tts_gemini(extras.performed(ln), voice, f"{who}. This is a children's cartoon story. {feel}. "
                                   + extras.PRONOUNCE.get(lang, ""), LANGS[lang]["name"], out_wav, SR)
        finally:
            extras.TTS_STATE["off"] = True
            try:
                extras.tts_budget_use(TTS_USAGE)
            except Exception:
                pass
    if not ok and extras.chirp_ok(TTS_USAGE) and env("CARTOON_CHIRP") != "0":
        ok = extras.chirp_tts(extras.strip_tags(str(ln.get("text", ""))), voice, out_wav, SR, TTS_USAGE, lang)
    return bool(ok) and os.path.exists(out_wav) and os.path.getsize(out_wav) > 2000


# how each emotion changes the voice: (speed %, pitch Hz, volume %, extra sound filter)
EMOTION_VOICE = {
    "normal": (0, 0, 0, ""),
    "calm": (-6, -2, -5, ""),
    "happy": (4, 6, 5, ""),
    "excited": (12, 12, 10, ""),
    "laughing": (8, 10, 5, ""),
    "proud": (-2, 2, 10, ""),
    "whisper": (-10, -6, -35, "highpass=f=180"),
    "scared": (12, 12, 5, ""),
    "angry": (5, -6, 20, ""),
    "sad": (-14, -10, -10, ""),
    "crying": (-10, 6, -5, ""),
}


def _add(a, b, unit):
    return f"{int(str(a).rstrip(unit).replace('+', '') or 0) + b:+d}{unit}"


def tts_line(text, voice_spec, gtts_lang, out_wav, emotion="normal"):
    """Speak one line -> mono 44.1k wav, acted with the given emotion. Returns seconds."""
    if MOCK and env("MOCK_VOICES"):              # test run: real recorded voices instead of beeps
        clips = sorted(glob.glob(os.path.join(env("MOCK_VOICES"), "*.wav")))
        shutil.copy(clips[abs(hash(text)) % len(clips)], out_wav)
        return duration(out_wav)
    if MOCK:
        secs = max(1.2, len(text) / 15)
        freq = 180 + (abs(hash(voice_spec[0] + voice_spec[2])) % 200)
        run(["ffmpeg", "-y", "-f", "lavfi", "-i", f"sine=frequency={freq}:duration={secs:.2f}",
             "-af", "volume=0.25", "-ar", str(SR), "-ac", "1", out_wav])
        return secs
    # 23 Nov 2026: the owner's rule - no Microsoft voice, ever (the cartoon always speaks with Gemini)
    raise RuntimeError("Microsoft voices are not used - the cartoon speaks only with the Gemini voices")
    voice, rate, pitch, ghost = voice_spec
    er, ep, ev, efx = EMOTION_VOICE.get(str(emotion).lower(), EMOTION_VOICE["normal"])
    rate, pitch = _add(rate, er, "%"), _add(pitch, ep, "Hz")
    volume = f"{ev:+d}%"
    mp3 = out_wav + ".mp3"
    # clean text: symbols/emoji can make the voice service return nothing
    text = re.sub(r"[\u2026]", "...", text)
    text = re.sub(r"[^\w\s\u0900-\u097F\u0980-\u09FF.,!?;:'\"\-()\u0964\u0965]", " ", text)
    text = re.sub(r"\s+", " ", text).strip() or "..."
    ok = False
    # Microsoft's free voice sometimes returns "No audio was received" for some pitch/speed
    # settings (seen with hi-IN-Madhur). So: ask with full settings once; if that fails, ask with
    # plain settings and change pitch/speed ourselves afterwards (sounds the same, never fails).
    def _num(x):
        try:
            return int(str(x).rstrip("%Hz").replace("+", "") or 0)
        except ValueError:
            return 0
    post_pitch, post_tempo = 1.0, 1.0
    tries = [(rate, pitch, volume, False), (rate, "+0Hz", volume, True), ("+0%", "+0Hz", "+0%", True),
             ("+0%", "+0Hz", "+0%", True)]
    for attempt, (r_, p_, v_, manual) in enumerate(tries):
        try:
            raise RuntimeError("no Microsoft voice")
            ok = os.path.exists(mp3) and os.path.getsize(mp3) > 800
            if ok:
                if manual:
                    post_pitch = max(0.85, min(1.22, 1 + _num(pitch) / 150))
                    if r_ == "+0%":
                        post_tempo = max(0.7, min(1.4, 1 + _num(rate) / 100))
                break
        except Exception as e:
            log(f"  voice attempt {attempt + 1} failed ({voice}): {str(e)[:80]}")
            time.sleep(2 + 3 * attempt)
    af = "aresample=44100"
    if ok and (post_pitch != 1.0 or post_tempo != 1.0):
        af = (f"asetrate=44100*{post_pitch:.3f},aresample=44100,"
              f"atempo={max(0.5, min(2.0, post_tempo / post_pitch)):.3f}")
    if not ok:
        # backup (Google) has only one voice -> change its pitch so characters still differ
        from gtts import gTTS
        gTTS(text, lang=gtts_lang).save(mp3)
        hz = int(pitch.replace("Hz", "")) if pitch.replace("Hz", "").lstrip("+-").isdigit() else 0
        male = voice in LANGS["hi"]["male"] + LANGS["bn"]["male"]
        f = max(0.72, min(1.3, (0.80 if male else 1.0) * (1 + hz / 160)))
        # (the Google voice comes at 24000 Hz: first make it 44100 Hz, THEN change its pitch - without this every
        # line came out ~1.8x too high and too fast, like a cartoon child)
        af = f"aresample=44100,asetrate=44100*{f:.3f},aresample=44100,atempo={min(2.0, max(0.5, 1 / f)):.3f}"
    if efx:
        af += "," + efx
    if ghost:
        # Scary ghost voice, three layers mixed together:
        #  1. a very deep, slow, trembling copy of the voice
        #  2. a thin, high, airy "whisper" copy that follows a moment later
        #  3. a low growl (the deep voice, much lower again, quiet)
        # then a long cold echo, like a voice from an empty hall.
        g = (f"[0:a]{af},asplit=3[a][b][c];"
             "[a]asetrate=44100*0.78,aresample=44100,atempo=1.15,vibrato=f=4.5:d=0.35[deep];"
             "[b]asetrate=44100*1.08,aresample=44100,atempo=0.83,highpass=f=1800,volume=0.45,adelay=70[air];"
             "[c]asetrate=44100*0.62,aresample=44100,atempo=1.445,lowpass=f=700,volume=0.55,adelay=20[growl];"
             "[deep][air][growl]amix=inputs=3:normalize=0,"
             "lowpass=f=7000,"                    # (owner, 6 Dec 2026: no echo on any voice)
             "dynaudnorm=f=150:g=7,volume=1.1[out]")
        run(["ffmpeg", "-y", "-i", mp3, "-filter_complex", g, "-map", "[out]", "-ac", "1", "-ar", str(SR), out_wav])
        return duration(out_wav)
    run(["ffmpeg", "-y", "-i", mp3, "-af", af, "-ac", "1", "-ar", str(SR), out_wav])
    return duration(out_wav)


# ----------------------------------------------------------------- 4. sound engine (no copyright)
def _np():
    import numpy as np
    return np


def _filt(x, kind, freq, order=2):
    from scipy.signal import butter, sosfilt
    sos = butter(order, freq, btype=kind, fs=SR, output="sos")
    return sosfilt(sos, x)


def _env_decay(n, secs):
    np = _np()
    return np.exp(-np.arange(n) / (SR * secs))


def _noise(n, rnd):
    np = _np()
    return rnd.standard_normal(n)


def _brown(n, rnd):
    np = _np()
    b = np.cumsum(rnd.standard_normal(n))
    b = _filt(b, "highpass", 20, 1)
    return b / (np.abs(b).max() + 1e-9)


def _smooth_lfo(n, rnd, speed=0.25):
    """Slowly wandering 0..1 curve."""
    np = _np()
    k = max(4, int(n / SR * speed * 4) + 4)
    pts = rnd.uniform(0, 1, k)
    return np.interp(np.linspace(0, k - 1, n), np.arange(k), pts)


def _place(track, sound, at):
    i = int(at * SR)
    if i >= len(track):
        return
    j = min(len(track), i + len(sound))
    track[i:j] += sound[:j - i]


def _user_sfx(tag, n):
    """Use your own file sfx/<tag>.mp3 (or .wav) if you add one."""
    np = _np()
    for ext in ("mp3", "wav", "ogg", "m4a"):
        p = os.path.join(SFX_DIR, f"{tag}.{ext}")
        if os.path.exists(p):
            raw = subprocess.run(["ffmpeg", "-v", "error", "-stream_loop", "-1", "-i", p, "-t", f"{n / SR:.2f}",
                                  "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"], capture_output=True).stdout
            a = np.frombuffer(raw, dtype=np.float32).astype("float64")
            out = np.zeros(n)
            out[:len(a)] = a[:n]
            return out * 0.8
    return None


def synth(tag, n, rnd):
    np = _np()
    user = _user_sfx(tag, n)
    if user is not None:
        return user
    t = np.arange(n) / SR
    out = np.zeros(n)
    if tag == "wind":
        b = _filt(_brown(n, rnd), "bandpass", [150, 900])
        out = b / (np.abs(b).max() + 1e-9) * (0.25 + 0.75 * _smooth_lfo(n, rnd, 0.3)) * 0.55
    elif tag == "rain":
        w = _filt(_noise(n, rnd), "bandpass", [1200, 9000]) * 0.08
        drops = np.zeros(n)
        for _ in range(int(n / SR * 25)):
            k = rnd.integers(0, n)
            drops[k] = rnd.uniform(0.2, 1)
        drops = _filt(drops, "highpass", 2500) * 0.6
        out = (w + drops) * (0.8 + 0.2 * _smooth_lfo(n, rnd))
    elif tag == "thunder":
        for _ in range(max(1, int(n / SR / 12))):
            m = int(SR * rnd.uniform(3, 5))
            th = _filt(_brown(m, rnd), "lowpass", 220) * _env_decay(m, rnd.uniform(0.8, 1.6))
            th[:int(SR * 0.05)] *= np.linspace(0, 1, int(SR * 0.05))
            _place(out, th * 1.4, rnd.uniform(0.3, max(0.4, n / SR - 4)))
    elif tag == "crickets":
        chirp = np.sin(2 * np.pi * 4600 * t[:int(SR * 0.035)]) * np.hanning(int(SR * 0.035))
        x = 0.0
        while x < n / SR:
            for k in range(3):
                _place(out, chirp * 0.07, x + k * 0.06)
            x += rnd.uniform(0.6, 1.1)
    elif tag == "owl":
        def hoot(f, d):
            m = int(SR * d)
            tt = np.arange(m) / SR
            return np.sin(2 * np.pi * (f + 8 * np.sin(2 * np.pi * 6 * tt)) * tt) * np.hanning(m)
        x = rnd.uniform(0.5, 2)
        while x < n / SR - 2:
            _place(out, hoot(380, 0.35) * 0.18, x)
            _place(out, hoot(360, 0.6) * 0.18, x + 0.5)
            x += rnd.uniform(5, 9)
        out = out + _filt(out, "lowpass", 2000) * 0.3
    elif tag == "heartbeat":
        def thump(d):
            m = int(SR * d)
            tt = np.arange(m) / SR
            return np.sin(2 * np.pi * 52 * tt) * _env_decay(m, 0.06)
        x, period = 0.2, 0.95
        while x < n / SR:
            _place(out, thump(0.25) * 0.9, x)
            _place(out, thump(0.25) * 0.6, x + 0.22)
            x += period
            period = max(0.55, period - 0.01)    # speeds up = more tension
    elif tag == "footsteps":
        x = rnd.uniform(0.3, 1)
        while x < n / SR - 0.3:
            m = int(SR * 0.18)
            st = _filt(_noise(m, rnd), "bandpass", [80, 700]) * _env_decay(m, 0.03)
            _place(out, st * 0.6, x)
            x += rnd.uniform(0.55, 0.75)
    elif tag == "creak":
        for _ in range(max(1, int(n / SR / 8))):
            m = int(SR * rnd.uniform(1.2, 2.2))
            tt = np.arange(m) / SR
            f = 170 + 160 * np.sin(np.pi * tt / tt[-1]) + 15 * rnd.standard_normal(m).cumsum() / np.sqrt(m)
            ph = 2 * np.pi * np.cumsum(f) / SR
            saw = (ph / np.pi % 2) - 1
            cr = _filt(saw * (0.5 + 0.5 * (rnd.uniform(0, 1, m) > 0.3)), "bandpass", [300, 2500])
            _place(out, cr * np.hanning(m) * 0.35, rnd.uniform(0.2, max(0.3, n / SR - 2.5)))
    elif tag == "whisper":
        w = _filt(_noise(n, rnd), "bandpass", [1800, 6000])
        syl = (_smooth_lfo(n, rnd, 3.0) > 0.55).astype(float)
        syl = _filt(syl, "lowpass", 12, 1)
        out = w * syl * 0.16 * (0.3 + 0.7 * _smooth_lfo(n, rnd, 0.2))
    elif tag == "clock":
        x = 0.0
        tick = _filt(_noise(int(SR * 0.012), rnd), "highpass", 3000) * np.hanning(int(SR * 0.012))
        while x < n / SR:
            _place(out, tick * 0.35, x)
            x += 1.0
    elif tag == "howl":
        x = rnd.uniform(0.5, 1.5)
        while x < n / SR - 3:
            m = int(SR * 2.6)
            tt = np.arange(m) / SR
            f = 420 + 300 * np.sin(np.pi * tt / tt[-1]) ** 0.7 + 10 * np.sin(2 * np.pi * 5 * tt)
            hw = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.hanning(m)
            hw = hw + 0.5 * np.concatenate([np.zeros(int(SR * 0.25)), hw[:-int(SR * 0.25)]])
            _place(out, hw * 0.12, x)
            x += rnd.uniform(9, 15)
    elif tag == "drip":
        x = rnd.uniform(0.2, 1)
        while x < n / SR:
            m = int(SR * 0.12)
            tt = np.arange(m) / SR
            d = np.sin(2 * np.pi * (1800 - 6000 * tt) * tt) * _env_decay(m, 0.025)
            _place(out, d * 0.3, x)
            x += rnd.uniform(1.2, 3.0)
    elif tag == "knock":
        x = rnd.uniform(0.5, 2)
        for k in range(3):
            m = int(SR * 0.15)
            kn = _filt(_noise(m, rnd), "bandpass", [100, 900]) * _env_decay(m, 0.02)
            _place(out, kn * 1.1, x + k * 0.38)
    elif tag == "birds":
        x = rnd.uniform(0.1, 0.8)
        while x < n / SR - 0.5:
            m = int(SR * rnd.uniform(0.08, 0.18))
            tt = np.arange(m) / SR
            f0 = rnd.uniform(2500, 4200)
            ch = np.sin(2 * np.pi * (f0 + 1500 * np.sin(np.pi * tt / tt[-1])) * tt) * np.hanning(m)
            for r in range(int(rnd.integers(1, 4))):
                _place(out, ch * 0.08, x + r * 0.12)
            x += rnd.uniform(0.6, 2.2)
    elif tag == "water":
        w = _filt(_noise(n, rnd), "bandpass", [400, 3000])
        out = w * (0.5 + 0.5 * _smooth_lfo(n, rnd, 2.0)) * 0.08
    elif tag == "boing":
        m = int(SR * 0.6)
        tt = np.arange(m) / SR
        out[:m] += np.sin(2 * np.pi * (180 + 250 * np.exp(-tt * 6) * np.cos(2 * np.pi * 9 * tt)) * tt) * np.exp(-tt * 5) * 0.6
    elif tag == "whoosh":
        m = int(SR * 0.7)
        w = _filt(_noise(m, rnd), "bandpass", [500, 4000]) * np.hanning(m)
        out[:m] += w * 0.35
    elif tag == "pop":
        m = int(SR * 0.08)
        tt = np.arange(m) / SR
        out[:m] += np.sin(2 * np.pi * (900 - 5000 * tt) * tt) * np.exp(-tt * 60) * 0.7
    elif tag == "bell":
        m = int(SR * 2.0)
        tt = np.arange(m) / SR
        out[:m] += sum(np.sin(2 * np.pi * 880 * r * tt) / r for r in (1, 2.4, 3.9)) * np.exp(-tt * 2.2) * 0.25
    elif tag == "splash":
        m = int(SR * 0.9)
        w = _filt(_noise(m, rnd), "bandpass", [300, 6000]) * np.exp(-np.arange(m) / (SR * 0.25))
        out[:m] += w * 0.5
    elif tag == "scare_hit":
        m = int(SR * 2.5)
        tt = np.arange(m) / SR
        boom = np.sin(2 * np.pi * (60 - 20 * tt) * tt) * _env_decay(m, 0.6)
        stab = _filt(_noise(m, rnd), "bandpass", [2000, 7000]) * _env_decay(m, 0.25) * 0.4
        _place(out, (boom + stab) * 0.9, 0.05)
    return out


SFX_KEYWORDS = [  # words in a sound name -> built-in sound used when no real recording is available
    (("bird", "chirp", "crow", "cuckoo", "sparrow", "parrot", "rooster", "peacock"), "birds"),
    (("river", "stream", "pond", "flowing"), "water"),
    (("splash", "jump into water", "fell in water"), "splash"),
    (("bounce", "boing", "spring", "jump"), "boing"),
    (("whoosh", "swish", "fly", "zoom", "swing"), "whoosh"),
    (("pop", "bubble", "click"), "pop"),
    (("bell", "temple", "ring", "chime"), "bell"),
    (("door", "creak", "hinge", "gate", "floorboard", "chair"), "creak"),
    (("knock", "bang on", "tap"), "knock"),
    (("step", "walk", "footstep", "running"), "footsteps"),
    (("thunder", "lightning", "storm"), "thunder"),
    (("rain", "drizzle", "monsoon"), "rain"),
    (("wind", "breeze", "gust"), "wind"),
    (("heart",), "heartbeat"),
    (("clock", "tick"), "clock"),
    (("owl",), "owl"),
    (("howl", "dog", "wolf", "jackal"), "howl"),
    (("drip", "drop", "tap water"), "drip"),
    (("whisper", "murmur"), "whisper"),
    (("cricket", "insect", "night", "field"), "crickets"),
    (("crash", "bang", "boom", "thud", "fall"), "knock"),
]
_SFX_CACHE = {}


def _keyword_tag(name):
    low = str(name).lower()
    for words, tag in SFX_KEYWORDS:
        if any(w in low for w in words):
            return tag
    return None


def _decode(path, max_sec):
    np = _np()
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-t", f"{max_sec:.2f}", "-f", "f32le", "-ac", "1",
                          "-ar", str(SR), "-"], capture_output=True).stdout
    a = np.frombuffer(raw, dtype=np.float32).astype("float64")
    peak = np.abs(a).max() if len(a) else 0
    return a / peak * 0.8 if peak > 0 else a


SOUND_BAN = re.compile(r"(?i)orgasm|\bsex(?:y|ual)?\b|\bmoan|porn|\bnude\b|naked|erotic|\blust\b|kinky|fetish|"
                       r"\bbdsm\b|bondage|\bkiss|vomit|\bpuke|\bfart\b|toilet|\burin|\bpoop|drunk|cocaine|"
                       r"\bdrugs?\b|fuck|\bshit\b|bitch|gunshot|\bguns?\b|rifle|pistol|explosion|\bgore\b|torture|"
                       r"suicide")
# (10 Dec 2026) a sound named 'Hush Rachel Orgasm' was put under a children's cartoon - never again: such names and
# tags are refused in both bots, whatever the query


def freesound(query, loop):
    """Real recorded sound from freesound.org (only Creative-Commons-0 = free for any use)."""
    key = env("FREESOUND_API_KEY")
    if not key or MOCK:
        return None
    ck = (query.lower(), loop)
    if ck in _SFX_CACHE:
        return _SFX_CACHE[ck]
    path = None
    try:
        dur = "[20 TO 600]" if loop else "[0.3 TO 10]"
        words = re.sub(r"[^a-z ]", " ", query.lower()).split()
        stop = {"a", "an", "the", "on", "of", "in", "at", "slowly", "suddenly", "old", "far", "away", "three", "two"}
        core = [w for w in words if w not in stop]
        pairs = [" ".join(core[i:i + 2]) for i in range(len(core) - 1)]
        tries = [" ".join(words), " ".join(core)] + pairs + core[:2]
        res = []
        for q in dict.fromkeys(t for t in tries if t):
            r = requests.get("https://freesound.org/apiv2/search/", timeout=30, params={
                "query": q, "token": key, "fields": "id,name,tags,duration,previews,avg_rating,num_downloads",
                "filter": f'license:"Creative Commons 0" duration:{dur}', "sort": "score", "page_size": 12})
            # (10 Dec 2026) only recordings whose NAME says what the story asks for ('Crashing Starship' was used
            # for 'spiritual trumpet tone'), never an adult / violent name or tag (SOUND_BAN)
            keyw = [w[:-1] if w.endswith("s") and len(w) > 4 else w for w in core if len(w) > 2 and w not in {
                "soft", "loud", "gentle", "distant", "faint", "deep", "low", "high", "sound", "sounds", "music",
                "noise", "ambient", "ambience", "atmosphere", "quiet", "heavy", "light", "slow", "fast", "small", "big"}]
            res = [x for x in (r.json().get("results", []) if r.ok else [])
                   if not SOUND_BAN.search(str(x.get("name", "")) + " " + " ".join(x.get("tags") or []))
                   and (not keyw or any(w in str(x.get("name", "")).lower() for w in keyw))]
            if res:
                # among the most relevant, prefer well-liked, much-used recordings (better quality)
                res = sorted(res[:5], key=lambda x: (x.get("avg_rating") or 0) * 10 + min(x.get("num_downloads") or 0, 5000) / 500,
                             reverse=True)
                break
        if res:
            pick = res[0]
            url = pick["previews"].get("preview-hq-mp3") or pick["previews"].get("preview-lq-mp3")
            path = os.path.join(WORK, f"fs_{pick['id']}.mp3")
            if not os.path.exists(path):
                with open(path, "wb") as f:
                    f.write(requests.get(url, timeout=60).content)
            log(f"    sound: '{query}' -> freesound #{pick['id']} {pick['name'][:40]}")
            try:
                import studio_house as SH
                SH.note_sound(pick["id"], pick["name"])
            except Exception:
                pass
    except Exception as e:
        log(f"    freesound error for '{query}': {str(e)[:100]}")
        path = None
    _SFX_CACHE[ck] = path
    return path


def get_oneshot(name, rnd, max_sec=4.0):
    """A single sound effect (door creak, scream...). Real recording if possible, else built-in."""
    try:                                              # owner 30 Nov 2026: the composer's own tunes ('motif:', 'tune:')
        import composer as _CP
        own_ = _CP.from_name(name, SR, "cartoon")
        if own_ is not None:
            return own_
    except Exception:
        pass
    np = _np()
    p = freesound(name, loop=False)
    if p:
        a = _decode(p, max_sec)
        if len(a) > SR * 0.2:
            fade = min(len(a) // 4, int(SR * 0.3))
            a[-fade:] *= np.linspace(1, 0, fade)
            return a
    tag = _keyword_tag(name)
    if not tag:
        return None
    a = synth(tag, int(SR * max_sec), rnd)
    nz = np.nonzero(np.abs(a) > 0.02)[0]
    if len(nz) == 0:
        return None
    a = a[max(0, nz[0] - int(SR * 0.05)):]
    end = nz[-1] - nz[0] + int(SR * 0.4)
    return a[:max(int(SR * 0.3), end)] / (np.abs(a).max() + 1e-9) * 0.8


def get_ambience(name, n, rnd):
    """A background sound for the whole scene (rain, crickets...), looped to n samples."""
    np = _np()
    p = freesound(name, loop=True)
    if p:
        a = _decode(p, 120)
        if len(a) > SR * 3:
            reps = int(np.ceil(n / len(a))) + 1
            a = np.tile(a, reps)[:n]
            fade = min(n // 6, int(SR * 1.5))
            a[:fade] *= np.linspace(0, 1, fade)
            a[-fade:] *= np.linspace(1, 0, fade)
            return a * 0.6
    tag = _keyword_tag(name)
    if tag and tag != "scare_hit":
        return synth(tag, n, rnd)
    return None


def drone(n, rnd, mood):
    """Soft, cheerful background music: warm chords + a gentle music-box melody (made here, no copyright)."""
    np = _np()
    t = np.arange(n) / SR
    root = rnd.choice([261.63, 293.66, 329.63, 349.23])         # C, D, E, F
    if mood == "sad":
        prog = [(0, 3, 7), (-4, 0, 3), (-2, 2, 5), (-5, -1, 2)]   # minor, slow
        tempo = 70
    else:
        prog = [(0, 4, 7), (5, 9, 12), (-3, 0, 4), (7, 11, 14)]   # I - IV - vi - V
        tempo = {"funny": 118, "adventure": 112, "happy": 104}.get(mood, 90)
    beat = 60 / tempo
    bar = beat * 4
    out = np.zeros(n)
    # warm pad chords
    for k in range(int(t[-1] / bar) + 1 if n else 0):
        chord = prog[k % len(prog)]
        a0, a1 = int(k * bar * SR), min(n, int((k + 1) * bar * SR))
        if a0 >= n:
            break
        tt = t[a0:a1] - t[a0]
        env = np.minimum(1, tt / 0.4) * np.minimum(1, (bar - tt) / 0.4)
        for semi in chord:
            f = root / 2 * 2 ** (semi / 12)
            out[a0:a1] += 0.06 * env * (np.sin(2 * np.pi * f * tt) + 0.3 * np.sin(4 * np.pi * f * tt))
    # music-box melody on the beat (pentatonic, so it always sounds sweet)
    scale = [0, 2, 4, 7, 9, 12, 14, 16]
    step = beat / (2 if mood in ("funny", "adventure") else 1)
    note_len = int(SR * min(0.9, step * 1.6))
    nt = np.arange(note_len) / SR
    pos, prev = 0.0, 4
    while pos < t[-1] if n else False:
        if rnd.uniform() < 0.8:
            prev = int(np.clip(prev + rnd.choice([-2, -1, 1, 2]), 0, len(scale) - 1))
            f = root * 2 ** (scale[prev] / 12)
            note = (np.sin(2 * np.pi * f * nt) + 0.25 * np.sin(2 * np.pi * 3 * f * nt)) * np.exp(-nt * 4.5)
            _place(out, note * 0.05, pos)
        pos += step
    fade = min(n // 4, int(SR * 1.5))
    if fade:
        out[:fade] *= np.linspace(0, 1, fade)
        out[-fade:] *= np.linspace(1, 0, fade)
    return out * (0.8 if mood == "calm" else 1.0)


def read_wav(path):
    np = _np()
    with wave.open(path) as w:
        a = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype("float64") / 32768
    return a


def write_wav(path, a):
    np = _np()
    a = np.clip(a, -1, 1)
    with wave.open(path, "w") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((a * 32767).astype(np.int16).tobytes())


LINE_WAVS = {}


def make_scene_audio(lines, voices, lang, idx, sounds, mood, out_wav, ambience=None):
    """Like a radio drama: every line is spoken with its own voice + emotion, and each sound
    effect is placed exactly where the story says it happens (before / during / after the line).
    Ambience (rain, crickets...) and music run underneath and get quieter while people talk.
    Returns (seconds, [(start, dur, speaker_is_narrator, text)])."""
    np = _np()
    rnd = np.random.default_rng(1000 + idx)
    gap, lead, tail = 0.35, 0.5, 1.0
    pieces, subs, cues, silences, t = [], [], [], [], lead
    LINE_WAVS[idx] = []
    for j, ln in enumerate(lines):
        text = str(ln.get("text", "")).strip()
        if not text:
            continue
        sfx = [x for x in (ln.get("sfx") or []) if isinstance(x, dict) and x.get("sound")]
        before = [x for x in sfx if str(x.get("when", "")).startswith("before")]
        during = [x for x in sfx if str(x.get("when", "")).startswith("during")]
        after = [x for x in sfx if str(x.get("when", "")).startswith("after")]
        # sounds that happen first, e.g. "the door creaked..." -> creak, then the words
        for x in before[:2]:
            snd = get_oneshot(x["sound"], rnd)
            if snd is not None:
                cues.append((t, snd, 0.85))
                t += min(len(snd) / SR, 2.2) * 0.75 + 0.15
        if ln.get("jump_scare"):
            # classic jump scare: everything goes almost silent, then a sudden hit
            silences.append((max(0.0, t - 0.9), t))
            cues.append((t, synth("scare_hit", int(SR * 2.5), rnd), 1.0))
            t += 0.45
        if ln.get("pre_audio") and os.path.exists(str(ln["pre_audio"])):
            try:                                      # 29 Nov 2026: YOUR own voice (Telegram) before this line
                ov = read_wav(ln["pre_audio"])
                pieces.append((t, ov))
                t += len(ov) / SR + 0.4
            except Exception as e:
                log("    your voice clip skipped:", str(e)[:80])
        spec = voices.for_speaker(ln.get("speaker", "narrator"))
        p = os.path.join(WORK, f"v_{idx:02d}_{j:02d}.wav")
        if (idx, j) in GEMINI_CACHE:
            shutil.copy(GEMINI_CACHE[(idx, j)], p)
        elif MOCK:
            tts_line(extras.strip_tags(text), spec, LANGS[lang]["gtts"], p, ln.get("emotion", "normal"))
        elif not one_gemini_line(ln, voices, lang, p):
            no_voice_stop()                           # (never another voice)
        if ln.get("owner_voice_line"):                # (2 Dec 2026) the opening / the goodbye in YOUR voice
            try:
                owner_voice_line(p)
            except Exception as e_:
                log("    your voice skipped:", str(e_)[:80])
        a = read_wav(p)
        try:                                          # 23 Nov 2026: a voice that says its line twice / thrice is cut back
            from tvtoon import voicecheck as _VC
            a, rep_ = _VC.fix_repeats(a, SR, extras.strip_tags(text))
            if rep_:
                write_wav(p, a)
                log(f"    the voice repeated itself in scene {idx + 1} line {j + 1} ({rep_}) - the repeat was cut")
        except Exception as e_:
            log("    repeat check skipped:", str(e_)[:80])
        pk = np.abs(a).max()
        if pk > 0:                                    # every voice equally clear; whispers softer
            emo = str(ln.get("emotion", "normal")).lower()
            a = a / pk * {"whisper": 0.6, "shout": 0.97, "angry": 0.93}.get(emo, 0.88)
        if spec[3]:                                   # ghost speaking: cold swell + whispers
            m = int(SR * 1.2)
            swell = _filt(_noise(m, rnd), "bandpass", [300, 3000]) * np.linspace(0, 1, m) ** 2 * 0.35
            cues.append((max(0.0, t - 1.1), swell, 1.0))
            cues.append((t, synth("whisper", len(a) + int(SR * 0.8), rnd) * 1.4, 0.8))
        pieces.append((t, a))
        sp = ascii_text(ln.get("speaker", "")).lower()
        is_nar = (not sp) or sp.startswith("narrat") or voices.cast.find(sp) is None
        subs.append((t, len(a) / SR, is_nar, text))
        extras.remember_voice(text, a, SR)
        LINE_WAVS[idx].append(p)                     # the voice alone - the cartoon's lip-sync listens to it
        for x in during[:2]:
            snd = get_oneshot(x["sound"], rnd, max_sec=min(6.0, len(a) / SR + 1))
            if snd is not None:
                cues.append((t + 0.25, snd, 0.55))
        t += len(a) / SR + gap
        for x in after[:2]:
            snd = get_oneshot(x["sound"], rnd)
            if snd is not None:
                cues.append((t - gap + 0.1, snd, 0.85))
                t += min(len(snd) / SR, 2.0) * 0.7
    total = t - gap + tail
    total = math.ceil(total * FPS - 1e-6) / FPS   # a whole number of video frames: picture and sound never drift
    n = int(total * SR)

    voice = np.zeros(n)
    for start, a in pieces:
        _place(voice, a, start)

    # background: music + place ambience (from the story) + any old-style tags
    bed = drone(n, rnd, mood)
    for name in (ambience or [])[:2]:
        amb = get_ambience(str(name), n, rnd)
        if amb is not None:
            bed += amb * 0.5
    for tag in (sounds or [])[:3]:
        if tag in SOUND_TAGS and tag != "scare_hit":
            bed += synth(tag, n, rnd) * 0.5

    fx = np.zeros(n)
    for start, snd, vol in cues:
        _place(fx, snd * vol, start)

    # quieter background while someone talks; near silence before a jump scare
    talk = np.zeros(n)
    for start, a in pieces:
        talk[int(start * SR):int(start * SR) + len(a)] = 1
    talk = np.clip(_filt(talk, "lowpass", 3, 1), 0, 1)
    quiet = np.ones(n)
    for s0, s1 in silences:
        quiet[int(s0 * SR):int(s1 * SR)] = 0.08
    quiet = _filt(quiet, "lowpass", 6, 1)
    if env("MIXER") != "0":                           # owner 30 Nov 2026: the re-recording mixer - the background is set
        try:                                          # by the VOICE's loudness, then measured again under the words
            vm_ = talk > 0.5
            v_rms = float(np.sqrt(np.mean(voice[vm_] ** 2))) if vm_.any() else 0.0
            b_rms = float(np.sqrt(np.mean(bed ** 2))) or 1.0
            if v_rms > 0:
                bed = bed * (float(env("BG_LEVEL") or 0.32) * v_rms / b_rms)
                for _k in range(3):                   # check: under the words the bed must stay ~-16 dB below
                    under = bed * (1 - 0.6 * talk) * quiet
                    u_rms = float(np.sqrt(np.mean(under[vm_] ** 2))) if vm_.any() else 0.0
                    if u_rms <= v_rms * 0.16:
                        break
                    bed = bed * 0.7
        except Exception as e:
            log("    mixer skipped:", str(e)[:80])
    mix = voice * 0.95 + bed * (1 - 0.6 * talk) * quiet + fx * (1 - 0.3 * talk)
    peak = np.abs(mix).max()
    if peak > 0.98:
        mix *= 0.98 / peak
    write_wav(out_wav, mix)
    return total, subs


# ----------------------------------------------------------------- fonts
def find_font(lang):
    g = LANGS[lang]["font_glob"]
    cands = [env(f"FONT_PATH_{lang.upper()}")]
    cands += glob.glob(f"/usr/share/fonts/**/{g}-Bold.ttf", recursive=True)
    cands += glob.glob(os.path.join(HERE, "fonts", f"{g}*.ttf"))
    cands += glob.glob(f"/usr/share/fonts/**/{g}*.tt*", recursive=True)
    for c in cands:
        if c and os.path.exists(c):
            return c
    sys.exit(f"ERROR: font for {lang} not found (install fonts-noto-core).")


FONT = None


def font(size):
    from PIL import features                 # Bengali/Hindi shaping needs Raqm; without it, still never crash
    eng = ImageFont.Layout.RAQM if features.check("raqm") else ImageFont.Layout.BASIC
    return ImageFont.truetype(FONT, size, layout_engine=eng)


# ----------------------------------------------------------------- 5. thumbnail
def thumb_bg_prompt(bp, ti, cast, dsg, fix=""):
    """(owner, 5 Dec 2026: "cartoon eo Cloudflare diyei banaben, tar sathe amader vector") the thumbnail's BACKGROUND
    only - the story's own place, its key object and mood in the 2D Bengali TV-cartoon look; NO people (our own vector
    characters are drawn in front of it, so they always look exactly like the video)"""
    import thumb_story as TS
    bp = bp or {}
    place = TS.safe(bp.get("place") or (ti or {}).get("place") or getattr(cast, "setting", "") or "a Bengal village", "cartoon")
    obj = TS.safe(bp.get("object") or "", "cartoon")
    atmo = TS.safe(bp.get("atmosphere") or "", "cartoon")
    pal = (dsg or {}).get("palette_words") or "bright warm colours"
    side = {"left": "the left two-thirds kept simple and open for the characters, the place's details on the right",
            "right": "the right two-thirds kept simple and open for the characters, the place's details on the left"}.get(
        (dsg or {}).get("subject"), "the middle kept open for the characters, the place's details at the sides")
    p = (f"Wide 16:9 background for a children's cartoon thumbnail: {place}." + (f" Key object in the scene: {obj}." if obj else "")
         + (f" Mood: {atmo}." if atmo else "") + f" {TS.CARTOON_STYLE}. Colour palette: {pal}, no red. Composition: "
         f"{side}. EMPTY of people - no humans, no characters, no faces, no animals unless they are the key object. "
         + (f"Fix: {fix}. " if fix else "") + "No text, no letters, no watermark, no logo. No photorealism, no 3D render.")
    return p[:1990]


def make_thumbnail(base_img, text, out, label):
    """Professional kids-channel thumbnail: bright punchy picture with the character big on the right,
    huge 2-line text on the left (yellow + white on a colour banner) with thick outline and glow,
    a story-type tag and a bright frame."""
    from PIL import ImageEnhance
    img = Image.open(base_img).convert("RGB").resize((W, H))
    img = ImageEnhance.Color(img).enhance(1.35)
    img = ImageEnhance.Contrast(img).enhance(1.15)
    img = ImageEnhance.Sharpness(img).enhance(1.6)
    img = ImageEnhance.Brightness(img).enhance(1.05)
    # soft colour fade on the left so the words stand out
    shade = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(shade)
    for x in range(int(W * 0.6)):
        d.line([(x, 0), (x, H)], fill=int(175 * (1 - x / (W * 0.6)) ** 1.4))
    img = Image.composite(Image.new("RGB", (W, H), (40, 10, 90)), img, shade)

    words = text.strip().split()
    if len(words) >= 2:
        half = len(words) // 2 + len(words) % 2
        lines = [" ".join(words[:half]), " ".join(words[half:])]
    else:
        lines = [text.strip()]
    box_w = int(W * 0.6)
    probe = ImageDraw.Draw(img)
    size = 170
    while size > 56:
        f = font(size)
        if all(probe.textlength(l, font=f) <= box_w - 70 for l in lines) and size * 1.35 * len(lines) <= H * 0.68:
            break
        size -= 6
    f = font(size)
    lh = int(size * 1.38)
    y0 = int((H - lh * len(lines)) / 2) + 20
    x0 = 46

    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))                      # white glow behind the words
    gd = ImageDraw.Draw(glow)
    for i, l in enumerate(lines):
        gd.text((x0, y0 + i * lh), l, font=f, fill=(255, 255, 255, 230), stroke_width=size // 6,
                stroke_fill=(255, 255, 255, 230))
    glow = glow.filter(ImageFilter.GaussianBlur(16))
    img = Image.alpha_composite(img.convert("RGBA"), glow).convert("RGB")

    draw = ImageDraw.Draw(img)
    banner = (255, 70, 120)
    for i, l in enumerate(lines):
        y = y0 + i * lh
        if i == len(lines) - 1 and len(lines) > 1:                     # last line on a pink banner
            tw = draw.textlength(l, font=f)
            draw.rounded_rectangle([x0 - 18, y - size * 0.02, x0 + tw + 18, y + size * 1.22], radius=22, fill=banner,
                                   outline=(255, 255, 255), width=5)
            draw.text((x0, y), l, font=f, fill=(255, 255, 255), stroke_width=max(5, size // 18), stroke_fill=(90, 0, 40))
        else:
            draw.text((x0, y), l, font=f, fill=(255, 225, 0), stroke_width=max(8, size // 10), stroke_fill=(20, 0, 60))

    lf = font(40)                                                        # story-type tag
    tw = draw.textlength(label, font=lf)
    draw.rounded_rectangle([30, 26, 30 + tw + 44, 26 + 72], radius=36, fill=(255, 200, 0), outline=(255, 255, 255), width=4)
    draw.text((52, 30), label, font=lf, fill=(60, 0, 80))
    draw.rectangle([0, 0, W - 1, H - 1], outline=(255, 200, 0), width=12)  # bright frame
    img.save(out, quality=94)


# ----------------------------------------------------------------- 6. video
_REMBG = None
_LOOK = {}


def cutout_session():
    global _REMBG
    if _REMBG is None:
        from rembg import new_session
        try:
            _REMBG = new_session("isnet-general-use")
        except Exception as e:
            log("  cut-out model unavailable, using small model:", str(e)[:120])
            _REMBG = new_session("u2netp")
    return _REMBG


def split_layers(img_path):
    np = _np()
    import cv2
    from rembg import remove
    pic = Image.open(img_path).convert("RGB").resize((W, H))
    alpha = np.array(remove(pic, session=cutout_session(), only_mask=True).convert("L").resize((W, H)))
    part = (alpha > 128).mean()
    if part < 0.03 or part > 0.60:
        return None
    rgb = np.array(pic)
    hole = cv2.dilate((alpha > 40).astype("uint8") * 255, np.ones((25, 25), "uint8"))
    small = cv2.inpaint(cv2.resize(rgb, (W // 2, H // 2)), cv2.resize(hole, (W // 2, H // 2)), 9,
                        cv2.INPAINT_TELEA)
    bg = cv2.resize(small, (W, H), interpolation=cv2.INTER_CUBIC)
    bg = np.where(hole[..., None] > 0, cv2.GaussianBlur(bg, (0, 0), 3), rgb)
    return bg, np.dstack([rgb, cv2.GaussianBlur(alpha, (0, 0), 1.2)])


def horror_look():
    """Pre-made vignette, film grain and fog textures (made once, reused every frame)."""
    if _LOOK:
        return _LOOK
    np = _np()
    import cv2
    rnd = np.random.default_rng(7)
    yy, xx = np.mgrid[0:H, 0:W]
    r = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2)
    _LOOK["vignette"] = np.clip(1.15 - 0.55 * r ** 1.6, 0.25, 1)[..., None].astype("float32")
    _LOOK["grain"] = [cv2.GaussianBlur((rnd.standard_normal((H, W)) * 4.5).astype("float32"), (0, 0), 0.8)[..., None]
                      for _ in range(6)]   # soft grain: looks like film, keeps the file small
    fog = cv2.resize(rnd.uniform(0, 1, (12, 24)).astype("float32"), (W * 2, H), interpolation=cv2.INTER_CUBIC)
    fog = cv2.GaussianBlur(fog, (0, 0), 25)
    _LOOK["fog"] = np.clip((fog - fog.min()) / (fog.max() - fog.min() + 1e-6), 0, 1)
    return _LOOK


def grade(frame_f32, f, sec, mood, rnd_flicker):
    """Bright, clean cartoon look: a touch more colour and a very soft vignette."""
    np = _np()
    look = horror_look()
    gray = frame_f32.mean(axis=2, keepdims=True)
    if STYLE_3D:                                               # brighter and livelier, never washed out
        frame = gray + (frame_f32 - gray) * 1.16
        frame = 255.0 * np.power(np.clip(frame / 255.0, 0, 1), 0.92)          # lift the dark parts a little
        frame = (frame - 128.0) * 1.04 + 131.0                               # a touch of contrast and light
        frame *= 0.94 + 0.06 * look["vignette"]
        return frame
    frame = gray + (frame_f32 - gray) * 1.08                    # slightly richer colours
    frame *= 0.88 + 0.12 * look["vignette"]
    return frame


_LAYER_CACHE = {}


def _layers_for(img):
    """Background + cut-out foreground for one picture (cached, pictures repeat)."""
    np = _np()
    import cv2
    if img in _LAYER_CACHE:
        return _LAYER_CACHE[img]
    layers = None
    try:
        layers = split_layers(img)
    except Exception as e:
        log(f"  cut-out failed: {str(e)[:100]}")
    d = {}
    if layers is not None:
        bg, fg = layers
        d["fg_a"] = fg[..., 3].astype("float32") / 255.0
        d["fg"] = cv2.cvtColor(fg[..., :3], cv2.COLOR_RGB2BGR).astype("float32")
        d["fg_rgb"] = fg[..., :3].astype("float32")
        ys_, xs_ = np.nonzero(d["fg_a"] > 0.5)
        bw_, bh_ = xs_.max() - xs_.min() + 1, ys_.max() - ys_.min() + 1
        # only a standing, full-body figure may walk (never someone sitting on a chair or a cushion)
        d["can_walk"] = bool(bh_ > 1.15 * bw_ and ys_.max() > 0.82 * H and bh_ > 0.45 * H)
        d["foot"], d["fig_h"] = (float(xs_.mean()), float(ys_.max())), float(bh_)
        # separate characters (if they do not touch): each can move on its own
        d["parts"] = []
        nl, lab_, st_, _c = cv2.connectedComponentsWithStats((d["fg_a"] > 0.5).astype("uint8"))
        big = [i for i in range(1, nl) if st_[i, 4] > 0.015 * W * H]
        if 2 <= len(big) <= 4:
            owner = {}                                # small loose bits (a hand, a tail) belong to the nearest character
            for i in range(1, nl):
                if i not in big:
                    owner[i] = min(big, key=lambda b: (_c[b][0] - _c[i][0]) ** 2 + (_c[b][1] - _c[i][1]) ** 2)
            for i in sorted(big, key=lambda i: st_[i, 0]):
                mine = [i] + [q for q, o in owner.items() if o == i]
                m_ = cv2.dilate(np.isin(lab_, mine).astype("uint8"), np.ones((9, 9), "uint8")).astype("float32")
                d["parts"].append({"a": d["fg_a"] * cv2.GaussianBlur(m_, (0, 0), 2), "lab": i})
                lab_[np.isin(lab_, mine)] = i
            d["part_lab"] = lab_
        d["faces"] = []
        if env("FACE_ANIM") != "0":
            try:                                      # eyes + mouth for blinking and talking
                import animate
                d["faces"] = sorted(animate.find_faces(np.ascontiguousarray(fg[..., :3])),
                                    key=lambda f_: f_["mouth"][0])           # left -> right
            except Exception as e:
                log(f"  face animation skipped: {str(e)[:100]}")
        for f_ in d["faces"]:                         # which separate character each face belongs to
            f_["part"] = None
            if d["parts"]:
                lb = d["part_lab"][int(min(H - 1, f_["mouth"][1])), int(min(W - 1, f_["mouth"][0]))]
                f_["part"] = next((j for j, pt in enumerate(d["parts"]) if pt["lab"] == lb), None)
        ys, xs = np.nonzero(d["fg_a"] > 0.5)
        d["cx"], d["cy"] = float(xs.mean()), float(ys.max())
        d["head"] = float(ys.min() + 0.28 * (ys.max() - ys.min()))
    else:
        bg = np.array(Image.open(img).convert("RGB").resize((W, H)))
        d["cx"], d["cy"], d["head"] = W / 2, H / 2, H * 0.42
    d["bg"] = cv2.cvtColor(bg, cv2.COLOR_RGB2BGR)
    _LAYER_CACHE[img] = d
    return d


def plan_shots(segments, total):
    """segments: [(image, start_sec)] -> [(image, start, end, close_up)].
    Long shots are split into a wide part and a close-up part so the screen keeps changing."""
    segs = []
    for k, (img, st) in enumerate(segments):
        en = segments[k + 1][1] if k + 1 < len(segments) else total
        if segs and segs[-1][0] == img:                       # same picture twice in a row -> one shot
            segs[-1] = (img, segs[-1][1], en, False)
        else:
            segs.append((img, st, en, False))
    out = []
    for i, (img, st, en, _) in enumerate(segs):
        d = en - st
        parts = 1 if d < 8 else (2 if d < 15 else 3)
        # (19 Dec 2026) a text card (words / quiz / lesson) is never cut to a close-up: the 1.25x zoom cut the
        # card's title and the first letters of the English words off ('onest', 'orest'); CARD_CLOSE=1 = before
        if env("CARD_CLOSE") != "1" and re.search(r"(?:^|/)(?:words|quiz_[qa]|lesson_card|card_\d+)\.jpg$", str(img)):
            parts = 1
        for p in range(parts):
            out.append((img, st + d * p / parts, st + d * (p + 1) / parts, p % 2 == 1))
    return out


def scene_clip_animated(segments, audio, out, idx, mood, talk=None, walks=None):
    """talk: [(start, end, silent, emotion, text, who)] - when characters speak (mouth moves in sync with the words).
    who = (left-to-right position of the speaker among the people in the picture, how many people) or None."""
    np = _np()
    import cv2
    dur = duration(audio)
    talk = talk or []
    try:
        import animate
        voice_env = animate.voice_envelope(audio, FPS)
    except Exception:
        animate, voice_env = None, None
    brnd = np.random.default_rng(idx + 900)
    blinks, bt = [], brnd.uniform(0.8, 2.5)
    while bt < dur:                                # a blink every 2.5-5 seconds ...
        blinks.append(bt)
        bt += brnd.uniform(2.5, 5.0)
    blinks += [tl[0] + 0.05 for tl in talk]        # ... and when someone starts to speak
    looks, lt = [], 0.0                            # small natural eye movements
    while lt < dur:
        looks.append((lt, brnd.uniform(-0.35, 0.35), brnd.uniform(-0.2, 0.2)))
        lt += brnd.uniform(1.2, 3.0)
    gaze_all = {}
    walks = walks or {}
    first_start = {}
    for (im_, st_, en_, cl_) in plan_shots(segments, dur):
        first_start.setdefault(im_, (st_, en_, cl_))
    sparks = np.c_[brnd.uniform(0, W, 28), brnd.uniform(0, H, 28), brnd.uniform(1.5, 3.5, 28),
                   brnd.uniform(8, 22, 28), brnd.uniform(0, 6.28, 28)]
    n = max(1, int(round(dur * FPS)))
    shots = plan_shots(segments, dur)
    rnd = np.random.default_rng(idx + 50)
    flicker = (rnd.uniform(0, 1, 400) > 0.93).astype("float32") * rnd.uniform(0.4, 1, 400)
    ff = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
         "-r", str(FPS), "-i", "-", "-i", audio, "-t", f"{dur:.2f}",
         "-vf", f"fade=t=in:st=0:d=0.4,fade=t=out:st={max(0, dur - 0.4):.2f}:d=0.4,format=yuv420p",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-maxrate", "3500k", "-bufsize", "7000k",
         "-c:a", "aac", "-b:a", "160k", "-ar", str(SR), "-ac", "2", out],
        stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    XF = 8                                                  # cross-fade frames between shots
    prev_last, cur_k, frame_in_shot = None, -1, 0
    try:
        for f in range(n):
            sec = f / FPS
            k = next((i for i, s in enumerate(shots) if s[1] <= sec < s[2]), len(shots) - 1)
            img, st, en, close = shots[k]
            if k != cur_k:
                cur_k, frame_in_shot = k, 0
            L = _layers_for(img)
            t = min(1.0, max(0.0, (sec - st) / max(en - st, 0.1)))
            ease = 0.5 - 0.5 * math.cos(math.pi * t)
            direction = 1 if (idx + k) % 2 == 0 else -1
            shake = 0.0
            pass
            if close:                                       # slow push towards the face
                fx, fy = L["cx"], L["head"]
                bz = 1.32 + 0.08 * ease
            else:                                           # wide shot, gentle drift
                fx, fy = W / 2, H / 2
                bz = 1.04 + 0.06 * ease
            Mb = cv2.getRotationMatrix2D((fx, fy), 0, bz)
            Mb[0, 2] += (W / 2 - fx) * (bz - 1) / bz * (1 if close else 0) + direction * (ease - 0.5) * (14 if STYLE_3D else 22) + shake
            Mb[1, 2] += (H / 2 - fy) * (bz - 1) / bz * (1 if close else 0) + shake * 0.6
            bg_src = _clean_bg(WALK_BG[img]) if img in WALK_BG and L.get("can_walk") else L["bg"]
            frame = cv2.warpAffine(bg_src, Mb, (W, H), borderMode=cv2.BORDER_REFLECT).astype("float32")
            if "fg" in L:
                mouth, emo, shape, speaking, who = 0.0, "", "a", False, None
                for (ta, tb, nar, em, tx, wh) in talk:
                    if ta <= sec < tb:
                        emo = str(em or "").lower()
                        if not nar and voice_env is not None and f < len(voice_env):
                            mouth, speaking, who = float(voice_env[f]), True, wh
                            if animate is not None:
                                shape = animate.viseme_at(tx, sec - ta, tb - ta)
                                if shape == "m":
                                    mouth = 0.0
                        break
                hop = tremble = 0.0
                if emo in ("excited", "laughing", "happy", "proud"):
                    hop = abs(math.sin(sec * math.pi * 2.6)) * (7 if emo != "proud" else 3)
                elif emo in ("scared",):
                    tremble = math.sin(sec * 55) * 1.6
                elif emo in ("sad", "crying"):
                    hop = -3.0
                # walking in: two pictures (left foot / right foot) swapped while the character comes in
                # from the side, then it stops and talks; puppet bounce if there is no second picture
                wdx = wb = wt = 0.0
                LL, align = L, None
                if (img in walks and L.get("can_walk") and first_start.get(img, (None,))[0] == st and not close
                        and "lumi_mithu" not in str(img)):
                    T = min(2.6, max(0.9, (en - st) * 0.55))
                    u_ = (sec - st) / T
                    if u_ < 1:
                        e_ = 1 - (1 - u_) ** 2
                        wdx = walks[img] * (1 - e_) * W * 0.62
                        pair = WALK_PAIRS.get(img)
                        LB = _layers_for(pair) if pair else None
                        if LB is not None and LB.get("can_walk"):
                            wb = 3 * abs(math.sin((sec - st) * math.pi * 4.0))
                            if int((sec - st) * 4) % 2 == 1:            # the other foot
                                LL = LB
                                sc = L["fig_h"] / max(1.0, LB["fig_h"])
                                (ax_, ay_), (bx_, by_) = L["foot"], LB["foot"]
                                align = np.float32([[sc, 0, ax_ - sc * bx_], [0, sc, ay_ - sc * by_]])
                        else:
                            wb = 14 * abs(math.sin((sec - st) * math.pi * 2.0)) * (1 - 0.5 * u_)
                            wt = 3.0 * math.sin((sec - st) * math.pi * 2.0) * (1 - u_)
                faces_ = LL.get("faces") or []
                # whose mouth moves: the speaker's face, matched by left-to-right position in the picture
                spk = spk_part = None
                parts_ = LL.get("parts") or []
                if speaking:
                    if who and who[0] is not None and parts_ and len(parts_) == who[1]:
                        spk_part = who[0]                                # the speaker's own cut-out
                        spk = next((q for q, fc in enumerate(faces_) if fc.get("part") == spk_part), None)
                    elif who and who[0] is not None and len(faces_) == who[1]:
                        spk = who[0]
                        spk_part = faces_[spk].get("part")
                    elif len(faces_) == 1 and (not who or who[1] <= 1):
                        spk, spk_part = 0, faces_[0].get("part")
                src = LL["fg"]
                if animate is not None and faces_ and (not STYLE_3D or env("FACE_ANIM") == "1"):
                    pic = LL["fg_rgb"]
                    for fi, fc in enumerate(faces_):
                        # each face blinks at its own moments
                        bl = 0.0
                        for b0 in blinks:
                            b1 = b0 + 0.9 * fi
                            if 0 <= sec - b1 < 0.2:
                                bl = math.sin(math.pi * (sec - b1) / 0.2)
                        # eyes: the speaker looks at us, the others look at the speaker
                        lx, ly = 0.0, 0.0
                        for (t0_, gx_, gy_) in looks:
                            if t0_ <= sec + 0.4 * fi:
                                lx, ly = gx_, gy_
                        if spk is not None and fi != spk:
                            lx = 0.7 if faces_[spk]["mouth"][0] > fc["mouth"][0] else -0.7
                            ly = 0.0
                        elif spk is None and not speaking:
                            lx += 0.45 if fc["mouth"][0] < W / 2 else -0.45
                        if emo in ("sad", "crying"):
                            ly = 0.6
                        elif emo == "scared":
                            lx = 0.6 * math.sin(sec * 9 + fi)
                        g_ = gaze_all.setdefault(fi, [0.0, 0.0])
                        g_[0] += (lx - g_[0]) * 0.35
                        g_[1] += (ly - g_[1]) * 0.35
                        lips = mouth if (fi == spk and env("LIP_SYNC") == "1") else 0.0    # lip sync off by default
                        pic = animate.draw_face(pic, [fc], bl, lips, shape, tuple(g_))
                    src = cv2.cvtColor(np.clip(pic, 0, 255).astype("float32"), cv2.COLOR_RGB2BGR)
                fz = bz * (1.0 + 0.03 * ease) + 0.004 * math.sin(sec * 1.6)
                Mf = cv2.getRotationMatrix2D((fx, fy), 0.3 * math.sin(sec * 0.9) + wt, fz)
                Mf[0, 2] = Mb[0, 2] + direction * (ease - 0.5) * (34 if STYLE_3D else 26) - (fz - bz) * fx + wdx
                Mf[1, 2] = Mb[1, 2] - 2.0 * math.sin(sec * 1.1) - (fz - bz) * fy - wb
                if align is not None:                               # put picture B's feet where A's are
                    Mf = (np.vstack([Mf, [0, 0, 1]]) @ np.vstack([align, [0, 0, 1]]))[:2].astype("float64")
                if parts_ and align is None and not wdx:
                    # every character moves on its own: the speaker bounces with the words and the feeling,
                    # the others just breathe gently (each at its own pace)
                    rest = np.clip(LL["fg_a"] - sum(pt["a"] for pt in parts_), 0, 1)
                    layers_ = [(rest, 0.0, 0.0)]
                    for j, pt in enumerate(parts_):
                        if spk_part is not None and j == spk_part:
                            layers_.append((pt["a"], tremble, -hop - 3.0 * mouth))
                        else:
                            layers_.append((pt["a"], 0.0, -1.6 * math.sin(sec * (1.2 + 0.25 * j) + 1.7 * j)))
                    for (a_, ddx, ddy) in layers_:
                        M2 = Mf.copy()
                        M2[0, 2] += ddx
                        M2[1, 2] += ddy
                        fgw = cv2.warpAffine(src, M2, (W, H))
                        aw = cv2.warpAffine(a_, M2, (W, H))[..., None]
                        frame = frame * (1 - aw) + fgw * aw
                else:
                    Mf[0, 2] += tremble
                    Mf[1, 2] += -hop - 3.0 * mouth
                    fgw = cv2.warpAffine(src, Mf, (W, H))
                    aw = cv2.warpAffine(LL["fg_a"], Mf, (W, H))[..., None]
                    frame = frame * (1 - aw) + fgw * aw
            if mood in ("happy", "funny") and env("SPARKLES") != "0":   # a few soft floating sparkles
                glow = np.zeros((H, W), "float32")
                for x_, y_, r_, sp_, ph_ in sparks:
                    cv2.circle(glow, (int(x_ + 10 * math.sin(sec * 0.8 + ph_)), int((y_ - sp_ * sec) % H)), int(r_),
                               float(0.5 + 0.5 * math.sin(sec * 4 + ph_)), -1)
                frame = frame + cv2.GaussianBlur(glow, (0, 0), 3)[..., None] * np.array([160, 230, 255], "float32") * 0.55
            frame = grade(frame, f, sec, mood, flicker)
            if prev_last is not None and k > 0 and frame_in_shot < XF:
                a_ = (frame_in_shot + 1) / (XF + 1)
                frame = prev_last * (1 - a_) + frame * a_
            frame_in_shot += 1
            if f + 1 < n:
                nk = next((i for i, s in enumerate(shots) if s[1] <= (f + 1) / FPS < s[2]), len(shots) - 1)
                if nk != k:
                    prev_last = frame.copy()
            ff.stdin.write(np.clip(frame, 0, 255).astype("uint8").tobytes())
        ff.stdin.close()
    except Exception:
        ff.kill()
        raise
    if ff.wait() != 0:
        raise RuntimeError(ff.stderr.read().decode()[-500:])
    return dur


def scene_clip_simple(segments, audio, out, idx, mood):
    """Backup: each picture as its own slow zoom, joined, with the scene sound."""
    dur = duration(audio)
    shots = plan_shots(segments, dur)
    parts = []
    for k, (img, st, en, close) in enumerate(shots):
        d = max(0.2, en - st)
        frames = int(d * FPS) + 1
        z = f"min(1.25+0.0006*on,1.35)" if close else ("min(1+0.0005*on,1.07)" if k % 2 == 0 else "max(1.07-0.0005*on,1)")
        p = os.path.join(WORK, f"seg_{idx:02d}_{k:02d}.mp4")
        run(["ffmpeg", "-y", "-loop", "1", "-i", img, "-t", f"{d:.3f}", "-vf",
             f"scale={W * 2}:{H * 2},zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps={FPS},"
             f"eq=saturation=1.08,format=yuv420p",
             "-r", str(FPS), "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", p])
        parts.append(p)
    lst = os.path.join(WORK, f"seg_{idx:02d}.txt")
    with open(lst, "w") as f:
        f.writelines(f"file '{os.path.basename(x)}'\n" for x in parts)
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-i", audio, "-t", f"{dur:.2f}",
         "-vf", f"fade=t=in:st=0:d=0.4,fade=t=out:st={max(0, dur - 0.4):.2f}:d=0.4,format=yuv420p",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-maxrate", "3500k", "-bufsize", "7000k",
         "-c:a", "aac", "-b:a", "160k", "-ar", str(SR), "-ac", "2", out])
    return dur


WALK_PAIRS = {}       # walking picture A (left foot) -> picture B (right foot)
WALK_BG = {}          # walking picture A -> the same place with nobody in it (the character walks over it)
_BG_CACHE = {}


def _clean_bg(path):
    if path not in _BG_CACHE:
        import cv2
        _BG_CACHE[path] = cv2.cvtColor(_np().array(Image.open(path).convert("RGB").resize((W, H))), cv2.COLOR_RGB2BGR)
    return _BG_CACHE[path]
WALK_RE = re.compile(r"\b(walk|walks|walking|walked|enter|enters|entering|arriv\w*|comes|coming|came|runs|running|"
                     r"ran|approach\w*|hurr\w*|marches|marching|strolls|strolling|steps in|wanders)\b")


def scene_clip(segments, audio, out, idx, mood, talk=None, walks=None):
    if env("SIMPLE_MOTION") == "1" or (MOCK and env("TEST_ANIM") != "1"):
        return scene_clip_simple(segments, audio, out, idx, mood)
    try:
        return scene_clip_animated(segments, audio, out, idx, mood, talk, walks)
    except Exception as e:
        log(f"  animation skipped ({str(e)[:150]}) - simple motion")
        return scene_clip_simple(segments, audio, out, idx, mood)


def ass_time(t):
    h, rem = divmod(max(t, 0), 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def split_subs(text, max_len=44):
    parts = [p.strip() for p in re.split(r"(?<=[।!?,\.])\s+", text) if p.strip()]
    out = []
    for p in parts:
        cur = ""
        for w in p.split():
            if cur and len(cur) + 1 + len(w) > max_len:
                out.append(cur)
                cur = w
            else:
                cur = (cur + " " + w).strip()
        if cur:
            out.append(cur)
    return out


def write_ass(segments, path, family, size=None):
    """segments: (start, dur, is_narrator, text). Narration white, dialogue yellow.
    size=(720, 1280): 9:16 Reel subtitles (bigger margin: above the 'watch the full story' band)."""
    pw, ph = size or (W, H)
    fs, mv = (46, 250) if size else (52, 38)
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {pw}
PlayResY: {ph}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Nar,{family},{fs},&H00FFFFFF,&H00FFFFFF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,1,4,2,2,40,40,{mv},1
Style: Talk,{family},{fs + 2},&H0000E6FF,&H0000E6FF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,1,4,2,2,40,40,{mv},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    rows = []
    for start, dur, is_nar, text in segments:
        chunks = split_subs(text, 26 if size else 44)
        for c, (s0, s1) in zip(chunks, extras.sub_times(text, dur, chunks)):   # in step with the real voice
            rows.append(f"Dialogue: 0,{ass_time(start + s0)},{ass_time(start + s1)},"
                        f"{'Nar' if is_nar else 'Talk'},,0,0,0,,{c}")
    with open(path, "w", encoding="utf-8") as f:
        f.write(head + "\n".join(rows) + "\n")


TIMELINE = ([], [])          # (start second of every part, every spoken line) of the last video
PORTRAIT_CLIPS = {}          # part number -> the cartoon scene filmed in 9:16 (for the Reels)
BADGE_COLORS = ((255, 60, 120), (255, 255, 255))


HOOK_TEXT = [""]             # big words on screen in the first seconds (the thumbnail's hook)


def hook_png(text, path):
    """the hook in big words at the top for the first seconds - most people watch the feed WITHOUT sound"""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if text:
        d = ImageDraw.Draw(img)
        rows, f, sz = extras._fit_text(d, text, FONT, W - 120, 78, lines_max=2)
        band = int(len(rows) * sz * 1.35 + 40)
        for y in range(band):
            d.line([(0, y), (W, y)], fill=(0, 0, 0, int(160 * (1 - y / band) ** 0.6)))
        y = 20
        for r in rows:
            tw = d.textlength(r, font=f)
            d.text(((W - tw) / 2, y), r, font=f, fill=(255, 230, 0, 255), stroke_width=max(4, sz // 12),
                   stroke_fill=(200, 30, 90, 255))
            y += int(sz * 1.35)
    img.save(path)
    return path


def build_video(scene_parts, lang, out):
    """scene_parts: list of dict(image, lines, sounds, mood). Returns mp4 path."""
    global TIMELINE
    clips, segs, t, wavs, part_times = [], [], 0.0, [], []
    voices = scene_parts[0]["voices"]
    try:                                             # 24 Nov 2026: no English stage direction is ever spoken
        from tvtoon import textclean as _TC
        n_ = sum(_TC.clean_story({"scenes": [{"lines": sp.get("lines") or []}]}) for sp in scene_parts)
        if n_:
            log(f"  {n_} line(s): an English stage direction was taken out of the spoken words (kept as the action)")
    except Exception as e_:
        log("  English check skipped:", str(e_)[:100])
    try:                                             # (owner, 19 Dec 2026) a noise is HEARD, never said by the voice
        import spoken_sounds as _SS
        import set_studio as _SST
        _SS.scrub({"scenes": scene_parts}, ask=_SST.gemini_text, kind="Bengali family cartoon", log=log)
    except Exception as e_:
        log("  spoken-sounds check skipped:", str(e_)[:100])
    GEMINI_CACHE.clear()
    prepare_voices([sp["lines"] for sp in scene_parts], voices, lang)
    if not MOCK:
        try:                                          # owner 30 Nov 2026: the voice director listens to the feeling
            import studio_crew as CRW
            vd_items = [{"key": (i, j), "wav": GEMINI_CACHE[(i, j)], "text": extras.strip_tags(str(ln.get("text", ""))),
                         "emotion": str(ln.get("emotion", "")).lower()}
                        for i, sp in enumerate(scene_parts) for j, ln in enumerate(sp.get("lines") or [])
                        if (i, j) in GEMINI_CACHE and str(ln.get("text", "")).strip()]

            def _vd_remake(k_):
                i_, j_ = k_
                ln_ = scene_parts[i_]["lines"][j_]
                tmp_ = GEMINI_CACHE[k_] + ".vd.wav"
                ok_ = gemini_line(extras.strip_tags(str(ln_.get("text", ""))), gemini_persona(voices, ln_.get("speaker", "narrator")),
                                  ln_.get("emotion", "normal"), lang, tmp_,
                                  "say it with exactly this feeling, clearly: " + str(ln_.get("emotion", "")))
                if ok_ and os.path.exists(tmp_) and os.path.getsize(tmp_) > 2000:
                    shutil.move(tmp_, GEMINI_CACHE[k_])
                    return True
                return False
            key_ = env("GEMINI_API_KEY")
            CRW.voice_director(vd_items, _vd_remake, ASSETS, key_, extras.helper_models(key_) if key_ else [], log=log)
        except Exception as e:
            log("  voice director skipped:", str(e)[:120])
    extras.parler_unload()                           # (frees ~4 GB before the video is put together)
    for i, sp in enumerate(scene_parts):
        log(f"Voices + sound + clip {i + 1}/{len(scene_parts)}" + extras.machine_room())
        part_times.append(t)
        a = os.path.join(WORK, f"audio_{i:02d}.wav")
        wavs.append(a)
        d, subs = make_scene_audio(sp["lines"], voices, lang, i, sp.get("sounds"), sp.get("mood", "creepy"), a,
                                   sp.get("ambience"))
        c = os.path.join(WORK, f"clip_{i:02d}.mp4")
        shots = sp.get("shots") or []
        segments = []
        for k, (st, du, nar, tx) in enumerate(subs):        # picture changes when the next line starts
            img = shots[k] if k < len(shots) and shots[k] else sp["image"]
            segments.append((img, 0.0 if k == 0 else max(0.0, st - 0.2)))
        if not segments:
            segments = [(sp["image"], 0.0)]
        spoken = [ln for ln in sp["lines"] if str(ln.get("text", "")).strip()]
        host_part = "lumi_mithu" in str(sp.get("image", ""))      # Lumi Didi's own picture: she is the narrator
        talk = []
        for k, (st, du, nar, tx) in enumerate(subs):
            ln = spoken[k] if k < len(spoken) else {}
            is_lumi = str(ln.get("speaker", "narrator")).lower().startswith("narrat")
            silent = (not is_lumi) if host_part else nar          # True = no mouth movement for this line
            who = None
            if not silent and not host_part:
                pic_ = ln.get("image") if isinstance(ln.get("image"), dict) else {}
                people = [n for n in (pic_.get("characters") or [])
                          if (voices.cast.find(n) or {}).get("kind", "human") != "animal"]
                spk_c = voices.cast.find(str(ln.get("speaker", "")))
                idx_ = next((q for q, n in enumerate(people) if spk_c and voices.cast.find(n) is spk_c), None)
                who = (idx_, len(people))
            talk.append((st, st + du, silent, ln.get("emotion", ""), tx, who))
        walks = {}
        for k, ln in enumerate(spoken):          # a line whose picture shows someone walking / coming in
            img_k = shots[k] if k < len(shots) and shots[k] else None
            pr = ln.get("image") if isinstance(ln.get("image"), dict) else {}
            words = f"{pr.get('prompt', '')} {ln.get('en', '')}".lower()
            if img_k and img_k not in walks and WALK_RE.search(words):
                walks[img_k] = 1 if re.search(r"from (the )?right|to the left", words) else -1
        d = None
        if (sp.get("tvtoon") is not None or sp.get("tvtoon_host")) and env("ANIM_MODE") == "tvtoon":
            try:                                 # 23 Nov 2026: the TV cartoon, on the bot's own lines and voices
                from tvtoon import kidsbot as tvk
                lw_ = LINE_WAVS.get(i, [])
                if sp.get("tvtoon_host"):
                    spec_ = tvk.host_spec(spoken, subs, lw_, duration(a), W, H, FPS)
                else:
                    spec_ = tvk.part_spec(tvk._STATE["ep"], sp["tvtoon"], spoken, subs, lw_, duration(a), W, H, FPS)
                d = tvk.render_part(spec_, a, c, W, H, FPS, SR, WORK, log)
                log(f"  cartoon scene {i + 1}: {spec_['location']}, {len(spec_['cast'])} people")
                if env("TVTOON_PORTRAIT") != "0":    # the same scene filmed in 9:16 for Facebook / the Reels
                    try:
                        pv = os.path.join(WORK, f"clip_{i:02d}_v.mp4")
                        tvk.render_part(dict(spec_, size=[720, 1280], aspect="9:16"), a, pv, 720, 1280, FPS, SR, WORK, log)
                        PORTRAIT_CLIPS[i] = pv
                    except Exception as e2:
                        log(f"  9:16 cartoon of scene {i + 1} skipped: {str(e2)[:120]}")
            except Exception as e:
                log(f"  cartoon scene {i + 1} failed ({str(e)[:160]}) - made the old way")
                d = None
                if os.path.exists(c):
                    os.remove(c)
        pz = sp.get("puppet")
        if d is None and pz and pz.get("bg"):    # TV-style cartoon with our own characters
            try:
                spec = dict(pz, lines=puppet_lines(sp, pz))
                pv = os.path.join(WORK, f"clip_{i:02d}_v.mp4")      # the same scene in 9:16 for the Reels
                d = puppet.render_scene(spec, [(st, du) for st, du, _, _ in subs], LINE_WAVS.get(i, []), a, c,
                                        W=W, H=H, FPS=FPS, log=log, portrait_out=pv)
                PORTRAIT_CLIPS[i] = pv
            except Exception as e:
                log(f"  cartoon scene failed ({str(e)[:200]}) - pictures instead")
                d = None
        if d is None and sp.get("c25") and env("SIMPLE_MOTION") != "1":
            try:                                 # (13 Dec 2026) the PAINTED 2D cartoon: the story's own painted shot
                import cartoon25d                # comes alive (depth, breathing, blinking, mouth, camera, leaves,
                os.environ.setdefault("C25D_KIDS", "1")   # water, birds only under open sky) - the horror's engine
                os.environ.setdefault("C25D_FEAR", "0")
                os.environ.setdefault("C25D_DIP", "0")
                c25 = dict(sp["c25"])
                c25["actions"] = [str(ln.get("action") or ln.get("en") or "") for ln in spoken]
                c25["speakers"] = [str(ln.get("speaker") or "") for ln in spoken]
                if os.path.exists(os.path.join(WORK, "cast.jpg")):
                    c25["cast_sheet"] = os.path.join(WORK, "cast.jpg")
                    c25["cast_names"] = [str(v_.get("name", k_)) for k_, v_ in getattr(voices.cast, "chars", {}).items()]

                def _cut25(pic, w_, h_):
                    from rembg import remove
                    return _np().array(remove(pic, only_mask=True).convert("L").resize((w_, h_)))
                talk5 = [tl[:5] for tl in talk]
                d = cartoon25d.render_scene(segments, a, c, i, sp.get("mood", "happy"), talk=talk5, meta=c25,
                                            W=W, H=H, FPS=FPS, SR=SR, cutout_fn=_cut25, log=log)
            except Exception as e:
                log(f"  painted cartoon scene {i + 1} failed ({str(e)[:160]}) - the old picture motion")
                d = None
        if d is None:
            d = scene_clip(segments, a, c, i, sp.get("mood", "creepy"), talk, walks)
        segs += [(t + s, du, nar, tx) for s, du, nar, tx in subs]
        clips.append(c)
        t += d
    if not MOCK:
        try:                                          # owner 30 Nov 2026: the production house's end credits (5 s)
            import studio_house as SH
            cc_, ca_ = os.path.join(WORK, "clip_credits.mp4"), os.path.join(WORK, "audio_credits.wav")
            if SH.credits_clip(cc_, ca_, W, H, FPS, SR, FONT, SH.credits_lines("cartoon", len(SH.SOUNDS_USED))):
                clips.append(cc_)
                wavs.append(ca_)
        except Exception as e:
            log("  credits skipped:", str(e)[:100])
    lst = os.path.join(WORK, "clips.txt")
    with open(lst, "w") as f:
        f.writelines(f"file '{os.path.basename(c)}'\n" for c in clips)
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", os.path.join(WORK, "joined.mp4")])
    alst = os.path.join(WORK, "audio.txt")
    with open(alst, "w") as f:
        f.writelines(f"file '{os.path.basename(a)}'\n" for a in wavs)
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", alst, "-c", "pcm_s16le", os.path.join(WORK, "full.wav")])
    extras.normalize_loudness(os.path.join(WORK, "full.wav"))    # as loud as big channels, quiet parts kept
    if not MOCK:
        try:                                         # owner 30 Nov 2026: the subtitle editor
            import studio_crew as CRW
            key_ = env("GEMINI_API_KEY")
            segs, ch_ = CRW.subtitle_editor(segs, ASSETS, key_, extras.helper_models(key_) if key_ else [], log=log)
            for o_, n_ in ch_.items():                # (the speaker's name label follows the corrected text)
                if "SUB_NAME" in globals() and o_ in SUB_NAME:
                    SUB_NAME[n_] = SUB_NAME[o_]
        except Exception as e:
            log("  subtitle editor skipped:", str(e)[:100])
    write_ass(segs, os.path.join(WORK, "subs.ass"), LANGS[lang]["font_family"])
    try:                                             # owner 30 Nov 2026: the title designer
        import studio_house as SH
        SH.title_event(os.path.join(WORK, "subs.ass"), STORY_TITLE[0], segs, LANGS[lang]["font_family"], "cartoon")
    except Exception as e:
        log("  title card skipped:", str(e)[:80])
    vf = f"ass=subs.ass:fontsdir={os.path.dirname(FONT)}:shaping=complex,tpad=stop_mode=clone:stop_duration=3"
    total = duration(os.path.join(WORK, "full.wav"))
    TIMELINE = (part_times, segs, clips, total)
    try:                                   # small "Like - Share - Follow" pill, top right, at the start and the end
        extras.make_badge(FONT, LANGS[lang]["badge"], os.path.join(WORK, "badge.png"), BADGE_COLORS)
        hook_png(HOOK_TEXT[0], os.path.join(WORK, "hook.png"))      # big words for people watching without sound
        import channel_logo as CL                    # (owner, 15 Dec 2026) the channel's round logo, top right
        lg_ = CL.make(WORK, H)
        bx_ = (CL.size_for(H) + CL.margin(H) + 12) if lg_ else 0
        pic = ["-i", "badge.png", "-i", "hook.png"] + (["-i", os.path.basename(lg_)] if lg_ else []) + [
               "-filter_complex",
               f"[0:v]{vf}[b];[b][2:v]overlay=W-w-24-{bx_}:22:enable='{extras.badge_filter(total)}'[c];"
               f"[c][3:v]overlay=0:0:enable='between(t,0,4.5)'[v0]" + (CL.overlay("v0", 4, H, "v") if lg_ else ";[v0]null[v]"),
               "-map", "[v]"]
    except Exception as e:
        log("  badge skipped:", str(e)[:120])
        pic = ["-vf", vf, "-map", "0:v"]
    r = subprocess.run(["ffmpeg", "-y", "-i", "joined.mp4", "-i", "full.wav"] + pic + ["-map", "1:a",
                        "-t", f"{total:.2f}", "-c:v", "libx264", "-preset", "medium",
                        "-crf", "23", "-maxrate", "3500k", "-bufsize", "7000k", "-c:a", "aac", "-b:a", "192k", "-ac", "2", "-movflags", "+faststart",
                        os.path.abspath(out)], capture_output=True, text=True, cwd=WORK)
    if r.returncode != 0:
        raise RuntimeError("final render failed:\n" + r.stderr[-2000:])
    return out


# ----------------------------------------------------------------- 7. posting
def _fb_json(r):
    try:
        return r.json()
    except Exception:
        raise RuntimeError(f"Facebook replied HTTP {r.status_code}: {r.text[:200]!r}")


def fb_when():
    at = extras.publish_time()
    if at:
        log(f"  Facebook: scheduled for {at.strftime('%H:%M')} India time")
        return {"published": "false", "scheduled_publish_time": str(int(at.timestamp()))}
    return {"published": "true"}


FB_LANG = ["bn"]


def portrait_thumb(thumb):
    """9:16 thumbnail: the tall poster (v118), else the whole poster in the middle, a blurred copy behind"""
    from PIL import ImageEnhance, ImageFilter
    VW, VH = 1080, 1920
    own = os.path.join(WORK, "thumbnail_portrait.jpg")
    if os.path.exists(own):
        return own
    t = Image.open(thumb).convert("RGB")
    s = max(VW / t.width, VH / t.height)
    bg = t.resize((int(t.width * s) + 1, int(t.height * s) + 1))
    bg = bg.crop(((bg.width - VW) // 2, (bg.height - VH) // 2, (bg.width - VW) // 2 + VW, (bg.height - VH) // 2 + VH))
    bg = ImageEnhance.Brightness(bg.filter(ImageFilter.GaussianBlur(30))).enhance(0.6)
    fg = t.resize((VW, VW * t.height // t.width))
    bg.paste(fg, (0, (VH - fg.height) // 2))
    out = os.path.join(WORK, "thumbnail_9x16.jpg")
    bg.save(out, quality=93)
    return out


def post_to_facebook(video, thumb, title, description):
    """Uploads in pieces (resumable), so big videos don't fail half-way."""
    pv = None
    if env("FB_PORTRAIT") != "0" and len(TIMELINE) >= 4 and PORTRAIT_CLIPS:
        try:                                          # 9:16 - fills the whole phone screen
            res = portrait_source(0, TIMELINE[3], FB_LANG[0])
            if res and os.path.exists(res[0]):
                pv = os.path.join(WORK, "facebook_9x16.mp4")
                shutil.copy(res[0], pv)
                log("  Facebook: 9:16 version made")
        except Exception as e:
            log("  9:16 version failed - square instead:", str(e)[:160])
            pv = None
    if pv:
        video = pv
        try:
            thumb = portrait_thumb(thumb) if thumb and os.path.exists(thumb) else thumb
        except Exception as e:
            log("  9:16 thumbnail skipped:", str(e)[:120])
    else:                                             # v118 (your rule): Facebook = ALWAYS 9:16 - also when the
        video, thumb = extras.fb_tall(video, thumb, WORK, portrait_thumb)   # tall cut could not be made
    description = extras.fb_caption(description)               # Facebook likes 10-400 characters
    page, token = need_env("FB_PAGE_ID"), need_env("FB_PAGE_TOKEN")
    url = f"https://graph-video.facebook.com/v21.0/{page}/videos"
    size = os.path.getsize(video)
    log(f"  video size: {size / 1e6:.0f} MB")
    for attempt in range(3):
        try:
            js = _fb_json(requests.post(url, data={"access_token": token, "upload_phase": "start",
                                                   "file_size": str(size)}, timeout=120))
            if "error" in js:
                err = js["error"]
                if err.get("code") in (190, 200, 10, 100):
                    raise PermissionError(f"Facebook refused: {err.get('message')} -> check FB_PAGE_ID / FB_PAGE_TOKEN")
                raise RuntimeError(err.get("message"))
            sid, start, end = js["upload_session_id"], int(js["start_offset"]), int(js["end_offset"])
            with open(video, "rb") as f:
                while start < end:
                    f.seek(start)
                    chunk = f.read(end - start)
                    for t in range(4):
                        try:
                            jr = _fb_json(requests.post(url, data={"access_token": token, "upload_phase": "transfer",
                                                                   "upload_session_id": sid, "start_offset": str(start)},
                                                        files={"video_file_chunk": ("chunk", chunk, "application/octet-stream")},
                                                        timeout=600))
                            if "error" in jr:
                                raise RuntimeError(jr["error"].get("message"))
                            break
                        except Exception as e:
                            if t == 3:
                                raise
                            log(f"    piece retry: {str(e)[:120]}")
                            time.sleep(10)
                    start, end = int(jr["start_offset"]), int(jr["end_offset"])
                    log(f"    uploaded {start / 1e6:.0f}/{size / 1e6:.0f} MB")
            with open(thumb, "rb") as th:
                jf = _fb_json(requests.post(url, data={"access_token": token, "upload_phase": "finish",
                                                       "upload_session_id": sid, "title": title,
                                                       "description": description, **fb_when()},
                                            files={"thumb": ("thumb.jpg", th, "image/jpeg")}, timeout=300))
            if jf.get("success") or jf.get("id"):
                extras.feed_note("video", extras.PUBLISH.get("at"))
                return js.get("video_id") or jf.get("id") or sid
            raise RuntimeError(str(jf)[:300])
        except PermissionError:
            raise
        except Exception as e:
            log(f"  Facebook upload attempt {attempt + 1} failed: {str(e)[:250]}")
            time.sleep(30)
    raise RuntimeError("Facebook upload failed 3 times")


def youtube_ready():
    return all(env(k) for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"))


YT_KIDS = [None]               # the category of the video being made (for the 'made for kids' mark)


# 30 Nov 2026 (owner: "the start and the end must not be the same every time"): Lumi Didi's greeting and goodbye
# take turns (six of each; the story's own Mithu lines, the quiz and the lesson differ anyway)
CARTOON_INTROS = ["নমস্কার বন্ধুরা! আজকের গল্প... {title}।", "এসে গেছেন? খুব ভালো! আজ শুনব... {title}।",
                  "সবাই আরাম করে বসুন, আজকের গল্পের নাম... {title}।", "আজ একটা দারুণ গল্প এনেছি... {title}।",
                  "পরিবারের সবাইকে ডেকে নিন! আজকের গল্প... {title}।", "চলুন, গল্পের দেশে যাই... আজ {title}।"]
CARTOON_INTROS_HI = ["नमस्ते दोस्तों! आज की कहानी... {title}।", "आ गए आप? बहुत अच्छा! आज सुनेंगे... {title}।",
                     "सब आराम से बैठ जाइए, आज की कहानी का नाम... {title}।", "आज एक बढ़िया कहानी लाई हूँ... {title}।",
                     "परिवार के सबको बुला लीजिए! आज की कहानी... {title}।", "चलिए, कहानी की दुनिया में चलें... आज {title}।"]
CARTOON_OUTROS = ["গল্পটা কেমন লাগল জানাবেন। আর এমন আরও গল্পের জন্য {page} ফলো করে রাখুন!",
                  "আজ এ পর্যন্তই। কাল আবার নতুন গল্প নিয়ে আসব - {page} সঙ্গে থাকুন!",
                  "গল্পটা ভালো লাগলে বাড়ির সবাইকে দেখাবেন। দেখা হবে পরের গল্পে!",
                  "এই গল্পের কোন চরিত্রটা আপনার সবচেয়ে প্রিয়? পরের গল্পে আবার দেখা হবে!",
                  "নতুন গল্প এলেই যেন জানতে পারেন, {page} ফলো করে রাখুন। টাটা!",
                  "ভালো থাকবেন সবাই। আবার আসছি, আরেকটা মজার গল্প নিয়ে!"]
CARTOON_OUTROS_HI = ["कहानी कैसी लगी बताइएगा। और ऐसी कहानियों के लिए {page} को फॉलो कीजिए!",
                     "आज बस इतना ही। कल फिर नई कहानी लेकर आऊँगी - {page} के साथ रहिए!",
                     "कहानी अच्छी लगी हो तो घर में सबको दिखाइए। मिलते हैं अगली कहानी में!",
                     "इस कहानी का कौन सा किरदार आपको सबसे अच्छा लगा? फिर मिलेंगे!",
                     "नई कहानी आते ही पता चले, इसलिए {page} को फॉलो कीजिए। टाटा!",
                     "सब अच्छे रहिए। फिर आऊँगी, एक और मज़ेदार कहानी के साथ!"]


def made_for_kids():
    """v112: YouTube's 'made for kids' mark is a LEGAL question (COPPA): the page is for everybody, so only the kinds
    of story that are really made for small children get it - learning, 'why?' questions, bedtime and fairy tales
    (change the list with the variable KIDS_CATEGORIES; YT_MADE_FOR_KIDS = 1 / 0 marks everything / nothing)"""
    if env("YT_MADE_FOR_KIDS") in ("1", "0"):
        return env("YT_MADE_FOR_KIDS") == "1"
    kids = [x.strip() for x in (env("KIDS_CATEGORIES") or "learn,keno,bedtime,fairy,jadu,aesop,bhootmoja,bigyan,rhyme,"
                                 "animal").split(",") if x.strip()]
    return str(YT_KIDS[0] or "") in kids


def post_to_youtube(video, thumb, title, description, tags, lang, localizations=None):
    r = requests.post("https://oauth2.googleapis.com/token", data={
        "client_id": env("YT_CLIENT_ID"), "client_secret": env("YT_CLIENT_SECRET"),
        "refresh_token": env("YT_REFRESH_TOKEN"), "grant_type": "refresh_token"}, timeout=60)
    if not r.ok:
        raise PermissionError("YouTube login failed (check YT_ secrets): " + r.text[:300])
    hdr = {"Authorization": f"Bearer {r.json()['access_token']}"}
    meta = {
        "snippet": {"title": title[:100], "description": description[:4900],
                    "tags": [t.lstrip("#") for t in tags][:15], "categoryId": "1",   # Film & Animation
                    "defaultLanguage": lang, "defaultAudioLanguage": lang},
        "status": {"privacyStatus": env("YT_PRIVACY") or "public", "selfDeclaredMadeForKids": made_for_kids(),
                   "containsSyntheticMedia": env("YT_SYNTHETIC") != "0"},      # v112: honest AI label
    }
    at = extras.publish_time()
    if at and not env("YT_PRIVACY"):                  # private until the planned time, then public by itself
        meta["status"]["privacyStatus"] = "private"
        meta["status"]["publishAt"] = at.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        log(f"  YouTube: scheduled for {at.strftime('%H:%M')} India time")
    size = os.path.getsize(video)
    if localizations:                                 # the title and summary in English / Hindi too (search reach)
        meta["localizations"] = localizations
    for attempt in range(2):
        parts = "snippet,status" + (",localizations" if meta.get("localizations") else "")
        r = requests.post("https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=" + parts,
                          headers={**hdr, "Content-Type": "application/json; charset=UTF-8",
                                   "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(size)},
                          data=json.dumps(meta), timeout=60)
        if r.ok or not meta.get("localizations"):
            break
        log("  YouTube did not take the translated titles - uploading without them:", r.text[:150])
        meta.pop("localizations", None)
    if not r.ok:
        raise RuntimeError("YouTube start failed: " + r.text[:400])
    with open(video, "rb") as f:
        up = requests.put(r.headers["Location"], headers={**hdr, "Content-Type": "video/mp4"}, data=f, timeout=1800)
    if not up.ok:
        raise RuntimeError("YouTube upload failed: " + up.text[:400])
    vid = up.json()["id"]
    if not thumb:
        return vid
    try:
        with open(thumb, "rb") as f:
            t = requests.post(f"https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId={vid}",
                              headers={**hdr, "Content-Type": "image/jpeg"}, data=f, timeout=120)
        if not t.ok:
            log("  YouTube thumbnail not set (channel may need phone verification):", t.text[:150])
    except Exception as e:
        log("  YouTube thumbnail error:", e)
    return vid


# ----------------------------------------------------------------- voice demo
DEMO_LINES = {
    "hi": {"narrator": "मैं इस कहानी का सूत्रधार हूँ।", "man": "मैं एक आदमी हूँ, मेरी आवाज़ ऐसी है।",
           "woman": "मैं एक औरत हूँ, मेरी आवाज़ ऐसी है।", "young man": "मैं एक नौजवान लड़का हूँ।",
           "young woman": "मैं एक नौजवान लड़की हूँ।", "old man": "मैं एक बूढ़ा आदमी हूँ।",
           "old woman": "मैं एक बूढ़ी औरत हूँ।", "boy": "मैं एक छोटा बच्चा हूँ।", "girl": "मैं एक छोटी बच्ची हूँ।",
           "ghost": "मैं... इस हवेली की आत्मा हूँ..."},
    "bn": {"narrator": "আমি এই গল্পের কথক।", "man": "আমি একজন পুরুষ, আমার গলা এরকম।",
           "woman": "আমি একজন মহিলা, আমার গলা এরকম।", "young man": "আমি একজন যুবক।",
           "young woman": "আমি একজন যুবতী।", "old man": "আমি একজন বুড়ো মানুষ।", "old woman": "আমি একজন বুড়ি।",
           "boy": "আমি একটা ছোট ছেলে।", "girl": "আমি একটা ছোট মেয়ে।", "ghost": "আমি... এই বাড়ির আত্মা..."},
}
DEMO_CAST = [("man", "male", "adult", "human"), ("woman", "female", "adult", "human"),
             ("young man", "male", "young", "human"), ("young woman", "female", "young", "human"),
             ("old man", "male", "old", "human"), ("old woman", "female", "old", "human"),
             ("boy", "male", "child", "human"), ("girl", "female", "child", "human"),
             ("ghost", "female", "old", "ghost")]


def voice_demo():
    """Makes work/voice_demo_hi.mp3 and work/voice_demo_bn.mp3 - every voice type says one line."""
    np = _np()
    shutil.rmtree(WORK, ignore_errors=True)
    os.makedirs(WORK)
    for lang in ("hi", "bn"):
        cast = Cast({"characters": [{"name": n, "gender": g, "age": a, "kind": k, "look": ""}
                                    for n, g, a, k in DEMO_CAST]})
        voices = Voices(lang, cast)
        lines = [{"speaker": "narrator", "text": DEMO_LINES[lang]["narrator"]}]
        lines += [{"speaker": n, "text": DEMO_LINES[lang][n]} for n, *_ in DEMO_CAST]
        out = os.path.join(WORK, f"voice_demo_{lang}.wav")
        make_scene_audio(lines, voices, lang, 0, ["wind"], "creepy", out)
        run(["ffmpeg", "-y", "-i", out, "-b:a", "160k", out.replace(".wav", ".mp3")])
        for n, *_ in DEMO_CAST:
            log(f"  {lang} {n:12s} -> {voices.map[n.lower()]}")
    log("Voice demo ready: download 'horror-video' from this run's page (Artifacts).")


# ----------------------------------------------------------------- main
def load_next_part(ready_only=True):
    """A big story told in parts: part 1 today 7 PM, part 2 tomorrow 7 PM, part 3 the day after."""
    try:
        with open(NEXT_PART, encoding="utf-8") as f:
            nxt = json.load(f)
        made = dt.datetime.fromisoformat(nxt["created"])
        if (dt.datetime.now(dt.timezone.utc) - made).total_seconds() < 5 * 86400:
            if ready_only and made.astimezone(extras.IST).date() >= dt.datetime.now(extras.IST).date():
                return None
            return nxt
    except Exception:
        pass
    return None


def viewer_names(history, n=2):
    """First names of real viewers who commented recently (they asked to appear in a story)."""
    if MOCK:
        return []
    used = {x for h in history[-15:] for x in (h.get("viewer_names") or [])}
    page = (env("PAGE_NAME_BN") + " " + env("PAGE_NAME_HI") + " Little Lumi").lower()
    names = []
    for h in reversed(history[-4:]):
        if not h.get("facebook"):
            continue
        try:
            for c in extras.post_comments(h.get("facebook")):
                first = str(c.get("name") or "").strip().split(" ")[0]
                first = re.sub(r"[^A-Za-z\u0980-\u09FF\u0900-\u097F]", "", first)
                if 2 <= len(first) <= 14 and first.lower() not in page and first not in used and first not in names:
                    names.append(first)
        except Exception:
            pass
    random.shuffle(names)
    return names[:n]


def vote_winner(history):
    """Yesterday's 1 PM video asked viewers to choose this evening's story (comment 1 or 2)."""
    for h in reversed(history[-6:]):
        v = h.get("vote")
        if not v or h.get("vote_used") or not h.get("facebook"):
            continue
        try:
            t = dt.datetime.fromisoformat(str(h.get("date")))
            if (dt.datetime.now(dt.timezone.utc) - t.replace(tzinfo=t.tzinfo or dt.timezone.utc)).total_seconds() > 36 * 3600:
                return None, None
        except Exception:
            return None, None
        try:
            vc = extras.vote_count(extras.post_comments(h.get("facebook"), h.get("youtube")), v.get("labels"))
            v1, v2 = len(vc["1"]), len(vc["2"])
        except Exception:
            v1 = v2 = 0
        win = 0 if v1 >= v2 else 1
        log(f"Viewers' vote for this story: 1 = {v1}, 2 = {v2}")
        h["vote_used"] = True
        return tuple(v["ideas"][win]), (v1 + v2)
    return None, None


CREATOR = {}                 # your own story from Telegram (if one is waiting)


# ===================================================================================================== v76: growth
ASSETS = os.path.join(HERE, "assets")
SLOT_WORDS = {"bn": {8: "সকাল ৮টায়", 7: "সকাল ৭টায়", 6: "সকাল ৬টায়", 9: "সকাল ৯টায়", 13: "দুপুর ১টায়", 19: "সন্ধ্যা ৭টায়"},
              "hi": {8: "सुबह 8 बजे", 7: "सुबह 7 बजे", 6: "सुबह 6 बजे", 9: "सुबह 9 बजे", 13: "दोपहर 1 बजे", 19: "शाम 7 बजे"}}


def growth_start(history):
    """every run: answers under YouTube comments, the fan channel's waiting messages, milestones (once a day)"""
    lang = env("LANGUAGE") or "bn"
    try:
        if extras.yt_reply_fans(history, lang, "cartoon"):
            save_history(history)
    except Exception as e:
        log("  YouTube replies skipped:", str(e)[:120])
    try:
        extras.tg_channel_flush(ASSETS)
    except Exception as e:
        log("  fan channel skipped:", str(e)[:100])
    try:                                             # v82: people who wrote to the Page on Messenger
        last_ = [h for h in history if not h.get("kind") and (h.get("youtube") or h.get("facebook"))][-2:]
        links_ = [f"{str(h.get('title', '')).strip()}: " + (f"https://youtu.be/{h['youtube']}" if h.get("youtube")
                                                           else f"https://www.facebook.com/{h['facebook']}")
                  for h in reversed(last_)]
        extras.messenger_replies("cartoon", links_)
    except Exception as e:
        log("  Messenger skipped:", str(e)[:100])
    try:
        got = extras.milestone_check(os.path.join(ASSETS, "milestones.json"))
        if got:
            font_ = find_font(lang)
            card = extras.milestone_card(None, got["n"], got["platform"], lang, os.path.join(WORK, "milestone.jpg"), font_)
            num = str(got['n']).translate(extras.BN_DIG) if lang == "bn" else f"{got['n']:,}"
            text = (f"🎉 আজ আমরা {num} জনের পরিবার! আমাদের গল্প ভালোবাসার জন্য সব বাচ্চা আর বড়দের অনেক ধন্যবাদ। "
                    "আরও মজার গল্প আসছে! ✨" if lang == "bn" else
                    f"🎉 आज हम {num} लोगों का परिवार हैं! हमारी कहानियों को प्यार देने के लिए सभी बच्चों और बड़ों का "
                    "बहुत धन्यवाद। और मज़ेदार कहानियाँ आ रही हैं! ✨")
            if env("FB_PAGE_TOKEN"):
                extras.fb_photo(card, text)
            extras.tg_channel_post(ASSETS, text, card)
            extras.telegram(f"🎉 কার্টুন bot - মাইলফলক: {'YouTube' if got['platform'] == 'yt' else 'Facebook'}-এ "
                            f"{num} পার হলো ({got['count']:,})!")
    except Exception as e:
        log("  milestones skipped:", str(e)[:100])
    if env("MONITOR") != "0":
        try:                                         # v77: once a day - keys, numbers, what the bot changes
            coach, lines, did = extras.growth_monitor(history, os.path.join(ASSETS, "coach.json"), "cartoon", lang)
            if lines is not None and not MOCK and env("DOCTOR") != "0":
                try:                                 # owner 29 Nov: the bot learns from its own videos' numbers
                    import doctor
                    key_ = env("GEMINI_API_KEY")
                    cn = (coach.get("counts") or {}).get(max(coach.get("counts") or {"": 0}), {})
                    dl = doctor.run(history, os.path.join(ASSETS, "coach.json"),
                                    "children's cartoon story (Indian kids and families)",
                                    "Bengali" if lang == "bn" else "Hindi", list(CATEGORIES), key_,
                                    extras.text_models(key_) if key_ else [],
                                    counts=json.dumps(cn, ensure_ascii=False)[:300], log=log)
                    if dl:
                        lines += [""] + dl
                except Exception as e:
                    log("  video doctor skipped:", str(e)[:120])
            if lines is not None and not MOCK:
                try:                                 # owner 30 Nov: the bot's long memory (channel, YouTube, Google, Wikipedia)
                    import brain
                    key_ = env("GEMINI_API_KEY")
                    bl = brain.daily(history, "cartoon", lang, ASSETS, key_, extras.helper_models(key_) if key_ else [],
                                     "cartoon story for all ages (Indian families)", log=log)
                    if bl:
                        lines += ["", bl]
                    wl = brain.weekly_links(history, ASSETS, extras.yt_stats if env("YT_REFRESH_TOKEN") else None, log=log)
                    if wl:
                        lines += [""] + wl
                except Exception as e:
                    log("  brain skipped:", str(e)[:120])
                try:                                 # owner 30 Nov: viewers' wishes (Sat) + the monthly report card
                    import channel_plus
                    key_ = env("GEMINI_API_KEY")
                    vi = channel_plus.viewer_ideas_collect(
                        history, ASSETS, "family cartoon story", key_, extras.helper_models(key_) if key_ else [],
                        yt_header=extras.yt_token() if env("YT_REFRESH_TOKEN") else None,
                        fb_token=env("FB_PAGE_TOKEN") or None, log=log)
                    if vi:
                        lines += [""] + vi
                    cn_ = (coach.get("counts") or {}).get(max(coach.get("counts") or {"": 0}), {})
                    mr = channel_plus.monthly_report(history, ASSETS, "কার্টুন চ্যানেল", cn_ if isinstance(cn_, dict) else {}, log=log)
                    if mr:
                        lines += [""] + mr
                except Exception as e:
                    log("  channel plus skipped:", str(e)[:120])
                try:                                 # owner 30 Nov: the autopilot (retention by line, second chance,
                    import autopilot as _AP          # content gaps, the week's plan)
                    key_ = env("GEMINI_API_KEY")
                    mods_ = extras.helper_models(key_) if key_ else []
                    yh_ = extras.yt_token() if env("YT_REFRESH_TOKEN") else None
                    for got_ in (
                            _AP.retention_lessons(history, ASSETS, yh_, "family cartoon story", key_, mods_, log=log),
        _GR_daily(history, yh_),
                            _AP.second_chance(history, ASSETS, yh_, env("FB_PAGE_TOKEN") or None, "family cartoon story",
                                              "Bengali" if lang == "bn" else "Hindi", key_, mods_, log=log),
                            _AP.find_gaps(ASSETS, ["bangla cartoon golpo", "gopal bhar"], lang, yh_, key_, mods_, log=log)):
                        if got_:
                            lines += [""] + got_
                    now_ = dt.datetime.now(extras.IST)
                    lab_ = LANGS["bn"]["labels"]
                    rows_ = []
                    for d_ in range(1, 8):
                        day_ = (now_ + dt.timedelta(days=d_)).date()
                        wd_ = day_.weekday()
                        for sl_, cat_ in ((7, morning_cat(day_)), (13, "gopal" if env("GOPAL_DAILY") != "0" else DAY_SPECIAL[wd_]),
                                          (19, EVENING_GRID[wd_])):
                            nm_ = "নতুন কার্টুন সিরিজ" if cat_ == "cnotun" else lab_.get(cat_, cat_)
                            rows_.append((day_.isoformat(), f"{extras.BN_WEEKDAYS[wd_] if hasattr(extras, 'BN_WEEKDAYS') else ['সোম', 'মঙ্গল', 'বুধ', 'বৃহস্পতি', 'শুক্র', 'শনি', 'রবি'][wd_]} "
                                          f"{ {7: 'সকাল ৭টা', 13: 'দুপুর ১টা', 19: 'সন্ধ্যা ৭টা'}[sl_]}", nm_, ""))
                    wp_ = _AP.week_plan(rows_, "কার্টুন", ASSETS)
                    if wp_:
                        lines += [""] + wp_
                except Exception as e:
                    log("  autopilot skipped:", str(e)[:120])
                try:                                 # owner 30 Nov: the production house's daily / weekly desks
                    import studio_house as SH
                    key_ = env("GEMINI_API_KEY")
                    mods_ = extras.helper_models(key_) if key_ else []
                    yh_ = extras.yt_token() if env("YT_REFRESH_TOKEN") else None
                    import studio_crew as CRW        # the thumbnail tester (click rate, 48 h)
                    tt_ = CRW.thumb_tester(history, ASSETS, extras.yt_ctr if yh_ else None, extras.yt_set_thumbnail,
                                           THUMB_B, log=log)
                    if tt_:
                        lines += [""] + tt_
                    cs_ = SH.call_sheet(ASSETS, "কার্টুন", ["সকাল ৭টা, দুপুর ১টা, সন্ধ্যা ৭টা"])
                    if cs_:
                        lines[:0] = cs_ + [""]
                    for got_ in (SH.accountant(ASSETS, history, TTS_USAGE, "কার্টুন"),
                                 SH.legal_check(history, ASSETS, yh_, log=log),
                                 SH.directors_meeting(ASSETS, history, "family cartoon", key_, mods_, log=log),
                                 SH.policy_watch(ASSETS, "family cartoon channel (AI-made animation, some videos made for kids)",
                                                 key_, extras.text_models(key_)[:2] if key_ else [], log=log)):
                        if got_:
                            lines += [""] + [x for x in got_ if x]
                except Exception as e:
                    log("  production house desks skipped:", str(e)[:120])
            if lines is not None:
                try:                                 # v100: which Reel opening keeps children watching
                    hl_ = extras.hook_learn(history, HOOK_FILE, "cartoon")
                    if hl_:
                        lines.append(hl_)
                except Exception as e:
                    log("  Reel opening test skipped:", str(e)[:100])
            todo = (coach.get("last_report") or {}).get("todo") or []
            if lines is not None and (lines or did or todo):
                msg = ["📈 কার্টুন চ্যানেল - আজকের খবর"] + lines
                if did:
                    msg += ["", "🤖 bot নিজে যা বদলাল:"] + [f"• {x}" for x in did]
                msg += (["", "⚠️ আপনাকে যা করতে হবে:"] + [f"• {x}" for x in todo]) if todo else \
                    ["", "✅ সব চাবি ঠিক আছে - আপনার কিছু করার নেই।"]
                extras.telegram("\n".join(msg))
        except Exception as e:
            log("  daily monitor skipped:", str(e)[:150])


PROMO_FILE = os.path.join(ASSETS, "promos.json")


def promo_list(lang):
    """v84: our features that can be advertised RIGHT NOW (Bengali or Hindi, like the video)"""
    if env("PROMOS") == "0":
        return {}
    bn = lang == "bn"
    ch = extras.tg_channel_link(ASSETS)
    names = [CARTOON_SERIES[k]["bn" if bn else "hi"] for k in CARTOON_SERIES]
    out = {}
    out["learn"] = ({"icon": "learn", "head": "শিখি মজায় - ছোট্টদের জন্য", "sub": "প্রতি সোম আর বৃহস্পতিবার সকাল ৮টা",
                     "sub2": "ছড়া, রং, সংখ্যা, অক্ষর - লুমি দিদি আর মিঠুর সাথে"} if bn else
                    {"icon": "learn", "head": "सीखो मज़े से - छोटे बच्चों के लिए", "sub": "हर सोमवार और गुरुवार सुबह 8 बजे",
                     "sub2": "रंग, गिनती, अक्षर - लूमी दीदी और मिठू के साथ"})
    out["series"] = ({"icon": "star", "head": "আমাদের নতুন কার্টুন সিরিজ", "sub": ", ".join(names[:3]),
                      "sub2": ", ".join(names[3:]) + " - নতুন পর্ব প্রতি সপ্তাহে"} if bn else
                     {"icon": "star", "head": "हमारी नई कार्टून सीरीज़", "sub": ", ".join(names[:3]),
                      "sub2": ", ".join(names[3:]) + " - हर हफ़्ते नया एपिसोड"})
    out["keno"] = ({"icon": "quiz", "head": "প্রতি বুধবার সকাল ৮টা: সায়নের কেন?", "sub": "আকাশ নীল কেন? চাঁদ ছোট-বড় হয় কেন?",
                    "sub2": "সায়নের প্রশ্ন, বাবার মজার উত্তর"} if bn else
                   {"icon": "quiz", "head": "हर बुधवार सुबह 8 बजे: सायन का क्यों?", "sub": "आसमान नीला क्यों? चाँद छोटा-बड़ा क्यों?",
                    "sub2": "सायन के सवाल, पापा के मज़ेदार जवाब"})
    if env("GOPAL_DAILY") != "0":
        out["gopal"] = ({"icon": "clock", "head": "রোজ দুপুর ১টা: গোপাল ভাঁড়", "sub": "রাজসভার মজার কাণ্ড, নতুন নতুন",
                         "sub2": "আমাদের নিজের গোপাল, টিভি কার্টুনের মতো"} if bn else
                        {"icon": "clock", "head": "रोज़ दोपहर 1 बजे: गोपाल भांड़", "sub": "राजदरबार की मज़ेदार कहानियाँ",
                         "sub2": "हमारा अपना गोपाल, टीवी कार्टून जैसा"})
    if env("YT_LIVE") != "0":
        out["live"] = ({"icon": "live", "head": "প্রতি শনিবার রাত ১০টায় লাইভ: গল্পের আসর",
                        "sub": "সপ্তাহের সেরা কার্টুন একটানা - YouTube-এ", "sub2": "পুরো পরিবার মিলে দেখুন"} if bn else
                       {"icon": "live", "head": "हर शनिवार रात 10 बजे लाइव: कहानियों की महफ़िल",
                        "sub": "हफ़्ते के बेस्ट कार्टून एक साथ - YouTube पर", "sub2": "पूरा परिवार साथ देखे"})
    if env("QUIZ") != "0":
        out["quiz"] = ({"icon": "quiz", "head": "গল্পের শেষে মজার কুইজ", "sub": "দেখো তো, ঠিক উত্তরটা বলতে পারো কিনা!",
                        "sub2": "প্রতিটা গল্পের একদম শেষে"} if bn else
                       {"icon": "quiz", "head": "कहानी के आख़िर में मज़ेदार क्विज़", "sub": "देखो, सही जवाब बता पाते हो या नहीं!",
                        "sub2": "हर कहानी के बिल्कुल आख़िर में"})
    if ch:
        out["channel"] = ({"icon": "channel", "head": "আমাদের Telegram চ্যানেল", "sub": "নতুন কার্টুনের খবর সবার আগে",
                           "link": re.sub(r"^https?://", "", ch), "url": ch} if bn else
                          {"icon": "channel", "head": "हमारा Telegram चैनल", "sub": "नए कार्टून की ख़बर सबसे पहले",
                           "link": re.sub(r"^https?://", "", ch), "url": ch})
    return out


def promo_card_for(lang, secs):
    """(png, start, seconds) of this video's feature card - or None (every 2nd video, each feature every month)"""
    feats = promo_list(lang)
    if not feats or secs < (30 if MOCK else 120):
        return None
    pid = extras.promo_pick(PROMO_FILE, list(feats), every=int(env("PROMO_EVERY") or 2), map_id="")
    if not pid:
        return None
    png = extras.promo_card_png((W, H), feats[pid], os.path.join(WORK, "promo_card.png"), FONT)
    log(f"  feature card in the video: {pid}")
    return (png, round(secs * 0.45, 1), 7.0)


def promo_monthly_post(thumb, lang):
    """v84: every feature gets its own Facebook poster once a month (at least 4 days apart, at 11:15 AM)"""
    feats = promo_list(lang)
    if not feats or not env("FB_PAGE_TOKEN") or env("PROMO_POSTS") == "0":
        return False
    pid = extras.promo_post_due(PROMO_FILE, list(feats), gap_days=4)
    if not pid:
        return False
    f = feats[pid]
    img = extras.promo_poster(thumb, f, os.path.join(WORK, "promo_poster.jpg"), FONT)
    msg = "\n".join(x for x in [f"✨ {f['head']}", f.get("sub", ""), f.get("sub2", ""),
                                (f"👉 {f['url']}" if f.get("url") else "")] if x)
    now = dt.datetime.now(extras.IST)
    when = now.replace(hour=11, minute=15, second=0, microsecond=0)
    if when < now + dt.timedelta(minutes=30):
        when += dt.timedelta(days=1)
    extras.fb_schedule_photo(img, msg, when)
    extras.promo_post_done(PROMO_FILE, pid)
    log(f"  monthly feature poster scheduled on Facebook: {pid}")
    return True


def growth_after_post(title, results, lang, thumb, slot_hour, video=None, history=None):
    """after a story is posted: the Facebook countdown story, the fan channel, a safe copy of the video"""
    try:                                             # v84: each feature's own poster, once a month
        if results.get("facebook"):
            promo_monthly_post(thumb, lang)
    except Exception as e:
        log("  feature poster skipped:", str(e)[:150])
    if video and env("VIDEO_BACKUP") != "0":
        try:                                         # v82: the video's safe copy (GitHub release)
            nm_ = re.sub(r"[^0-9A-Za-z-]", "-", str(SLOT or dt.datetime.now(extras.IST).strftime("%Y-%m-%d@%H")))
            bk = extras.backup_video(video, f"cartoon-{nm_}.mp4")
            if bk and history and history[-1].get("title") == title:
                history[-1]["backup"] = bk
                save_history(history)
                log("  video backup kept")
        except Exception as e:
            log("  video backup skipped:", str(e)[:150])
    at = extras.publish_time()
    when = SLOT_WORDS.get(lang, SLOT_WORDS["bn"]).get(slot_hour, "")
    clean = re.sub(r"\s*[|].*$", "", title).strip()
    if at and results.get("facebook") and env("FB_COUNTDOWN") != "0" and when:
        try:
            card = extras.story_card_vertical(thumb, [("আজ " if lang == "bn" else "आज ") + when, clean[:40],
                                                      "✨ নতুন গল্প" if lang == "bn" else "✨ नई कहानी"],
                                              os.path.join(WORK, "countdown.jpg"), FONT)
            extras.fb_photo_story(card)
            log("  Facebook story: countdown picture posted")
        except Exception as e:
            log("  Facebook countdown story skipped:", str(e)[:150])
    try:
        if extras.tg_get(ASSETS).get("id"):
            fb_link = f"https://www.facebook.com/{results['facebook']}" if results.get("facebook") else ""
            yt_link = f"https://youtu.be/{results['youtube']}" if results.get("youtube") else ""
            extras.tg_channel_post(ASSETS, f"✨ {('আজ ' if lang == 'bn' else 'आज ') + when}: {clean}", thumb)
            extras.tg_channel_post(ASSETS, f"📺 {clean}\n\n▶ YouTube: {yt_link}\n▶ Facebook: {fb_link}",
                                   at=at or dt.datetime.now(dt.timezone.utc))
    except Exception as e:
        log("  fan channel post skipped:", str(e)[:100])


def weekly_live(history):
    """SUNDAY MORNING LIVE on YouTube - 'গল্পের আসর': the week's best cartoon stories one after another, with
    cards between them that greet the children / families in the live chat by name; the bot answers in the chat."""
    global FONT
    import threading
    lang = next((h.get("lang") for h in reversed(history) if h.get("lang") and not h.get("kind")), None) \
        or env("CHANNEL_LANG") or "bn"
    lang = lang if lang in ("bn", "hi") else "bn"
    FONT = find_font(lang)
    BN = lang == "bn"
    if MOCK or DRY_RUN or not youtube_ready() or env("YT_LIVE") == "0":
        log("Live: not in this run")
        return
    hours = float(env("LIVE_HOURS") or 2.0)
    now = dt.datetime.now(dt.timezone.utc)
    cands = []
    for h in history:
        if h.get("kind") or not h.get("facebook") or not h.get("youtube"):
            continue
        try:
            age = (now - dt.datetime.fromisoformat(str(h["date"]))).days
        except Exception:
            continue
        if age <= 60:
            cands.append(((age <= 7) * 1000 + extras.score(h.get("stats") or {}), h))
    cands.sort(key=lambda x: -x[0])
    clips, titles, total = [], [], 0.0
    for _s, h in cands:
        if total >= hours * 3600:
            break
        try:
            src, _l = extras.fb_video_source(h["facebook"])
            if not src:
                continue
            raw = extras.download(src, os.path.join(WORK, f"lraw_{len(clips)}.mp4"))
            c = extras.live_clip(raw, os.path.join(WORK, f"l_{len(clips):02d}.mp4"))
            os.remove(raw)
            clips.append(c)
            titles.append(re.sub(r"\s*[|].*$", "", str(h.get("title", ""))).strip())
            total += duration(c)
            log(f"  live: {titles[-1][:50]} ({duration(c) / 60:.0f} min)")
        except Exception as e:
            log("  live: a video skipped:", str(e)[:120])
    if len(clips) < 2:
        log("Live: not enough videos - no live tonight")
        return
    bg = os.path.join(WORK, "live_bg.jpg")
    run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "60", "-i", clips[0], "-frames:v", "1", bg])
    names = []

    def card(k, secs=10.0):
        bn_ = [x for x in names[-8:] if re.search(r"[\u0980-\u09FF]", x)][-4:]
        en_ = [x for x in names[-8:] if not re.search(r"[\u0980-\u09FF]", x)][-4:]
        bn_ = [x for x in names[-8:] if re.search(r"[\u0900-\u09FF]", x)][-4:]
        en_ = [x for x in names[-8:] if not re.search(r"[\u0900-\u09FF]", x)][-4:]
        who = ([("লাইভে আছে" if BN else "लाइव में हैं")] + ([", ".join(bn_)] if bn_ else []) +
               ([", ".join(en_)] if en_ else [])) if names else [("সবাই মিলে গল্প শুনি" if BN else "आओ मिलकर कहानी सुनें")]
        lines = ([("গল্পের আসর - লাইভ" if BN else "कहानी का मेला - लाइव"), ("প্রথম গল্প" if BN else "पहली कहानी"),
                  titles[0][:36]] if k == 0 else [("পরের গল্প" if BN else "अगली कहानी"), titles[k][:40]]) + who
        sizes_ = [96, 64] + [56] * 4
        img = extras.text_card(bg, lines, os.path.join(WORK, f"card_{k}.jpg"), FONT, sizes=sizes_)
        tmp = os.path.join(WORK, f"c_{k:02d}.tmp.mp4")
        extras.live_card(img, secs, tmp)
        os.replace(tmp, os.path.join(WORK, f"c_{k:02d}.mp4"))
    for k in range(len(clips)):
        card(k)
    lst = os.path.join(WORK, "live.txt")
    with open(lst, "w") as f:
        for k, c in enumerate(clips):
            f.write(f"file 'c_{k:02d}.mp4'\nfile '{os.path.basename(c)}'\n")
    title = ("✨ গল্পের আসর - লাইভ | একটানা ছোটদের গল্প | Bangla Cartoon Live" if BN else
             "✨ कहानी का मेला - लाइव | लगातार बच्चों की कहानियाँ | Hindi Cartoon Live")
    desc = (("আজ একটানা সপ্তাহের সেরা কার্টুন গল্প। চ্যাটে নাম লেখো - পরের গল্পের আগে পর্দায় তোমার নাম দেখাবে!" if BN else
             "आज लगातार हफ़्ते की सबसे अच्छी कार्टून कहानियाँ। चैट में अपना नाम लिखो - अगली कहानी से पहले स्क्रीन पर "
             "तुम्हारा नाम दिखेगा!") + "\n\n" + "\n".join(f"{k + 1}. {t}" for k, t in enumerate(titles)))
    thumb = extras.text_card(bg, (["গল্পের আসর", "লাইভ", "একটানা ছোটদের গল্প"] if BN else
                                  ["कहानी का मेला", "लाइव", "लगातार बच्चों की कहानियाँ"]),
                             os.path.join(WORK, "live_thumb.jpg"), FONT)
    try:
        try:                                         # v98: the live starts at 10 PM sharp (cron-job.org starts us early)
            hh_, mm_ = (env("LIVE_AT") or "22:00").split(":")
            at_ = dt.datetime.now(extras.IST).replace(hour=int(hh_), minute=int(mm_), second=0, microsecond=0)
            wait_ = (at_ - dt.datetime.now(extras.IST)).total_seconds()
            if 0 < wait_ <= 45 * 60:
                log(f"Live: everything ready - waiting {wait_ / 60:.0f} min until {hh_}:{mm_}")
                time.sleep(wait_)
        except Exception:
            pass
        bid, rtmp, chat = extras.yt_live_create(title, desc, thumb)
    except Exception as e:
        msg = str(e)
        log("Live could not start:", msg[:300])
        if "liveStreamingNotEnabled" in msg or "not enabled" in msg.lower():
            extras.telegram("⚠️ কার্টুন চ্যানেলে শনিবারের লাইভ হলো না: আপনার YouTube চ্যানেলে লাইভ এখনো চালু নয়। একবার YouTube Studio-তে "
                            "'Create → Go live' টিপে ফোন নম্বর দিয়ে যাচাই করুন - ২৪ ঘণ্টা পরে লাইভ চালু হয়ে যাবে, তারপর "
                            "bot নিজেই প্রতি শনিবার রাত ১০টায় লাইভ করবে।")
        return
    link = f"https://www.youtube.com/watch?v={bid}"
    log("LIVE:", link)
    extras.telegram(f"🔴 কার্টুন লাইভ শুরু হচ্ছে: {link}")
    live_txt = (f"🔴 এখন YouTube-এ লাইভ - গল্পের আসর! একটানা সপ্তাহের সেরা কার্টুন গল্প, চ্যাটে নাম লিখলে পর্দায় "
                f"দেখাবে ✨\n{link}" if BN else
                f"🔴 अभी YouTube पर लाइव - कहानी का मेला! लगातार हफ़्ते की सबसे अच्छी कार्टून कहानियाँ, चैट में नाम "
                f"लिखो तो स्क्रीन पर दिखेगा ✨\n{link}")
    extras.tg_channel_post(ASSETS, live_txt, thumb)
    try:
        if env("FB_PAGE_TOKEN"):
            extras.fb_photo(thumb, live_txt)
    except Exception:
        pass
    starts, t = [], 0.0
    for c in clips:
        starts.append(t)
        t += 10.0 + duration(c)
    stop = threading.Event()

    def watcher():
        tok, said, t0 = None, 0, time.time()
        while not stop.is_set():
            try:
                if chat:
                    msgs, tok = extras.yt_live_chat(chat, tok)
                    for a, _m in msgs:
                        if a and a not in names:
                            names.append(a)
                            if said < int(env("LIVE_REPLIES") or 8):
                                said += extras.yt_live_say(chat, (f"স্বাগতম {a} ✨ পরের গল্পের আগে পর্দায় তোমার নাম থাকবে"
                                                                  if BN else f"स्वागत है {a} ✨ अगली कहानी से पहले "
                                                                  "स्क्रीन पर तुम्हारा नाम होगा"))
                el = time.time() - t0
                for k in range(1, len(clips)):        # the next card: made again with the newest names
                    if starts[k] - 150 <= el < starts[k] - 40:
                        card(k)
            except Exception as e:
                log("  live chat:", str(e)[:80])
            stop.wait(int(env("LIVE_CHAT_SEC") or 120))
    th = threading.Thread(target=watcher, daemon=True)
    th.start()
    try:
        subprocess.run(["ffmpeg", "-loglevel", "error", "-re", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy",
                        "-f", "flv", rtmp], cwd=WORK, timeout=int(hours * 3600 + 3600))
    finally:
        stop.set()
    log(f"Live finished ({t / 60:.0f} min, {len(names)} people in the chat)")
    history.append({"date": now.isoformat(timespec="minutes"), "lang": lang, "kind": "live", "youtube": bid,
                    "title": title, "people": len(names)})
    save_history(history)
    extras.telegram(f"✅ কার্টুন লাইভ শেষ: {t / 60:.0f} মিনিট, চ্যাটে {len(names)} জন। {link}")


SCRIPTS_FILE = os.path.join(HERE, "assets", "cartoon_scripts.json")    # the stories written the night before


@contextlib.contextmanager
def pretend_now(at):
    """While TOMORROW's stories are written at night: every 'what day / time is it' asked with a time zone (main.py
    and extras.py) answers as if it were `at` - so tomorrow's programme, series part and festival are chosen. The
    log clock (asked without a time zone) stays real."""
    real = dt.datetime
    shift = at - real.now(dt.timezone.utc)

    class _Now(real):
        @classmethod
        def now(cls, tz=None):
            return real.now(tz) if tz is None else real.now(tz) + shift

    dt.datetime = _Now
    try:
        yield
    finally:
        dt.datetime = real


def _scripts():
    try:
        with open(SCRIPTS_FILE, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def load_script(slot):
    """the story written at 11 PM for this video (None: the run writes it itself, as before)"""
    if not slot or env("USE_NIGHT_SCRIPT") == "0":
        return None
    got = _scripts().get(str(slot))
    if isinstance(got, dict) and isinstance(got.get("story"), dict) and got["story"].get("scenes"):
        return got
    return None


def save_script(slot, got):
    try:                                             # (owner, 16 Dec 2026) the production bible made with the story
        from tvtoon import preprod as _PPD
        if isinstance(got, dict) and isinstance(got.get("story"), dict):
            if SADHAK is not None and got.get("category") == SADHAK.SID:
                got["story"]["_setting_hint"] = SADHAK.data().get("setting", "")
                try:                                 # (owner, 18 Dec 2026) everyone ages together (logic.py R11)
                    _th = (got.get("theme") or ["", ""])[1]
                    _pt = SADHAK.parts()[SADHAK.topics().index(_th)]
                    got["story"]["_series_life"] = dict(SADHAK.data().get("life") or {}, id=SADHAK.SID,
                                                        hero_age=_pt.get("hero_age"))
                except Exception:
                    pass
            _PPD.build(got["story"], bot="cartoon", log=log)
    except Exception as _e:
        log("  pre-production skipped:", str(_e)[:100])
    d = _scripts()
    cut = (dt.date.today() - dt.timedelta(days=3)).isoformat()
    d = {k: v for k, v in d.items() if k[:10] >= cut}
    d[str(slot)] = json.loads(json.dumps(got, ensure_ascii=False, default=str))
    os.makedirs(os.path.dirname(SCRIPTS_FILE), exist_ok=True)
    with open(SCRIPTS_FILE, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)


def _write_day():
    now = dt.datetime.now(extras.IST)
    return (now + dt.timedelta(days=1)).date() if now.hour >= 12 else now.date()   # (11 PM: tomorrow)


OWNER_VOICE_FILE = os.path.join(HERE, "assets", "owner_voice.json")


def _tg_get(tok, fid, path):
    try:
        info = requests.get(f"https://api.telegram.org/bot{tok}/getFile", params={"file_id": fid}, timeout=30).json()
        fp = (info.get("result") or {}).get("file_path")
        if not fp:
            return False
        data = requests.get(f"https://api.telegram.org/file/bot{tok}/{fp}", timeout=120).content
        with open(path, "wb") as f_:
            f_.write(data)
        return os.path.getsize(path) > 500
    except Exception:
        return False


OWNER_CLIPS = []
OWNER_CLONE_USED = []           # (2 Dec 2026) the lines of this video that were given your voice


def owner_clip_paths(most=6):
    """the audio of YOUR own cartoon clips (fetched from Telegram) - for your voice print (owner_clone.py)"""
    try:
        st = extras.load_json_loose(open(OWNER_VOICE_FILE, encoding="utf-8").read()) or {}
    except Exception:
        st = {}
    out = []
    for name, fid in sorted((st.get("files") or {}).items())[-most:]:
        p = os.path.join(WORK, f"ovp_{name}.ogg")
        if os.path.exists(p) or _tg_get(env("TELEGRAM_BOT_TOKEN"), fid, p):
            out.append(p)
    return out


def owner_voice_line(path):
    """(2 Dec 2026, owner: the opening and the goodbye in MY voice) the line at `path` gets your voice"""
    import owner_clone as OC
    if not OC.on():
        return False
    if not OWNER_CLIPS:
        OWNER_CLIPS.extend(owner_clip_paths())
    ok = OC.convert_file(path, OWNER_CLIPS, SR, log=log)
    if ok:
        OWNER_CLONE_USED.append(os.path.basename(path))
    return ok


def owner_voice_inbox():
    """29 Nov 2026 (owner): YOUR own short voice messages for the CARTOON (2-20 s) - send the voice message on
    Telegram and right after it the word 'কার্টুন'. Each is a greeting that opens a video (they take turns): a real
    person behind the channel. Only the Telegram id is kept in the (public) repo - the audio is fetched from
    Telegram when a video needs it. 'কার্টুন গলা মুছে দাও' forgets them all. Returns how many new clips."""
    tok, chat = env("TELEGRAM_BOT_TOKEN"), env("TELEGRAM_CHAT_ID")
    if MOCK or DRY_RUN or not tok or not chat or env("OWNER_VOICE") == "0":
        return 0
    try:
        r = requests.get(f"https://api.telegram.org/bot{tok}/getUpdates",
                         params={"allowed_updates": json.dumps(extras.TG_UPDATES)}, timeout=30).json()
    except Exception as e:
        log("  your voice clips: Telegram not read -", str(e)[:100])
        return 0
    st = extras.load_json_loose(open(OWNER_VOICE_FILE, encoding="utf-8").read()) if os.path.exists(OWNER_VOICE_FILE) else {}
    st = st if isinstance(st, dict) else {}
    seen = set(st.get("seen") or [])
    msgs = [u for u in (r.get("result") or []) if str(((u.get("message") or {}).get("chat") or {}).get("id")) == str(chat)]
    texts = [(int(u["message"].get("date") or 0), str(u["message"].get("text") or "").strip().lower()) for u in msgs
             if u["message"].get("text")]
    got = got_s = 0
    for u in msgs:
        m, uid = u["message"], u.get("update_id")
        if uid in seen:
            continue
        txt = str(m.get("text") or "").strip()
        if re.search(r"কার্টুন\s*গলা\s*মুছে|cartoon\s*voice\s*delete|(?:kartun|cartoon|karton)\s*gola\s*mu", txt, re.I):
            seen.add(uid)
            st["files"], st["used"] = {}, []
            extras.telegram("🗑️ কার্টুনের জন্য আপনার সব গলার clip ভুলে গেলাম। নতুন পাঠালে আবার বাজবে।")
            continue
        v = m.get("voice") or m.get("audio") or {}
        dur_ = int(v.get("duration") or 0)
        if not v.get("file_id") or not (2 <= dur_ <= 60):
            continue
        d0 = int(m.get("date") or 0)
        cap = str(m.get("caption") or "").strip().lower()
        tag = cap or next((t for d, t in texts if 0 <= d - d0 <= 660 and len(t) < 40), "")
        if not re.search(CARTOON_WORDS_RX, tag):
            continue                                   # (an untagged voice is the horror bot's)
        sh_ = slot_of_words(tag)
        if sh_ is not None:                            # 30 Nov 2026: YOUR words about ONE story ('kartun sokal shesh')
            seen.add(uid)
            sent_ = dt.datetime.fromtimestamp(d0, extras.IST)
            day_ = sent_.date()
            if dt.datetime(day_.year, day_.month, day_.day, sh_, 0, tzinfo=extras.IST) <= sent_ + dt.timedelta(minutes=20):
                day_ = day_ + dt.timedelta(days=1)
            target = f"{day_.isoformat()}@{sh_}"
            pos = "start" if re.search(START_RX, tag) and not re.search(END_RX, tag) else "end"
            st.setdefault("story", {})[target] = {"fid": v["file_id"], "pos": pos, "dur": dur_}
            word_ = {7: "সকাল", 13: "দুপুর", 19: "সন্ধ্যা"}.get(sh_, "")
            extras.telegram(f"✅ {'আজ' if day_ == sent_.date() else 'কাল'} {word_}ের কার্টুনের জন্য আপনার কথা পেয়েছি - "
                            f"{'গল্পের শুরুতে' if pos == 'start' else 'গল্পের শেষে'} বাজবে।")
            got_s += 1
            continue
        if dur_ > 20:
            continue                                   # (a greeting is 2-20 s)
        seen.add(uid)
        st.setdefault("files", {})[f"v{uid}"] = v["file_id"]
        got += 1
    st["seen"] = sorted(seen)[-400:]
    with open(OWNER_VOICE_FILE, "w", encoding="utf-8") as f_:
        json.dump(st, f_, ensure_ascii=False, indent=1)
    if got:
        extras.telegram(f"✅ কার্টুনের জন্য আপনার গলার {got}টা clip পেয়েছি (মোট {len(st['files'])}টা)। প্রতিটা "
                        "কার্টুনের শুরুতে এর একটা করে বাজবে, ঘুরিয়ে ঘুরিয়ে।")
        log(f"  your cartoon voice clips: {got} new")
    return got


def owner_intro_wav():
    """one of YOUR cartoon clips (the one used longest ago), cleaned, as a wav - or None"""
    if env("OWNER_VOICE") == "0" or not os.path.exists(OWNER_VOICE_FILE):
        return None
    st = extras.load_json_loose(open(OWNER_VOICE_FILE, encoding="utf-8").read())
    files = (st or {}).get("files") or {}
    if not files:
        return None
    used = [u for u in (st.get("used") or []) if u in files]
    pick = next((c for c in sorted(files) if c not in used), None) or (used[0] if used else sorted(files)[0])
    st["used"] = [u for u in used if u != pick] + [pick]
    raw = os.path.join(WORK, f"owner_{pick}.ogg")
    if not _tg_get(env("TELEGRAM_BOT_TOKEN"), files[pick], raw):
        log("  your voice clip could not be fetched from Telegram this time")
        return None
    out = os.path.join(WORK, "owner_intro.wav")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", raw, "-af",
                    "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05,areverse,"
                    "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05,areverse,"
                    "highpass=f=70,loudnorm=I=-18:TP=-2,afade=t=in:d=0.05", "-ar", str(SR), "-ac", "1", out], check=True)
    if not MOCK:
        with open(OWNER_VOICE_FILE, "w", encoding="utf-8") as f_:
            json.dump(st, f_, ensure_ascii=False, indent=1)
    log(f"  your own voice opens the cartoon ({pick})")
    return out


def chain_noon():
    """the morning video is out -> start today's 1 PM run at once, for its own slot (cron-job.org no longer starts
    it; GitHub's own clock was hours late). It waits in GitHub's queue until this run has finished, makes the 1 PM
    video early and schedules it for 1 PM on YouTube and Facebook. CHAIN_NOON=0 turns it off."""
    if DRY_RUN or env("CHAIN_NOON") == "0" or env("MODE") != "auto" or not SLOT or \
            not str(SLOT).endswith(f"@{MORNING_HOUR}"):
        return False
    tok, repo = env("GH_DISPATCH_TOKEN"), env("GITHUB_REPOSITORY")
    if not tok or not repo:
        log("  1 PM run: no GitHub token in this run - not started")
        return False
    noon = f"{str(SLOT).split('@')[0]}@13"
    r = requests.post(f"https://api.github.com/repos/{repo}/actions/workflows/daily-story.yml/dispatches",
                      headers={"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json"},
                      json={"ref": "main", "inputs": {"mode": "auto", "slot": noon}}, timeout=30)
    if r.status_code in (200, 204):
        log(f"  the 1 PM run is started ({noon}) - it runs as soon as this one has finished")
        return True
    log(f"  1 PM run NOT started: {r.status_code} {r.text[:200]}")
    extras.telegram(f"⚠️ কার্টুন: দুপুর ১টার ভিডিওর run নিজে থেকে চালু করা গেল না ({r.status_code})।")
    return False


THUMB_WORDS_SLOT = {7: ("সকাল", "sokal", "sakal", "shokal", "morning", "৭", "7"),
                    13: ("দুপুর", "dupur", "dupure", "noon", "১টা", "1টা", "1ta", "১৩"),
                    19: ("সন্ধ্যা", "sondhya", "sondha", "sandhya", "sondhe", "shondha", "evening", "রাত", "raat", "rat",
                         "সন্ধে")}
CARTOON_WORDS_RX = r"^\s*(?:কার্টুন|কার্টূন|cartoon|kartun|karton|cartun|kartoon)"
START_RX = r"শুরু|shuru|suru|start|age\b|agey|agee"
END_RX = r"শেষ|shesh|sesh|ses\b|end\b|pore|porey"


def slot_of_words(tag):
    """'kartun sokal shesh' -> 7 (Bengali or English letters); None when no time is named"""
    t = str(tag or "").lower()
    for h, words in THUMB_WORDS_SLOT.items():
        if any(re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", t) if w.isascii() else w in t for w in words):
            return h
    return None


def story_voice_wav(slot):
    """(YOUR words about this video's story as a clean wav, 'start'/'end') or (None, None)"""
    if not slot or env("STORY_VOICE") == "0" or not os.path.exists(OWNER_VOICE_FILE):
        return None, None
    st = extras.load_json_loose(open(OWNER_VOICE_FILE, encoding="utf-8").read()) or {}
    it = (st.get("story") or {}).get(str(slot))
    if not it:
        return None, None
    raw = os.path.join(WORK, "story_voice_raw.ogg")
    if not _tg_get(env("TELEGRAM_BOT_TOKEN"), it["fid"], raw):
        log("  your words about the story could not be fetched from Telegram")
        return None, None
    out = os.path.join(WORK, "story_voice.wav")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", raw, "-af",
                    "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05,areverse,"
                    "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05,areverse,"
                    "highpass=f=70,loudnorm=I=-18:TP=-2,afade=t=in:d=0.05", "-ar", str(SR), "-ac", "1", out], check=True)
    log(f"  YOUR words about this story ({it.get('dur')} s) - {it.get('pos')}")
    return out, it.get("pos") or "end"


def owner_thumb(slot_hour):
    """29 Nov 2026 (owner): YOUR picture from Telegram is this video's thumbnail. Send it to the bot with the caption
    'কার্টুন সকাল' (7 AM), 'কার্টুন দুপুর' (1 PM) or 'কার্টুন সন্ধ্যা' (7 PM) - within 18 hours before the video.
    The newest one wins; a tall picture is the Reel / Short thumbnail. Returns {"l": wide path, "p": tall path}."""
    tok, chat = env("TELEGRAM_BOT_TOKEN"), env("TELEGRAM_CHAT_ID")
    out = {}
    if MOCK or not tok or not chat or env("OWNER_THUMBS") == "0" or slot_hour not in THUMB_WORDS_SLOT:
        return out
    try:
        r = requests.get(f"https://api.telegram.org/bot{tok}/getUpdates",
                         params={"allowed_updates": json.dumps(extras.TG_UPDATES)}, timeout=30).json()
    except Exception as e:
        log("  your Telegram thumbnail: could not read -", str(e)[:100])
        return out
    now = time.time()
    found = []
    for u in r.get("result") or []:
        m = u.get("message") or {}
        if str((m.get("chat") or {}).get("id")) != str(chat) or now - int(m.get("date") or 0) > 18 * 3600:
            continue
        cap = str(m.get("caption") or "").strip().lower()
        if not re.search(CARTOON_WORDS_RX, cap):
            continue                                   # (pictures for the horror bot are not ours)
        if slot_of_words(cap) != slot_hour:
            continue
        doc = m.get("document") or {}
        if m.get("photo"):
            fid = max(m["photo"], key=lambda p: p.get("width", 0) * p.get("height", 0))["file_id"]
        elif str(doc.get("mime_type", "")).startswith("image/"):
            fid = doc["file_id"]
        else:
            continue
        found.append((int(m.get("date") or 0), u.get("update_id"), fid))
    for _d, uid, fid in sorted(found):
        try:
            info = requests.get(f"https://api.telegram.org/bot{tok}/getFile", params={"file_id": fid}, timeout=30).json()
            fp = (info.get("result") or {}).get("file_path")
            data = requests.get(f"https://api.telegram.org/file/bot{tok}/{fp}", timeout=120).content
            path = os.path.join(WORK, f"owner_thumb_{uid}.jpg")
            with open(path, "wb") as f_:
                f_.write(data)
            with Image.open(path) as im_:
                o_ = "p" if im_.height > im_.width * 1.15 else "l"
                im_.convert("RGB").save(path, quality=93)
            out[o_] = path                             # (sorted by time: the newest wins)
        except Exception as e:
            log("  your Telegram thumbnail not downloaded:", str(e)[:100])
    if out:
        log(f"YOUR thumbnail from Telegram for the {slot_hour}:00 video: " + ", ".join(sorted(out)))
    return out


def write_tomorrow(history):
    """YOUR WISH (23 Nov 2026): at 11 PM (cron-job.org, Request body {"ref":"main","inputs":{"mode":"write"}}) the
    three stories of TOMORROW (7 AM, 1 PM, 7 PM) are written - each exactly as its own run would write it (that
    day's programme, series part, your Telegram story, the viewers' vote) - and saved in
    assets/cartoon_scripts.json. Nothing else: no voice, no video, no post. The video runs take them as they are."""
    global SLOT
    day = _write_day()
    log(f"=== WRITING RUN: the three stories of {day.isoformat()} - nothing is posted ===")
    hist2, done, notes = list(history), [], []
    for hh, mm, post in TRIGGERS:
        key = f"{day.isoformat()}@{post}"
        if load_script(key):
            log(f"  {post}:00 - already written")
            done.append(key)
            continue
        at = dt.datetime(day.year, day.month, day.day, hh, mm, tzinfo=extras.IST)
        try:
            SLOT = key
            CREATOR.pop("story", None)
            with pretend_now(at):
                lang = pick_language(hist2)
                got = write_story(hist2, lang, LANGS[lang], find_font(lang))
            save_script(key, got)
            done.append(key)
            t_ = str(got["story"].get("title", ""))
            notes.append(f"{post}:00 - {t_[:60]} ({got['category']})")
            try:                                     # 29 Nov 2026: the thumbnail prompt with OUR vector characters
                if env("ANIM_MODE") == "tvtoon" and env("THUMB_PROMPT") != "0":
                    from tvtoon import kidsbot as tvk_
                    ep_ = tvk_.plan(got["story"], got["category"])
                    ti_ = got["story"].get("thumbnail_image") or {}
                    ti_ = ti_ if isinstance(ti_, dict) else {"moment": str(ti_)}
                    hero_ = ti_.get("hero") or (ti_.get("characters") or [""])[0]
                    pr_ = tvk_.poster_prompt(ep_, hero_, ti_.get("second"), ti_.get("place", ""),
                                             ti_.get("moment") or ti_.get("action") or "")
                    word_ = {7: "সকাল", 13: "দুপুর", 19: "সন্ধ্যা"}.get(post, str(post))
                    if env("THUMB_DIRECTOR") != "0":     # (4 Dec 2026) this video's design + the TITLE on the picture
                        import thumb_director as TD
                        d_ = TD.design("cartoon", key, hours=(7, 13, 19))
                        pr_ = (re.sub(r"\s*No text, no letters, no logos, no watermark\.?", "", pr_).replace(
                            "clean composition with empty space at the top for a title", "clean composition")
                            + " " + TD.title_clause(d_, t_, False))
                    notes.append(f"🖼️ নিজে thumbnail বানাতে চাইলে এই prompt দিন (আমাদের কার্টুনের চরিত্রের মতোই হবে, "
                                 f"গল্পের নামও ছবিতে লেখা হবে), তারপর ছবিটা এখানে পাঠান, নিচে লিখুন: কার্টুন {word_}\n{pr_}\n")
            except Exception as e:
                log("  thumbnail prompt skipped:", str(e)[:100])
            log(f"  {post}:00 - written: {t_[:80]} ({got['category']})")
            hist2.append({"category": got["category"], "lang": got["lang"], "title": t_, "theme": got["theme"][1],
                          "shape": got["story"].get("_shape"),
                          "date": at.astimezone(dt.timezone.utc).isoformat(timespec="minutes")})
        except Exception as e:
            log(f"  {post}:00 - not written now ({str(e)[:200]}) - its own run writes it")
            notes.append(f"{post}:00 - লেখা যায়নি, ভিডিওর run নিজেই লিখবে")
    SLOT = None
    if not MOCK and notes:
        try:
            extras.telegram("📝 রাতের লেখা (কার্টুন):\n" + "\n".join(notes))
        except Exception:
            pass
    return done


def night_assets():
    """YOUR WISH (23 Nov 2026): at 2 AM (Request body {"ref":"main","inputs":{"mode":"assets"}}) ONLY the new
    characters of the night's three stories are made: the STORY SCOUT (tvtoon/prep.py) reads each story and finds
    every character the asset library does not have (with its details); the CHARACTER ASSET BUILDER makes each one
    as a permanent character, draws and checks it, and saves it in assets/tvtoon_library.json. The video runs take
    the characters from there. No voice, no video, nothing posted, no picture service."""
    import time as _t
    from tvtoon import prep as PRP
    day = _write_day()
    hours = float(env("PREP_HOURS") or 5)
    start = _t.time()
    log(f"=== CHARACTER ASSET RUN: the stories of {day.isoformat()} - nothing is posted ===")
    notes = []
    for hh, mm, post in TRIGGERS:
        key = f"{day.isoformat()}@{post}"
        got = load_script(key)
        if not got:
            log(f"  {post}:00 - no story written yet")
            continue
        left = hours - (_t.time() - start) / 3600.0
        if left < 0.05:
            break
        try:
            _p, rep = PRP.make_assets(got["story"], key, bot="kids", category=got.get("category", ""), hours=left, log=log)
            notes.append(f"{post}:00 - নতুন চরিত্র {len(rep['built'])}টা"
                         + (f" ({', '.join(b['name'] for b in rep['new'])})" if rep["new"] else ""))
        except Exception as e:
            log(f"  {key}: character assets failed ({str(e)[:200]}) - the video run casts as before")
    for fn in PRP.cleanup():
        log("  old report removed:", fn)
    if not MOCK and notes:
        try:
            extras.telegram("🎭 রাতের চরিত্র-তৈরি (কার্টুন):\n" + "\n".join(notes))
        except Exception:
            pass
    if not MOCK:
        try:                                          # owner 30 Nov 2026: the first assistant director's check
            import studio_crew as CRW
            slots_ = [{"name": {7: "সকাল ৭টা", 13: "দুপুর ১টা", 19: "সন্ধ্যা ৭টা"}.get(post, str(post)),
                       "story": (load_script(f"{day.isoformat()}@{post}") or {}).get("story")} for _h, _m, post in TRIGGERS]
            ad_lines, miss_ = CRW.first_ad(slots_, ASSETS, "কার্টুন", extras.tts_budget_left(TTS_USAGE), log=log)
            if miss_ and env("AD_WRITE_MISSING") != "0":           # a story is missing: the write run starts now
                repo, tok = env("GITHUB_REPOSITORY"), env("GH_DISPATCH_TOKEN")
                if repo and tok:
                    r_ = requests.post(f"https://api.github.com/repos/{repo}/actions/workflows/daily-story.yml/dispatches",
                                       headers={"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json"},
                                       json={"ref": "main", "inputs": {"mode": "write"}}, timeout=30)
                    ad_lines.append("• লেখার run শুরু করা হলো" if r_.status_code in (200, 204) else "• লেখার run শুরু করা গেল না")
            if ad_lines:
                extras.telegram("\n".join(ad_lines))
        except Exception as e:
            log("  1st AD skipped:", str(e)[:120])
    return notes


def write_story(history, lang, L, FONT):
    """the story of THIS slot (SLOT): today's kind of story, the series part, the viewers' vote, your own
    Telegram story, the trend, then the writers' team. Moved out of main() unchanged (23 Nov 2026) so the 11 PM
    run can write tomorrow's three stories ahead (write_tomorrow) and the video runs take them as they are."""
    global ART_STYLE
    theme = pick_theme(history)
    festival = None
    KAHANI, KAH = False, None
    try:                                             # (owner, 15 Dec 2026) the reference-script style, trending topics,
        import kahani_style as KS                    # no fixed subject categories any more (kahani_style.py)
        KAHANI = KS.on()
    except Exception as e:
        log("  kahani style not loaded:", str(e)[:100])
    NO_CAT = env("YT_MODEL") != "0" and not MOCK    # (owner, 19 Dec 2026) no old category / desk picks a subject
    fest = extras.festival_today("cartoon") if (not KAHANI or NO_CAT) else None   # big festivals stay
    if fest and not any(h.get("festival") == fest[0] and h.get("date") and
                        (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(h["date"])).total_seconds() < 20 * 3600
                        for h in history[-4:]):
        festival = fest[0]
        theme = ("divine" if fest[0] in DIVINE_FESTIVALS else "festival", fest[1])
        log(f"Festival special: {festival}")
    # ---- the weekly routine, the 7 PM serial, the viewers' vote (a festival always comes first)
    slot_hour = int(str(SLOT).split("@")[1]) if SLOT and "@" in str(SLOT) else None
    weekday = dt.datetime.now(extras.IST).weekday()
    part, total, prev, episode, voted = 0, 2, None, None, None
    SADHAK_PART = (SADHAK.next_part(history) if SADHAK is not None and SADHAK.SID in GOD_SERIES and slot_hour == 19
                   and env("SADHAK_SERIES") != "0" else None)
    if SADHAK_PART:                                  # (owner, 16 Dec 2026) every night the next part of Bamakhepa's life
        cat = SADHAK.SID
        episode = SADHAK_PART["n"]
        theme = (cat, SADHAK_PART["topic"])
        log(f"Sadhak Bamakhepa: part {episode} of {len(SADHAK.parts())} - {SADHAK_PART['title_bn']}")
    elif KAHANI:                                     # the day's trending topic in the reference script's style
        cat = "kahani"
        hint_ = ""
        if not MOCK:
            try:                                      # the owner's plain-word Telegram orders still count (as a hint)
                import autopilot as _AP
                day_iso = str(SLOT).split("@")[0] if SLOT and "@" in str(SLOT) else dt.datetime.now(extras.IST).date().isoformat()
                ods_ = _AP.orders_for(_AP.fetch_orders(ORDERS_URL), day_iso, slot_hour or 0, "cartoon", _AP.orders_used(ASSETS))
                if ods_:
                    ORDERS_NOW[:] = ods_
                    _AP.mark_used(ASSETS, ods_)
                    hint_ = "THE OWNER ASKED FOR THIS TODAY (follow it): " + "; ".join(o["what"] for o in ods_)
                    log(f"  your order(s) for this cartoon: {'; '.join(o['what'] for o in ods_)}")
            except Exception as e:
                log("  your orders not read:", str(e)[:100])
        mine = (extras.take_creator_story(os.path.join(HERE, "assets", "my_stories.json"), "cartoon")
                if slot_hour in (MORNING_HOUR, 19) else None)
        if mine:                                     # YOUR OWN story from Telegram is today's story
            theme = (cat, "the creator's own story")
            CREATOR["story"] = mine
            if re.search(r"[\u0980-\u09FF]", mine["text"]) and "bn" in LANGS:
                lang, L, FONT = "bn", LANGS["bn"], find_font("bn")
            elif re.search(r"[\u0900-\u097F]", mine["text"]) and "hi" in LANGS:
                lang, L, FONT = "hi", LANGS["hi"], find_font("hi")
            log(f"YOUR OWN STORY from Telegram is today's story ({len(mine['text'])} characters)")
        elif NO_CAT and festival:
            theme = (cat, f"a festival special for {festival}: {fest[1]} - a NEW story told the way TODAY'S MODEL "
                          "(the trending cartoon described below) tells its story")
        elif env("YT_MODEL") != "0" and not MOCK and env("GEMINI_API_KEY"):
            # (owner, 18-19 Dec 2026: "youtube theke golpo bar kore ... sei vabe sob banabe") the story comes from the
            # slot's trending YouTube model (yt_model.py, below) - not from a separate trend topic
            theme = (cat, "a NEW story modelled on TODAY'S MODEL (the trending cartoon described below)")
        else:
            key_ = env("GEMINI_API_KEY")
            sk_ = SLOT or f"{dt.datetime.now(extras.IST).date().isoformat()}@{dt.datetime.now(extras.IST).hour}"
            if key_ and not MOCK:
                try:
                    KAH = KS.pick(ASSETS, sk_, key_, gemini_models(key_)[:3], lang=L["name"], hint=hint_, log=log)
                except Exception as e:
                    log("  kahani topic skipped:", str(e)[:100])
            theme = (cat, KS.premise_text(KAH) or KS.fallback_premise())
        os.environ.setdefault("CARTOON_ANGLE", "0")  # (the old subject angles are gone too)
        log("Kahani style: " + (f"today's trend '{KAH.get('trend')}' -> {KAH.get('title')}" if KAH else theme[1][:120]))
    elif not festival and env("ROUTINE") != "0":
        if slot_hour == 13:                          # every noon: the Gopal Bhar TV cartoon (our animated series)
            cat = "gopal" if (env("GOPAL_DAILY") != "0" and (puppet_ready("gopal") or STYLE_3D)) else DAY_SPECIAL[weekday]
        elif slot_hour == MORNING_HOUR:
            cat = morning_cat()
        else:
            cat = EVENING_GRID[weekday]
        if not MOCK:
            try:                                      # owner 30 Nov 2026: his plain-word Telegram orders
                import autopilot as _AP
                day_iso = str(SLOT).split("@")[0] if SLOT and "@" in str(SLOT) else dt.datetime.now(extras.IST).date().isoformat()
                ods_ = _AP.orders_for(_AP.fetch_orders(ORDERS_URL), day_iso, slot_hour or 0, "cartoon", _AP.orders_used(ASSETS))
                for o_ in ods_:
                    w_ = str(o_.get("what", "")).lower()
                    hit_ = next((k for k in CATEGORIES if k in w_), None)
                    if hit_ and o_["kind"] == "topic":
                        cat = hit_
                if ods_:
                    ORDERS_NOW[:] = ods_
                    _AP.mark_used(ASSETS, ods_)
                    log(f"  your order(s) for this cartoon: {'; '.join(o['what'] for o in ods_)}")
            except Exception as e:
                log("  your orders not read:", str(e)[:100])
        if cat == "cnotun":                          # v80: one of our new cartoon series (they take turns)
            cat = pick_cartoon_series(history)
            log(f"Today's cartoon series: {CARTOON_SERIES[cat]['bn']}")
        prev = extras.series_get(NEXT_PART, cat)     # this category's story that continues today
        if prev:
            part = int(prev.get("done", 1)) + 1
            total = max(part, int(prev.get("total", 2)))
            theme = (prev["category"], prev["idea"])
            log(f"Category {cat}: part {part} of {total} of '{prev.get('title')}'")
        elif cat in EPIC:
            episode = 1 + sum(1 for h in history if h.get("category") == cat)
            theme = (cat, EPIC[cat][(episode - 1) % len(EPIC[cat])])
        else:
            theme = (cat, random.choice(CATEGORIES[cat]))
            mine = (extras.take_creator_story(os.path.join(HERE, "assets", "my_stories.json"), "cartoon")
                    if slot_hour in (MORNING_HOUR, 19) and cat not in MYTH and cat != "gopal" else None)
            if mine:                                 # YOUR OWN story from Telegram is today's story
                theme = (cat, "the creator's own story")
                CREATOR["story"] = mine
                if re.search(r"[\u0980-\u09FF]", mine["text"]) and "bn" in LANGS:
                    lang, L, FONT = "bn", LANGS["bn"], find_font("bn")   # a Bengali story is told in Bengali
                elif re.search(r"[\u0900-\u097F]", mine["text"]) and "hi" in LANGS:
                    lang, L, FONT = "hi", LANGS["hi"], find_font("hi")
                log(f"YOUR OWN STORY from Telegram is today's story ({len(mine['text'])} characters)")
            # TREND STORY (v79: EVERY story): built on what families watch MOST on YouTube this week in exactly this
            # kind of story (YouTube search of the category, sorted by views) - our own new story, never a copy
            if (not mine and cat not in MYTH and cat not in ("divine", "festival") and env("TREND_STORY") != "0"
                    and not MOCK):
                try:
                    tr_ = extras.trending_topics("cartoon", lang, os.path.join(HERE, "assets"), cat)
                except Exception as e:
                    tr_ = []
                    log("  trend story skipped:", str(e)[:100])
                done_ = {str(h.get("idea", "")).strip() for h in history} | {str(h.get("theme", "")).strip() for h in history}
                tr_ = [x for x in tr_ if x.strip() and not any(d.startswith(x.strip()) for d in done_ if d)]
                if tr_:
                    theme = (cat, tr_[0].strip() + " (told as a " + cat + " story for children)")
                    log(f"TREND STORY ({cat}) - what families watch most on YouTube this week: {tr_[0][:120]}")
            if slot_hour == 19 and not mine:
                win, n_votes = vote_winner(history)  # yesterday's 1 PM vote chose between two of today's stories
                if win and win[0] == cat:
                    theme, voted = win, n_votes
                    log(f"This story was chosen by the viewers: {win[1]}")
            if cat in SERIES_CATS and not mine and random.random() < float(env("SERIES_CHANCE") or 0.5):
                part = 1                             # a big story: the next part comes on this category's next day
        log(f"Weekly programme: {slot_hour}:00 - {cat}" + (f" episode {episode}" if episode else "")
            + (f" | part {part}" if part else ""))
    if env("FORCE_CATEGORY") in CATEGORIES:          # manual run: this kind of story
        theme = (env("FORCE_CATEGORY"), random.choice(CATEGORIES[env("FORCE_CATEGORY")]))
    category = theme[0]
    YT_KIDS[0] = category
    if category in MYTH:
        ART_STYLE = MYTH_STYLE                       # reverent devotional look for the epics and the Gita
    log(f"Language: {L['name']} | Story type: {theme[0]} / {theme[1]}" + (f" | SERIES part {part}" if part else ""))

    extra = ""
    wx = extras.weather_now(lang) if not MOCK else None
    if wx and any(k in wx for k in ("rain", "drizzle", "thunder", "fog", "cold")) and category not in ("divine", "panchatantra"):
        extra = f"\nTODAY'S WEATHER: {wx}. If it fits, let the story happen in this weather (cosy, not scary).\n"
        log("Weather:", wx)
    YT_KIDS[0] = category                            # (who the video is for decides the viewer-name feature too)
    vnames = viewer_names(history) if (category not in MYTH and part < 2 and env("VIEWER_NAMES") != "0"
                                       and not puppet_ready(category) and not made_for_kids()) else []
    if vnames:
        extra += (f"\nOUR VIEWERS IN THE STORY: give 1-2 friendly side characters these first names of real viewers "
                  f"(kind, positive roles only): {', '.join(vnames)}.\n")
        log("Viewer names in the story:", ", ".join(vnames))
    tr = []
    if not MOCK:
        try:                                         # ride what families are watching this week (+ hashtags, search words)
            tr = extras.trending_topics("cartoon", lang, os.path.join(HERE, "assets"), category)
        except Exception:
            tr = []
    if not MOCK:
        try:                                         # title + thumbnail words in this week's winning style
            extra += extras.trend_style_rule("cartoon", lang, os.path.join(HERE, "assets"))
            extra += extras.coach_rule(extras.coach_load(os.path.join(HERE, "assets", "coach.json")), "cartoon")
        except Exception:
            pass
        try:                                         # owner 29 Nov: what our own numbers taught us
            if env("DOCTOR") != "0":
                import doctor
                extra += doctor.rule(os.path.join(HERE, "assets", "coach.json"))
            if env("BRAIN") != "0":                  # owner 30 Nov: the long memory
                import brain
                extra += brain.rule(os.path.join(HERE, "assets"), tuple(tr or ()))
            import channel_plus                      # owner 30 Nov: the season now, the viewers' wishes
            extra += channel_plus.season_rule()
            if ORDERS_NOW:
                import autopilot as _AP
                extra += _AP.order_rule(ORDERS_NOW)
            import studio_house as SH                # owner 30 Nov: the production house's writers' room
            key_ = env("GEMINI_API_KEY")
            if part < 2 and not NO_CAT:
                extra += SH.pitch_room(ASSETS, f"{category}: {theme}", "family cartoon story (all ages)",
                                       LANGS[lang]["name"], key_, extras.helper_models(key_) if key_ else [], log=log)
            if category not in MYTH:
                extra += SH.season_rule(ASSETS, "family cartoon channel", LANGS[lang]["name"], key_,
                                        extras.helper_models(key_) if key_ else [], log=log)
                extra += SH.COSTUME_RULE
                if dt.datetime.now(extras.IST).weekday() == 4:
                    extra += SH.LYRIC_RULE
            extra += SH.ACTION_RULE + SH.house_rules_text(ASSETS) + SH.policy_rules_text(ASSETS) + SH.fans_rule(ASSETS)
            if part < 2 and category not in MYTH and not NO_CAT:
                extra += channel_plus.viewer_idea_rule(os.path.join(HERE, "assets"), lang)
        except Exception:
            pass
    if part < 2 and category not in MYTH and not NO_CAT:   # (5 Dec 2026) every episode its own shape
        try:
            import story_variety as SV
            b_ = SV.brief("cartoon", SLOT or f"{dt.datetime.now(extras.IST).date().isoformat()}@{dt.datetime.now(extras.IST).hour}",
                          (7, 13, 19))
            if b_:
                extra += "\n" + b_
                log("  episode shape: " + b_[b_.find(":") + 1:][:160])
        except Exception as e:
            log("  story variety skipped:", str(e)[:100])
    if part < 2 and category != "bamakhepa":         # (owner, 6 Dec 2026, strict) the craft school + one web story a day
        try:
            import craft_school as CS
            cpath_ = os.path.join(HERE, "assets", "craft_skills.json")
            sk_ = SLOT or f"{dt.datetime.now(extras.IST).date().isoformat()}@{dt.datetime.now(extras.IST).hour}"
            key_ = env("GEMINI_API_KEY")
            if CS.on() and key_ and not MOCK:
                CS.learn_today(cpath_, key_, gemini_models(key_)[:3], what="Bengali children's cartoon stories",
                               log=log, bot="cartoon", history=history)
            cr_ = CS.rule(cpath_, sk_)
            if cr_:
                extra += cr_
                log("  craft school: this episode is built with - " + "; ".join(
                    ln_.split("] ", 1)[-1].split(":", 1)[0] for ln_ in cr_.splitlines() if ln_.startswith("* [")))
            if key_ and not MOCK and str(sk_).endswith("@19") and category not in MYTH and not KAHANI:
                extra += CS.web_seed(cpath_, "cartoon", key_, gemini_models(key_)[:3], sk_, log=log)
        except Exception as e:
            log("  craft school skipped:", str(e)[:100])
    TREND_BP, TS_, YTM_REC = None, None, None
    if part < 2 and not CREATOR.get("story") and not MOCK and category != "bamakhepa":
        try:                                         # (owner, 18 Dec 2026) every cartoon modelled on the most watched
            import yt_model as _YTM                  # story cartoon of the week + its character sheet (yt_model.py)
            key_ = env("GEMINI_API_KEY")
            if _YTM.on() and key_:
                import brain as _brv
                _vf = lambda vid, p_: _brv.gemini_any(      # (19 Dec 2026) every key in turn
                    [{"fileData": {"fileUri": f"https://www.youtube.com/watch?v={vid}"},
                      "videoMetadata": {"startOffset": "0s", "endOffset": f"{int(env('YT_WATCH_SEC') or 1500)}s"}},
                     {"text": p_}], log, video=True, models_fn=lambda k_: extras.helper_models(k_)[:3])
                sk_ = SLOT or f"{dt.datetime.now(extras.IST).date().isoformat()}@{dt.datetime.now(extras.IST).hour}"
                YTM_REC = _YTM.model_for(os.path.join(HERE, "assets"), "cartoon", sk_, _vf, log=log)
                if YTM_REC:
                    extra += _YTM.rule(YTM_REC, "cartoon")
                    extra += ("\nCOLOURFUL: a bright, colourful cartoon world - vivid clothes, sunny or warmly lit places, "
                              "cheerful colours in every scene (night scenes lit warm and readable).\n")
        except Exception as e:
            log("  youtube model skipped:", str(e)[:120])
    if part < 2 and not CREATOR.get("story") and env("TREND_STUDIO") != "0" and not MOCK and category != "bamakhepa" \
            and not YTM_REC:
        # (owner, 14 Dec 2026: "Youtube, facebook theke trending story bar kore sei onusare video banaben") the
        # episode is modelled on a much-watched Bengali cartoon of this week, studied by watching it (trend_studio.py)
        try:
            import trend_studio as TS_
            key_ = env("GEMINI_API_KEY")
            if KAHANI:                               # study a much-watched story cartoon LIKE the reference
                TS_.QUERIES = list(KS.QUERIES)
            if TS_.on() and key_:
                sk_ = SLOT or f"{dt.datetime.now(extras.IST).date().isoformat()}@{dt.datetime.now(extras.IST).hour}"
                TREND_BP = TS_.pick(os.path.join(HERE, "assets"), sk_, key_, gemini_models(key_)[:3], log)
                fixed_ = category in MYTH or category in globals().get("EPIC", ()) or \
                    category in globals().get("PUPPET_SERIES", ()) or KAHANI   # (kahani: its structure is fixed)
                extra += TS_.rule(TREND_BP, myth=fixed_)
        except Exception as e:
            log("  trend studio skipped:", str(e)[:120])
    if tr and category not in MYTH and category != "gopal" and part < 2:
            extra += ("\nTRENDING THIS WEEK (Indian families are watching these - if one fits today's kind of story, "
                      "build on it): " + " | ".join(tr) + "\n")
    if not MOCK:
        try:                                         # what worked on our own page, and what viewers asked for
            extra += extras.lessons_rule(extras.learn_lessons(history, "cartoon", lang, os.path.join(HERE, "assets")))
        except Exception as e:
            log("  lessons skipped:", str(e)[:100])
    if category == "bamakhepa":                      # (owner, 16 Dec 2026) the saved life only: no trend / season /
        extra = ""                                   # song / viewer-wish / lesson rules that could add anything
    if KAHANI and category == "kahani" and not YTM_REC:      # (the YouTube model gives its own structure)
        extra += KS.style_rule(KS.premise_text(KAH) if KAH else None)
    vote_ideas = None
    if slot_hour == 13 and env("VOTE") != "0" and not KAHANI:      # viewers choose tomorrow evening's story
        tcat = EVENING_GRID[(weekday + 1) % 7]
        if tcat in EPIC or tcat == "cnotun":         # an epic goes in its order / a series has its own - no vote then
            tcat = None
        if tcat:
            i1, i2 = random.sample(CATEGORIES[tcat], 2)
            vote_ideas = [[tcat, i1], [tcat, i2]]
            extra += (f"\nAlso add the JSON key \"vote_labels\": two short catchy {L['name']} labels (2-5 words each) "
                      f"for these two story ideas for tomorrow: 1) {vote_ideas[0][1]} 2) {vote_ideas[1][1]}.\n")
    if CREATOR.get("story"):
        extra += ("\nTHE CREATOR'S OWN STORY - written by our page's creator. THIS is today's story; build the whole "
                  f"video on it:\n<<<{CREATOR['story']['text']}>>>\nKeep its people, places, events, their ORDER and its "
                  "ending exactly as the creator wrote them; turn it into our lively cartoon with dialogue, the "
                  "narrator, sounds and fun small moments - never new main events or a different ending. Keep it "
                  "child-friendly. If something is unclear or missing, fill it in the creator's own spirit.\n")
    story = team_story(lang, theme, history, extra_rules=extra, part=part, prev=prev, total=total)   # v118: the team
    if YTM_REC:                                      # (18 Dec 2026) never a copy of the model video's plot
        try:
            import yt_model as _YTM
            import brain as _brv
            key_ = env("GEMINI_API_KEY")
            _close, _why = _YTM.too_close(YTM_REC, story, lambda p_: _brv._gemini([{"text": p_}], key_,
                                                                                    extras.helper_models(key_)[:3], log), log=log)
            if _close:
                story = team_story(lang, theme, history, extra_rules=extra + (
                    "\nORIGINALITY - THE LAST DRAFT COPIED THE MODEL VIDEO (" + _why + "). Keep the same KIND of story "
                    "and characters, but invent a completely NEW chain of events, new names, new lines and a new title.\n"),
                    part=part, prev=prev, total=total)
            story["_yt_model"] = {k: YTM_REC.get(k) for k in ("id", "title", "views")}
            story["_yt_sheet"] = _YTM.sheet_looks(YTM_REC)
            story["_yt_board"] = _YTM.board_text(YTM_REC)
        except Exception as e:
            log("  youtube model check skipped:", str(e)[:120])
    if TREND_BP and TS_ is not None:                 # the originality guard: the trend's KIND, never its plot
        try:
            key_ = env("GEMINI_API_KEY")
            bad_, why_ = TS_.too_close(story, TREND_BP, key_, gemini_models(key_)[:3], log)
            if bad_:
                log("  trend studio: the story came too close to the trending video (" + why_ + ") - written again")
                story = team_story(lang, theme, history, extra_rules=extra + (
                    "\nORIGINALITY - THE LAST DRAFT COPIED THE TRENDING VIDEO (" + why_ + "). Keep the same KIND of "
                    "story and characters, but invent a completely NEW chain of events, new names, new lines and a new "
                    "title.\n"), part=part, prev=prev, total=total)
            story["_trend"] = {"src": TREND_BP.get("_src"), "animation": TS_.anim_note(TREND_BP)}
        except Exception as e:
            log("  trend originality check skipped:", str(e)[:120])
    if not TEAM.get("ok"):                           # (the team's editor already read it all - no patching after)
        try:                                         # v100: every line follows the one before (no jumps)
            extras.line_flow_fix(story, L["name"], kind="cartoon", inserts=category not in PUPPET_SERIES)
        except Exception as e:
            log("  line-by-line check skipped:", str(e)[:100])
    if (CREATOR.get("story") or {}).get("true"):         # 'সত্য ঘটনা অবলম্বনে' everywhere
        extras.mark_true_story(story, lang)
    if part == 1:
        try:
            total = min(3, max(2, int(str(story.get("total_parts") or 2)[:1])))
        except ValueError:
            total = 2
    continues = bool(part) and part < total
    series_id = (prev or {}).get("series_id") if part >= 2 else (
        dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes") if part == 1 else None)
    if part >= 2:                                    # same people and place as part 1
        story["characters"], story["setting"] = prev["characters"], prev["setting"]
    if category in MYTH:                             # the holy characters always look the same, as tradition shows
        for c in story.get("characters", []):
            k = MYTH_ALIASES.get(str(c.get("name", "")).lower().strip(), str(c.get("name", "")).lower().strip())
            if k in MYTH_LOOKS:
                c["look"] = MYTH_LOOKS[k]
        story["mithu_intro"] = story["mithu_outro"] = ""   # no parrot jokes in the holy stories
    return {"lang": lang, "category": category, "continues": continues, "episode": episode, "festival": festival, "part": part, "prev": prev, "series_id": series_id, "slot_hour": slot_hour, "story": story, "theme": theme, "total": total, "vnames": vnames, "vote_ideas": vote_ideas, "voted": voted, "weekday": weekday, "creator": dict(CREATOR)}


KNOWN_MODES = {"", "auto", "story", "write", "assets", "amavasya", "compilation", "live", "tvtoon_demo", "rig_demo",
               "rig_art", "painted_demo"}


def main():
    if env("MODE") not in KNOWN_MODES:
        # (18 Dec 2026) a mode this code does not know is NEVER run as a normal posting run
        log(f"UNKNOWN MODE '{env('MODE')}' - this code does not know it; nothing is made, nothing is posted")
        return
    if env("MODE") == "tvtoon_demo":                 # (14 Dec 2026) the upgraded vector cartoon (nothing posted)
        import tvtoon_demo
        return tvtoon_demo.main()
    if env("MODE") == "rig_demo":                    # (14 Dec 2026) the painted puppet rig acting a scene (nothing posted)
        import rig_demo
        return rig_demo.main()
    if env("MODE") == "rig_art":                     # (14 Dec 2026) the puppet rig's model sheets (nothing posted)
        import rig_art
        return rig_art.main()
    if env("MODE") == "painted_demo":                # (14 Dec 2026) the owner's demo of the painted 2D cartoon
        import painted_demo
        return painted_demo.main()
    global FONT
    pass
    shutil.rmtree(WORK, ignore_errors=True)
    os.makedirs(WORK)
    history = load_history()
    if not MOCK and not DRY_RUN:
        try:
            changed = extras.flush_pending(history)    # comments of earlier videos that are live now
            changed = extras.reply_fans(history, env("LANGUAGE") or "bn", kind="cartoon") or changed   # answer the fans
            if changed:
                save_history(history)
        except Exception as e:
            log("  earlier comments skipped:", str(e)[:120])
    if not MOCK and not DRY_RUN and env("MY_STORIES") != "0":
        try:                                         # every run collects the stories you sent on Telegram
            extras.creator_inbox(MY_STORIES, "cartoon", bot_status)   # (Telegram keeps a message 24 h) + commands
        except Exception as e:
            log("  Telegram stories not read:", str(e)[:120])
        try:
            owner_voice_inbox()                      # 29 Nov 2026: your own short voice greetings for the cartoon
        except Exception as e:
            log("  your voice clips skipped:", str(e)[:120])
    if not MOCK and not DRY_RUN:
        for fn_, nm_ in ((cartoon_watchdog, "missed-video check"), (cartoon_followers, "follower count")):
            try:                                     # v109
                fn_(history)
            except Exception as e:
                log(f"  {nm_} skipped:", str(e)[:120])
    if not MOCK and not DRY_RUN:
        try:                                         # v76: YouTube replies, fan channel, milestones
            growth_start(history)
        except Exception as e:
            log("  growth start skipped:", str(e)[:150])
    if env("MODE") == "live":
        return weekly_live(history)
    if env("MODE") == "write":                       # 23 Nov 2026: 11 PM - tomorrow's three stories, written + saved
        return write_tomorrow(history)
    if env("MODE") == "assets":                      # 2 AM - ONLY the new characters of those stories
        return night_assets()
    if not MOCK:
        try:                                          # owner 30 Nov 2026: 'kartun bondho' / 'kartun chalu' in plain words
            import autopilot as _AP
            used_ = _AP.orders_used(ASSETS)
            pr_ = [o for o in _AP.fetch_orders(ORDERS_URL) if o.get("bot") == "cartoon"
                   and o.get("kind") in ("pause", "resume") and o.get("at") not in used_]
            if pr_:
                d_ = extras._jl(MY_STORIES, {})
                d_ = d_ if isinstance(d_, dict) else {}
                last_ = pr_[-1]
                d_["paused"] = ({"until": "forever", "since": last_["at"]} if last_["kind"] == "pause" else None)
                extras._js(MY_STORIES, d_)
                _AP.mark_used(ASSETS, pr_)
                log(f"  your plain-word order: cartoon {'paused' if last_['kind'] == 'pause' else 'running again'}")
        except Exception as e:
            log("  plain-word pause not read:", str(e)[:100])
    if extras.bot_paused(MY_STORIES) and not MOCK:
        log("PAUSED from Telegram ('বন্ধ') - no video this time. Send 'চালু' to start again.")
        return
    global SLOT
    SLOT = None if env("MODE") in ("amavasya", "compilation") else extras.current_slot(TRIGGERS)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}@\d{1,2}", env("FORCE_SLOT") or ""):
        SLOT = env("FORCE_SLOT")                     # (30 Nov 2026: the morning run starts the 1 PM run for its slot)
        log(f"This run is for the slot {SLOT} (started by the morning run)")
    try:                                             # (29 Nov 2026: the workflow reads it - the morning run starts 1 PM's)
        with open(os.path.join(HERE, "run_slot.txt"), "w") as f_:
            f_.write(str(SLOT or ""))
    except Exception:
        pass
    extras.plan_publish(SLOT)
    try:                                             # (owner, 14 Dec 2026) the last film's faults are cured now
        import video_review as _VRn
        _VRn.apply_next("children's cartoon", log)
        import target_gap as _TG0                     # (26 Dec 2026) the trending target video's lessons
        _TG0.apply_next("cartoon", log)
    except Exception as e:
        log("  lessons from the last film skipped:", str(e)[:100])
    if env("MODE") == "compilation":
        return make_compilation(history)
    # automatic runs (GitHub's clock or the cron-job.org clock) must not post twice for one time slot
    if (env("EVENT") == "schedule" or env("MODE") == "auto") and (extras.slot_done(history, SLOT) or (not SLOT and recently_posted(history, hours=2))):
        log("A video for this time slot was already posted - this backup run has nothing to do.")
        # 29 Nov 2026: cron-job.org no longer sends the 11 PM 'write' and 2 AM 'assets' jobs, and GitHub's own clock
        # started them 5-8 hours late. The evening's second (backup) run - 5 PM India time, after the 7 PM video is
        # ready - writes tomorrow's three stories and makes their new characters instead of doing nothing.
        now_ = dt.datetime.now(extras.IST)
        if env("CHAIN_NIGHT") != "0" and SLOT and SLOT.endswith("@19") and 16 <= now_.hour <= 23:
            log("  ... so tomorrow's three stories are written now, then their new characters")
            try:
                write_tomorrow(history)
            except Exception as e:
                log("  writing tomorrow's stories failed:", str(e)[:200])
            try:
                night_assets()
            except Exception as e:
                log("  night assets failed:", str(e)[:200])
        return
    if not MOCK:
        try:
            extras.refresh_stats(history)            # learn which kinds of stories people liked
            if extras.yt_title_test(history, thumb_dir=THUMB_B):   # a weak video gets its 2nd thumbnail (once)
                save_history(history)
        except Exception as e:
            log("  stats skipped:", str(e)[:150])
    lang = pick_language(history)
    L = LANGS[lang]
    FONT = find_font(lang)
    shout_names, shout_ids = [], []
    lastp = extras.last_post(history, key="quiz")
    if lastp and not MOCK and lastp.get("facebook"):
        try:
            qa = lastp["quiz"]
            shout_names, shout_ids = extras.winners(extras.post_comments(lastp.get("facebook")),
                                                    words=(qa.get("text", ""),), label=qa.get("label"))
            log(f"Right quiz answers last time: {len(shout_names)}")
        except Exception as e:
            log("  quiz-answer check skipped:", str(e)[:120])
    got = load_script(SLOT) if env("MODE") != "write" else None   # written at 11 PM (write_tomorrow)?
    if got:
        log(f"The story was written at night: '{str(got['story'].get('title', ''))[:80]}' ({got['category']})")
    else:
        got = write_story(history, lang, L, FONT)
    (lang, category, continues, episode, festival, part, prev, series_id, slot_hour, story, theme, total, vnames,
     vote_ideas, voted, weekday) = (got[k] for k in ("lang", "category", "continues", "episode", "festival", "part", "prev", "series_id", "slot_hour", "story", "theme", "total", "vnames", "vote_ideas", "voted", "weekday"))
    theme = tuple(theme)
    CREATOR.update(got.get("creator") or {})
    L = LANGS[lang]
    FONT = find_font(lang)
    YT_KIDS[0] = category
    global ART_STYLE
    if category in MYTH:
        ART_STYLE = MYTH_STYLE
    title = story["title"].strip()[:85]
    if episode or part:                              # v118: the writer's own 'পর্ব 2' / '| রামায়ণ পর্ব ২' out - added once below
        title = re.sub(r"\s*[|:,-]?\s*(?:[\u0980-\u09FF\w]+\s+)?(?:পর্ব|भाग|एपिसोड|episode)\s*[0-9০-৯]+\s*[|:,-]?\s*", " ",
                       title, flags=re.I).strip(" |:-,") or title
        sname_ = L["series_titles"].get(category, "")
        if sname_ and title.startswith(sname_):
            title = title[len(sname_):].strip(" |:-,") or title
    if story.get("true_label"):
        title = extras.true_title(title, lang)
    if episode:
        title = f"{L['episode'].format(name=L['series_titles'].get(category, ''), n=episode)}: {title}"[:95]
    if part:
        title = f"{title} | {L['part'].format(n=part)}"[:95]
    if lang == "bn":                                 # Bengali titles: Bengali digits (পর্ব ২, not পর্ব 2)
        title = title.translate(str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯"))
    log("Title:", title)
    try:                                             # v118: how the hard words are said (the voice gets them)
        pron_guide(story, lang)
    except Exception as e:
        log("  pronunciation guide skipped:", str(e)[:100])
    if story.get("sources") and category in MYTH:    # the gods' series: where the episode comes from
        story["description"] = (str(story.get("description") or "").rstrip() + "\n\n📖 " +
                                ("এই পর্বের কাহিনি শাস্ত্র ও প্রচলিত কথা অনুযায়ী - সূত্র:" if lang == "bn" else
                                 "इस भाग की कथा शास्त्रों के अनुसार - स्रोत:") + "\n" +
                                "\n".join(f"• {x.get('title', '')} {x['url']}".strip() for x in story["sources"][:4]))
    try:
        team_report(story, title)
    except Exception as e:
        log("  team report skipped:", str(e)[:100])
    with open(os.path.join(WORK, "story.json"), "w", encoding="utf-8") as f:
        json.dump(story, f, ensure_ascii=False, indent=1)

    cast = Cast(story)
    voices = Voices(lang, cast)
    for c in cast.chars.values():
        log(f"  {c['name']} ({c['gender']}, {c['age']}, {c['kind']}) -> Gemini voice {gemini_persona(voices, c['name'])[0]}")
    seed = random.randint(1, 1_000_000)
    try:                                    # (owner, 20 Dec 2026) the picture goes where the narration goes: a scene
        if env("STORY_SPLIT") != "0":       # is cut where its narration moves the people to another place
            from tvtoon import story as _TSPL
            story = _TSPL.split_story(story, log=log)
    except Exception as e:
        log("  place split skipped:", str(e)[:100])
    scenes = story["scenes"][:24]          # never cut the story short

    pup = puppet_ready(category) if env("ANIM_MODE") != "painted" else None   # (13 Dec 2026) painted: no puppets
    rig = RigMap(story, pup) if pup else None
    pups = [puppet_scene(s, rig) if rig else None for s in scenes]
    for p in pups:
        if p:
            p["rig"] = rig
    if pup:
        log(f"Our own cartoon characters act {sum(1 for p in pups if p)} of {len(scenes)} scenes"
            + (f" (no animated character for: {', '.join(sorted(PUPPET_MISS))[:200]})" if PUPPET_MISS else ""))
    elif category in PUPPET_SERIES:
        log(f"  our animated characters are not available for {category} - check the 'characters' folder")
    tv_ep = None
    if env("ANIM_MODE") == "tvtoon":                 # 23 Nov 2026: every story scene is the new TV cartoon (tvtoon/)
        try:
            from tvtoon import kidsbot as tvk
            tv_ep = tvk.plan(story, category)
            try:                                     # (owner, 18 Dec 2026: the boy Bama drawn as the tallest)
                from tvtoon import logic as _LGa         # every character at the size of his age in this story
                _LGa.fit_ages(tv_ep, story, log=log)
            except Exception as e_:
                log("  age check skipped:", str(e_)[:120])
            try:                                     # (owner, 18 Dec 2026) nothing ever shown twice (tvtoon/unique.py)
                from tvtoon import unique as _UQ
                _UQ.apply_ep(tv_ep, SLOT or "", log=log)
            except Exception as e_:
                log("  never-twice skipped:", str(e_)[:120])
            TVEP[0] = tv_ep
            pups = [None] * len(scenes)               # (the old puppets stay only as the fallback for Lumi Didi)
            log(f"Cartoon (tvtoon): {len(tv_ep['scenes'])} scenes, cast " +
                ", ".join(f"{k}={v['actor']}" for k, v in tv_ep.get("cast", {}).items()))
        except Exception as e:
            log("  cartoon plan failed - the pictures are made as before:", str(e)[:200])
            tv_ep = None
    log("Cast reference picture")
    if tv_ep:
        log("  not needed - the cartoon draws every character itself")
    elif pups and all(pups):
        log("  not needed - every scene uses our ready-made characters")
    elif not make_cast_sheet(cast, os.path.join(WORK, "cast.jpg"), seed):
        log("  no cast picture - using text descriptions only")
    cast.chars["mithu"] = dict(MITHU)
    voices = Voices(lang, cast)

    # one picture per spoken line (a new "camera shot" every few seconds), within the free budget
    budget = int(env("MAX_IMAGES") or 30)          # 3 videos a day must fit the free picture limit
    scene_lines = [[ln for ln in (s.get("lines") or []) if str(ln.get("text", "")).strip()] for s in scenes]
    total_lines = sum(len(x) for x in scene_lines) or 1
    imgs, shots_per_scene, last_ok, count = [], [], None, 0
    painted = {}                                     # 26 Nov 2026: one painted set per place of the story
    for i, (s, lines) in enumerate(zip(scenes, scene_lines)):
        if tv_ep:                                    # the cartoon's own picture of the scene (no picture service)
            try:                                     # (5 Dec 2026) the scene's nature sets the wind: hair, cloth,
                nat_ = s.get("nature") if isinstance(s.get("nature"), dict) else {}   # leaves and water move with it
                w_ = {"calm": 0.2, "breeze": 0.6, "strong": 1.0, "storm": 1.35}.get(str(nat_.get("wind", "")).strip().lower())
                if w_ is None and str(nat_.get("weather", "")).lower() in ("storm",):
                    w_ = 1.35
                if w_ is not None:
                    tv_ep["scenes"][min(i, len(tv_ep["scenes"]) - 1)].setdefault("world", {})["_wind"] = w_
            except Exception:
                pass
            try:
                paint_set(tv_ep, i, s, story, painted, seed)
            except Exception as e:
                log(f"  painted set of scene {i + 1} skipped ({str(e)[:120]}) - our own drawn place is used")
            try:
                p_ = tvk.still(tv_ep, i, os.path.join(WORK, f"tv_still_{i:02d}.jpg"), W, H)
                shots_per_scene.append([p_] * max(1, len(lines)))
                imgs.append(p_)
                last_ok = p_
                continue
            except Exception as e:
                log(f"  cartoon picture of scene {i + 1} failed ({str(e)[:120]}) - a picture is made as before")
        pz = pups[i]
        if pz:                                       # TV-style scene: only an empty set picture is needed
            bg = get_set(pz.get("set"), pz.get("place") or s.get("place", ""), seed)
            if bg:
                pz["bg"] = bg
                shots_per_scene.append([bg] * max(1, len(lines)))
                imgs.append(bg)
                last_ok = bg
                continue
            pups[i] = None
        want = max(1, min(len(lines), round(len(lines) * budget / total_lines))) if lines else 1
        groups = [lines[round(g * len(lines) / want):round((g + 1) * len(lines) / want)] for g in range(want)] or [[]]
        scene_shots = []
        for g, grp in enumerate(groups):
            count += 1
            p = os.path.join(WORK, f"shot_{i:02d}_{g:02d}.jpg")
            first = grp[0] if grp else {}
            pic = first.get("image") if isinstance(first.get("image"), dict) else {}
            action = pic.get("prompt") or first.get("shot") or s.get("action", "")
            names = pic.get("characters") if isinstance(pic.get("characters"), list) else s.get("characters")
            people = [x for x in (pic.get("people") or []) if isinstance(x, dict) and x.get("name")]
            if people:                                   # exact poses first: the picture model follows them best
                side_ = lambda x: (0 if "left" in str(x.get("where", "")).lower() else
                                   2 if "right" in str(x.get("where", "")).lower() else 1)
                people = sorted(people, key=side_)       # left -> right, same order as the positions below
                n_ = len(people)
                desc = "; ".join(
                    f"{x['name']} is {x.get('pose', '')} {x.get('where', '')}, {x.get('doing', '')}, face: {x.get('feeling', '')}"
                    for x in people[:4])
                action = (f"EXACTLY {n_} {'character' if n_ == 1 else 'characters'} in the picture, no one else, nobody "
                          f"appears twice. {desc}. {action}")
                names = [x["name"] for x in people]
                pic["characters"] = names                 # used later to know who stands where
            log(f"Picture {count} (scene {i + 1}, shot {g + 1}/{len(groups)})")
            walking = bool(WALK_RE.search(f"{action} {first.get('en', '')}".lower())) and len(WALK_PAIRS) < int(
                env("MAX_WALKS") or 2)
            if walking:
                action = (f"{action}. Full body, side view, walking, mid-stride with the LEFT leg forward and the "
                          "right arm forward, feet visible")
            if make_image(cast, action, s.get("place", ""), names, p, seed):
                last_ok = p
                if walking:                              # the same moment with the other foot forward
                    pb = p.replace(".jpg", "_b.jpg")
                    act_b = action.replace("LEFT leg forward and the right arm", "RIGHT leg forward and the left arm")
                    log("  second walking picture (other foot)")
                    if make_image(cast, act_b, s.get("place", ""), names, pb, seed):
                        WALK_PAIRS[p] = pb
                        pg = p.replace(".jpg", "_bg.jpg")
                        log("  empty background for the walk")
                        if make_image(cast, f"{s.get('place', '')}. Empty place, nobody in the picture, wide shot",
                                      s.get("place", ""), [], pg, seed):
                            WALK_BG[p] = pg
            elif scene_shots:
                p = scene_shots[-1]                      # reuse; the camera move makes it look different
            elif last_ok:
                p = last_ok
            else:
                p = None
            scene_shots += [p] * max(1, len(grp))
        shots_per_scene.append(scene_shots)
        imgs.append(next((x for x in scene_shots if x), None))
    first_ok = next((p for p in imgs if p), None)
    if not first_ok:
        if CF_QUOTA_OUT:
            extras.telegram("⚠️ Little Lumi: today's free picture limit is used up - this video was skipped. "
                            "It resets at 5:30 AM India time.")
            log("STOPPED: today's free Cloudflare picture limit is used up on every account. "
                "Nothing was posted. It resets every day at 5:30 AM India time; the next run will work.")
            sys.exit(0)
        raise RuntimeError("No pictures could be made (check CF_ACCOUNT_ID / CF_API_TOKEN).")
    imgs = [p or first_ok for p in imgs]
    shots_per_scene = [[x or imgs[i] for x in sh] for i, sh in enumerate(shots_per_scene)]
    if category == "learn" and lang == "bn" and env("LETTER_CARD") != "0":
        try:                                         # v118: the RIGHT letter on screen, drawn by the bot itself
            import unicodedata as _ud
            nf = lambda x: _ud.normalize("NFD", str(x))
            todo_ = list(learn_items(theme[1]))
            for i, s in enumerate(story["scenes"]):
                if not todo_:
                    break
                txt_ = nf(" ".join(str(ln.get("text", "")) for ln in s.get("lines", [])) + " " + str(s.get("item", "")))
                it_ = next((x for x in todo_ if nf(x) in txt_), None)
                if not it_ or i >= len(shots_per_scene):
                    continue
                todo_.remove(it_)
                done_ = {}
                for k_, x in enumerate(shots_per_scene[i]):
                    if x and os.path.exists(x):
                        if x not in done_:
                            done_[x] = stamp_item(x, it_, x.replace(".jpg", "") + f"_item{i}.jpg")
                        shots_per_scene[i][k_] = done_[x]
                imgs[i] = shots_per_scene[i][0] if shots_per_scene[i] else imgs[i]
                log(f"  letter card '{it_}' on scene {i + 1}")
        except Exception as e:
            log("  letter cards skipped:", str(e)[:120])

    thumb_base = os.path.join(WORK, "thumb_base.jpg")
    ti = story.get("thumbnail_image") or {}
    if isinstance(ti, str):
        ti = {"action": ti}
    # poster-style thumbnail: the formula stays the same, only the people and the moment change
    hero = ti.get("hero") or (ti.get("characters") or [""])[0]
    second = ti.get("second") or ((ti.get("characters") or ["", ""])[1:2] or [""])[0]
    describe = lambda n: (f"{cast.find(n)['name']} ({cast.find(n)['look']})" if n and cast.find(n) else n)
    series_en = {"gopal": "Gopal Bhar", "divine": "Bengali devotional", "folk": "Thakurmar Jhuli fairy-tale",
                 "panchatantra": "Panchatantra fable", "birbal": "Akbar-Birbal", "betal": "Vikram-Betal",
                 "ramayan": "Ramayana (reverent devotional)", "mahabharat": "Mahabharata (reverent devotional)",
                 "gita": "Bhagavad Gita (reverent devotional)", "detective": "family detective",
                 "para": "Bengali family comedy"}.get(category, "Bengali family story")
    t_prompt = extras.poster_prompt("cartoon", {**ti, "hero": hero, "second": second}, describe, series_en,
                                    cast.setting)
    tkind = extras.thumb_kind("cartoon", category)
    if env("POSTER_STYLE") != "old":                 # YOUR thumbnail formula (7 Nov 2026)
        subj = " and ".join(x for x in (describe(hero) if hero else "", describe(second) if second else "") if x) \
            or "charming cartoon characters"
        if category in MYTH or category == "divine":
            subj += " (a respectful, devotional scene)"
        t_prompt = extras.user_thumb_prompt(tkind, subj, ti.get("place") or cast.setting,
                                            " ".join(x for x in (ti.get("hero_action"), ti.get("moment") or ti.get("action")) if x))
        log(f"Thumbnail formula: {tkind}")
    dsg = None
    if env("THUMB_DIRECTOR") != "0":                 # (4 Dec 2026) the thumbnail art director: a new look every video
        try:
            import thumb_director as TD
            d_key = SLOT or f"{dt.datetime.now(extras.IST).date().isoformat()}@{slot_hour}"
            dsg = TD.design("cartoon", d_key, hours=(7, 13, 19))
            bits_ = TD.read_story(story, title, "cartoon", log)
            if not bits_.get("subject"):
                bits_["subject"] = subj if env("POSTER_STYLE") != "old" else (hero or "the main characters")
            t_prompt = TD.image_prompt(dsg, bits_)
            log("Thumbnail design: " + TD.tokens(dsg))
        except Exception as e:
            log("  thumbnail director skipped:", str(e)[:120])
            dsg = None
    poster_done = False
    own_thumb = owner_thumb(slot_hour) if not (MOCK or DRY_RUN) else {}
    bp_ = (bits_ or {}).get("_bp") if dsg and isinstance(locals().get("bits_"), dict) else None
    tv_scenes_ = (tv_ep or {}).get("scenes") or [] if tv_ep else []
    best_scene_ = None
    if bp_:                                          # (5 Dec 2026) the story's best scene -> the cartoon's own scene
        try:
            n_story_ = len(story.get("scenes") or [])
            k_ = int((bp_.get("scene") or {}).get("scene") or 0) - 1
            if 0 <= k_ < n_story_ and tv_scenes_:
                best_scene_ = min(len(tv_scenes_) - 1, int(round(k_ * len(tv_scenes_) / max(1, n_story_))))
            people_ = [c.get("name") for c in (bp_.get("characters") or []) if c.get("name")]
            if not hero and people_:
                hero = people_[0]
        except Exception:
            best_scene_ = None

    def _thumb_picture(attempt=0, fix=""):         # attempt 0 = the cartoon's own characters in the best scene,
        nonlocal_moment = " ".join(str(x) for x in (ti.get("moment"), ti.get("hero_action")) if x)
        if bp_ and (bp_.get("scene") or {}).get("what"):   # 1 = the same characters in another scene, 2 = a painted one
            nonlocal_moment = bp_["scene"]["what"]
        if tv_ep and env("VECTOR_THUMB") != "0" and attempt < 3:
            try:
                pref_ = best_scene_ if attempt != 1 else None
                bgimg_ = None
                if attempt < 2 and env("THUMB_CF_BG") != "0" and not MOCK:   # (owner, 5 Dec 2026) Cloudflare paints
                    try:                                                     # the story's own place, OUR characters
                        bgimg_ = os.path.join(WORK, f"thumb_bg_{attempt + 1}.jpg")   # stand in front of it
                        save_picture(cf_request(CF_MODEL, thumb_bg_prompt(bp_, ti, cast, dsg, fix), None,
                                                seed=seed + 313 * (attempt + 1)), bgimg_)
                    except Exception as e:
                        log("  painted thumbnail background skipped:", str(e)[:120])
                        bgimg_ = None
                tvk.poster(tv_ep, hero or (list((tv_ep.get("cast") or {}).keys()) or [""])[0], second, thumb_base,
                           1280, 720, nonlocal_moment, subject=(dsg or {}).get("subject", "center"), prefer=pref_,
                           bg_image=bgimg_)
                log("Thumbnail: our own cartoon characters" + (" on a painted story background" if bgimg_ else "")
                    + (f" (scene {pref_ + 1})" if pref_ is not None else ""))
                return True
            except Exception as e:
                log("  cartoon-character thumbnail skipped:", str(e)[:150])
        if attempt == 0 and rig and rig(hero):       # poster from our own characters: they look exactly like the video
            try:
                r1, r2 = rig(hero), (rig(second) if second else None)
                bgs = [p["bg"] for p in pups if p and p.get("bg") and r1 in p["cast"]] or \
                      [p["bg"] for p in pups if p and p.get("bg")]
                if bgs:
                    puppet.poster(bgs[0], (r1, f"{ti.get('hero_action', '')} {ti.get('moment', '')}"),
                                  (r2, ti.get("second_action", "")) if r2 and r2 != r1 else None, thumb_base)
                    return True
            except Exception as e:
                log("  cartoon poster skipped:", str(e)[:150])
        p_ = t_prompt if not fix else (t_prompt[:1650].rstrip() + " FIX: " + fix)[:1990]
        if attempt == 0 and extras.hq_image(p_, thumb_base, seed):   # (Lucid Origin: only ~2 free pictures a day -
            return True                                              # a retry uses the cheaper FLUX.2 model)
        if make_image(cast, p_, "", [n for n in (hero, second) if n], thumb_base, seed + 7919 * attempt):
            return True
        if attempt == 0:
            shutil.copy(first_ok, thumb_base)
            return True
        return False
    if own_thumb.get("l"):                           # YOUR picture from Telegram (used as it is, your own words)
        shutil.copy(own_thumb["l"], thumb_base)
        poster_done = True
    elif not (dsg and env("THUMB_QC") != "0" and env("POSTER_STYLE") != "old"):
        _thumb_picture(0)
        poster_done = True
    thumb = os.path.join(WORK, "thumbnail.jpg")
    series_bn = L.get("series_titles", {}).get(category)
    big = re.sub(r"[^\w\sঀ-৿ऀ-ॿ!?,।'’-]", " ", re.sub(r"\s*\|.*$", "", title))   # the title on the thumbnail
    big = re.sub(r"\s{2,}", " ", re.sub(r"[0-9০-৯०-९]+", " ", big)).strip()   # the poster font has no digits
    sub = str(story.get("tagline") or story.get("thumbnail_text") or story.get("episode_name") or "").strip()   # ... + tag line
    own = re.sub(r"\s*\|.*$", "", title).strip()   # ONLY the title on the picture (your formula)
    if ":" in own:
        own = own.split(":", 1)[1].strip() or own
    small = ""
    if part:
        small = L.get("part_word", "পর্ব" if lang == "bn" else "भाग") + " " + (
            str(part).translate(str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")) if lang == "bn" else str(part))
    if story.get("true_label"):
        small = " · ".join(x for x in (extras.TRUE_LABEL.get(lang, extras.TRUE_LABEL["bn"]), small) if x)
    done_ = False
    tw = own if (env("THUMB_WORDS") == "title" or dsg) else extras.thumb_words(story, title)
    try:                                             # (owner, 10 Dec 2026) the hook line ABOVE the title
        import thumb_story as TS
        extras.THUMB_HOOK["text"] = TS.hook_line(story, title, "cartoon", log) if dsg else ""
    except Exception as e_:
        extras.THUMB_HOOK["text"] = ""
        log("  thumbnail hook line skipped:", str(e_)[:100])
    if not poster_done:                              # (5 Dec 2026) story-aware: picture -> exact title -> quality check
        try:                                         # -> a better picture if needed (at most 3 pictures)
            import thumb_story as TS
            import thumb_director as TD
            bp2_ = bp_ or TS.blueprint(story, title, "cartoon", log)
            trep_ = TS.run(_thumb_picture, lambda: extras.title_poster(thumb_base, tw, thumb, tkind, small=small,
                                                                     fallback_font=FONT, design=dsg),
                           thumb_base, thumb, tw, bp2_, "cartoon", WORK, log=log)
            STATE["thumb_quality"] = {"score": trep_.get("score"), "attempts": len(trep_.get("attempts") or []),
                                      "passed": trep_.get("passed")}
            if not MOCK and not DRY_RUN and SLOT:
                TS.ledger(os.path.join(HERE, "assets"), SLOT, trep_, TD.tokens(dsg))
        except Exception as e:
            log("  thumbnail quality loop skipped:", str(e)[:150])
            if not os.path.exists(thumb_base):
                _thumb_picture(0)
        poster_done = True
    if env("POSTER_STYLE") != "old":
        try:
            extras.title_poster(thumb_base, tw, thumb, tkind, small=small, fallback_font=FONT, design=dsg)
            try:                                     # v118: Facebook's thumbnail is ALWAYS 9:16 - its own tall poster
                extras.title_poster(thumb_base, tw, os.path.join(WORK, "thumbnail_portrait.jpg"), tkind, small=small,
                                    portrait=True, fallback_font=FONT, design=dsg)
            except Exception as e:
                log("  tall thumbnail poster skipped:", str(e)[:100])
            done_ = True
            log(f"Thumbnail words: '{tw}'" + (f" + '{small}'" if small else ""))
        except Exception as e:
            log("  thumbnail title failed, the older poster:", str(e)[:120])
    if not done_:
        try:
            extras.poster_thumbnail(thumb_base, big, sub, thumb, "cartoon", FONT)
        except Exception as e:
            log("  poster thumbnail failed, simple one:", str(e)[:120])
            make_thumbnail(thumb_base, story.get("thumbnail_text") or title, thumb, L["labels"][category])
    if own_thumb.get("l"):                           # YOUR picture is used exactly as you made it (your words)
        from PIL import ImageOps as _IO
        _IO.fit(Image.open(own_thumb["l"]).convert("RGB"), (1280, 720)).save(thumb, quality=93)
    if own_thumb.get("p"):                           # your tall picture: the Reel / Short / Facebook thumbnail
        Image.open(own_thumb["p"]).convert("RGB").save(os.path.join(WORK, "thumbnail_portrait.jpg"), quality=93)
    try:                                             # a SECOND thumbnail (used only if the video gets few views):
        mir = os.path.join(WORK, "thumb_base_b.jpg")  # the picture mirrored, the title in the other colours
        Image.open(thumb_base).convert("RGB").transpose(Image.FLIP_LEFT_RIGHT).save(mir, quality=92)
        other = {"c_3d": "c_funny", "c_funny": "c_adventure", "c_adventure": "c_3d"}.get(tkind, "c_3d")
        dsg_b = None
        if dsg:                                      # the second one in the NEXT design's look
            import thumb_director as TD
            dsg_b = TD.mirrored(dsg, "cartoon", SLOT or f"{dt.datetime.now(extras.IST).date().isoformat()}@{slot_hour}",
                                hours=(7, 13, 19))
        extras.title_poster(mir, own if own != tw else tw, os.path.join(WORK, "thumbnail_b.jpg"), other, small=small,
                            fallback_font=FONT, design=dsg_b)
    except Exception as e:
        log("  second thumbnail skipped:", str(e)[:100])
    try:                                             # (owner, 15 Dec 2026: the "STORY-WISE CARTOON THUMBNAIL
        import platform_thumbs as PT                 # GENERATION ENGINE") Facebook Story + Reels cover, each its own
        if PT.on() and not DRY_RUN:                  # picture: the story's place painted EMPTY + OUR vector cast
            try:
                import prodreport as PR
                if PR.budget() - PR.used_today() <= PR.budget() * 0.25 and not MOCK:
                    os.environ["PLATFORM_THUMBS_PICS"] = "0"
            except Exception:
                pass

            def _pt_pic(prompt, out, w, h, seed_, name):
                bg_ = None
                if not MOCK and env("THUMB_CF_BG") != "0":
                    try:
                        bg_ = out + ".bg.jpg"
                        lay_ = ("a tall vertical view with depth, sky and open space at the top" if name == "facebook_story"
                                else "a simple soft background, the middle kept open")
                        save_picture(cf_request(CF_MODEL, thumb_bg_prompt(bp_, ti, cast, dict(dsg or {}, subject="center"),
                                                                          lay_).replace("Wide 16:9", "Tall 9:16 vertical"),
                                                None, w, h, seed=seed + seed_), bg_)
                    except Exception as e_:
                        log(f"  {name}: painted background skipped - {str(e_)[:100]}")
                        bg_ = None
                if not tv_ep:
                    return False
                tvk.poster(tv_ep, hero or (list((tv_ep.get("cast") or {}).keys()) or [""])[0],
                           second if name == "facebook_story" else None, out, w, h,
                           (bp_ or {}).get("scene", {}).get("what", "") if bp_ else "", subject="center",
                           prefer=best_scene_, bg_image=bg_)
                return os.path.exists(out)
            res_ = PT.run(story, title, "cartoon", WORK,
                          SLOT or f"{dt.datetime.now(extras.IST).date().isoformat()}@{slot_hour}", _pt_pic,
                          youtube_path=thumb if os.path.exists(thumb) else None, design=dsg, log=log,
                          kids=bool(made_for_kids()))
            if res_.get("facebook_story") and not own_thumb.get("p"):
                Image.open(res_["facebook_story"]).convert("RGB").save(os.path.join(WORK, "thumbnail_portrait.jpg"),
                                                                      quality=94)
                log("  Facebook film thumbnail = the Facebook Story cover (its own tall picture)")
            if res_.get("reels_cover"):
                shutil.copy(res_["reels_cover"], os.path.join(WORK, "reels_cover.png"))
                if not MOCK and env("PLATFORM_THUMBS_TG") != "0":
                    extras.tg_send(env("TELEGRAM_CHAT_ID"), "🎬 আজকের কার্টুনের Reels কভার (1080×1920) - চাইলে "
                                   "Reel-এর কভার হিসেবে দিতে পারেন।", photo=res_["reels_cover"])
    except Exception as e:
        log("  platform thumbnails skipped:", str(e)[:150])

    clean_title = re.sub(r"[^\w\sऀ-ॿঀ-৿,।!?-]", "", title).strip()
    page = env(f"PAGE_NAME_{lang.upper()}") or env("PAGE_NAME") or L["page_default"]
    host = ensure_mascot() or thumb_base
    said_title = clean_title
    if story.get("true_label"):                      # the narrator says it: based on true events
        base = re.sub(r"[^\w\sऀ-ॿঀ-৿,।!?-]", "", re.sub(r"\s*\|.*$", "", title)).strip()
        said_title = f"{extras.TRUE_LABEL.get(lang, extras.TRUE_LABEL['bn'])}... {base}"
    n_ = len(history)                               # 30 Nov 2026: never the same greeting / goodbye every day
    if env("VARIED_ENDS") != "0":
        intro_t = (CARTOON_INTROS if lang == "bn" else CARTOON_INTROS_HI)[n_ % 6].format(title=said_title)
    else:
        intro_t = L["intro"].format(title=said_title)
    intro = [{"speaker": "narrator", "text": intro_t, "owner_voice_line": True}]
    if str(story.get("mithu_intro", "")).strip():
        intro.append({"speaker": "Mithu", "emotion": "excited", "text": str(story["mithu_intro"]).strip()})
    sv_, sv_pos = (None, None)
    if not MOCK:
        try:                                         # 30 Nov 2026: YOUR words about THIS story
            sv_, sv_pos = story_voice_wav(SLOT)
        except Exception as e:
            log("  your words about the story skipped:", str(e)[:120])
        try:                                         # YOUR own greeting opens the video (a real person, every day)
            ov_ = sv_ if (sv_ and sv_pos == "start") else (None if sv_ else owner_intro_wav())
            if ov_:
                intro[0]["pre_audio"] = ov_
        except Exception as e:
            log("  your voice clip skipped:", str(e)[:120])
    parts = [{"image": host, "lines": intro, "host_part": True,
              "sounds": ["birds"], "mood": "happy", "voices": voices}]
    # v118 (Meta, 19 Nov 2026, the Ramayan video: 281 views, only 5 s watched on average, 3% left at 0:15 - that is
    # exactly Lumi Didi's 'নমস্কার বন্ধুরা! আজকের গল্প...' + Mithu + the tune after the 5-second hook): NO greeting at
    # the start any more - the hook, then the story itself at once. Lumi Didi stays at the end (lesson, goodbye).
    # HOST_INTRO=1 brings the greeting back; a true story keeps a short one (it says 'based on true events').
    if env("HOST_INTRO") != "1":
        if story.get("true_label"):
            parts[0]["lines"] = [{"speaker": "narrator", "text": said_title}]
        else:
            parts = []
    for si_, (img, s, sh, pz) in enumerate(zip(imgs, scenes, shots_per_scene, pups)):
        parts.append({"image": img, "shots": sh, "lines": s.get("lines", []), "sounds": s.get("sounds", []), "puppet": pz,
                      "ambience": s.get("ambience", []), "mood": s.get("mood", "happy"), "voices": voices})
        if tv_ep:
            parts[-1]["tvtoon"] = si_
        elif env("ANIM_MODE") == "painted":
            parts[-1]["c25"] = {"place": f"{s.get('place', '')} {story.get('setting', '')}",
                                "ambience": s.get("ambience", []), "ghost_names": []}
    end_lines = []
    moral = str(story.get("moral", "")).strip()
    if moral:
        end_lines.append({"speaker": "narrator", "emotion": "calm",
                          "text": (f"{L['moral_intro']} {moral}" if category != "funny" else moral)})
    elif story.get("ending_line") and not any(same_said(a_, b_) for a_ in _sents(story["ending_line"])
                                              for sc in scenes[-2:] for ln in sc.get("lines") or []
                                              for b_ in _sents(ln.get("text", ""))):
        end_lines.append({"speaker": "narrator", "text": story["ending_line"]})
    end_img = host if host != thumb_base else (shots_per_scene[-1][-1] if shots_per_scene[-1] else imgs[-1])
    lesson_img = None
    if moral and category != "funny" and env("MORAL_CARD") != "0":   # v70: the lesson on a card of its own
        try:
            lesson_img = moral_card(shots_per_scene[-1][-1] if shots_per_scene[-1] else imgs[-1], moral, lang,
                                    os.path.join(WORK, "lesson_card.jpg"))
        except Exception as e:
            log("  lesson card skipped:", str(e)[:120])
    if end_lines:                                   # Lumi Didi tells the lesson, then the quiz, then goodbye
        parts.append({"image": lesson_img or end_img, "lines": end_lines, "sounds": ["birds"], "mood": "happy",
                      "voices": voices, "host_part": (not lesson_img) and end_img == host})
        end_lines = []
    quiz = story.get("quiz") if isinstance(story.get("quiz"), dict) else {}
    qopts = [str(o).strip() for o in (quiz.get("options") or []) if str(o).strip()][:3]
    try:
        qans = int(str(quiz.get("answer", 0)).strip()[0])
    except Exception:
        qans = 0
    quiz_saved = None
    if quiz.get("question") and len(qopts) == 3 and 0 <= qans < 3:
        quiz_saved = {"label": L["quiz_labels"][qans], "text": qopts[qans]}
        try:
            labs = L["quiz_labels"]
            qimg, aimg = extras.quiz_cards(shots_per_scene[-1][-1] if shots_per_scene[-1] else imgs[-1], FONT,
                                           L["quiz_title"], str(quiz["question"]), qopts, qans, labs,
                                           os.path.join(WORK, "quiz_q.jpg"), os.path.join(WORK, "quiz_a.jpg"))
            read = " ".join(f"{labs[i]}, {o}." for i, o in enumerate(qopts))
            parts.append({"image": qimg, "shots": [qimg, qimg, aimg], "mood": "happy", "voices": voices,
                          "sounds": [], "lines": [
                              {"speaker": "narrator", "emotion": "excited", "text": f"{L['quiz_intro']} {quiz['question']} {read}"},
                              {"speaker": "narrator", "emotion": "calm", "text": L["quiz_count"]},
                              {"speaker": "narrator", "emotion": "happy",
                               "text": L["quiz_answer"].format(lab=labs[qans], ans=qopts[qans])}]})
        except Exception as e:
            log("  quiz skipped:", str(e)[:150])
    words = [(str(w.get("en", "")).strip(), str(w.get("meaning", "")).strip()) for w in (story.get("english_words") or [])
             if isinstance(w, dict) and w.get("en") and w.get("meaning")][:3]
    if len(words) == 3:
        try:
            wimg = extras.words_card(end_img, FONT, L["words_title"], words, os.path.join(WORK, "words.jpg"))
            items = " ".join(L["word_item"].format(en=e, m=m) for e, m in words)
            parts.append({"image": wimg, "mood": "happy", "voices": voices, "sounds": [],
                          "lines": [{"speaker": "narrator", "emotion": "happy", "text": L["words_line"].format(items=items)}]})
        except Exception as e:
            log("  English words skipped:", str(e)[:150])
    kids_ = made_for_kids()                          # a 'made for kids' video: YouTube turns its comments off, and
    if kids_ and env("KIDS_SAFE_END") != "0":        # a child is never asked for a name or a comment (COPPA)
        shout_names, vnames, vote_ideas = [], [], None
    if shout_names:
        end_lines.append({"speaker": "narrator", "emotion": "happy",
                          "text": L["shout_line"].format(names=extras.name_list(shout_names, lang))})
    if vnames:
        end_lines.append({"speaker": "narrator", "emotion": "happy",
                          "text": L["viewer_chars"].format(names=extras.name_list(vnames, lang))})
    if voted:
        end_lines.append({"speaker": "narrator", "emotion": "happy", "text": L["vote_thanks"]})
    vote_saved = None
    vl = [str(x).strip() for x in (story.get("vote_labels") or []) if str(x).strip()][:2]
    if vote_ideas and len(vl) == 2:
        vote_saved = {"ideas": vote_ideas, "labels": vl}
        end_lines.append({"speaker": "narrator", "emotion": "excited", "text": L["vote_line"].format(o1=vl[0], o2=vl[1])})
    if not (kids_ and env("KIDS_SAFE_END") != "0"):
        end_lines.append({"speaker": "narrator", "emotion": "happy", "text": L["how_to_join"]})
    if str(story.get("mithu_outro", "")).strip():
        end_lines.append({"speaker": "Mithu", "emotion": "laughing", "text": str(story["mithu_outro"]).strip()})
    if continues:                                    # when the next part comes: this category's next day
        nd = 7
        for d in range(1, 8):
            day_ = (dt.datetime.now(extras.IST).weekday() + d) % 7
            if (slot_hour == MORNING_HOUR and morning_cat(dt.datetime.now(extras.IST).date() + dt.timedelta(days=d)) == category) or (slot_hour == 19 and EVENING_GRID[day_] == category) \
                    or (slot_hour == 13 and category == "gopal"):
                nd = d
                break
        days_bn = ["সোমবার", "মঙ্গলবার", "বুধবার", "বৃহস্পতিবার", "শুক্রবার", "শনিবার", "রবিবার"]
        days_hi = ["सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"]
        tday = (dt.datetime.now(extras.IST) + dt.timedelta(days=nd)).weekday()
        t_bn = {MORNING_HOUR: "সকালে", 13: "দুপুরে", 19: "সন্ধ্যায়"}.get(slot_hour, "")
        t_hi = {MORNING_HOUR: "सुबह", 13: "दोपहर", 19: "शाम"}.get(slot_hour, "")
        when_ = (("কাল " if nd == 1 else days_bn[tday] + " ") + t_bn) if lang == "bn" else \
                (("कल " if nd == 1 else days_hi[tday] + " ") + t_hi)
        end_lines.append({"speaker": "narrator", "text": (
            f"গল্পের পরের পর্ব আসবে {when_}... মিস করতে না চাইলে এখনই {page} ফলো করে রাখুন!" if lang == "bn" else
            f"कहानी का अगला भाग आएगा {when_}... मिस मत कीजिए, अभी {page} को फॉलो कीजिए!")})
    else:
        end_lines.append({"speaker": "narrator", "text": (
            (CARTOON_OUTROS if lang == "bn" else CARTOON_OUTROS_HI)[
                ((1, 3, 5)[len(history) % 3] if kids_ else len(history) % 6)].format(page=page)
            if env("VARIED_ENDS") != "0" else L["outro"].format(page=page))})
    if sv_ and sv_pos == "end" and end_lines:          # YOUR words right after the story (before the lesson)
        end_lines[0]["pre_audio"] = sv_
    if end_lines:
        end_lines[-1]["owner_voice_line"] = True       # (2 Dec 2026) the goodbye in YOUR voice (OWNER_CLONE=1)
    parts.append({"image": end_img, "lines": end_lines, "sounds": ["birds"], "mood": "happy", "voices": voices,
                      "host_part": end_img == host})

    # COLD OPEN: people decide in 3 seconds - start INSIDE the story (its first, funniest/most gripping scene),
    # then Lumi Didi greets and says the title, then the rest of the story
    hk = None if env("HOOK_OPEN") == "0" else new_hook_line(scenes, story, lang, pick_hook(scenes))
    if hk and (parts[0].get("host_part") or env("HOST_INTRO") != "1"):   # 1) the hook (5 s), (2) Lumi Didi), 3) the story
        hi, hlines = hk
        himg = shots_per_scene[hi][0] if shots_per_scene[hi] else imgs[hi]
        parts.insert(0, {"image": himg, "lines": hlines, "sounds": [], "mood": scenes[hi].get("mood", "happy"),
                         "puppet": pups[hi], "voices": voices, "hook_part": True})
        if tv_ep:
            parts[0]["tvtoon"] = hi
        log(f"Hook at the start (from scene {hi + 1}): {str(hlines[0].get('text', ''))[:80]}")
        h_nar = next((x for x in hlines if str(x.get("speaker", "narrator")).lower().startswith("narrat")), None)
        if h_nar is not None and hlines.index(h_nar) == 0:
            h_nar["owner_voice_line"] = True           # (the first words of the video, when the narrator says them)
        cold = False
    else:
        cold = env("COLD_OPEN") != "0" and len(parts) > 2 and not parts[1].get("host_part") and parts[0].get("host_part")
    if cold:
        parts[0], parts[1] = parts[1], parts[0]
    first_host = True
    for k, p in enumerate(parts):                # Lumi Didi + Mithu (he flies in and sits on her shoulder)
        if p.get("host_part"):
            p["puppet"] = None if tv_ep else host_puppet(first_host)
            first_host = False
            if tv_ep:
                p["tvtoon_host"] = True              # Lumi Didi and Mithu in the cartoon courtyard
    try:
        no_line_twice(parts)
    except Exception as e:
        log("  repeat check of the whole video skipped:", str(e)[:100])
    HOOK_TEXT[0] = str(story.get("thumbnail_text") or "").strip()
    STORY_TITLE[0] = str(story.get("title") or "")
    video = os.path.join(WORK, "final.mp4")
    if not MOCK and not DRY_RUN:
        try:                                          # owner 30 Nov 2026: the storyboard to you + the channel's teaser
            import glob as _gl
            import studio_house as SH
            sb_ = SH.storyboard(sorted(_gl.glob(os.path.join(WORK, "tv_still_*.jpg"))), os.path.join(WORK, "storyboard.jpg"),
                                re.sub(r"\s*\|.*$", "", STORY_TITLE[0]).strip(), FONT)
            if sb_:
                extras.tg_send(extras.tg_chat_id(env("TELEGRAM_BOT_TOKEN")), f"🎞️ কার্টুনের স্টোরিবোর্ড - «{STORY_TITLE[0][:60]}»", sb_)
                tt_ = SH.teaser_text(STORY_TITLE[0], "আজকের কার্টুন", HOOK_TEXT[0])
                if tt_:
                    extras.tg_channel_post(ASSETS, tt_, sb_)
                SH.house_log(ASSETS, "স্টোরিবোর্ড", f"«{STORY_TITLE[0][:50]}»")
        except Exception as e:
            log("  storyboard / teaser skipped:", str(e)[:100])
    build_video(parts, lang, video)
    if env("JINGLE") != "0":
        try:                                         # v109 (C5): the show's own little tune under Lumi Didi's hello
            hk_ = next((k for k, p_ in enumerate(parts) if p_.get("host_part")), None)
            if hk_ is not None and hk_ <= 1 and TIMELINE[0] and hk_ < len(TIMELINE[0]):   # (only a greeting at the start)
                add_jingle(video, float(TIMELINE[0][hk_]))
        except Exception as e:
            log("  show tune skipped:", str(e)[:120])
    log(f"Video ready: {duration(video):.0f} seconds")
    cards_ = []                                      # pictures laid over the video (one re-encode for all)
    if category in CARTOON_SERIES and env("PREV_CARD") != "0":
        try:                                         # v82: 'আগের পর্বে: ...' over the first seconds (no voice)
            prev_ep = next((h for h in reversed(history) if h.get("category") == category and h.get("title")), None)
            if prev_ep:
                nm_ = CARTOON_SERIES[category]["bn" if lang == "bn" else "hi"]
                png_ = extras.prev_card_png(f"{nm_} - আগের পর্বে" if lang == "bn" else f"{nm_} - पिछली बार",
                                            re.sub(r"^.*?:\s*", "", str(prev_ep["title"]))[:60], (W, H),
                                            os.path.join(WORK, "prev_card.png"), FONT)
                cards_.append((png_, 0.0, 5.0))
                log(f"  'last episode' card: {prev_ep['title'][:60]}")
        except Exception as e:
            log("  last-episode card skipped:", str(e)[:150])
    try:                                             # v84: a small card for one of our features (every 2nd video)
        pc_ = promo_card_for(lang, duration(video))
        if pc_:
            cards_.append(pc_)
    except Exception as e:
        log("  feature card skipped:", str(e)[:150])
    if cards_:
        try:
            vw_ = os.path.join(WORK, "final_cards.mp4")
            extras.overlay_cards(video, cards_, vw_)
            os.replace(vw_, video)
        except Exception as e:
            log("  cards over the video skipped:", str(e)[:150])
    qz = story.get("quiz") if isinstance(story.get("quiz"), dict) else None
    if qz and env("QUIZ") != "0" and category not in MYTH:
        try:                                         # v82: a little quiz at the very end (no voice)
            opts = [str(x).strip() for x in (qz.get("options") or []) if str(x).strip()][:3]
            ans = int(str(qz.get("answer", 0)).strip()[:1] or 0)
            if len(opts) == 3 and 0 <= ans <= 2 and str(qz.get("q", "")).strip():
                vq_ = os.path.join(WORK, "final_quiz.mp4")
                extras.append_quiz(video, {"q": str(qz["q"]).strip(), "options": opts, "answer": ans}, lang, FONT, vq_,
                                   bg=(imgs[-1] if imgs else None))
                os.replace(vq_, video)
                log(f"  quiz at the end: {qz['q']}")
        except Exception as e:
            log("  quiz skipped:", str(e)[:150])

    own = [t if t.startswith("#") else "#" + t.replace(" ", "") for t in story.get("hashtags", [])[:15]]
    seeds = ([category, "bangla cartoon golpo", "গোপাল ভাঁড়" if category == "gopal" else "বাংলা কার্টুন"] if lang == "bn"
             else [category, "hindi cartoon kahani", "moral stories hindi"])
    trend_tags, seo_words = extras.seo_pack("cartoon", lang, os.path.join(HERE, "assets"), seeds) if not MOCK else ([], [])
    # (13 Dec 2026) the monetisation gate refused the 12 Dec video: 'gopal bhar new episode', 'thakurmar jhuli' were
    # in the tags of a Bhagavad Gita story = misleading metadata. A word that NAMES a series / hero / book is kept only
    # when this story really is about it.
    _story_txt = " ".join([title, str(category), str(story.get("description", "")), str(story.get("summary", "")),
                           " ".join(str(c.get("name", "")) for c in story.get("characters", []) if isinstance(c, dict))]
                          ).lower()
    _named = {"gopal": ["gopal", "গোপাল"], "thakurmar": ["thakurmar", "ঠাকুরমা"], "birbal": ["birbal", "বীরবল"],
              "tenali": ["tenali", "তেনালি"], "betal": ["betal", "বেতাল"], "panchatantra": ["panchatantra", "পঞ্চতন্ত্র"],
              "jataka": ["jataka", "জাতক"], "sheikh": ["sheikh", "শেখচিল্লি"], "mulla": ["mulla", "মোল্লা"],
              "alibaba": ["alibaba", "আলিবাবা"], "aesop": ["aesop", "ঈশপ"], "ramayan": ["ramayan", "রামায়ণ", "রাম"],
              "mahabharat": ["mahabharat", "মহাভারত"], "krishna": ["krishna", "কৃষ্ণ"], "bhoot": ["bhoot", "ভূত"]}

    def _relevant(t):
        tl = str(t).lower()
        for k_, forms in _named.items():
            if any(f_.lower() in tl for f_ in forms) and not any(f_.lower() in _story_txt for f_ in forms) \
                    and k_ not in str(category).lower():
                return False
        try:                                          # (19 Dec 2026) 'bhuter cartoon' / 'horror' / 'movie' / 'song'
            import growth_engines as _GE_            # only when the story shows it (the gate blocked a Bamakhepa
            if _GE_.relevant([t], _story_txt, str(story.get("scenes", ""))[:30000])[1]:   # video)
                return False
        except Exception:
            pass
        return True
    dropped_ = [t for t in list(trend_tags) + list(seo_words) if not _relevant(t)]
    trend_tags = [t for t in trend_tags if _relevant(t)]
    seo_words = [t for t in seo_words if _relevant(t)]
    if dropped_:
        log("  tags not about this story left out: " + ", ".join(dict.fromkeys(dropped_))[:200])
    tags = []                                        # Facebook shows the first 5: 2 of this story + 3 trending tags
    for t in own[:2] + trend_tags[:3] + own[2:] + trend_tags[3:]:
        if t.lower() not in {x.lower() for x in tags}:
            tags.append(t)
    source = ascii_text(story.get("source", ""))
    description = (f"{title}\n\n{story.get('description', '').strip()}\n\n" + (f"✨ {moral}\n\n" if moral else "")
                   + (f"📖 {source}\n\n" if source else "") + f"{L['share_cta']}\n\n"
                   + f"{L['ai_note']}\n\n{' '.join(tags)}")
    if OWNER_CLONE_USED:                             # (2 Dec 2026) honest: Meta asks a label for a realistic AI voice
        description = description.replace(L["ai_note"], L["ai_note"] + " " + (
            "🎙️ শুরু ও শেষের কথা নির্মাতার নিজের গলা থেকে, তাঁর অনুমতিতে, AI-এর সাহায্যে তৈরি।" if lang == "bn" else
            "🎙️ शुरुआत और अंत की बातें निर्माता की अपनी आवाज़ से, उनकी अनुमति से, AI की मदद से बनी हैं।"), 1)
    part_times, segs = TIMELINE[0], TIMELINE[1]
    _lab = [sc.get("chapter") or f"{k + 1}" for k, sc in enumerate(scenes)]
    lead_ = next((k for k, p_ in enumerate(parts) if not (p_.get("host_part") or p_.get("hook_part"))), 0)
    _lab = [_lab[0], L["ch_intro"]] + _lab[1:] if cold else [L["ch_intro"]] * lead_ + _lab
    chap = extras.chapters_text(part_times, _lab + [L["ch_end"]], L["chapters"])
    yt_description = description.replace(L["ai_note"], (f"{chap}\n\n" if chap else "") + L["ai_note"])
    # YouTube: the first lines are what search shows - a short summary and the words people search for
    yt_description = extras.search_head("cartoon", lang, story.get("description", ""), seo_words[:4]) + "\n\n" + \
        yt_description.replace(f"\n\n{story.get('description', '').strip()}\n\n", "\n\n", 1)
    kw = next((w for w in seo_words if w.lower() not in title.lower() and len(title) + 3 + len(w) <= 100), "")
    yt_title = f"{title} | {kw}" if kw else title
    yt_tags = list(seo_words) + tags
    try:                                             # v77: the safety check before every upload
        yt_title, yt_description, yt_tags, n1 = extras.safety_check(yt_title, yt_description, yt_tags, "cartoon")
        title, description, _t, n2 = extras.safety_check(title, description, [], "cartoon")
        extras.thumb_safe(thumb)
        if n1 or n2:
            log("  safety check: " + "; ".join(dict.fromkeys(n1 + n2)))
    except Exception as e:
        log("  safety check skipped:", str(e)[:120])

    results = {}
    try:                                             # (13 Dec 2026) a picture sheet of every video kept in the repo
        _qa_sheet(video, os.path.join(HERE, "assets", "qa", "cartoon_" + (str(SLOT or "now@x").split("@")[-1]) + ".jpg"))
    except Exception as e:
        log("  QA picture sheet skipped:", str(e)[:100])
    if env("QC_GATE") != "0":                        # (2 Dec 2026) the quality gate: a broken video is never posted
        import episode_ledger as _EL
        _ok, _rep = _EL.quality_gate(video, size=None, log=log)
        _hard = [p_ for p_ in _rep.get("problems", []) if env("QC_STRICT") == "1" or
                 not p_.startswith(("the picture freezes", "the sound drops"))]   # (those two: a warning only here)
        if _hard:                                    # (the self-healing step makes the video once more)
            raise RuntimeError("quality gate failed: " + "; ".join(_hard)[:300])
    if not MOCK and env("VIDEO_REVIEW") != "0":       # (owner, 14 Dec 2026: "Nijey video dekhe tar por analysis
        try:                                          # kore post korun") the director's last look at the whole film
            import video_review as _VR
            _pt, _sg = TIMELINE[0], TIMELINE[1]

            def _moment(t_):
                k_ = max([i_ for i_, st_ in enumerate(_pt or [0]) if st_ <= t_] or [0])
                sc_ = scenes[min(k_, len(scenes) - 1)] if scenes else {}
                ln_ = ""
                for s_ in _sg or []:
                    if s_[0] <= t_:
                        ln_ = s_[3]
                return sc_.get("place", ""), ln_
            try:                                      # (26 Dec 2026) the same film against the trending TARGET video
                import target_gap as _TG
                _tg_ = _TG.compare(video, "cartoon", _TG.pick_target("cartoon", globals().get("TREND_BP"), log), WORK,
                                   str(story.get("title", "")), log)
                if _tg_:
                    (extras.telegram if hasattr(extras, "telegram") else extras.note)(_TG.telegram_line(_tg_))
            except Exception as e_tg:
                log("  target comparison skipped:", str(e_tg)[:100])
            vrep_ = _VR.review(video, story, _moment, WORK, "children's cartoon", log=log)
            if vrep_:
                (extras.telegram if hasattr(extras, "telegram") else extras.note)(f"🎬 পোস্টের আগে পুরো কার্টুন দেখা হলো: {vrep_['score']:.0f}/10 - {vrep_['summary_bn']}"
                    + (f"\n{vrep_['ratchet_bn']}" if vrep_.get("ratchet_bn") else ""))
                if not vrep_["pass"]:                 # (only a truly broken film - the rest = next video's lessons)
                    raise RuntimeError(f"director's last look failed ({vrep_['score']:.0f}/10, "
                                       f"{vrep_['severe_share']:.0%} frames not fitting the story) - not posted")
            else:
                log("  director's last look skipped (no answer) - the other gates still decide")
        except RuntimeError:
            raise
        except Exception as e:
            log("  director's last look skipped:", str(e)[:120])
    ok_m, mrep_ = True, {}
    try:                                             # (5 Dec 2026) the MONETISATION GATE: every rule, or no release
        import monetize_gate as MG
        portrait_ = os.path.join(WORK, "thumbnail_portrait.jpg")

        def _remake_thumbs():                        # a softer picture + the next design's look
            from PIL import Image as _I, ImageFilter as _F
            import thumb_director as TD
            soft = os.path.join(WORK, "thumb_base_soft.jpg")
            _I.open(thumb_base).convert("RGB").filter(_F.GaussianBlur(4)).save(soft)
            d2 = TD.design("cartoon", SLOT or f"{dt.datetime.now(extras.IST).date().isoformat()}@{slot_hour}",
                           hours=(7, 13, 19), shift=2)
            extras.title_poster(soft, tw, thumb, tkind, small=small, fallback_font=FONT, design=d2)
            extras.title_poster(soft, tw, portrait_, tkind, small=small, portrait=True, fallback_font=FONT, design=d2)
            return [thumb, portrait_]
        earlier_ = [] if (part or 0) > 1 else [str(h.get("summary") or "") for h in history[-60:] if h.get("summary")]
        ok_m, video, yt_title, yt_description, yt_tags, mrep_ = MG.gate(
            video, [thumb, portrait_], yt_title, yt_description, yt_tags, "Bengali family cartoon", HERE,
            kids=bool(made_for_kids()), remake_thumbs=_remake_thumbs, synthetic_flag=env("YT_SYNTHETIC") != "0",
            ai_note=L["ai_note"][:20] in yt_description, story_text=str(story.get("summary") or ""),
            earlier_texts=earlier_, log=log, telegram=None if (MOCK or DRY_RUN) else extras.telegram)
        if ok_m and not (MOCK or DRY_RUN) and os.environ.get("GEMINI_API_KEY"):
            j_ = MG.check_words("Bengali family cartoon (Facebook)", title, description, [], os.environ["GEMINI_API_KEY"],
                                kids=bool(made_for_kids()))
            if isinstance(j_, dict) and not j_.get("ok", True):
                title = str(j_.get("title") or title)[:100]
                description = str(j_.get("description") or description)
                log("  monetisation gate: the Facebook words mended - " + str(j_.get("why", ""))[:120])
    except Exception as e:
        log("  monetisation gate could not run:", str(e)[:150])
        ok_m = True
    if not ok_m:
        raise RuntimeError("monetisation gate failed: " + "; ".join(mrep_.get("problems", []))[:300])
    if DRY_RUN:
        log("DRY RUN - not posting. Files are in the 'work' folder.")
    else:
        try:
            FB_LANG[0] = lang
            results["facebook"] = post_to_facebook(video, thumb, title, description)
            log("Posted to Facebook:", results["facebook"])
        except Exception as e:
            log("FACEBOOK FAILED:", e)
            results["facebook_error"] = str(e)[:200]
        if youtube_ready():
            try:
                loc = extras.yt_localizations(yt_title, yt_description, lang, env("GEMINI_API_KEY"))
                results["youtube"] = post_to_youtube(video, thumb, yt_title, yt_description, yt_tags, lang, loc)
                log("Posted to YouTube:", results["youtube"])
                try:                                 # owner 30 Nov: the line timeline (where viewers leave)
                    import autopilot as _AP2
                    if results.get("youtube") and TIMELINE and len(TIMELINE) > 1 and TIMELINE[1]:
                        _AP2.save_timeline(ASSETS, results["youtube"], TIMELINE[1])
                    import studio_house as SH        # (the legal department's licence ledger)
                    SH.legal_save(ASSETS, results.get("youtube"))
                except Exception as e_:
                    log("  line timeline not saved:", str(e_)[:80])
            except Exception as e:
                log("YOUTUBE FAILED:", e)
                results["youtube_error"] = str(e)[:200]
        else:
            log("YouTube secrets not set - skipping YouTube")
        extras.alert_post_errors(results, "কার্টুন bot", title)
        if not results.get("facebook") and not results.get("youtube"):
            raise SystemExit("Posting failed everywhere - see messages above.")
        if results.get("youtube"):                   # the second thumbnail, kept for the weak-video test
            try:
                tb = os.path.join(WORK, "thumbnail_b.jpg")
                if os.path.exists(tb):
                    extras.keep_thumb_b(THUMB_B, results["youtube"], tb)
            except Exception as e:
                log("  second thumbnail not kept:", str(e)[:100])

    first = [str(story.get("comment_question", "")).strip()]
    if shout_names:
        first.append(L["shout_comment"].format(names=extras.name_list(shout_names, lang, 10)))
    first.append(L["join_comment"])
    story["comment_question"] = "\n\n".join(x for x in first if x)
    results.update(grow(video, story, title, lang, L, category, tags, results, history, page))
    if shout_ids and results.get("facebook") and not DRY_RUN:
        n = extras.reply_to(shout_ids, L["congrats_reply"].format(link=f"https://www.facebook.com/{results['facebook']}"))
        log(f"  congratulated {n} children/parents under their comments")

    history.append({"date": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "lang": lang, "slot": SLOT,
                    "pending_comments": list(extras.PENDING),
                    "pub_off": extras.PUBLISH.get("off", 0),
                    "category": category, "idea": theme[1], "episode": episode, "part": part, "continues": continues,
                    "series_id": series_id, "title": title, "festival": festival, "vote": vote_saved,
                    "viewer_names": vnames, "quiz": quiz_saved, "hook_style": STATE.get("hook_style"),
                    "shape": story.get("_shape"),
                    "moral": str(story.get("moral", "")).strip()[:160] or None,
                    "title_b": str(story.get("title_b") or "").strip()[:95] or None,
                    "question_post": extras.fb_question_post(history, "cartoon", lang) if not (MOCK or DRY_RUN) else None,
                    **results})
    CREATOR["posted_now"] = True
    if not MOCK:
        save_history(history)
        try:                                         # 30 Nov 2026: the 1 PM video is started by this morning run
            chain_noon()
        except Exception as e:
            log("  starting the 1 PM run failed:", str(e)[:150])
        if continues:                                # the next part comes on this category's next day
            last_sc = story["scenes"][-1] if story.get("scenes") else {}
            extras.series_put(NEXT_PART, category, {
                "created": (prev or {}).get("created") or dt.datetime.now(dt.timezone.utc).isoformat(),
                "category": category, "idea": theme[1], "title": (prev or {}).get("title") or story["title"],
                "done": part, "total": total, "series_id": series_id,
                "summary": (((prev or {}).get("summary") or "") + " " + str(story.get("summary", "")))[-3000:],
                "part2_plan": story.get("part2_plan", ""), "characters": story.get("characters"),
                "last_lines": " / ".join(str(ln.get("text", "")) for ln in (last_sc.get("lines") or [])[-4:]),
                "setting": story.get("setting", "")})
            log(f"Series: part {part + 1} of {total} comes on the next {category} day")
        elif part >= 2:
            extras.series_put(NEXT_PART, category, None)
    if not MOCK and not DRY_RUN:
        try:                                         # v76: countdown story + fan channel
            growth_after_post(title, results, lang, thumb, slot_hour, video, history)
        except Exception as e:
            log("  growth steps skipped:", str(e)[:150])
    extras.telegram(extras.report_text(env(f"PAGE_NAME_{lang.upper()}") or "Little Lumi Stories", title, results, history))


CALM_SKIP = ("bhootmoja", "rohosyo", "detective", "funny", "adventure", "mahabharat", "ramayan", "poribar", "itihas")
BED_TITLE = {"bn": "🌙 ঘুমপাড়ানি গল্প | {m} মিনিটের শান্ত গল্প, ঘুমের আগে 💤",
             "hi": "🌙 सोने से पहले की कहानियाँ | {m} मिनट की शांत कहानियाँ 💤"}


def make_compilation(history):
    """Sunday special: this week's stories (one language) joined into one long video with chapters."""
    global FONT
    now = dt.datetime.now(dt.timezone.utc)
    week = []
    for h in history[-40:]:
        try:
            t = dt.datetime.fromisoformat(str(h.get("date")))
        except Exception:
            continue
        if (now - t.replace(tzinfo=t.tzinfo or dt.timezone.utc)).days <= 7 and h.get("facebook") \
                and h.get("kind") != "compilation":
            week.append(h)
    langs = [h.get("lang") for h in week]
    lang = env("LANGUAGE") if env("LANGUAGE") in LANGS else (max(set(langs), key=langs.count) if langs else "bn")
    items = [h for h in week if h.get("lang") == lang][-12:]
    bed = env("BEDTIME_COMP") != "0"
    if bed:                                          # 30 Nov 2026: 'ঘুমপাড়ানি গল্প' - the calm stories of the week
        calm = [h for h in items if h.get("category") not in CALM_SKIP]
        items = (calm if len(calm) >= 3 else items)[-8:]
    if len(items) < 3:
        log(f"Weekly compilation: only {len(items)} stories this week - skipped")
        return
    L = LANGS[lang]
    FONT = find_font(lang)
    clips, chapters, frames, t = [], [], [], 0.0
    for k, h in enumerate(items):
        try:
            src, _ = extras.fb_video_source(h["facebook"])
            if not src:
                raise RuntimeError("no video link")
            raw = extras.download(src, os.path.join(WORK, f"raw_{k}.mp4"))
            c = extras.normalize_clip(raw, os.path.join(WORK, f"c_{k:02d}.mp4"))
            os.remove(raw)
            d = duration(c)
            fr = os.path.join(WORK, f"fr_{k}.jpg")
            run(["ffmpeg", "-y", "-ss", f"{min(40, d / 3):.1f}", "-i", c, "-frames:v", "1", fr])
            frames.append(fr)
            chapters.append((t, h.get("title", f"{k + 1}")))
            clips.append(c)
            t += d
            log(f"  added: {h.get('title', '')[:50]} ({d / 60:.1f} min)")
        except Exception as e:
            log(f"  skipped one story: {str(e)[:150]}")
    if len(clips) < 3:
        log("Weekly compilation: not enough videos could be downloaded - skipped")
        return
    lst = os.path.join(WORK, "comp.txt")
    with open(lst, "w") as f:
        f.writelines(f"file '{os.path.basename(c)}'\n" for c in clips)
    video = os.path.join(WORK, "final.mp4")
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", "-movflags", "+faststart", video])
    if bed:                                          # softer light and sound for the night, a slow fade at the end
        try:
            soft = os.path.join(WORK, "final_soft.mp4")
            run(["ffmpeg", "-y", "-loglevel", "error", "-i", video, "-vf",
                 f"eq=brightness=-0.05:saturation=0.85,fade=t=out:st={max(0.0, t - 6):.1f}:d=6", "-af",
                 f"volume=0.85,acompressor=threshold=-20dB:ratio=3,afade=t=out:st={max(0.0, t - 6):.1f}:d=6",
                 "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-c:a", "aac", "-b:a", "160k",
                 "-movflags", "+faststart", soft])
            os.replace(soft, video)
        except Exception as e:
            log("  softer night version skipped:", str(e)[:120])
    minutes = int(round(t / 60))
    title = (BED_TITLE.get(lang, BED_TITLE["bn"]).format(m=minutes, n=len(clips)) if bed else
             L["comp_title"].format(m=minutes, n=len(clips)))[:95]
    YT_KIDS[0] = "bedtime" if bed else YT_KIDS[0]    # (bedtime stories are made for children)
    base = extras.collage(frames, os.path.join(WORK, "thumb_base.jpg"))
    thumb = os.path.join(WORK, "thumbnail.jpg")
    make_thumbnail(base, L["comp_thumb"].format(m=minutes), thumb, L["labels"]["bedtime"])
    chap = L["chapters"] + "\n" + "\n".join(f"{extras.fmt_time(s)} {n[:60]}" for s, n in chapters)
    tags = ["#KidsStories", "#MoralStories", "#BedtimeStories", "#StoryCompilation"]
    description = f"{title}\n\n{chap}\n\n{L['ai_note']}\n\n{' '.join(tags)}"
    log(f"Compilation ready: {minutes} minutes, {len(clips)} stories")
    results = {}
    if not DRY_RUN:
        try:
            FB_LANG[0] = lang
            results["facebook"] = post_to_facebook(video, thumb, title, description)
            log("Posted compilation to Facebook:", results["facebook"])
        except Exception as e:
            log("FACEBOOK FAILED:", e)
        if youtube_ready() and extras.yt_extra_ok():
            try:
                results["youtube"] = post_to_youtube(video, thumb, title, description, tags, lang)
                log("Posted compilation to YouTube:", results["youtube"])
                extras.yt_add_to_playlist(results["youtube"], f"{L['labels']['bedtime']} | {L['playlist_tail']}", lang)
            except Exception as e:
                log("YouTube compilation skipped:", str(e)[:200])
        history.append({"date": now.isoformat(timespec="minutes"), "lang": lang, "kind": "compilation",
                        "title": title, **results})
        save_history(history)


def _run_in(cmd, cwd):
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)
    if r.returncode != 0:
        raise RuntimeError(f"Command failed: {' '.join(cmd[:3])}...\n{r.stderr[-1500:]}")


def portrait_source(st, en, lang):
    """A 9:16 video of the teaser's part of the story: the cartoon scenes come from their own 9:16 camera,
    any other part (quiz card...) is fitted in. With the voices and 9:16 subtitles. Returns (path, start)."""
    if len(TIMELINE) < 4 or not PORTRAIT_CLIPS:
        return None
    part_times, segs, clips, total = TIMELINE
    ends = list(part_times[1:]) + [total]
    use = [i for i in range(len(part_times)) if ends[i] > st and part_times[i] < en]
    if not use or not any(i in PORTRAIT_CLIPS and os.path.exists(PORTRAIT_CLIPS[i]) for i in use):
        return None
    parts = []
    for i in use:
        p = PORTRAIT_CLIPS.get(i)
        if not (p and os.path.exists(p)):
            p = os.path.join(WORK, f"clip_{i:02d}_vf.mp4")
            run(["ffmpeg", "-y", "-i", clips[i], "-an", "-filter_complex",
                 "[0:v]split[a][b];[a]scale=-2:1280,crop=720:1280,boxblur=20:2,eq=brightness=-0.2[bg];"
                 "[b]scale=720:-2[fg];[bg][fg]overlay=0:(H-h)/2,format=yuv420p",
                 "-r", str(FPS), "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", p])
        parts.append(p)
    lst = os.path.join(WORK, "portrait.txt")
    with open(lst, "w") as f:
        f.writelines(f"file '{os.path.basename(p)}'\n" for p in parts)
    off = part_times[use[0]]
    dur = ends[use[-1]] - off
    ass = os.path.join(WORK, "subs_v.ass")
    write_ass([(s - off, d, n, tx) for s, d, n, tx in segs if off <= s < off + dur], ass,
              LANGS[lang]["font_family"], size=(720, 1280))
    out = os.path.join(WORK, "portrait.mp4")
    import channel_logo as CL                        # (owner, 15 Dec 2026) the channel's round logo, top right
    lg_ = CL.make(WORK, 800, "channel_logo_v.png")
    vf_ = f"ass=subs_v.ass:fontsdir={os.path.dirname(FONT)}:shaping=complex"
    _run_in(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-ss", f"{off:.2f}", "-t", f"{dur:.2f}",
         "-i", os.path.join(WORK, "full.wav")] + (["-i", os.path.basename(lg_)] if lg_ else []) + [
         "-map", "[pv]" if lg_ else "0:v", "-map", "1:a", "-t", f"{dur:.2f}"] + (
         ["-filter_complex", f"[0:v]{vf_}[s]" + CL.overlay("s", 2, 800, "s2") + ";[s2]format=yuv420p[pv]"] if lg_ else
         ["-vf", vf_ + ",format=yuv420p"]) + [
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-c:a", "aac", "-b:a", "160k", out],
        cwd=WORK)
    return out, off

KIDS_FILE = os.path.join(HERE, "assets", "kids_extras.json")


def _gem_kids(prompt):
    key = env("GEMINI_API_KEY")
    if MOCK or not key:
        return None
    for model in extras.helper_models(key)[:4]:
        try:
            r = requests.post(f"{extras.GEMINI_BASE}/models/{model}:generateContent", headers={"x-goog-api-key": key},
                              json={"contents": [{"parts": [{"text": prompt}]}],
                                    "generationConfig": {"temperature": 0.5, "responseMimeType": "application/json"}},
                              timeout=90)
            if r.ok:
                return extras.load_json_loose(r.json()["candidates"][0]["content"]["parts"][0]["text"])
        except Exception:
            continue
    return None


def worksheet_png(ws, title, lang, out):
    """an A4 printable worksheet: trace the letters / numbers, count and write, match the pairs"""
    BN = lang == "bn"
    Wp, Hp = 1240, 1754
    im = Image.new("RGB", (Wp, Hp), "white")
    d = ImageDraw.Draw(im)
    fp = FONT
    F = lambda s: extras._font(fp, s)
    T = lambda s: extras.fit_glyphs(str(s), fp)

    def put(x, y_, txt, size, fill, max_w=None, center=False, **_):
        """Bengali / Hindi text with the signs (: - ( ) _) the Indian fonts lack, from an English-letter font"""
        runs, sz = extras._mixed_fit(d, txt, fp, size, max_w or Wp - 2 * x)
        w_ = extras._mixed_width(d, runs, sz)
        extras._mixed_draw(d, (Wp - w_) / 2 if center else x, y_ + sz * 0.95, runs, sz, fill, 0)
        return sz
    d.rectangle([24, 24, Wp - 24, Hp - 24], outline=(40, 40, 40), width=5)
    y = 50
    put(60, y, title, 60, (20, 20, 20), Wp - 120, center=True)
    y += 100
    put(60, y, "নাম: ____________________" if BN else "नाम: ____________________", 36, (60, 60, 60))
    y += 80
    # 1) trace
    put(60, y, "১) দাগ ধরে লেখো" if BN else "1) लकीर पर लिखो", 44, (200, 40, 90))
    y += 70
    tr = [str(x) for x in (ws.get("trace") or [])][:6]
    if tr:
        cw = (Wp - 120) // len(tr)
        for k, ch in enumerate(tr):
            x0 = 60 + k * cw
            fz = F(min(150, int(cw * 0.75)) if len(ch) <= 2 else min(70, int(cw * 0.5)))
            s_ = T(ch)
            d.text((x0 + (cw - d.textlength(s_, font=fz)) / 2, y), s_, font=fz, fill=(205, 205, 205),
                   stroke_width=2, stroke_fill=(150, 150, 150))
            d.rounded_rectangle([x0 + 10, y + 190, x0 + cw - 10, y + 330], radius=14, outline=(150, 150, 150), width=3)
        y += 360
    # 2) count
    put(60, y, "২) গুনে বাক্সে সংখ্যা লেখো" if BN else "2) गिनो और डिब्बे में लिखो", 44, (30, 120, 200))
    y += 70
    for it in (ws.get("count") or [])[:3]:
        n_ = max(1, min(9, int(str(it.get("n", 3))[:1] or 3)))
        for k in range(n_):
            cx, cy, r = 110 + k * 95, y + 45, 36
            pts = [(cx + (r if j % 2 == 0 else r * 0.45) * math.sin(j * math.pi / 5),
                    cy - (r if j % 2 == 0 else r * 0.45) * math.cos(j * math.pi / 5)) for j in range(10)]
            d.polygon(pts, outline=(40, 40, 40), width=3)
        d.text((110 + 9 * 95 - 40, y + 15), T(it.get("word", "")), font=F(34), fill=(40, 40, 40))
        d.rounded_rectangle([Wp - 190, y, Wp - 70, y + 90], radius=12, outline=(40, 40, 40), width=4)
        y += 120
    y += 20
    # 3) match
    pairs = [p for p in (ws.get("match") or []) if isinstance(p, (list, tuple)) and len(p) == 2][:4]
    if pairs:
        put(60, y, "৩) দাগ টেনে মেলাও" if BN else "3) रेखा खींचकर मिलाओ", 44, (40, 150, 70))
        y += 75
        right = [p[1] for p in pairs]
        random.Random(len(title)).shuffle(right)
        for k, (a_, _b) in enumerate(pairs):
            yy = y + k * 95
            d.text((90, yy), T(a_), font=F(42), fill=(20, 20, 20))
            d.ellipse([480, yy + 18, 500, yy + 38], fill=(20, 20, 20))
            d.ellipse([740, yy + 18, 760, yy + 38], fill=(20, 20, 20))
            d.text((800, yy), T(right[k]), font=F(42), fill=(20, 20, 20))
    pg = env("PAGE_NAME_BN" if BN else "PAGE_NAME_HI") or ""
    if pg:
        s_ = T(pg)
        d.text(((Wp - d.textlength(s_, font=F(30))) / 2, Hp - 80), s_, font=F(30), fill=(120, 120, 120))
    im.save(out, quality=95)
    return out


# ===================== v109: C3 - a daily 'শিখি' Short (one letter a day), C2 - a weekly rhyme video ===================
# (the letter-word pairs are plain everyday words; the rhymes are anonymous Bengali folk rhymes, centuries old -
# public domain)
BN_LETTERS = [("অ", "অজগর", "a big friendly cartoon python"), ("আ", "আম", "a ripe yellow mango"),
              ("ই", "ইঁদুর", "a cute little grey mouse"), ("ঈ", "ঈগল", "a brave eagle flying"),
              ("উ", "উট", "a smiling camel in the desert"), ("ঊ", "ঊষা", "a soft orange sunrise over a village"),
              ("ঋ", "ঋষি", "a kind old sage with a white beard under a tree"), ("এ", "একতারা", "a one-string folk instrument, ektara"),
              ("ঐ", "ঐরাবত", "a royal white elephant with a golden cloth"), ("ও", "ওল", "an elephant foot yam vegetable"),
              ("ঔ", "ঔষধ", "a small bottle of medicine and a spoon"), ("ক", "কলা", "a bunch of yellow bananas"),
              ("খ", "খরগোশ", "a fluffy white rabbit"), ("গ", "গরু", "a friendly brown cow in a green field"),
              ("ঘ", "ঘড়ি", "a round wall clock"), ("চ", "চাঁদ", "a smiling crescent moon in the night sky"),
              ("ছ", "ছাতা", "a colourful umbrella in the rain"), ("জ", "জাহাজ", "a big ship on the blue sea"),
              ("ঝ", "ঝুড়ি", "a woven bamboo basket full of fruit"), ("ট", "টিয়া", "a green parrot with a red beak"),
              ("ঠ", "ঠেলাগাড়ি", "a wooden hand cart"), ("ড", "ডিম", "two white eggs in a nest"),
              ("ঢ", "ঢাক", "a big festival drum, dhak, with white feathers"), ("ত", "তরমুজ", "a sliced red watermelon"),
              ("থ", "থালা", "a shiny brass plate"), ("দ", "দোলনা", "a swing hanging from a tree"),
              ("ধ", "ধান", "golden rice paddy plants in a field"), ("ন", "নৌকা", "a small wooden boat on a river"),
              ("প", "পাখি", "a little colourful bird on a branch"), ("ফ", "ফুল", "a bright red flower"),
              ("ব", "বই", "an open picture book"), ("ভ", "ভালুক", "a cuddly brown bear"),
              ("ম", "মাছ", "a happy orange fish in water"), ("য", "যাদুকর", "a friendly magician with a hat"),
              ("র", "রথ", "a colourful festival chariot"), ("ল", "লাটিম", "a spinning wooden top toy"),
              ("শ", "শাপলা", "a pink water lily on a pond"), ("ষ", "ষাঁড়", "a strong bull in a field"),
              ("স", "সূর্য", "a big smiling sun"), ("হ", "হাতি", "a friendly grey elephant")]
RHYMES = [
    {"title": "আয় আয় চাঁদ মামা", "pic": "a smiling full moon over a Bengal village at night, a mother holding a baby on a veranda",
     "lines": ["আয় আয় চাঁদ মামা টি দিয়ে যা,", "চাঁদের কপালে চাঁদ টি দিয়ে যা।", "ধান ভানলে কুঁড়ো দেব,",
               "মাছ কাটলে মুড়ো দেব,", "কালো গাইয়ের দুধ দেব,", "দুধ খাবার বাটি দেব,", "চাঁদের কপালে চাঁদ টি দিয়ে যা।"]},
    {"title": "বৃষ্টি পড়ে টাপুর টুপুর", "pic": "gentle rain over a village river, children watching from a hut, green fields",
     "lines": ["বৃষ্টি পড়ে টাপুর টুপুর, নদেয় এল বান,", "শিব ঠাকুরের বিয়ে হল, তিন কন্যা দান।",
               "এক কন্যা রাঁধেন বাড়েন, এক কন্যা খান,", "এক কন্যা না পেয়ে বাপের বাড়ি যান।"]},
    {"title": "হাট্টিমাটিম টিম", "pic": "funny cute imaginary creatures with two horns laying eggs in a field, colourful",
     "lines": ["হাট্টিমাটিম টিম,", "তারা মাঠে পাড়ে ডিম,", "তাদের খাড়া দুটো শিং,", "তারা হাট্টিমাটিম টিম।"]},
    {"title": "আতা গাছে তোতা পাখি", "pic": "a green parrot on a custard apple tree and bees around a pomegranate tree",
     "lines": ["আতা গাছে তোতা পাখি,", "ডালিম গাছে মৌ,", "এত ডাকি তবু কথা", "কও না কেন বউ?"]},
    {"title": "খোকা ঘুমোলো পাড়া জুড়োলো", "pic": "a baby sleeping peacefully in a village home at night, birds on paddy fields",
     "lines": ["খোকা ঘুমোলো, পাড়া জুড়োলো, বর্গি এল দেশে,", "বুলবুলিতে ধান খেয়েছে, খাজনা দেব কিসে?",
               "ধান ফুরোলো, পান ফুরোলো, খাজনার উপায় কী?", "আর ক'টা দিন সবুর করো, রসুন বুনেছি।"]},
    {"title": "ঘুম পাড়ানি মাসি পিসি", "pic": "two kind aunties visiting a sleepy child at night, stars, soft lamp light",
     "lines": ["ঘুম পাড়ানি মাসি পিসি মোদের বাড়ি এসো,", "খাট নেই, পালং নেই, চোখ পেতে বোসো।",
               "বাটা ভরে পান দেব, গাল ভরে খেয়ো,", "খোকার চোখে ঘুম নেই, ঘুম দিয়ে যেয়ো।"]},
    {"title": "নোটন নোটন পায়রাগুলি", "pic": "pigeons by a river, children bathing on the other bank, big fish jumping",
     "lines": ["নোটন নোটন পায়রাগুলি ঝোটন বেঁধেছে,", "ওপারেতে ছেলেমেয়ে নাইতে নেমেছে।",
               "দুই ধারে দুই রুই কাতলা ভেসে উঠেছে,", "কে দেখেছে, কে দেখেছে? দাদা দেখেছে।"]},
]


def _kid_voice(text, out, style):
    """one recording for the children's extras: Gemini (1 request, while today's share lasts) or Chirp"""
    voice = NARRATOR_GEMINI[0]
    ok = False
    if extras.tts_keys() and extras.gemini_quota_left() and extras.tts_budget_left(TTS_USAGE) > 0:
        extras.TTS_STATE["off"] = False
        extras.TTS_USED[0] += 1
        try:
            ok = extras.tts_gemini(text, voice, style, LANGS["bn"]["name"], out, SR, max_tries=1)
        finally:
            extras.tts_budget_use(TTS_USAGE)
    if not ok and extras.chirp_ok(TTS_USAGE):
        ok = extras.chirp_tts(extras.strip_tags(text), voice, out, SR, TTS_USAGE, "bn")
    return ok and os.path.exists(out)


def _kid_picture(prompt, out, seed):
    try:
        if CF_QUOTA_OUT:
            raise RuntimeError("no pictures left today")
        with open(out, "wb") as f:
            f.write(cf_request(CF_MODEL, "bright cute children's cartoon illustration, simple shapes, soft colours, "
                                         f"no text: {prompt}", w=768, h=1024, seed=seed))
        return out
    except Exception as e:
        log("  picture for the children's extra:", str(e)[:100])
        Image.new("RGB", (768, 1024), (255, 236, 179)).save(out)
        return out


def _kid_frame(pic, out, big="", lines=(), hi=-1, title=""):
    """a 1080x1920 frame: the picture on top, then big words / the rhyme with the current line in colour"""
    VW, VH = 1080, 1920
    img = Image.new("RGB", (VW, VH), (255, 248, 225))
    p = Image.open(pic).convert("RGB")
    s = VW / p.width
    p = p.resize((VW, int(p.height * s)))
    top_h = int(VH * (0.5 if len(lines) <= 4 else 0.4))
    img.paste(p.crop((0, 0, VW, min(p.height, top_h))), (0, 0))
    d = ImageDraw.Draw(img)
    y = top_h + 30
    if title:
        rows, f, sz = extras._fit_text(d, title, FONT, VW - 80, 70, lines_max=1)
        for r in rows:
            d.text(((VW - d.textlength(r, font=f)) / 2, y), r, font=f, fill=(200, 40, 90))
            y += int(sz * 1.4)
    if big:
        rows, f, sz = extras._fit_text(d, big, FONT, VW - 80, 300, lines_max=1)
        for r in rows:
            d.text(((VW - d.textlength(r, font=f)) / 2, y), r, font=f, fill=(230, 60, 20), stroke_width=6,
                   stroke_fill=(255, 255, 255))
            y += int(sz * 1.15)
    for k, ln in enumerate(lines):
        rows, f, sz = extras._fit_text(d, ln, FONT, VW - 70, (110 if len(lines) == 1 else 64 if len(lines) <= 4 else 52),
                                       lines_max=2 if len(lines) <= 4 else 1)
        for r in rows:
            d.text(((VW - d.textlength(r, font=f)) / 2, y), r, font=f,
                   fill=(220, 30, 90) if k == hi or len(lines) == 1 else (70, 70, 70))
            y += int(sz * 1.3)
        y += 10
    img.save(out, quality=92)
    return out


def _kid_video(frames, wav, out):
    """frames: [(jpg, seconds)] + the voice -> a 9:16 video"""
    lst = out + ".txt"
    with open(lst, "w") as f:
        for jpg, sec in frames:
            f.write(f"file '{os.path.abspath(jpg)}'\nduration {max(0.4, sec):.2f}\n")
        f.write(f"file '{os.path.abspath(frames[-1][0])}'\n")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-i", wav,
                    "-vf", "scale=1080:1920,format=yuv420p", "-r", "25", "-c:v", "libx264", "-preset", "veryfast",
                    "-crf", "23", "-c:a", "aac", "-b:a", "160k", "-ac", "2", "-shortest", "-movflags", "+faststart", out],
                   check=True)
    return out


def _kid_post(video, thumb, title, desc, tags, lang, kind):
    out = {}
    if youtube_ready() and env("KIDS_EXTRA_YT") != "0":
        try:
            out["youtube"] = post_to_youtube(video, thumb, f"{title[:85]} #Shorts", desc, tags, lang)
            log(f"  {kind} on YouTube: {out['youtube']}")
        except Exception as e:
            log(f"  {kind} YouTube skipped:", str(e)[:150])
    if env("FB_REELS") != "0":
        try:
            out["facebook"] = extras.fb_post_reel(video, f"{title}\n\n{' '.join(tags[:3])}")
            log(f"  {kind} on Facebook: {out['facebook']}")
        except Exception as e:
            log(f"  {kind} Facebook skipped:", str(e)[:150])
    return out


TVEP = [None]                                        # (today's cartoon episode - for the 'how we make it' Short)
MAKING_POSES = [("front_relaxed", "neutral", None, 0.0, "সামনে থেকে"), ("tq_l", "happy", None, -0.45, "একটু ঘুরে"),
                ("side", None, None, None, "পাশ থেকে"), ("back", None, None, None, "পেছন থেকে"),
                ("wave", "happy", "wave", 0.0, "হাত নাড়া"), ("laugh", "laughing", "belly_laugh", 0.0, "হাসি"),
                ("scared", "scared", "scared", 0.0, "ভয়"), ("namaste", "happy", "namaste", 0.0, "নমস্কার")]


def alt_ending_short(history, lang, story=None):
    """30 Nov 2026 (owner: 'features no other channel has'): every Thursday '🔀 যদি অন্যভাবে শেষ হতো?' - Lumi Didi
    tells ANOTHER possible ending of today's story (a 'what if', never the real one), over its own last scene, and
    says the real ending is in the full video. New creative work, not a cut of the video. ALT_END=0 turns it off."""
    now = dt.datetime.now(extras.IST)
    ep = TVEP[0]
    if env("ALT_END") == "0" or lang != "bn" or not story or now.weekday() != int(env("ALT_END_DAY") or 3):
        return False
    st = extras._jl(KIDS_FILE, {})
    st = st if isinstance(st, dict) else {}
    wk = f"{now.isocalendar()[0]}-{now.isocalendar()[1]}"
    if st.get("alt_end_week") == wk or story.get("_part_continues"):
        return False
    gist = " ".join(str(story.get(k, "")) for k in ("title", "summary", "moral"))[:700]
    j = extras.load_json_loose(_gcall(
        f"Our Bengali family cartoon story: {gist}. Imagine ANOTHER possible ending (a playful 'what if', fiction) that "
        "does NOT reveal or contradict the real ending. Answer ONLY JSON: {\"say\": \"45-60 words of warm spoken "
        "Bengali for Lumi Didi: 'ভাবুন তো, যদি...' and the other ending, then 'আসল শেষটা কী হয়েছিল? দেখুন পুরো গল্পে!'\", "
        "\"lines\": [\"3 short Bengali lines for the screen (max 7 words each)\"]}", json_mode=True, temp=0.9,
        max_tokens=900, who="alt") or "")
    say = str((j or {}).get("say") or "").strip() if isinstance(j, dict) else ""
    lines = [str(x).strip() for x in ((j or {}).get("lines") or []) if str(x).strip()][:3] if isinstance(j, dict) else []
    if len(say) < 60 or not lines:
        return False
    pic = None
    if ep is not None:
        try:
            from tvtoon import kidsbot as tvk_
            pic = tvk_.still(ep, len(ep["scenes"]) - 1, os.path.join(WORK, "alt_scene.jpg"), 1280, 720)
        except Exception:
            pic = None
    pic = pic or os.path.join(WORK, "thumbnail.jpg")
    if not os.path.exists(pic):
        return False
    wav = os.path.join(WORK, "alt.wav")
    if not _kid_voice(say, wav, "Lumi Didi, warm and playful, telling a 'what if' ending to the whole family - natural, "
                                "not theatrical"):
        return False
    fr = [(_kid_frame(pic, os.path.join(WORK, f"alt_{k}.jpg"), lines=lines, hi=k, title="🔀 যদি অন্যভাবে শেষ হতো?"), 0)
          for k in range(len(lines))]
    from scipy.io import wavfile
    rate, a_ = wavfile.read(wav)
    each = len(a_) / rate / len(fr)
    v = _kid_video([(f_, each) for f_, _ in fr], wav, os.path.join(WORK, "alt_end.mp4"))
    t_ = re.sub(r"\s*\|.*$", "", str(story.get("title", "")))[:50]
    res = _kid_post(v, fr[0][0], f"যদি অন্যভাবে শেষ হতো? {t_}", f"যদি অন্যভাবে শেষ হতো? {t_}\nআসল শেষটা দেখুন পুরো গল্পে।",
                    ["#অন্যশেষ", "#বাংলাকার্টুন", "#Shorts"], lang, "another-ending Short")
    if res:
        st.update(alt_end_week=wk)
        extras._js(KIDS_FILE, st)
    return bool(res)


def week_recap_short(history, lang):
    """30 Nov 2026: every Saturday '🗓️ এই সপ্তাহের গল্প' - the week's stories in one minute: each one's own
    thumbnail and name, Lumi Didi says them. A missed story is found again. RECAP=0 turns it off."""
    now = dt.datetime.now(extras.IST)
    if env("RECAP") == "0" or lang != "bn" or now.weekday() != int(env("RECAP_DAY") or 5):
        return False
    st = extras._jl(KIDS_FILE, {})
    st = st if isinstance(st, dict) else {}
    wk = f"{now.isocalendar()[0]}-{now.isocalendar()[1]}"
    if st.get("recap_week") == wk:
        return False
    week = []
    for h in history[-30:]:
        try:
            t_ = dt.datetime.fromisoformat(str(h.get("date")))
        except Exception:
            continue
        if h.get("youtube") and h.get("title") and not h.get("kind") and h.get("lang", "bn") == "bn" and \
                (dt.datetime.now(dt.timezone.utc) - t_.replace(tzinfo=t_.tzinfo or dt.timezone.utc)).days < 7:
            week.append(h)
    week = week[-6:]
    if len(week) < 3:
        return False
    frames, names = [], []
    for k, h in enumerate(week):
        p_ = os.path.join(WORK, f"recap_{k}.jpg")
        try:
            r_ = requests.get(f"https://i.ytimg.com/vi/{h['youtube']}/hqdefault.jpg", timeout=30)
            if r_.status_code != 200 or len(r_.content) < 3000:
                continue
            with open(p_, "wb") as f_:
                f_.write(r_.content)
        except Exception:
            continue
        nm = re.sub(r"\s*\|.*$", "", str(h["title"])).strip()[:46]
        names.append(nm)
        frames.append(_kid_frame(p_, os.path.join(WORK, f"recap_f{k}.jpg"), lines=[nm], title="🗓️ এই সপ্তাহের গল্প"))
    if len(frames) < 3:
        return False
    say = "এই সপ্তাহে আমরা শুনেছি... " + "... ".join(names) + "... কোনটা দেখা হয়নি? সব গল্প আছে আমাদের চ্যানেলে!"
    wav = os.path.join(WORK, "recap.wav")
    if not _kid_voice(say, wav, "Lumi Didi, warm and cheerful, naming the week's stories to the family - natural pace"):
        return False
    from scipy.io import wavfile
    rate, a_ = wavfile.read(wav)
    each = len(a_) / rate / len(frames)
    v = _kid_video([(f_, each) for f_ in frames], wav, os.path.join(WORK, "recap.mp4"))
    keep = YT_KIDS[0]
    YT_KIDS[0] = "making_of"                          # (a list of the week's stories for the whole family)
    try:
        res = _kid_post(v, frames[0], "এই সপ্তাহের গল্প 🗓️ | এক মিনিটে সব গল্প", "এই সপ্তাহের সব গল্প:\n" +
                        "\n".join(f"• {n} - https://youtu.be/{h['youtube']}" for n, h in zip(names, week)),
                        ["#সপ্তাহেরগল্প", "#বাংলাকার্টুন", "#Shorts"], lang, "week recap Short")
    finally:
        YT_KIDS[0] = keep
    if res:
        st.update(recap_week=wk)
        extras._js(KIDS_FILE, st)
    return bool(res)


def character_card_post(history, lang, story=None):
    """30 Nov 2026: every Friday a character's 'পরিচয়-কার্ড' on Facebook - our own drawing of one of the week's
    characters with three fun facts from his story (people get to know the characters). CHAR_CARD=0 turns it off."""
    now = dt.datetime.now(extras.IST)
    ep = TVEP[0]
    if env("CHAR_CARD") == "0" or lang != "bn" or ep is None or not story or not env("FB_PAGE_TOKEN") or \
            now.weekday() != int(env("CHAR_CARD_DAY") or 4):
        return False
    st = extras._jl(KIDS_FILE, {})
    st = st if isinstance(st, dict) else {}
    wk = f"{now.isocalendar()[0]}-{now.isocalendar()[1]}"
    if st.get("char_card_week") == wk:
        return False
    import cairo
    from tvtoon import characters as CH_, sheets as SH_, puppet as PP_
    cast = [(k, v.get("actor")) for k, v in (ep.get("cast") or {}).items() if v.get("actor") in CH_.SPECS
            and not CH_.SPECS[v["actor"]].get("animal")]
    done_ = set(st.get("char_card_cast") or [])
    cast = [c for c in cast if c[1] not in done_] or cast
    if not cast:
        return False
    name, cid = cast[0]
    gist = " ".join(str(story.get(k, "")) for k in ("title", "summary"))[:600]
    j = extras.load_json_loose(_gcall(
        f"Character '{name}' of our Bengali family cartoon; his story: {gist}. Answer ONLY JSON: {{\"name_bn\": \"his "
        "name in Bengali script\", \"facts\": [\"3 short, funny or warm 'did you know' facts about him in simple "
        "Bengali (max 9 words each), true to the story\"]}}", json_mode=True, temp=0.8, max_tokens=600, who="card") or "")
    facts = [str(x).strip() for x in ((j or {}).get("facts") or []) if str(x).strip()][:3] if isinstance(j, dict) else []
    nm = str((j or {}).get("name_bn") or name).strip() if isinstance(j, dict) else name
    if len(facts) < 2:
        return False
    VW, VH = 1080, 1350
    font_ = FONT or find_font("bn")
    surf = cairo.ImageSurface(cairo.FORMAT_RGB24, VW, VH)
    ctx = cairo.Context(surf)
    g_ = cairo.LinearGradient(0, 0, 0, VH)
    g_.add_color_stop_rgb(0, 1.0, 0.93, 0.78)
    g_.add_color_stop_rgb(1, 0.98, 0.80, 0.62)
    ctx.set_source(g_)
    ctx.paint()
    pp = PP_.Puppet(CH_.SPECS[cid])
    stt = SH_.still_state(cid, pp, "happy", "namaste", 0.25, None)
    SH_.draw_still(ctx, pp, stt, VW * 0.27, VH * 0.93, VH * 0.70 / pp.P["H"])
    fp = os.path.join(WORK, "char_card.png")
    surf.write_to_png(fp)
    img = Image.open(fp).convert("RGB")
    d = ImageDraw.Draw(img)
    rows, f_, _sz = extras._fit_text(d, "চেনেন তো?", font_, VW - 80, 64, lines_max=1)
    d.text((60, 50), rows[0], font=f_, fill=(170, 30, 60))
    rows, f_, _sz = extras._fit_text(d, nm, font_, VW - 80, 96, lines_max=1)
    d.text((60, 130), rows[0], font=f_, fill=(40, 30, 60))
    y = 330
    for fact in facts:
        rows, f_, _sz = extras._fit_text(d, "• " + fact, font_, int(VW * 0.44), 44, lines_max=3)
        for r in rows:
            d.text((int(VW * 0.55), y), r, font=f_, fill=(60, 40, 40))
            y += int(_sz * 1.35)
        y += 30
    out = fp.replace(".png", ".jpg")
    img.save(out, quality=92)
    if DRY_RUN or MOCK:
        return False
    pid = extras.fb_photo(out, f"🎨 চেনেন তো? আমাদের কার্টুনের {nm}!\n\n" + "\n".join(f"• {x}" for x in facts)
                          + f"\n\n🎬 {re.sub(chr(10), ' ', str(story.get('title', '')))[:80]}")
    log("  character card on Facebook:", pid)
    st.update(char_card_week=wk, char_card_cast=sorted(done_ | {cid})[-60:])
    extras._js(KIDS_FILE, st)
    return bool(pid)


def character_playlist(results, lang, L, story=None):
    """30 Nov 2026: a playlist for each of our recurring characters ('গোপালের সব গল্প') - one liked story leads to the
    next. A character gets his playlist once he has been in 3 videos. CHAR_PLAYLIST=0 turns it off."""
    ep = TVEP[0]
    if env("CHAR_PLAYLIST") == "0" or not results.get("youtube") or ep is None or not story:
        return False
    from tvtoon import characters as CH_
    spoke = {}
    for sc in story.get("scenes", []):
        for ln in sc.get("lines", []):
            spoke[str(ln.get("speaker", ""))] = spoke.get(str(ln.get("speaker", "")), 0) + 1
    cast = sorted(((k, v.get("actor")) for k, v in (ep.get("cast") or {}).items() if v.get("actor") in CH_.SPECS),
                  key=lambda c: -spoke.get(c[0], 0))
    if not cast:
        return False
    name, cid = cast[0]
    st = extras._jl(KIDS_FILE, {})
    st = st if isinstance(st, dict) else {}
    seen = st.setdefault("char_seen", {})
    base_ = re.sub(r"_v[0-9a-f]{6}$|_[0-9a-f]{5}$", "", str(cid))     # (the same character in every story)
    seen[base_] = int(seen.get(base_, 0)) + 1
    extras._js(KIDS_FILE, st)
    if seen[base_] < 3:
        return False
    nm = str(CH_.SPECS[cid].get("name_bn") or "")
    nm = nm if re.search(r"[ঀ-৿]", nm) else name
    extras.yt_add_to_playlist(results["youtube"], (f"{nm}-এর সব গল্প" if lang == "bn" else f"{nm} की सारी कहानियाँ")
                              + f" | {L['playlist_tail']}", lang)
    log(f"  added to {nm}'s own playlist")
    return True


def making_of_short(history, lang):
    """30 Nov 2026 (owner: 'features no other channel has'): every Sunday one 'এভাবেই তৈরি হয় আমাদের কার্টুন' Short -
    one of the week's characters turns round on the drawing board (front, three-quarter, side, back), shows his
    faces and gestures, then steps into his scene. It shows the real work behind the channel (YouTube and Facebook
    value original, made-by-us content) and makes people curious about the characters. MAKING_OF=0 turns it off."""
    now = dt.datetime.now(extras.IST)
    ep = TVEP[0]
    # (owner, 14 Dec 2026 - Meta's Creator assistant: a behind-the-scenes Reel of how the characters are made works)
    # twice a week now: Wednesday + Sunday (MAKING_OF_DAYS="2,6"; MAKING_OF_DAY=n = only that day, as before)
    days_ = [int(x) for x in str(env("MAKING_OF_DAY") or env("MAKING_OF_DAYS") or "2,6").split(",") if x.strip().isdigit()]
    if env("MAKING_OF") == "0" or lang != "bn" or ep is None or now.weekday() not in days_:
        return False
    st = extras._jl(KIDS_FILE, {})
    st = st if isinstance(st, dict) else {}
    wk = f"{now.isocalendar()[0]}-{now.isocalendar()[1]}" + (f"-{now.weekday()}" if len(days_) > 1 else "")
    if st.get("making_of_week") == wk:
        return False
    import cairo
    from tvtoon import characters as CH_, sheets as SH_, puppet as PP_
    cast = [(k, v.get("actor")) for k, v in (ep.get("cast") or {}).items() if v.get("actor") in CH_.SPECS
            and not CH_.SPECS[v["actor"]].get("animal")]
    done_ = set(st.get("making_of_cast") or [])
    cast = [c for c in cast if c[1] not in done_] or cast
    if not cast:
        return False
    name, cid = cast[0]
    VW, VH = 1080, 1920
    font_ = FONT or find_font("bn")
    frames = []
    pp = PP_.Puppet(CH_.SPECS[cid])
    for i, (pose, emo, ges, turn, label) in enumerate(MAKING_POSES):
        surf = cairo.ImageSurface(cairo.FORMAT_RGB24, VW, VH)
        ctx = cairo.Context(surf)
        ctx.set_source_rgb(0.97, 0.95, 0.90)
        ctx.paint()
        ctx.set_source_rgba(0.55, 0.62, 0.75, 0.25)          # the drawing board's grid
        ctx.set_line_width(2)
        for x in range(0, VW, 60):
            ctx.move_to(x, 0)
            ctx.line_to(x, VH)
        for y in range(0, VH, 60):
            ctx.move_to(0, y)
            ctx.line_to(VW, y)
        ctx.stroke()
        stt = SH_.still_state(cid, pp, emo or "neutral", ges, turn or 0.0, None)
        if pose == "side":
            stt["side"] = {"d": 1, "mode": "stand", "t": 0.0}
        elif pose == "back":
            stt["back"] = True
        SH_.draw_still(ctx, pp, stt, VW / 2, VH * 0.80, VH * 0.62 / pp.P["H"])
        fp = os.path.join(WORK, f"making_{i}.png")
        surf.write_to_png(fp)
        img = Image.open(fp).convert("RGB")
        d = ImageDraw.Draw(img)
        nm_ = str(CH_.SPECS[cid].get("name_bn") or name)
        rows_ = [("এভাবেই তৈরি হয় আমাদের কার্টুন", 70, 70, (190, 40, 80)), (label, VH - 230, 80, (30, 90, 160))]
        if re.search(r"[ঀ-৿]", nm_):                  # (the Bengali font has no Latin letters)
            rows_.append((nm_, 170, 90, (40, 40, 60)))
        for txt_, y_, sz_, col_ in rows_:
            rows, f_, _sz = extras._fit_text(d, txt_, font_, VW - 100, sz_, lines_max=1)
            for r in rows:
                d.text(((VW - d.textlength(r, font=f_)) / 2, y_), r, font=f_, fill=col_)
        img.save(fp.replace(".png", ".jpg"), quality=92)
        frames.append(fp.replace(".png", ".jpg"))
    si = next((k for k, sc in enumerate(ep["scenes"]) if any(c.get("id") == cid for c in sc.get("cast") or [])), 0)
    scene_ = tvk_still = None
    try:
        from tvtoon import kidsbot as tvk_
        tvk_still = tvk_.still(ep, si, os.path.join(WORK, "making_scene.jpg"), 1280, 720)
    except Exception:
        tvk_still = None
    if tvk_still:
        img = Image.new("RGB", (VW, VH), (24, 22, 30))
        sc_ = Image.open(tvk_still).convert("RGB").resize((VW, int(VW * 720 / 1280)))
        img.paste(sc_, (0, (VH - sc_.height) // 2))
        d = ImageDraw.Draw(img)
        for txt_, y_ in (("তারপর সে নামে গল্পের ভেতরে", 300), ("পুরো গল্প আমাদের চ্যানেলে", VH - 380)):
            rows, f_, _sz = extras._fit_text(d, txt_, font_, VW - 100, 72, lines_max=1)
            for r in rows:
                d.text(((VW - d.textlength(r, font=f_)) / 2, y_), r, font=f_, fill=(255, 230, 120))
        scene_ = os.path.join(WORK, "making_scene_tall.jpg")
        img.save(scene_, quality=92)
    wav = os.path.join(WORK, "making.wav")
    say = (f"আজ দেখাই, কীভাবে তৈরি হয় আমাদের কার্টুনের {name}। প্রথমে আঁকা হয় তার চেহারা... তারপর সামনে, পাশে, "
           "পেছন থেকে - প্রতিটা দিক। হাসি, ভয়, নমস্কার - প্রতিটা ভঙ্গি আলাদা করে। তারপর তাকে নামানো হয় গল্পের "
           "জায়গায়, আর সে কথা বলে, হাঁটে, অভিনয় করে। পুরো গল্প দেখুন আমাদের চ্যানেলে!")
    if not _kid_voice(say, wav, "Lumi Didi, a warm, natural young woman showing the family how the cartoon is made - "
                                "friendly, conversational, not theatrical"):
        return False
    from scipy.io import wavfile
    rate, a_ = wavfile.read(wav)
    total = len(a_) / rate
    seq = [(frames[0], total * 0.16)] + [(f_, total * 0.075) for f_ in frames[1:]] + \
          ([(scene_, total * 0.315)] if scene_ else [(frames[-1], total * 0.315)])
    v = _kid_video(seq, wav, os.path.join(WORK, "making_of.mp4"))
    keep = YT_KIDS[0]
    YT_KIDS[0] = "making_of"                          # (a look behind the scenes for everybody - not 'made for kids')
    try:
        title = f"এভাবেই তৈরি হয় আমাদের কার্টুন: {name} | পর্দার আড়ালে"
        res = _kid_post(v, frames[0], title, f"{title}\nআমাদের কার্টুনের চরিত্র কীভাবে তৈরি হয় - আঁকা থেকে অভিনয় পর্যন্ত।",
                        ["#পর্দারআড়ালে", "#বাংলাকার্টুন", "#BehindTheScenes"], lang, "making-of Short")
    finally:
        YT_KIDS[0] = keep
    if res:
        st.update(making_of_week=wk, making_of_cast=sorted(done_ | {cid})[-60:])
        extras._js(KIDS_FILE, st)
    return bool(res)


# 30 Nov 2026: the days our characters themselves greet everybody (all communities' festivals; Eid's day depends on
# the moon - the window covers both likely days)
GREET_DAYS = [("--12-25", "--12-25", "বড়দিন"), ("--01-01", "--01-01", "নতুন বছর"), ("2027-03-10", "2027-03-11", "ঈদ"),
              ("2027-04-15", "2027-04-15", "পয়লা বৈশাখ"), ("--08-15", "--08-15", "স্বাধীনতা দিবস"),
              ("--01-26", "--01-26", "প্রজাতন্ত্র দিবস")]
FEST_BN = {"Durga Puja": "দুর্গাপুজো", "Kojagari Lakshmi Puja": "লক্ষ্মীপুজো", "Kali Puja / Diwali": "কালীপুজো আর দীপাবলি",
           "Saraswati Puja": "সরস্বতী পুজো", "Maha Shivaratri": "শিবরাত্রি", "Bhoot Chaturdashi": "ভূত চতুর্দশী"}


def greet_day():
    now = dt.datetime.now(extras.IST).date()
    for st_, en_, name in GREET_DAYS:
        try:
            if st_.startswith("--"):
                a, b = dt.date(now.year, int(st_[2:4]), int(st_[5:7])), dt.date(now.year, int(en_[2:4]), int(en_[5:7]))
            else:
                a, b = dt.date.fromisoformat(st_), dt.date.fromisoformat(en_)
            if a <= now <= b:
                return name
        except Exception:
            continue
    f = extras.festival_today("cartoon")
    return FEST_BN.get(f[0], f[0]) if f else None


ORDERS_URL = os.environ.get("ORDERS_URL") or "https://raw.githubusercontent.com/Sumonsham/horror-story-bot/bot-state/control.json"
ORDERS_NOW = []       # the owner's plain-word orders for the story being written now
STORY_TITLE = [""]    # the title of the video being made (the title designer, the storyboard)


CHAR_DAY_STARS = ["Gopal", "Birbal", "Bhutu", "Tukai", "Didima", "Sumon", "Sayan", "Lumi Didi", "Akbar"]


def character_short(history, lang, story=None):
    """30 Nov 2026 (owner: 'features no other channel has'): every Wednesday one character of the week's cartoon
    speaks to us HIMSELF - 'আমার মনের কথা': who he is, what really went on in his story, one secret thought - in his
    own voice, lip-synced, in his own place, as a tall Short. The characters become people the audience knows and
    follows. Written fresh by Gemini from his own story (nothing copied). CHAR_SHORT=0 turns it off."""
    now = dt.datetime.now(extras.IST)
    ep = TVEP[0]
    st = extras._jl(KIDS_FILE, {})
    st = st if isinstance(st, dict) else {}
    fest = greet_day() if env("FEST_GREET") != "0" else None
    if fest and st.get("fest_greet") == f"{now.date().isoformat()}:{fest}":
        fest = None                                   # (one greeting a festival day)
    if fest and any(str(v).endswith(f":{fest}") and str(v)[:10] >= (now.date() - dt.timedelta(days=3)).isoformat()
                    for v in [st.get("fest_greet", "")]):
        fest = None                                   # (a two-day festival: one greeting)
    star = None
    try:                                              # owner 30 Nov: every main character has its own day
        import channel_plus
        star = None if fest else channel_plus.character_day(CHAR_DAY_STARS)
        if star and st.get("char_day") == now.date().isoformat():
            star = None
    except Exception:
        star = None
    if env("CHAR_SHORT") == "0" or lang != "bn" or ep is None or not story or \
            (not fest and not star and now.weekday() != int(env("CHAR_SHORT_DAY") or 2)):
        return False
    wk = f"{now.isocalendar()[0]}-{now.isocalendar()[1]}"
    if not fest and not star and st.get("char_short_week") == wk:
        return False
    from tvtoon import characters as CH_, kidsbot as tvk_
    cast = [(k, v.get("actor")) for k, v in (ep.get("cast") or {}).items() if v.get("actor") in CH_.SPECS
            and not CH_.SPECS[v["actor"]].get("animal")]
    spoke = {}
    for sc in story.get("scenes", []):
        for ln in sc.get("lines", []):
            spoke[str(ln.get("speaker", ""))] = spoke.get(str(ln.get("speaker", "")), 0) + 1
    cast.sort(key=lambda c: -spoke.get(c[0], 0))
    if star:
        from tvtoon import kids as kids_
        sid_ = kids_._match(star)
        if sid_ and sid_ in CH_.SPECS and not CH_.SPECS[sid_].get("animal"):
            cast = [(star, sid_)] + [c for c in cast if c[1] != sid_]
        else:
            star = None
    if not cast:
        return False
    name, cid = cast[0]
    gist = " ".join(str(story.get(k, "")) for k in ("title", "summary", "moral"))[:600]
    if fest:
        txt = _gcall(f"You are {name}, a character of our Bengali family cartoon (your story: {gist}). Today is {fest}. "
                     "Greet ALL the viewers and their families for it yourself, warmly, in 40-60 words of natural "
                     "spoken Bengali (Bengali script): one line in your own character's manner about how you spend the "
                     "day, then a heartfelt wish for everyone. Respectful, inclusive of everybody, no comparing "
                     "religions, no asking for comments or likes. Answer ONLY the words to say.", temp=0.8,
                     max_tokens=600, who="character")
    elif star:
        in_story = spoke.get(name, 0) > 0
        txt = _gcall(f"You are {name}, a recurring character of our Bengali family cartoon"
                     + (f" (your story this week: {gist})" if in_story else "") + ". Today is YOUR OWN DAY on our "
                     "channel. Speak to the viewers YOURSELF for about 25 seconds (55-75 words) in natural spoken Bengali "
                     "(Bengali script): start with the joy that today is your day ('আজ আমার দিন!'), say who you are in "
                     "one line, what you love most, one small funny or touching memory in your own manner, and thank "
                     "everyone for watching your stories on the channel. First person, warm, true to your character; no "
                     "real people, no asking for comments or likes. Answer ONLY the words to say.", temp=0.8,
                     max_tokens=800, who="character")
    else:
        txt = _gcall(f"You are {name}, a character of our Bengali family cartoon. Your story this week: {gist}. Speak to "
                     "the viewers YOURSELF for about 25 seconds (55-75 words) in natural spoken Bengali (Bengali script): "
                     "who you are in one line, what you really felt or thought during your story (something the story did "
                     "not show), one small funny or touching secret, and at the end ask people to watch your whole story "
                     "on the channel. First person, warm and true to your character; no new facts that contradict the "
                     "story, no real people, no asking for comments or likes. Answer ONLY the words to say.", temp=0.8,
                     max_tokens=800, who="character")
    say = re.sub(r"\s+", " ", str(txt or "")).strip().strip('"')
    if len(say) < 60 or not re.search(r"[ঀ-৿]", say):
        return False
    sp = CH_.SPECS[cid]
    female = sp.get("costume", {}).get("type") in ("saree", "frock") or sp.get("gender") == "female"
    heads = float(sp.get("heads") or 5)
    ag = "child" if heads < 4 else "old" if (sp.get("age") or 30) >= 60 else "adult"
    voice = GEMINI_POOL[("female" if female else "male", ag)][0]
    wav = os.path.join(WORK, "char_short.wav")
    ok = False
    if extras.tts_keys() and extras.gemini_quota_left() and extras.tts_budget_left(TTS_USAGE) > 0:
        extras.TTS_STATE["off"] = False
        extras.TTS_USED[0] += 1
        try:
            ok = extras.tts_gemini(say, voice, f"{name}, speaking warmly and naturally to the viewers, like a real "
                                               "person, not stage acting", LANGS["bn"]["name"], wav, SR, max_tries=1)
        finally:
            extras.tts_budget_use(TTS_USAGE)
    if not ok:
        return False
    si = next((k for k, sc in enumerate(ep["scenes"]) if any(c.get("id") == cid for c in sc.get("cast") or [])), 0)
    from scipy.io import wavfile
    rate, a_ = wavfile.read(wav)
    du = len(a_) / rate
    lead = 0.6
    full = os.path.join(WORK, "char_short_full.wav")
    import numpy as _np_
    pad = _np_.zeros(int(rate * lead), dtype=a_.dtype)
    wavfile.write(full, rate, _np_.concatenate([pad, a_, _np_.zeros(int(rate * 0.8), dtype=a_.dtype)]))
    spec = tvk_.part_spec(ep, si, [{"speaker": name, "text": say, "emotion": "happy"}], [(lead, du, False, say)],
                          [wav], du + lead + 0.8, 1080, 1920, 25)
    spec["cast"] = [c for c in spec["cast"] if c.get("id") == cid] or spec["cast"][:1]
    keep_ = {c.get("id") for c in spec["cast"]} | set((spec.get("vehicles") or {}) if isinstance(spec.get("vehicles"), dict) else [])
    spec["beats"] = [b for b in spec.get("beats") or [] if not b.get("who") or b.get("who") in keep_]   # (10 Dec 2026)
    spec["life"] = False                              # a beat for a character not in this Short crashed it ('acts')
    clip = os.path.join(WORK, "char_short.mp4")
    tvk_.render_part(spec, full, clip, 1080, 1920, 25, SR, WORK)
    nm_ = str(sp.get("name_bn") or "")
    nm_ = nm_ if re.search(r"[ঀ-৿]", nm_) else name
    title = (f"{nm_}-এর {fest}-র শুভেচ্ছা 🎉" if fest else f"🎂 আজ {nm_}-এর দিন! | {nm_}-এর মনের কথা" if star
             else f"{nm_}-এর মনের কথা | আমাদের কার্টুনের চরিত্র নিজেই বলছে")
    thumb_ = os.path.join(WORK, "char_short.jpg")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "2", "-i", clip, "-frames:v", "1", thumb_])
    res = _kid_post(clip, thumb_, title, f"{title}\n{say}", ["#মনেরকথা", "#বাংলাকার্টুন", "#Shorts"], lang,
                    "character Short")
    if res:
        if fest:
            st.update(fest_greet=f"{now.date().isoformat()}:{fest}")
        elif star:
            st.update(char_day=now.date().isoformat())
        else:
            st.update(char_short_week=wk)
        extras._js(KIDS_FILE, st)
    return bool(res)


def learn_short(history, lang):
    """C3: every morning (8 AM run) one Bengali letter: the letter big, a picture, Lumi Didi says it twice
    ('অ - অ-তে অজগর!'). Small children learn by repeating; parents search for exactly this."""
    slot_h = int(str(SLOT).split("@")[1]) if SLOT and "@" in str(SLOT) else None
    if lang != "bn" or env("LEARN_SHORT") != "1" or slot_h != 8:   # (17 Nov: the page is for EVERYONE - only if switched on)
        return False
    st = extras._jl(KIDS_FILE, {})
    st = st if isinstance(st, dict) else {}
    today = dt.datetime.now(extras.IST).date().isoformat()
    if st.get("learn_day") == today:
        return False
    k = int(st.get("learn_i") or 0) % len(BN_LETTERS)
    letter, word, pic_p = BN_LETTERS[k]
    pic = _kid_picture(pic_p, os.path.join(WORK, "learn_pic.jpg"), 100 + k)
    wav = os.path.join(WORK, "learn.wav")
    if not _kid_voice(f"{letter}! {letter}-তে {word}! ... বলো তো সবাই, {letter}-তে {word}!", wav,
                      "Lumi Didi, a warm cheerful young teacher, saying it slowly and clearly to small children, "
                      "with a happy smile in the voice"):
        return False
    a = _kid_frame(pic, os.path.join(WORK, "learn_a.jpg"), big=letter, lines=[word],
                   title="শিখি মজায়")
    v = _kid_video([(a, 8.0)], wav, os.path.join(WORK, "learn_short.mp4"))
    title = f"{letter}-তে {word} | বাংলা বর্ণমালা শিখি | শিখি মজায়"
    res = _kid_post(v, a, title, f"{title}\nছোট্টদের জন্য রোজ একটা নতুন অক্ষর। সায়নের সঙ্গে শিখি!",
                    ["#বাংলাবর্ণমালা", "#শিখিমজায়", "#ছোটদেরগল্প"], lang, "learning Short")
    if res:
        st.update(learn_day=today, learn_i=k + 1)
        extras._js(KIDS_FILE, st)
    return bool(res)


def rhyme_video(history, lang):
    """C2: every Sunday morning one old Bengali rhyme - a picture, the words big with the line being said in colour,
    Lumi Didi chanting it twice in a sing-song way. Children play rhymes again and again."""
    slot_h = int(str(SLOT).split("@")[1]) if SLOT and "@" in str(SLOT) else None
    now = dt.datetime.now(extras.IST)
    if (lang != "bn" or env("RHYME") != "1" or slot_h != 8     # (17 Nov: the page is for EVERYONE - only if switched on)
            or now.weekday() != int(env("RHYME_DAY") or 6)):
        return False
    st = extras._jl(KIDS_FILE, {})
    st = st if isinstance(st, dict) else {}
    if st.get("rhyme_day") == now.date().isoformat():
        return False
    k = int(st.get("rhyme_i") or 0) % len(RHYMES)
    rh = RHYMES[k]
    pic = _kid_picture(rh["pic"], os.path.join(WORK, "rhyme_pic.jpg"), 300 + k)
    text = " ".join(rh["lines"])
    wav = os.path.join(WORK, "rhyme.wav")
    if not _kid_voice(f"{text} ... আবার একবার, সবাই মিলে! ... {text}", wav,
                      "Lumi Didi chanting an old Bengali nursery rhyme for small children: a cheerful sing-song "
                      "chant with a clear, steady, bouncy rhythm, every line in the same beat"):
        return False
    from scipy.io import wavfile
    rate, a_ = wavfile.read(wav)
    total = len(a_) / rate
    weights = [len(x) for x in rh["lines"]] * 2
    gap = 1.2                                          # ('আবার একবার' between the two rounds)
    unit = (total - gap) / max(1, sum(weights))
    frames = []
    for rnd in range(2):
        for i, ln in enumerate(rh["lines"]):
            fr = _kid_frame(pic, os.path.join(WORK, f"rhyme_{rnd}_{i}.jpg"), lines=rh["lines"], hi=i, title=rh["title"])
            frames.append((fr, len(ln) * unit))
        if rnd == 0:
            frames.append((_kid_frame(pic, os.path.join(WORK, "rhyme_again.jpg"), lines=["আবার একবার, সবাই মিলে!"],
                                      title=rh["title"]), gap))
    v = _kid_video(frames, wav, os.path.join(WORK, "rhyme.mp4"))
    title = f"{rh['title']} | বাংলা ছড়া | ছোটদের ছড়া"
    res = _kid_post(v, frames[0][0], title, f"{title}\nপুরনো বাংলা ছড়া - ছোট্টদের সঙ্গে গলা মিলিয়ে বলুন।",
                    ["#বাংলাছড়া", "#ছোটদেরছড়া", "#ছড়া"], lang, "rhyme video")
    if res:
        st.update(rhyme_day=now.date().isoformat(), rhyme_i=k + 1)
        extras._js(KIDS_FILE, st)
    return bool(res)


WATCH_FILE = os.path.join(HERE, "assets", "watchdog.json")
FOLLOW_FILE = os.path.join(HERE, "assets", "followers.json")


def cartoon_watchdog(history):
    """X1: a cartoon of the last two days that should be out but is not -> one Telegram note"""
    if env("WATCHDOG") == "0":
        return []
    now = dt.datetime.now(extras.IST)
    posted = {h.get("slot") for h in history if h.get("slot") and (h.get("facebook") or h.get("youtube"))}
    data = extras._jl(WATCH_FILE, {})
    data = data if isinstance(data, dict) else {}
    told = set(data.get("told") or [])
    miss = []
    for back in (1, 0):
        day = (now - dt.timedelta(days=back)).date()
        for (_hh, _mm, h) in TRIGGERS:
            key = f"{day.isoformat()}@{h}"
            due = dt.datetime(day.year, day.month, day.day, h, 30, tzinfo=extras.IST)
            if now > due + dt.timedelta(minutes=30) and key not in posted and key not in told:
                miss.append(key)
    if miss:
        extras.telegram("⚠️ কার্টুন: এই ভিডিও(গুলো) যায়নি: " + ", ".join(
            f"{k.split('@')[0]} {k.split('@')[1]}:00" for k in miss)
            + "\nদেখে নিন: GitHub → hindi-story-bot → Actions-এ ওই সময়ের run লাল কিনা, আর cron-job.org-এ job চলেছিল কিনা।")
        told |= set(miss)
        data["told"] = sorted(told)[-40:]
        extras._js(WATCH_FILE, data)
    return miss


def cartoon_followers(history):
    """H5 for the cartoon page: followers once a day; a drop -> Telegram note with the day's posts"""
    page, token = env("FB_PAGE_ID"), env("FB_PAGE_TOKEN")
    if not (page and token) or env("FOLLOWER_WATCH") == "0":
        return None
    today = dt.datetime.now(extras.IST).date()
    d = extras._jl(FOLLOW_FILE, {})
    d = d if isinstance(d, dict) else {}
    if today.isoformat() in d:
        return None
    js = requests.get(f"{extras.GRAPH}/{page}", params={"fields": "followers_count,fan_count", "access_token": token},
                      timeout=30).json()
    n = int(js.get("followers_count") or js.get("fan_count") or 0)
    if not n:
        return None
    prev = sorted(k for k in d if k < today.isoformat())
    d[today.isoformat()] = n
    extras._js(FOLLOW_FILE, {k: v for k, v in d.items() if k >= (today - dt.timedelta(days=60)).isoformat()})
    if prev:
        last = int(d[prev[-1]])
        log(f"  cartoon followers: {n} ({n - last:+d})")
        if n - last <= -max(3, int(last * 0.01)):
            fl = extras._jl(extras.FEED_FILE, {})
            y = (today - dt.timedelta(days=1)).isoformat()
            kinds = (fl.get(y) or []) if isinstance(fl, dict) else []
            extras.telegram(f"⚠️ কার্টুন পেজে follower কমেছে: {last} → {n} ({n - last})। গতকাল পেজে গিয়েছিল "
                            f"{len(kinds)}টা পোস্ট ({', '.join(sorted(set(kinds))) or 'হিসেব নেই'})।")
    return n


def jingle_wav(path):
    """C5: the show's 3-second tune - always the SAME (children recognise it): a bright bell-like melody"""
    import numpy as np
    sr = 44100
    notes = [(523.25, 0.22), (659.25, 0.22), (783.99, 0.22), (1046.5, 0.36), (880.0, 0.22), (1046.5, 0.6)]
    out = []
    for f, d in notes:
        n = int(sr * d)
        tt = np.arange(n) / sr
        env_ = np.exp(-tt * 5.5)
        tone = (np.sin(2 * np.pi * f * tt) + 0.35 * np.sin(2 * np.pi * 2 * f * tt) + 0.15 * np.sin(2 * np.pi * 3 * f * tt))
        out.append(tone * env_)
    a = np.concatenate(out)
    a = np.concatenate([a, np.zeros(int(sr * 0.4))]) * 0.5
    from scipy.io import wavfile
    wavfile.write(path, sr, (np.clip(a, -1, 1) * 32767).astype(np.int16))
    return path


def add_jingle(video, at):
    """the tune mixed softly into the video's sound at 'at' seconds (Lumi Didi's hello) - the picture is untouched"""
    jw = jingle_wav(os.path.join(WORK, "jingle.wav"))
    tmp = video + ".j.mp4"
    ms = int(max(0.0, at) * 1000)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", video, "-i", jw, "-filter_complex",
                    f"[1:a]adelay={ms}|{ms},volume=0.45[j];[0:a][j]amix=inputs=2:duration=first:normalize=0[a]",
                    "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", tmp], check=True)
    os.replace(tmp, video)
    log(f"  the show's tune added at {at:.1f} s")


def worksheet_post(story, category, title, lang):
    """v100: 'শিখি মজায়' days - a printable worksheet for the same lesson (Facebook photo + Telegram channel)"""
    if category != "learn" or env("WORKSHEET") == "0":
        return False
    BN = lang == "bn"
    ws = _gem_kids(f"Make a printable worksheet for small children (3-6 years) for this lesson video: '{title}'. In "
                   f"{'Bengali' if BN else 'Hindi'} script only. Answer ONLY JSON: {{\"trace\": [up to 6 letters, "
                   "numbers or very short words from the lesson to trace], \"count\": [3 items: {\"word\": \"a thing "
                   "from the lesson\", \"n\": 1-9}], \"match\": [4 pairs [\"item\", \"what it matches\"] from the lesson "
                   "(e.g. a letter and a word that starts with it, a colour and a thing of that colour)]}")
    if not isinstance(ws, dict) or not ws.get("trace"):
        return False
    img = worksheet_png(ws, ("কাজের পাতা: " if BN else "अभ्यास पत्र: ") + re.sub(r"^.*?:\s*", "", title)[:40], lang,
                        os.path.join(WORK, "worksheet.jpg"))
    msg = ("✏️ আজকের 'শিখি মজায়'-এর কাজের পাতা - ছাপিয়ে নিয়ে ছোট্টদের দিয়ে করান।" if BN else
           "✏️ आज के 'सीखो मज़े से' का अभ्यास पत्र - प्रिंट करके बच्चों से करवाइए।") + f"\n\n🎬 {title}"
    extras.fb_photo(img, msg)
    try:
        extras.tg_channel_post(ASSETS, msg, img)
    except Exception:
        pass
    log("  worksheet posted")
    return True


def moral_card_post(history, lang):
    """v100: once a week (Sunday) - the week's lesson as a bright card: 'এই সপ্তাহে সায়ন শিখল: ...'"""
    now = dt.datetime.now(extras.IST)
    if now.weekday() != 6 or env("MORAL_CARD") == "0":
        return False
    st = _jload(KIDS_FILE, {}) if "_jload" in globals() else extras._jl(KIDS_FILE, {})
    st = st if isinstance(st, dict) else {}
    wk = f"{now.isocalendar()[0]}-W{now.isocalendar()[1]:02d}"
    if st.get("moral_week") == wk:
        return False
    BN = lang == "bn"
    morals = [str(h.get("moral")) for h in history[-25:] if h.get("moral") and h.get("lang") == lang]
    if not morals:
        return False
    got = _gem_kids(f"These are the lessons of this week's children's cartoons: {json.dumps(morals[-14:], ensure_ascii=False)}. "
                    f"Write ONE short, warm line in {'Bengali (Kolkata)' if BN else 'Hindi'} (max 12 words) - the most "
                    "useful lesson for children, said simply. Answer ONLY JSON: {\"line\": \"..\"}")
    line = str((got or {}).get("line") or morals[-1]).strip()
    W_, H_ = 1080, 1080
    im = Image.new("RGB", (W_, H_), (255, 244, 214))
    d = ImageDraw.Draw(im)
    for k in range(H_):                                # soft sunny gradient
        c = int(255 - k * 0.06)
        d.line([(0, k), (W_, k)], fill=(255, max(200, c), max(150, int(214 - k * 0.06))))
    d.rounded_rectangle([50, 50, W_ - 50, H_ - 50], radius=50, outline=(255, 140, 60), width=10)
    T = lambda s: extras.fit_glyphs(str(s), FONT)
    head = T("এই সপ্তাহে সায়ন শিখল" if BN else "इस हफ़्ते सायन ने सीखा")
    f1 = extras._font(FONT, 70)
    d.text(((W_ - d.textlength(head, font=f1)) / 2, 150), head, font=f1, fill=(220, 70, 40))
    words, rows, cur = T(line).split(), [], ""
    f2 = extras._font(FONT, 78)
    for w_ in words:
        if cur and d.textlength(cur + " " + w_, font=f2) > W_ - 200:
            rows.append(cur)
            cur = w_
        else:
            cur = (cur + " " + w_).strip()
    rows.append(cur)
    y = 420 - len(rows) * 45
    for r_ in rows:
        d.text(((W_ - d.textlength(r_, font=f2)) / 2, y), r_, font=f2, fill=(40, 40, 60))
        y += 110
    pg = T(env("PAGE_NAME_BN" if BN else "PAGE_NAME_HI") or "")
    if pg:
        f3 = extras._font(FONT, 40)
        d.text(((W_ - d.textlength(pg, font=f3)) / 2, H_ - 160), pg, font=f3, fill=(120, 90, 60))
    out = os.path.join(WORK, "moral_card.jpg")
    im.save(out, quality=93)
    msg = (("🌟 এই সপ্তাহে সায়ন শিখল: " if BN else "🌟 इस हफ़्ते सायन ने सीखा: ") + line)
    extras.fb_photo(out, msg)
    try:
        extras.tg_channel_post(ASSETS, msg, out)
    except Exception:
        pass
    st["moral_week"] = wk
    extras._js(KIDS_FILE, st)
    log("  weekly lesson card posted")
    return True


HOOK_FILE = os.path.join(HERE, "assets", "hook_test.json")


def hook_window(segs, part_times, story, style, max_len=None):
    """v100: a Reel that OPENS on its best moment: 'voice' = Sayan's question / a funny line, 'sound' = a big laugh or
    an exciting shout. Starts at the start of that line, ends at the end of a line within the Reel length."""
    max_len = float(max_len or env("REEL_SECONDS") or 30)
    if not segs or len(part_times) < 3:
        return None
    lines = {str(ln.get("text", "")).strip(): ln for sc in story.get("scenes", []) for ln in sc.get("lines", [])}
    lo, hi = part_times[1], part_times[1] + (part_times[-1] - part_times[1]) * 0.8
    best, bs = None, 0
    for s, d, nar, tx in segs:
        if not (lo <= s <= hi) or s + max_len > (segs[-1][0] + segs[-1][1]):
            continue
        ln = lines.get(str(tx).strip()) or {}
        emo = str(ln.get("emotion", "")).lower()
        spk = str(ln.get("speaker", "")).lower()
        if style == "sound":
            sc_ = (3 if emo in ("laughing", "excited", "scared", "shout") else 0) + (1 if "!" in str(tx) else 0)
        else:
            sc_ = (3 if "sayan" in spk or "সায়ন" in spk else 0) + (2 if "?" in str(tx) else 0) + (0 if nar else 1)
        if sc_ > bs:
            best, bs = s, sc_
    if best is None or bs < 2:
        return None
    start, end = max(0.0, best - 0.2), best
    for s, d, *_ in segs:
        if s >= best and s + d - start <= max_len:
            end = s + d
    if end - start < 12:
        return None
    log(f"  Reel opens on {'a big laugh / excitement' if style == 'sound' else 'Sayan / a funny line'} at {best:.0f} s")
    return start, end + 0.5


def grow(video, story, title, lang, L, category, tags, results, history, page):
    """Extra reach after the main post: Reel + Short teaser, first comment, playlist. Never stops the run.
    (Kids videos on YouTube have comments switched off by YouTube, so the question goes only to Facebook.)"""
    out = {}
    part_times, segs = TIMELINE[0], TIMELINE[1]
    teaser = os.path.join(WORK, "teaser.mp4")
    # v106 (Facebook's numbers, 17 Nov 2026: 2 s average watch on a 45 s Reel): the Reel opens with the story's
    # QUESTION in big letters ('লাল পায়ের ছাপ কার?') and the title small under it - a title alone does not hold anyone
    tl_ = str(story.get("tagline") or story.get("thumbnail_text") or "").strip()
    clean_t = re.sub(r"\s*\|.*$", "", title).strip()
    top_, sub_ = ((tl_, clean_t) if tl_.endswith(("?", "?")) and env("REEL_QUESTION_TOP") != "0" else (clean_t, tl_))
    cta_ = L["cta"] if env("REEL_LINK_IN_CAPTION") == "1" else \
        ("পুরো গল্পের লিংক কমেন্টে" if lang == "bn" else "पूरी कहानी का लिंक कमेंट में")
    try:
        st, en = extras.pick_window(segs, part_times, story.get("teaser_scene") or 2)
        if env("HOOK_TEST") != "0":                  # v100: the Reel starts on its best moment (two kinds, learned)
            try:
                STATE["hook_style"] = extras.hook_pick(HOOK_FILE, history)
                hw_ = hook_window(segs, part_times, story, STATE["hook_style"])
                if hw_:
                    st, en = hw_
            except Exception as e:
                log("  Reel opening test skipped:", str(e)[:100])
        src = None
        try:
            src = portrait_source(st, en, lang)          # the cartoon itself filmed in 9:16 (looks native on phones)
        except Exception as e:
            log("  9:16 teaser picture not made, using the wide one:", str(e)[:150])
        if src:
            path, off = src
            extras.make_teaser(path, st - off, en - off, teaser, FONT, top_,
                               cta_, WORK, colors=((255, 225, 0), (255, 60, 120)), vertical=True, tagline=sub_)
        else:
            extras.make_teaser(video, st, en, teaser, FONT, top_, cta_, WORK, tagline=sub_,
                               colors=((255, 225, 0), (255, 60, 120)))
        log(f"Teaser ready ({en - st:.0f} s, from {st:.0f} s)")
    except Exception as e:
        log("  teaser skipped:", str(e)[:200])
        teaser = None
    if DRY_RUN:
        return out
    question = str(story.get("comment_question", "")).strip()
    fb_full = f"https://www.facebook.com/watch/?v={results['facebook']}" if results.get("facebook") else page
    short_desc = f"{title}\n\n{L['full_link']} {fb_full}\n\n{' '.join(tags[:5])}"   # the FULL story's own link
    # v106: a Reel whose caption sends people AWAY is watched less - the Reel caption has no link now (the story's
    # question + 3 hashtags); the full story's link goes into the Reel's first comment
    reel_desc = short_desc if env("REEL_LINK_IN_CAPTION") == "1" else \
        "\n\n".join(x for x in (title, tl_ if tl_ and tl_ not in title else "", " ".join(tags[:3])) if x)
    if env("REEL_LINK_IN_CAPTION") != "1":
        try:                                 # (owner's Reel Script Master Prompt, 14 Dec 2026): hook -> value ->
            import reel_script               # payoff -> one CTA (none at all for a made-for-kids video)
            reel_desc = reel_script.caption(story, title, tags, "cartoon", bool(made_for_kids()), log) or reel_desc
        except Exception as e:
            log("reel script caption skipped:", e)

    def link_comment(rid):                           # (a scheduled Reel cannot take a comment yet: the next run
        if rid and env("REEL_LINK_IN_CAPTION") != "1":   # posts it once the Reel is live)
            extras.PENDING.append({"id": str(rid), "text": f"{L['full_link']} {fb_full}"})
    if teaser and env("FB_REELS") != "0":
        try:
            extras.FEED["priority"] = True           # (the story's own Reel always goes)
            try:
                out["fb_reel"] = extras.fb_post_reel(teaser, reel_desc)
            finally:
                extras.FEED["priority"] = False
            log("Posted Facebook Reel:", out["fb_reel"])
            link_comment(out["fb_reel"])
        except Exception as e:
            log("  Facebook Reel skipped:", str(e)[:200])
        try:                                     # the teaser on the page Story too (24 h, top of the feed)
            out["fb_story"] = extras.fb_post_story(teaser)
            if out["fb_story"]:
                log("Shared to Facebook Story:", out["fb_story"])
        except Exception as e:
            log("  Facebook Story skipped:", str(e)[:200])
        if env("SECOND_REEL") != "0":                # a second Reel from another moment, 2 hours later
            try:
                pt_, sg_ = TIMELINE[0], TIMELINE[1]
                s2, e2 = extras.pick_window(sg_, pt_, max(2, (len(pt_) * 3) // 5),
                                            max_len=float(env("REEL2_SECONDS") or 30))
                try:                                  # v106: it too opens on a strong moment (the other kind)
                    other_ = "sound" if STATE.get("hook_style") == "voice" else "voice"
                    late_ = [x for x in sg_ if x[0] >= (en if teaser else 0)]
                    hw2 = hook_window(late_, pt_, story, other_)
                    if hw2:
                        s2, e2 = hw2
                except Exception:
                    pass
                reel2 = os.path.join(WORK, "reel2.mp4")
                extras.make_teaser(video, s2, e2, reel2, FONT, top_, cta_, WORK, tagline=sub_)
                base = extras.PUBLISH.get("at") or dt.datetime.now(extras.IST)
                out["fb_reel2"] = extras.fb_post_reel(reel2, reel_desc, at=max(base, dt.datetime.now(extras.IST))
                                                      + dt.timedelta(hours=2))
                link_comment(out["fb_reel2"])
                log("Second Facebook Reel scheduled (2 hours later):", out["fb_reel2"])
            except Exception as e:
                log("  second Reel skipped:", str(e)[:200])
    if teaser and env("INSTAGRAM") == "1":           # only if you switch Instagram on (secret INSTAGRAM = 1)
        try:
            out["ig_reel"] = extras.ig_post_reel(teaser, short_desc)
            log("Posted Instagram Reel:", out["ig_reel"])
        except Exception as e:
            log("  Instagram Reel skipped:", str(e)[:200])
    today = dt.datetime.now(extras.IST).date()
    done_today = any(h.get("coloring") and dt.datetime.fromisoformat(h["date"]).astimezone(extras.IST).date() == today
                     for h in history[-4:] if h.get("date"))
    if results.get("facebook") and env("COLORING") != "0" and not done_today and not CF_QUOTA_OUT:
        try:                                          # printable colouring page of today's main character
            main_c = next((c for c in story.get("characters", []) if c.get("look")), {})
            names_ = {str(c.get("name", "")).lower() for c in story.get("characters", [])}
            who_ = (f"{ascii_text(main_c.get('look', ''))} {ascii_text(main_c.get('name', ''))}, happy pose")
            if "sayan" in names_:                     # v100: our two heroes on the page
                who_ = (f"two characters: a boy of 8 ({SAYAN_LOOK}) and his kind young father ({SAHEB_FACE}), both "
                        "smiling, the boy pointing at something exciting")
            raw = os.path.join(WORK, "color_raw.jpg")
            prompt = ("black and white coloring book page for small children, clean thick black outlines only, no "
                      "shading, no grey, no colour, pure white background, simple cute shapes, full body: "
                      f"{who_}, a few simple background elements")
            with open(raw, "wb") as f:                # keep it portrait (no 16:9 frame)
                f.write(cf_request(CF_MODEL, prompt, w=768, h=1024, seed=random.randint(1, 99999)))
            page_img = extras.coloring_sheet(raw, os.path.join(WORK, "coloring.jpg"), FONT, L["color_title"])
            out["coloring"] = extras.fb_photo(page_img, f"{L['color_msg']}\n\n🎬 {title}")
            log("Posted colouring page:", out["coloring"])
            try:
                extras.tg_channel_post(ASSETS, f"🖍️ {L['color_msg']}\n\n🎬 {title}", page_img)
            except Exception:
                pass
        except Exception as e:
            log("  colouring page skipped:", str(e)[:200])
    if results.get("facebook") and not DRY_RUN:
        for fn_, nm_ in ((lambda: worksheet_post(story, category, title, lang), "worksheet"),
                         (lambda: moral_card_post(history, lang), "moral card"),
                         (lambda: learn_short(history, lang), "learning Short"),
                         (lambda: rhyme_video(history, lang), "rhyme video"),
                         (lambda: making_of_short(history, lang), "making-of Short"),
                         (lambda: character_short(history, lang, story), "character Short"),
                         (lambda: alt_ending_short(history, lang, story), "another-ending Short"),
                         (lambda: week_recap_short(history, lang), "week recap Short"),
                         (lambda: character_card_post(history, lang, story), "character card")):
            try:                                     # v100
                fn_()
            except Exception as e:
                log(f"  {nm_} skipped:", str(e)[:150])
    if results.get("youtube"):
        try:
            extras.yt_add_to_playlist(results["youtube"], f"{L['labels'][category]} | {L['playlist_tail']}", lang)
            log("  added to YouTube playlist")
            try:
                character_playlist(results, lang, L, story)   # 30 Nov 2026: the character's own playlist
            except Exception as e:
                log("  character playlist skipped:", str(e)[:120])
        except Exception as e:
            log("  playlist skipped:", str(e)[:200])
        if (teaser and extras.yt_extra_ok() and env("YT_SHORTS") != "0"
                and extras.shorts_today(history) < int(env("YT_SHORTS_PER_DAY") or 2)):
            try:
                desc = f"{L['full_link']} https://youtu.be/{results['youtube']}\n\n{title}\n{' '.join(tags[:5])}"
                loc = extras.shorts_localizations(extras.yt_localizations(title, desc, lang, env("GEMINI_API_KEY")),
                                                  desc)
                out["yt_short"] = post_to_youtube(teaser, None, f"{title[:80]} #Shorts", desc, tags, lang, loc)
                log("Posted YouTube Short:", out["yt_short"])
            except Exception as e:
                log("  YouTube Short skipped:", str(e)[:200])
    if results.get("facebook"):
        try:                                          # closed captions (CC) on the Facebook video
            extras.fb_add_captions(results["facebook"], segs, lang,
                                   {str(ln.get("text", "")).strip(): str(ln.get("en", "")).strip()
                                    for sc in story.get("scenes", []) for ln in sc.get("lines", []) if ln.get("en")})
        except Exception as e:
            log("  Facebook captions skipped:", str(e)[:160])
    if results.get("youtube") and extras.yt_extra_ok():
        try:                                          # English subtitles: more families can follow
            tr = {str(ln.get("text", "")).strip(): str(ln.get("en", "")).strip()
                  for sc in story.get("scenes", []) for ln in sc.get("lines", []) if ln.get("en")}
            srt = extras.write_srt(segs, tr, os.path.join(WORK, "subs_en.srt"))
            if srt:
                extras.yt_upload_captions(results["youtube"], srt)
                log("  English subtitles added on YouTube")
        except Exception as e:
            log("  subtitles skipped:", str(e)[:160])
        if env("HINDI_SUBS") != "0":
            try:                                      # v82: subtitles in the other language (Bengali <-> Hindi)
                other, code, nm = ("Hindi", "hi", "हिन्दी") if lang == "bn" else ("Bengali", "bn", "বাংলা")
                tr2 = extras.translate_lines([s[3] for s in segs], other)
                srt2 = extras.write_srt(segs, tr2, os.path.join(WORK, f"subs_{code}.srt"))
                if srt2:
                    extras.yt_upload_captions(results["youtube"], srt2, language=code, name=nm)
                    log(f"  {other} subtitles added on YouTube")
            except Exception as e:
                log("  second-language subtitles skipped:", str(e)[:160])
    if results.get("facebook") and env("ANNOUNCE") != "0":
        try:                                          # "coming soon" post 2 hours before the evening video
            nxt = extras.next_slot([8, 13, 19], [19])
            if nxt:
                slot, when, day = nxt
                words = f"{extras.DAY_WORDS[lang][day]} {extras.TIME_WORDS[lang][slot.hour]}"
                card = extras.announcement_card(ensure_mascot() or os.path.join(WORK, "thumb_base.jpg"), FONT,
                                                L["ann1"], words, os.path.join(WORK, "announce.jpg"),
                                                colors=((255, 225, 0), (255, 60, 120)))
                extras.fb_schedule_photo(card, L["ann_msg"].format(when=words), when)
                log(f"  'coming soon' post scheduled for {when.strftime('%d %b %H:%M')} India time")
        except Exception as e:
            log("  announcement skipped:", str(e)[:160])
    live = extras.wait_for_publish()
    if question and results.get("facebook"):
        try:
            extras.comment_when_live(results["facebook"], question, live)
            log("  first comment posted on Facebook")
        except Exception as e:
            log("  Facebook comment skipped (needs pages_manage_engagement):", str(e)[:160])
    # the 1-minute Reel / Short: its first comment links to the full story
    if out.get("fb_reel") and results.get("facebook"):
        try:
            extras.comment_when_live(out["fb_reel"], L["reel_comment"].format(
                link=f"https://www.facebook.com/{results['facebook']}"), live)
            log("  Reel comment with the full-story link posted")
        except Exception as e:
            log("  Reel comment skipped:", str(e)[:160])
    if out.get("yt_short") and results.get("youtube") and env("YT_MADE_FOR_KIDS") != "1":
        try:
            extras.yt_comment(out["yt_short"], L["reel_comment"].format(link=f"https://youtu.be/{results['youtube']}"))
            log("  Short comment with the full-story link posted")
        except Exception as e:
            log("  Short comment skipped:", str(e)[:160])
    # one riddle picture a day (made from today's video - no new AI picture)
    rd = story.get("riddle") if isinstance(story.get("riddle"), dict) else {}
    riddle_today = any(h.get("riddle_post") and dt.datetime.fromisoformat(h["date"]).astimezone(extras.IST).date() == today
                       for h in history[-5:] if h.get("date"))
    if rd.get("q") and rd.get("a") and results.get("facebook") and not riddle_today and env("RIDDLE") != "0":
        try:
            frame = os.path.join(WORK, "riddle_frame.jpg")
            run(["ffmpeg", "-y", "-ss", "40", "-i", video, "-frames:v", "1", frame])
            card = extras.riddle_card(frame, FONT, L["riddle_title"], str(rd["q"]), os.path.join(WORK, "riddle.jpg"))
            last = next((h for h in reversed(history) if h.get("riddle_post") and h.get("riddle")), None)
            msg = L["riddle_msg"].format(q=str(rd["q"]).strip())
            if last:
                msg = L["riddle_prev"].format(a=last["riddle"].get("a", "")) + "\n\n" + msg
            out["riddle_post"] = extras.fb_photo(card, msg)
            out["riddle"] = {"q": str(rd["q"]), "a": str(rd["a"])}
            log("Posted today's riddle:", out["riddle_post"])
        except Exception as e:
            log("  riddle post skipped:", str(e)[:160])
    # (owner, 14 Dec 2026 - Meta's Creator assistant: "turn the story's moral into a photo post with a 'What would you
    # do?' question") one picture a day from the day's OTHER video (the riddle has its own): the story's real choice as
    # an open question - no "comment / like / share / tag" asks (Facebook's engagement-bait rule). MORAL_Q=0 off.
    moral_today = any(h.get("moral_q_post") and dt.datetime.fromisoformat(h["date"]).astimezone(extras.IST).date() == today
                      for h in history[-5:] if h.get("date"))
    if results.get("facebook") and not out.get("riddle_post") and not moral_today and env("MORAL_Q") != "0" \
            and str(story.get("moral", "")).strip():
        try:
            BN_ = lang == "bn"
            got = _gem_kids(
                "A children's cartoon story. Title: " + str(story.get("title", ""))[:120] + ". Summary: "
                + str(story.get("summary", ""))[:500] + ". Its lesson: " + str(story.get("moral", ""))[:200]
                + f". Write in {'Bengali (Kolkata, simple)' if BN_ else 'Hindi (simple)'} ONE short 'what would you do?' "
                "question for children and parents, built on the REAL choice the hero faced in this story (max 16 "
                "words, ends with '?'). No asking to comment, like, share, tag or vote; no emoji; nothing scary. "
                "Answer ONLY JSON: {\"q\": \"..\"}")
            q_ = str((got or {}).get("q") or "").strip()
            if q_ and len(q_) <= 140 and not re.search(r"(কমেন্ট|কমেন্টে|লাইক|শেয়ার|ট্যাগ|comment|like|share|tag|कमेंट|लाइक|शेयर)", q_, re.I):
                frame = os.path.join(WORK, "moral_q_frame.jpg")
                run(["ffmpeg", "-y", "-ss", "70", "-i", video, "-frames:v", "1", frame])
                card = extras.riddle_card(frame, FONT, "তুমি হলে কী করতে?" if BN_ else "तुम होते तो क्या करते?", q_,
                                          os.path.join(WORK, "moral_q.jpg"))
                msg = ("🤔 " + q_ + "\n\n🌟 " + ("গল্পের শিক্ষা: " if BN_ else "कहानी की सीख: ")
                       + str(story.get("moral", "")).strip()[:160]
                       + f"\n\n🎬 {story.get('title', '')}\nhttps://www.facebook.com/{results['facebook']}")
                out["moral_q_post"] = extras.fb_photo(card, msg)
                log("Posted today's 'what would you do?' picture:", out["moral_q_post"])
        except Exception as e:
            log("  moral question post skipped:", str(e)[:160])
    return out


# ----------------------------------------------------------------- offline test helpers
def mock_story(lang):
    if env("MOCK_STORY"):                          # test run with a story from a file
        with open(env("MOCK_STORY"), encoding="utf-8") as f:
            return json.load(f)
    return {
        "title": "लालची बंदर और जादुई आम 🥭", "thumbnail_text": "लालची बंदर का सबक",
        "description": "एक बंदर को मिला जादुई आम का पेड़!\nआप होते तो क्या करते?",
        "hashtags": ["#HindiKahani", "#MoralStories"], "setting": "green jungle by a river, sunny morning",
        "characters": [{"name": "Chiku", "gender": "male", "age": "child", "kind": "animal", "look": "small brown monkey, red cap"},
                       {"name": "Meenu", "gender": "female", "age": "young", "kind": "animal", "look": "white rabbit, pink scarf"},
                       {"name": "Dadi", "gender": "female", "age": "old", "kind": "animal", "look": "old grey elephant, glasses"}],
        "thumbnail_image": {"characters": ["Chiku"], "action": "monkey holding a golden mango"},
        "scenes": [
            {"characters": ["Chiku", "Meenu"], "action": "play", "place": "river bank", "mood": "happy",
             "ambience": ["birds chirping in forest", "river stream"], "lines": [
                {"speaker": "narrator", "text": "एक घने जंगल में चीकू नाम का एक छोटा सा बंदर रहता था।", "emotion": "happy",
                 "sfx": [{"sound": "monkey chattering", "when": "after"}], "shot": "monkey on a tree"},
                {"speaker": "Meenu", "text": "चीकू! चलो नदी में खेलते हैं!", "emotion": "excited",
                 "sfx": [{"sound": "small footsteps running on grass", "when": "during"}], "shot": "rabbit running"},
                {"speaker": "Chiku", "text": "हाँ हाँ, मैं आ रहा हूँ!", "emotion": "laughing",
                 "sfx": [{"sound": "water splash", "when": "after"}], "shot": "monkey jumps in river"}]},
            {"characters": ["Dadi"], "action": "advice", "place": "big tree", "mood": "calm",
             "ambience": ["gentle wind in trees"], "lines": [
                {"speaker": "Dadi", "text": "बच्चों, लालच बुरी बला है।", "emotion": "calm", "sfx": [], "shot": "elephant smiling"}]},
        ],
        "moral": "लालच बुरी बला है।"}


# (owner, 14 Dec 2026 23:50: "golpo sei vabe likhben jeno sob banar jonno detailing thake") the story is written so
# the cartoon can be ANIMATED from its words: tvtoon acts every movement and every sky / weather event it names
ANIMATION_DETAIL = ("" if env("ANIM_DETAIL") == "0" else """
ANIMATION-READY WRITING (the cartoon is animated FROM your words): say plainly what the PLACE does when it matters -
the wind rises, rain starts, lightning flashes, the moon rises, dust blows on the road, a kite or the washing flies
in the wind - and every MOVEMENT a character makes - walks in, turns round to look, runs, walks away down the road,
gets into a car / rickshaw and it drives off, sits, stands up, climbs a tree. One clear picture per sentence, in the
order it happens. Fill each scene's "nature" and "blocking" for the animators.
""")


def nature_words(s):
    """(5 Dec 2026) the scene's own weather, trees and water for the painted set (the animation moves them)"""
    nat = s.get("nature") if isinstance(s.get("nature"), dict) else {}
    bits = [f"{nat.get('weather')} weather" if nat.get("weather") else "",
            f"trees and plants: {nat.get('trees')}" if nat.get("trees") and "none" not in str(nat.get("trees")).lower() else "",
            f"water: {nat.get('water')}" if nat.get("water") and not str(nat.get("water")).lower().startswith("none") else ""]
    t = "; ".join(b for b in bits if b)
    return (". " + t[:240]) if t else ""


PAINT_SKIP = ("boat", "train_inside", "bus_inside", "tram_inside")   # (their insides are drawn with the people)
PAINT_INFO = {}                                  # painting key -> (location, room, time of day, place text)
CINEMA_NOTE = [None]                             # (6 Dec 2026) this episode's cinema-school skills (None = not yet)


def set_cinema():
    """(owner, 6 Dec 2026: "cinematic skill") the cinema school (craft_school.py, school='cinema'): learns once a day
    and gives this episode its own picture skills (light, colour, composition) for every painted set"""
    CINEMA_NOTE[0] = ""
    try:
        import craft_school as CS
        path_ = os.path.join(HERE, "assets", "cinema_skills.json")
        key_ = env("GEMINI_API_KEY")
        if key_ and not MOCK and env("CINEMA_SCHOOL") != "0":
            CS.learn_today(path_, key_, gemini_models(key_)[:3], what="Bengali children's cartoon episodes",
                           log=log, bot="cartoon", school="cinema")
        sk_ = SLOT or dt.datetime.now(extras.IST).strftime("%Y-%m-%d@%H")
        CINEMA_NOTE[0] = CS.cinema_rule(path_, sk_)
        if CINEMA_NOTE[0]:
            log("  cinema school: this episode is painted with -" + CINEMA_NOTE[0][17:220])
    except Exception as e:
        log("  cinema school skipped:", str(e)[:120])


STORY_SETS = {}       # (18 Dec 2026) this run's story sets (set_studio.py)


def paint_set(tv_ep, i, s, story, painted, seed):
    """26 Nov 2026 (owner: the horror bot's 2.5D look for the cartoon's video, "logically"): the HYBRID 2.5D
    cartoon. Behind our own LIVE characters (they still walk, act and talk - nothing of them becomes a picture) the
    scene gets an illustrated, story-matched background: a bright children's picture-book painting of the story's
    own place, time of day and weather, EMPTY (no people in it), from this bot's own Cloudflare account. The same
    place in one story keeps the same painting; a scene whose painting fails (or the free limit is over, or
    HYBRID_25D_BG=0) keeps our drawn place exactly as before. tvtoon/paintbg.py has the rules."""
    from tvtoon import paintbg as PB
    sc_tv = tv_ep["scenes"][min(i, len(tv_ep["scenes"]) - 1)]
    try:                                             # (owner, 18 Dec 2026) every story's OWN new vector sets, in the
        import set_studio as _SST                    # look of its model video (set_studio.py) - before anything else
        if _SST.on() and sc_tv.get("location") not in ("boat", "train_inside", "bus_inside", "tram_inside", "sky"):
            key_ = (story.get("title"), len(story.get("scenes") or []))
            if STORY_SETS.get("key") != key_:
                _ref = None
                try:
                    import yt_model as _YTMr
                    _ref = ((_YTMr.record(os.path.join(HERE, "assets"), (story.get("_yt_model") or {}).get("id")) or {})
                            .get("blueprint"))
                except Exception:
                    _ref = None
                paths_, _rep = _SST.build(story, story.get("scenes") or [], os.path.join(HERE, "assets"), ref=_ref or {},
                                          hints=_SST.hints_from_ep(tv_ep),
                                          text_fn=_SST.gemini_text, video_fn=None, bot="cartoon", log=log)
                STORY_SETS.update(key=key_, paths=paths_)
            p_ = (STORY_SETS.get("paths") or [None] * (i + 1))[min(i, len(STORY_SETS.get("paths") or [1]) - 1)]
            if p_ and os.path.exists(p_):
                w_ = sc_tv.setdefault("world", {})
                w_["_bg_image"], w_["_story_set"] = p_, True
                return p_
    except Exception as e:
        log("  set studio skipped:", str(e)[:150])
    if env("HYBRID_25D_BG") != "1" or MOCK or CF_QUOTA_OUT:   # (owner, 15 Dec 2026 20:46: our own drawn places only)
        return None
    if sc_tv.get("location") in PAINT_SKIP or any(v.get("lane") == "tracks" or v.get("kind") == "train"
                                                  for v in sc_tv.get("vehicles") or []):
        return None
    world = sc_tv.setdefault("world", {})
    hour = (world.get("hours") or [[0, 12.0]])[0][1]
    room = world.get("kind", "") if sc_tv.get("location") == "ghar" else ""
    k = PB.key(s.get("place", ""), sc_tv.get("location", ""), room, hour, story.get("title", ""))
    tod = "night" if (float(hour) % 24) >= 19.5 or (float(hour) % 24) < 5 else "dusk" if (float(hour) % 24) >= 17.5 else "day"
    for k_, v_ in painted.items():                   # the same place again: the same painting (continuity)
        loc_, room_, tod_, place_ = PAINT_INFO.get(k_, ("", "", "", ""))
        if k_ == k or (loc_ == sc_tv.get("location") and room_ == room and tod_ == tod
                       and PB.same_place(place_, s.get("place", ""))):
            if v_:
                world["_bg_image"] = v_
            return v_
    PAINT_INFO[k] = (sc_tv.get("location"), room, tod, s.get("place", ""))
    if len([v for v in painted.values() if v]) >= int(env("HYBRID_BG_MAX") or 20):   # (29 Nov: was 8 - a 21-scene story
        # lost its own places after scene 8; a place seen before still reuses its painting and costs nothing)
        # (the free picture limit is shared by three videos a day) - no new painting: the painting of the same
        # kind of place in this story, whatever its hour (the light of the hour is laid over it), else our drawn place
        same = [v_ for k_, v_ in painted.items() if v_ and PAINT_INFO.get(k_, ("",))[0] == sc_tv.get("location")
                and PAINT_INFO.get(k_, ("", ""))[1] == room]
        if same:
            world["_bg_image"] = same[0]
            return same[0]
        return None
    ps_ = s.get("production_spec") if isinstance(s.get("production_spec"), dict) else {}
    pr = PB.prompt(s.get("place", ""), story.get("setting", ""), ps_.get("props") or [], hour, "kids",
                   sc_tv.get("location", ""), room, (s.get("action", "") + nature_words(s)).strip())
    if CINEMA_NOTE[0] is None:
        set_cinema()
    cn_ = PB.set_cinema(CINEMA_NOTE[0]) if CINEMA_NOTE[0] else ""
    if cn_ and len(cn_) > 40:
        pr = (pr + cn_.replace("CINEMATOGRAPHY:", "LIGHT, COLOUR AND COMPOSITION (keep it bright and "
                                                  "friendly for children):"))[:1900]
    # (14 Dec 2026) the set is ALWAYS asked empty, before anything else (a painted figure stood behind our characters)
    # (owner, 15 Dec 2026: "gari jaoar jonno rasta thakbe") a road where the scene's people drive / walk along
    rd_ = PB.road_clause(json.dumps(s, ensure_ascii=False)[:6000], s.get("place", ""))
    pr = ("An EMPTY place with nobody in it, no figure and no silhouette." + rd_ + " " + pr +
          (env("SET_PROMPT_NOTE") or ""))[:2000]
    path = os.path.join(WORK, f"tv_paint_{len(painted):02d}.jpg")
    log(f"  painted set {len(painted) + 1} (scene {i + 1}): {str(s.get('place', ''))[:70]}")
    ok_path = None
    crowded = None
    tries_ = [(CF_MODEL, 1344, 576, pr, 0), (CF_MODEL, 1344, 576, (PB.NO_PEOPLE + pr)[:2000], 1),
              (CF_BACKUP, PIC_W, PIC_H, (PB.NO_PEOPLE + pr)[:2000], 2)]
    for model, w_, h_, pr_, k_try in tries_:
        if k_try == 1 and crowded is None:
            continue                                  # (the second try is only for a painting with people in it)
        try:
            data = cf_request(model, pr_, None, w=w_, h=h_, seed=seed + 900 + len(painted) + 37 * k_try)
            with open(path + ".raw", "wb") as f_:
                f_.write(data)
            im = Image.open(path + ".raw").convert("RGB")
            good, why = PB.usable(im)
            if not good:
                log(f"    painting not usable ({why})")
                continue
            # (owner, 14 Dec 2026) a painted person in the set stood behind our characters like a big shadow: a
            # set with people in it is painted once more (PAINT_PEOPLE_CHECK=0 = no check)
            if env("PAINT_PEOPLE_CHECK") != "0" and k_try < 2:
                n_ = PB.people(im)
                if n_:
                    log(f"    painting has {n_} painted person(s) in it - painting it again, empty")
                    crowded = im
                    continue
            im.save(path, quality=92)
            ok_path = path
            break
        except Exception as e:
            log(f"    painting failed ({model.split('/')[-1]}): {str(e)[:140]}")
            if CF_QUOTA_OUT:
                break
    if not ok_path and crowded is not None:          # every try had people: the first one is still better than none
        crowded.save(path, quality=92)
        ok_path = path
    painted[k] = ok_path
    if ok_path:
        world["_bg_image"] = ok_path
    return ok_path


def mock_image(path, seed):
    rnd = random.Random(seed + hash(path) % 1000)
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    for y in range(H):
        d.line([(0, y), (W, y)], fill=(20 + y // 30, 25 + y // 25, 40 + y // 18))
    d.rectangle([700, 260, 1100, 640], fill=(50, 45, 40), outline=(10, 10, 10), width=6)
    d.ellipse([rnd.randint(380, 520), 300, 600, 420], fill=(200, 200, 190), outline=(0, 0, 0), width=5)
    d.rectangle([420, 410, 580, 660], fill=(220, 220, 215), outline=(0, 0, 0), width=5)
    img.save(path, quality=90)
    return True


MY_STORIES = os.path.join(HERE, "assets", "my_stories.json")      # stories YOU send on Telegram
THUMB_B = os.path.join(HERE, "assets", "thumb_b")                   # second thumbnails (for weak videos)


def bot_status():
    """What 'অবস্থা' on Telegram answers for this bot."""
    hist = load_history()
    last = next((h for h in reversed(hist) if h.get("facebook") or h.get("youtube")), None)
    if not last:
        return []
    try:
        when = dt.datetime.fromisoformat(str(last.get("date"))).astimezone(extras.IST).strftime("%d %b %I:%M %p")
    except Exception:
        when = ""
    return [f"শেষ ভিডিও: {re.sub(r'[|].*$', '', str(last.get('title', '')))[:50].strip()} ({when}) "
            + ("FB ✓ " if last.get("facebook") else "FB ✗ ") + ("YT ✓" if last.get("youtube") else "YT ✗")]


def day_report():
    """After the evening cartoon: the day's report on Telegram."""
    try:
        if str(SLOT or "").endswith("@19") and CREATOR.get("posted_now"):
            hist = load_history()
            kinds = extras.best_kinds(hist, (LANGS.get("bn") or {}).get("labels") or {})
            extras.daily_report(hist, "Little Lumi (cartoon)", kinds)
            if dt.datetime.now(extras.IST).weekday() == 6 and env("MONEY_METER") != "0":   # v112: Sundays
                meter = extras.monetization_meter(hist, os.path.join(HERE, "assets", "monet.json"), "(কার্টুন পেজ)")
                if meter:
                    extras.telegram("\n".join(meter))
    except Exception as e:
        log("  daily report skipped:", str(e)[:120])


try:                                                 # owner 30 Nov 2026: the policy officer before every upload
    import autopilot as _AP                          # (and the note for the self-healing that something was posted)
    post_to_youtube = _AP.guard_upload(post_to_youtube, HERE, "family cartoon story (all ages)",
                                       kids_of=lambda _t: bool(made_for_kids()), telegram=extras.telegram, log=log)
    post_to_facebook = _AP.guard_upload(post_to_facebook, HERE, "family cartoon story (all ages)",
                                        kids_of=lambda _t: bool(made_for_kids()), telegram=extras.telegram, log=log)
except Exception as _e:
    print("autopilot not loaded:", _e)


try:                                                 # (owner, 16 Dec 2026) the growth engines' SEO desk first,
    import growth_engines as _GE                     # then the policy officer, then the upload (YouTube + Facebook)
    post_to_youtube = _GE.wrap_youtube(post_to_youtube, HERE, log=log)
    post_to_facebook = _GE.wrap_facebook(post_to_facebook, HERE, log=log)
except Exception as _e:
    print("growth engines not loaded:", _e)


def _GR_daily(history, yh_):
    """(11 Dec 2026) the growth desk: episode reports from the platforms' own numbers + cautious lessons"""
    try:
        import growth_report as GR
        out_ = GR.daily(history, ASSETS, yh_, env("FB_PAGE_TOKEN") or None, log=log) or []
    except Exception as e:
        log("  growth desk skipped:", str(e)[:100])
        out_ = []
    try:                                             # (16 Dec 2026) keywords, SEO, competitors, audience, length, ideas
        import growth_engines as GE
        out_ += GE.daily("cartoon", history, ASSETS, yh_, env("FB_PAGE_TOKEN") or None, log=log) or []
    except Exception as e:
        log("  growth engines skipped:", str(e)[:100])
    try:                                             # (27 Dec 2026) our own numbers -> title words + length rules
        import own_data
        own_data.update(ASSETS, "history.json")
    except Exception as e:
        log("  own data skipped:", str(e)[:100])
    return out_ or None



def _qa_sheet(video, out):
    """(13 Dec 2026) the first 3 seconds (4 frames - where the viewers decide) + 12 frames across the video, on one
    small JPEG in assets/qa/ (committed with the run), so the owner and Claude can SEE every finished cartoon"""
    from PIL import Image as _I
    d = duration(video) or 0
    if d < 5:
        return
    times = [0.2, 0.8, 1.6, 2.8] + [d * (k + 0.5) / 12 for k in range(12)]
    tiles = []
    for k, t in enumerate(times):
        f = os.path.join(WORK, f"qa_{k:02d}.jpg")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", video, "-frames:v", "1",
                        "-vf", "scale=400:-2", f], check=False)
        if os.path.exists(f):
            tiles.append(_I.open(f).convert("RGB"))
    if not tiles:
        return
    w, h = tiles[0].size
    sheet = _I.new("RGB", (w * 4, h * ((len(tiles) + 3) // 4)), (0, 0, 0))
    for k, im in enumerate(tiles):
        sheet.paste(im.resize((w, h)), ((k % 4) * w, (k // 4) * h))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    sheet.save(out, quality=72)
    log(f"  QA picture sheet: {os.path.relpath(out, HERE)} (top row = the first 3 seconds)")

if __name__ == "__main__":
    import traceback as _tb
    try:
        main()
    except SystemExit as e:                          # a stop with a reason -> the reason in Bengali on Telegram
        if e.code not in (None, 0):
            extras.fail_note(HERE, str(e.code), "কার্টুন bot")
            try:
                _AP.note_trace(HERE, f"SystemExit: {e.code}")
            except Exception:
                pass
        raise
    except BaseException as e:
        extras.fail_note(HERE, f"{type(e).__name__}: {e}", "কার্টুন bot")
        try:
            _AP.note_trace(HERE, _tb.format_exc())
        except Exception:
            pass
        raise
    day_report()

