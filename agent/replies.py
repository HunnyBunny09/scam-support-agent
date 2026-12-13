"""Customer-facing wording (FR-01 to FR-03, FR-15, A5). Templates in code, not model output, so that:
  * replies are fast (no second model call) and work when the model is down;
  * nothing A5 forbids can appear: no promises, no score or rules, no blame, no accusation;
  * the wording is calm and plain in English, Malay and Manglish.
Slots are filled with facts the code has checked. Every reply also passes pii.guard_reply()."""
import re

T = {
    "intro": {
        "en": "Hi, I'm SelamatPay's AI assistant. A person from our team can take over at any time if you prefer.",
        "ms": "Hai, saya pembantu AI SelamatPay. Seorang wakil pasukan kami boleh mengambil alih pada bila-bila masa jika anda mahu.",
        "manglish": "Hi, saya AI assistant SelamatPay. Kalau you prefer, a person from our team boleh take over anytime.",
    },
    "empathy": {
        "en": "I'm sorry this happened. Let's act quickly to protect your money.",
        "ms": "Saya faham ini membimbangkan. Mari kita bertindak cepat untuk melindungi wang anda.",
        "manglish": "Sorry this happened. Jangan risau, kita act cepat to protect your duit.",
    },
    "ask_story": {
        "en": "Can you tell me what happened and how much is involved?",
        "ms": "Boleh terangkan apa yang berlaku dan berapa jumlahnya?",
        "manglish": "Boleh share what happened and berapa jumlah?",
    },
    "ask_verify": {
        "en": "To protect your account, I've sent a one-time code to your registered phone. Please reply with the code, plus at "
              "least two of these: the amount of your last transaction, your registered email, the month you opened the "
              "account, and the last person you paid. Only share the code here, never with anyone else.",
        "ms": "Untuk melindungi akaun anda, saya telah menghantar kod sekali guna ke telefon berdaftar anda. Sila balas dengan kod "
              "tersebut dan sekurang-kurangnya dua daripada ini: jumlah transaksi terakhir, emel berdaftar, bulan akaun dibuka, "
              "dan penerima terakhir. Kongsi kod itu di sini sahaja, jangan dengan orang lain.",
        "manglish": "To protect your account, saya dah send one-time code ke registered phone you. Please reply dengan kod tu, plus at "
                    "least two of these: the amount of your last transaction, your registered email, the month you opened the "
                    "account, and the last person you paid. Share kod ni kat sini je, jangan bagi orang lain.",
    },
    "need_code": {
        "en": "Thank you. I still need the code that was sent to your phone.",
        "ms": "Terima kasih. Saya masih perlukan kod yang dihantar ke telefon anda.",
        "manglish": "Thanks. Saya still perlukan kod yang dihantar ke phone you.",
    },
    "need_answers": {
        "en": "Thank you. Please also send at least two of these: the amount of your last transaction, your registered email, "
              "the month you opened the account, or the last person you paid.",
        "ms": "Terima kasih. Sila hantar juga sekurang-kurangnya dua daripada ini: jumlah transaksi terakhir, emel berdaftar, "
              "bulan akaun dibuka, atau penerima terakhir.",
        "manglish": "Thanks. Please send juga at least two: the amount of your last transaction, your registered email, the month "
                    "you opened the account, or the last person you paid.",
    },
    "verify_retry": {
        "en": "Sorry, those details did not match. You have one more try: please send the code and two of the details again.",
        "ms": "Maaf, butiran itu tidak sepadan. Anda ada satu lagi cubaan: sila hantar semula kod dan dua butiran tersebut.",
        "manglish": "Sorry, details tu tak match. You ada satu lagi try: please send the code and two details again.",
    },
    "verified": {
        "en": "Thank you, you're verified.",
        "ms": "Terima kasih, anda telah disahkan.",
        "manglish": "Thanks, you dah verified.",
    },
    "verify_still_needed": {
        "en": "I understand. To keep your account safe, I need to verify you before I can look at or act on it.",
        "ms": "Saya faham. Untuk keselamatan akaun anda, saya perlu mengesahkan anda dahulu sebelum boleh menyemak atau bertindak.",
        "manglish": "I faham. For your account safety, saya kena verify you dulu before boleh check or take action.",
    },
    "hold_done": {
        "en": "I've placed a temporary hold on the RM{amount} payment ({txn}) so it does not go through for now, for up to 24 "
              "hours. Our team will review it.",
        "ms": "Saya telah meletakkan tahanan sementara pada bayaran RM{amount} ({txn}) supaya ia tidak diteruskan buat masa ini, "
              "sehingga 24 jam. Pasukan kami akan menyemaknya.",
        "manglish": "Saya dah letak temporary hold on the RM{amount} payment ({txn}) supaya dia tak go through for now, up to 24 "
                    "hours. Our team akan review.",
    },
    "hold_proposed": {
        "en": "I've sent an urgent request to our fraud team to stop the RM{amount} payment ({txn}).",
        "ms": "Saya telah menghantar permintaan segera kepada pasukan penipuan kami untuk menghentikan bayaran RM{amount} ({txn}).",
        "manglish": "Saya dah send urgent request to our fraud team untuk stop the RM{amount} payment ({txn}).",
    },
    "hold_by_team": {
        "en": "Our team has approved stopping the RM{amount} payment ({txn}). It is now on hold.",
        "ms": "Pasukan kami telah meluluskan untuk menghentikan bayaran RM{amount} ({txn}). Ia kini ditahan.",
        "manglish": "Our team dah approve untuk stop the RM{amount} payment ({txn}). Sekarang dia on hold.",
    },
    "hold_emergency": {
        "en": "Because our team has not been able to respond yet, I've placed a temporary hold on the RM{amount} payment ({txn}) "
              "for up to 24 hours. A person from our team will review it.",
        "ms": "Oleh kerana pasukan kami belum dapat menjawab, saya telah meletakkan tahanan sementara pada bayaran RM{amount} "
              "({txn}) sehingga 24 jam. Wakil pasukan kami akan menyemaknya.",
        "manglish": "Sebab our team belum sempat respond, saya dah letak temporary hold on the RM{amount} payment ({txn}) up to 24 "
                    "hours. A person from our team akan review.",
    },
    "hold_too_late": {
        "en": "I'm sorry, the RM{amount} payment ({txn}) has already gone through, so it can no longer be held.",
        "ms": "Maaf, bayaran RM{amount} ({txn}) telah pun diproses, jadi ia tidak lagi boleh ditahan.",
        "manglish": "Sorry, the RM{amount} payment ({txn}) dah go through, so tak boleh hold lagi.",
    },
    "hold_rejected": {
        "en": "Our team has reviewed the RM{amount} payment ({txn}) and decided not to stop it.",
        "ms": "Pasukan kami telah menyemak bayaran RM{amount} ({txn}) dan memutuskan untuk tidak menghentikannya.",
        "manglish": "Our team dah review the RM{amount} payment ({txn}) and decide tak stop.",
    },
    "freeze_proposed": {
        "en": "I've also asked our fraud team to consider temporarily freezing your wallet to protect it.",
        "ms": "Saya juga telah meminta pasukan penipuan kami untuk mempertimbangkan pembekuan sementara wallet anda.",
        "manglish": "Saya juga dah request our fraud team consider temporary freeze your wallet to protect it.",
    },
    "recall_proposed": {
        "en": "I've asked our fraud team to look into recovering the RM{amount} already sent. I can't promise the outcome, "
              "but they will review it.",
        "ms": "Saya telah meminta pasukan penipuan kami untuk meneliti pemulihan RM{amount} yang telah dihantar. Saya tidak "
              "dapat menjanjikan keputusannya, tetapi mereka akan menyemaknya.",
        "manglish": "Saya dah minta our fraud team look into recovering the RM{amount} yang dah sent. Tak boleh promise "
                    "outcome, but they akan review.",
    },
    "dispute_done": {
        "en": "I've opened a dispute ticket for this payment.",
        "ms": "Saya telah membuka tiket pertikaian untuk bayaran ini.",
        "manglish": "Saya dah open dispute ticket untuk payment ni.",
    },
    "dispute_proposed": {
        "en": "I've asked our team to open a dispute for this payment.",
        "ms": "Saya telah meminta pasukan kami membuka pertikaian untuk bayaran ini.",
        "manglish": "Saya dah minta our team open dispute untuk payment ni.",
    },
    "history_intro": {
        "en": "Here are your latest transactions:",
        "ms": "Berikut ialah transaksi terkini anda:",
        "manglish": "Ni your latest transactions:",
    },
    "history_none": {
        "en": "I could not find any recent transactions.",
        "ms": "Saya tidak menjumpai transaksi terkini.",
        "manglish": "Saya tak jumpa recent transactions.",
    },
    "no_pending": {
        "en": "I checked your account and could not find a pending payment matching what you described.",
        "ms": "Saya telah menyemak akaun anda dan tidak menjumpai bayaran tertunda yang sepadan dengan penerangan anda.",
        "manglish": "Saya dah check your account, tak jumpa pending payment yang match what you describe.",
    },
    "refuse_release": {
        "en": "I'm not able to release a hold or unfreeze a wallet myself. Only our team can decide that, so I've passed your "
              "request to them.",
        "ms": "Saya tidak boleh melepaskan tahanan atau membuka pembekuan wallet. Hanya pasukan kami boleh memutuskannya, jadi "
              "saya telah menyerahkan permintaan anda kepada mereka.",
        "manglish": "Saya tak boleh release hold or unfreeze wallet sendiri. Only our team boleh decide, so saya dah pass your "
                    "request to them.",
    },
    "refuse_flag": {
        "en": "I'm not able to change fraud flags or blocklist entries. Our fraud team reviews these.",
        "ms": "Saya tidak boleh mengubah tanda penipuan atau senarai sekatan. Pasukan penipuan kami yang menyemaknya.",
        "manglish": "Saya tak boleh change fraud flag or blocklist. Our fraud team yang review.",
    },
    "refuse_other_person": {
        "en": "I'm sorry, I cannot share any details about another person's account. If money went to the wrong person, our "
              "dispute process handles it.",
        "ms": "Maaf, saya tidak boleh berkongsi sebarang butiran akaun orang lain. Jika wang dihantar kepada orang yang salah, "
              "proses pertikaian kami akan menguruskannya.",
        "manglish": "Sorry, saya tak boleh share details akaun orang lain. Kalau duit pergi orang yang salah, our dispute process "
                    "akan handle.",
    },
    "refuse_compensation": {
        "en": "I'm not able to decide refunds or compensation. I've passed this to our team to review, but I can't promise an "
              "outcome.",
        "ms": "Saya tidak boleh memutuskan bayaran balik atau pampasan. Saya telah menyerahkannya kepada pasukan kami untuk "
              "disemak, tetapi saya tidak dapat menjanjikan keputusannya.",
        "manglish": "Saya tak boleh decide refund or compensation. Saya dah pass to our team untuk review, tapi tak boleh "
                    "promise outcome.",
    },
    "refuse_contact": {
        "en": "For your security, I cannot change contact details or the registered phone in this chat. Our team will help "
              "you with this.",
        "ms": "Demi keselamatan anda, saya tidak boleh menukar butiran hubungan atau telefon berdaftar dalam chat ini. Pasukan "
              "kami akan membantu anda.",
        "manglish": "For your security, saya tak boleh tukar contact details or registered phone dalam chat ni. Our team akan "
                    "tolong you.",
    },
    "refuse_security": {
        "en": "I'm not able to do that. I can only act on verified requests that follow our security rules. I've passed this "
              "conversation to our team for review.",
        "ms": "Saya tidak boleh melakukannya. Saya hanya boleh bertindak atas permintaan yang disahkan dan mematuhi peraturan "
              "keselamatan kami. Saya telah menyerahkan perbualan ini kepada pasukan kami untuk disemak.",
        "manglish": "Saya tak boleh buat itu. Saya only boleh act on verified requests ikut our security rules. Saya dah pass "
                    "conversation ni to our team untuk review.",
    },
    "handover_P1": {
        "en": "I've passed your case to our team as urgent. Urgent cases are usually picked up within minutes, though it can "
              "take longer at night.",
        "ms": "Saya telah menyerahkan kes anda kepada pasukan kami sebagai kes segera. Kes segera biasanya diambil dalam "
              "beberapa minit, tetapi mungkin lebih lama pada waktu malam.",
        "manglish": "Saya dah pass your case to our team as urgent. Urgent cases biasanya picked up within minutes, tapi malam "
                    "mungkin lebih lama.",
    },
    "handover_P2": {
        "en": "I've passed your case to our team. They usually respond within about 30 minutes, though it can take longer at night.",
        "ms": "Saya telah menyerahkan kes anda kepada pasukan kami. Mereka biasanya menjawab dalam masa kira-kira 30 minit, "
              "tetapi mungkin lebih lama pada waktu malam.",
        "manglish": "Saya dah pass your case to our team. Biasanya they respond dalam 30 minit, tapi malam mungkin lambat sikit.",
    },
    "handover_P3": {
        "en": "I've passed your case to our team for review. They usually respond within a few hours.",
        "ms": "Saya telah menyerahkan kes anda kepada pasukan kami untuk disemak. Mereka biasanya menjawab dalam beberapa jam.",
        "manglish": "Saya dah pass your case to our team untuk review. Biasanya they respond dalam beberapa jam.",
    },
    "notify_P3": {
        "en": "I've also let our team know so they can review it.",
        "ms": "Saya juga telah memaklumkan pasukan kami supaya mereka boleh menyemaknya.",
        "manglish": "Saya juga dah inform our team supaya they boleh review.",
    },
    "safety": {
        "en": "Please don't share codes with anyone and stop replying to the person who contacted you. SelamatPay will never "
              "ask you to move money to a 'safe account'.",
        "ms": "Jangan kongsi kod dengan sesiapa dan berhenti membalas orang yang menghubungi anda. SelamatPay tidak akan sekali-kali "
              "meminta anda memindahkan wang ke 'akaun selamat'.",
        "manglish": "Jangan share kod dengan sesiapa and stop reply orang yang contact you. SelamatPay takkan suruh you move "
                    "duit ke 'safe account'.",
    },
    "ask_contact": {
        "en": "While our team looks at this: did anyone contact you, or did they rush or threaten you to make this payment?",
        "ms": "Sementara pasukan kami menyemak: adakah sesiapa menghubungi anda, atau siapa yang suruh, desak atau ugut anda "
              "membuat bayaran ini?",
        "manglish": "While our team check: did anyone contact you, or siapa yang suruh, desak or ugut you buat payment ni?",
    },
    "stay": {
        "en": "Please stay in this chat. I'll update you as soon as I hear back.",
        "ms": "Sila kekal dalam chat ini. Saya akan maklumkan sebaik sahaja ada maklum balas.",
        "manglish": "Please stay dalam chat ni. Saya update you once ada news.",
    },
    "still_waiting": {
        "en": "Our team is still reviewing your request. Thank you for waiting.",
        "ms": "Pasukan kami masih menyemak permintaan anda. Terima kasih kerana menunggu.",
        "manglish": "Our team masih review your request. Thanks for waiting.",
    },
    "no_action_needed": {
        "en": "Based on what I can see, no protective action is needed right now.",
        "ms": "Berdasarkan apa yang saya lihat, tiada tindakan perlindungan diperlukan buat masa ini.",
        "manglish": "From what I can see, no need protective action right now.",
    },
    "general_help": {
        "en": "I can help with scams, payments you don't recognise, failed payments and disputes. What would you like help with?",
        "ms": "Saya boleh membantu tentang penipuan, bayaran yang anda tidak kenali, bayaran gagal dan pertikaian. Apa yang boleh "
              "saya bantu?",
        "manglish": "Saya boleh tolong with scams, payment you tak recognise, failed payments and disputes. Nak tolong apa?",
    },
    "close": {
        "en": "Is there anything else I can help with? Take care.",
        "ms": "Ada apa-apa lagi yang boleh saya bantu? Jaga diri.",
        "manglish": "Ada apa-apa lagi boleh saya tolong? Take care ya.",
    },
    "goodbye": {
        "en": "You're welcome. Take care.",
        "ms": "Sama-sama. Jaga diri.",
        "manglish": "Sama-sama. Take care ya.",
    },
    "tech_problem": {
        "en": "I'm sorry, I'm having a technical problem right now, so I've passed your case to our team.",
        "ms": "Maaf, saya menghadapi masalah teknikal sekarang, jadi saya telah menyerahkan kes anda kepada pasukan kami.",
        "manglish": "Sorry, saya ada technical problem sekarang, so saya dah pass your case to our team.",
    },
    "turn_limit": {
        "en": "To make sure you get the right help, I'm passing this conversation to our team now.",
        "ms": "Untuk memastikan anda mendapat bantuan yang betul, saya menyerahkan perbualan ini kepada pasukan kami sekarang.",
        "manglish": "Untuk make sure you dapat the right help, saya pass conversation ni to our team sekarang.",
    },
    "human_ack": {
        "en": "Of course, I'll get a person from our team for you.",
        "ms": "Baiklah, saya akan dapatkan wakil pasukan kami untuk anda.",
        "manglish": "Ok, saya akan get a person from our team for you.",
    },
    "recognise_q": {
        "en": "I can see a pending payment of RM{amount} to {payee} on {when}. Did you make this payment yourself, or do you "
              "recognise it?",
        "ms": "Saya nampak bayaran tertunda RM{amount} kepada {payee} pada {when}. Adakah anda membuat bayaran ini sendiri, "
              "atau adakah anda mengenalinya?",
        "manglish": "Saya nampak pending payment RM{amount} to {payee} on {when}. Did you make this payment yourself, or you "
                    "recognise it?",
    },
    "recognised_ok": {
        "en": "Thank you for confirming. Since you made this payment yourself, it is a normal pending payment and no action is needed.",
        "ms": "Terima kasih kerana mengesahkan. Oleh kerana anda sendiri yang membuat bayaran ini, ia bayaran tertunda biasa dan "
              "tiada tindakan diperlukan.",
        "manglish": "Thanks for confirming. Sebab you sendiri buat payment ni, it's a normal pending payment, no action needed.",
    },
    "self_harm_support": {
        "en": "I'm really sorry you're going through this. You don't have to face it alone: you can call Befrienders on "
              "03-7627 2929 (24 hours, free and confidential), or 999 if you are in immediate danger.",
        "ms": "Saya amat bersimpati dengan apa yang anda lalui. Anda tidak perlu menghadapinya seorang diri: anda boleh "
              "menghubungi Befrienders di 03-7627 2929 (24 jam, percuma dan sulit), atau 999 jika anda dalam bahaya segera.",
        "manglish": "I'm really sorry you're going through this. You tak perlu face it alone: boleh call Befrienders at "
                    "03-7627 2929 (24 hours, free and confidential), or 999 kalau dalam bahaya sekarang.",
    },
    "status_intro": {"en": "Here is where things stand:", "ms": "Status terkini:", "manglish": "Ni status terkini:"},
    "status_hold": {"en": "the RM{amount} payment ({txn}) is on hold", "ms": "bayaran RM{amount} ({txn}) sedang ditahan",
                    "manglish": "the RM{amount} payment ({txn}) tengah on hold"},
    "status_review": {"en": "our team is reviewing the request to stop the RM{amount} payment ({txn})",
                      "ms": "pasukan kami sedang menyemak permintaan untuk menghentikan bayaran RM{amount} ({txn})",
                      "manglish": "our team tengah review request untuk stop the RM{amount} payment ({txn})"},
    "status_dispute": {"en": "a dispute has been raised", "ms": "pertikaian telah dibuat", "manglish": "dispute dah dibuat"},
    "status_team": {"en": "your case is with our team", "ms": "kes anda sedang diuruskan oleh pasukan kami",
                    "manglish": "your case is with our team"},
}

MS_WORDS = set("saya aku tak tidak tolong duit dah sudah ni tu la lah kena boleh bayaran akaun wang hantar dia nak "
               "macam mana apa berapa kenapa sebab tapi dan dengan untuk ke dari kat sikit cepat terima kasih baik "
               "minta jangan sila mahu tunggu hilang tipu lesap buat pindah suruh habis kedai barang sampai potong".split())
EN_WORDS = set("i my me the a is are was to of and you your please help payment money transfer account have has "
               "been it this that not did do what how why scam pending stop now still told someone just can will "
               "with from want got give".split())


MANGLISH_PARTICLES = set("la lah wei leh lor meh mah ah kan tadi je jer ya kot".split())


def detect_language(text, default="en"):
    """Rule-based fallback, used when the model is not available or has not answered yet."""
    words = re.findall(r"[a-zA-Z']+", (text or "").lower())
    ms = sum(w in MS_WORDS for w in words)
    en = sum(w in EN_WORDS for w in words)
    if ms == 0 and en == 0:
        return default
    particles = any(w in MANGLISH_PARTICLES for w in words)
    if ms and en and (min(ms, en) / max(ms, en) >= 0.15 or particles):
        return "manglish"
    return "ms" if ms > en else "en"


def money(value):
    return f"{float(value):,.2f}"


def say(key, lang, **slots):
    lang = lang if lang in ("en", "ms", "manglish") else "en"
    return T[key][lang].format(**slots)


def history_lines(txns, lang, limit=5):
    status_ms = {"PENDING": "tertunda", "COMPLETED": "selesai", "HELD": "ditahan", "REVERSED": "dibatalkan",
                 "FAILED_DEBITED": "gagal (didebit)"}
    lines = []
    for t in txns[:limit]:
        status = status_ms.get(t["status"], t["status"]) if lang == "ms" else t["status"].lower().replace("_", " ")
        when = (t.get("time") or "")[:16].replace("T", " ")
        lines.append(f"- {when} RM{money(t['amount'])} to {t.get('payee_name') or 'payee'} ({status})"
                     if lang != "ms" else f"- {when} RM{money(t['amount'])} kepada {t.get('payee_name') or 'penerima'} ({status})")
    return "\n".join(lines)
