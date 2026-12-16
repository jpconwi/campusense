"""
ai/language.py - understanding the language the person writes in.

* English, Tagalog (Filipino) and Bisaya (Cebuano), also mixed ("Taglish", "Bislish"):
  the rules understand common words of all three and the fixed replies are sent back
  in the same language (ai/texts.py). The language model is told to answer in it too.
* Any other language (Spanish, Chinese, Korean, ...): the question is translated to
  English by the language model, answered, and the answer is translated back.
"""

import re

from app.ai import texts

# words that only (or mostly) one language uses; shared words (wala, nga, ba, pwede, ...) are left out
BISAYA = {
    "unsa", "asa", "kinsa", "ngano", "unsaon", "pila", "naa", "naay", "dili", "ug", "kaayo",
    "gyud", "ni", "kini", "kana", "kadto", "diri", "didto", "dapit", "imong", "atong", "among",
    "nimo", "nako", "kasabot", "kasabut", "makasabot", "palihug", "daghang", "maayong", "buntag",
    "gabii", "adlaw", "lagi", "ra", "tabang", "tabangi", "pangita", "gipangita", "akoa", "imoha",
    "abri", "abli", "abre", "run", "ron", "karon", "kanus", "unsay", "kinsay", "gani", "pud",
    "usab", "pag", "mao", "murag", "lagot", "gamay", "dako", "kuyaw", "sirado", "gikan", "adto",
    "moadto", "musta", "makita", "nakit", "kabalo", "tagpila", "oy", "bitaw", "diay", "bay", "dong",
    "day", "ayaw", "makig", "amigo", "makiamigo", "mag-amigo", "kauban", "higala", "wa", "mi", "nato", "ato", "ila", "ilang", "niya", "siya", "sila", "mga",
    "kahibalo", "kahibaw", "kabalo", "kabuok", "daghan", "gamay", "duol", "dool", "layo",
    "unsaon", "ngadto", "ari", "anha", "unya", "dayon", "gani", "ba", "nakit-an",
    "koy", "konsensya", "konsensiya",
}
# Surigaonon vocabulary supplied for speech and language recognition. Keep the
# variants together so the transcript prompt and language detector use the same list.
SURIGAONON_HINTS = (
    "ug sanan kay ky dakan ra ayaw gayud gyud sab dab iban yaon naa wara wala amo oo dili indi sa "
    "ako ko ikaw kaw siya iya niya imo iyo kami mi kita ta sila unsa uno kinsa siman hain kanus-a nus-a ngano pila pilay "
    "ngadi nganha ngaton ngadto ton sulod gawas ibabaw taas ibayom ubos bukid ilaya suba dagat "
    "gwapa gwapo ganahan pasikat sikat madayaw maayo yaot bati dako gamay hamok daghan paso init tignaw bugnaw kapoy gutom "
    "kaon inom tulog mata panaw lakaw dagan laong sulti tan-aw atud ingkod tindog suyat palit hatag kuha huyat katawa hibi "
    "hilam-os hugas ligo luto silhig labay lukso saka hulog abri sira pangutana tubag hinumdom kalimot "
    "uyan hangin adlaw bulan bituon kahoy bato lupa sagbot bulak buwak kayayo tubig ido miya manok baboy "
    "isda bayay pultahan bintana salog atop hagdan kusina pinggan plato kutsara baso kaldero unlan habol "
    "banig kan-on suda gulay utan karne itlog asin asukar suka toyo marasa lami tam-is parat aslom pait "
    "halang hilaw hinog buntag hapon duyom gabii kuman karon silom ugma kagahapon "
    "isa duha tulo upat lima unom pito walo siyam napulo gatos libo"
)
BISAYA.update(word.lower() for word in re.findall(r"[^\W\d_']+", SURIGAONON_HINTS, re.UNICODE))
TAGALOG = {
    "ano", "saan", "sino", "bakit", "paano", "kailan", "magkano", "nasaan", "hindi", "ako",
    "ikaw", "kami", "tayo", "kayo", "ito", "iyan", "iyon", "yan", "yun", "po", "opo", "ng",
    "paki", "pakiusap", "maraming", "kumusta", "kamusta", "magandang", "umaga", "hapon",
    "naman", "din", "rin", "may", "mayroon", "kasi", "pero", "tulong", "tulungan", "hanap",
    "hanapin", "hinahanap", "bukas", "sarado", "ngayon", "dito", "doon", "diyan", "mo", "ko",
    "natin", "namin", "nila", "niya", "kita", "lang", "talaga", "sana", "naiintindihan",
    "marunong", "wika", "kaibigan", "makipagkaibigan", "patulong", "magkaibigan", "aking", "iyong", "inyong", "nito", "niyan", "nun", "pwedeng",
    "ilan", "ilang", "alin", "kuwarto", "kwarto", "silid", "paaralan", "eskwela", "malapit",
    "malayo", "pakisabi", "pakitulungan", "puwede", "meron", "merong", "ganito", "ganoon",
    "nandito", "nandoon", "nakita", "napansin", "pumunta", "problema", "sira",
}
# these overlap with the other language so they carry no weight
_SHARED = {"mga", "siya", "niya", "sila", "wa", "mi", "ko", "mo"}
BISAYA -= _SHARED
TAGALOG -= _SHARED

# Tagalog AND Bisaya use these, so alone they only say "not English"
LOCAL = {"sige", "ge", "cge", "sge", "ouh", "oo", "opo", "pede", "pwede", "nawala", "akong", "akoang", "wala", "nga", "ba", "pwede", "salamat", "para", "ang", "sa",
         "na", "po", "pa", "nawalan", "gikawat", "ninakaw", "nakawan", "naiwan", "nakalimtan"}

ENGLISH = {
    "the", "is", "are", "what", "where", "how", "can", "you", "my", "i", "a", "an", "to", "of",
    "and", "in", "for", "do", "does", "this", "that", "it", "me", "please", "when", "who",
    "why", "which", "there", "have", "has", "need", "want", "help", "find", "show", "about",
    "with", "on", "at", "your", "we", "they", "be", "was", "will", "would", "could",
}
SPANISH = {"hola", "donde", "dónde", "está", "estan", "gracias", "quiero", "puedo", "cómo", "como",
           "qué", "que", "por", "favor", "necesito", "biblioteca", "cuándo", "tengo", "buenos",
           "días", "dias", "ayuda", "universidad", "escuela", "sala", "y", "el", "la", "los", "las",
           "dónde", "esta", "una", "un", "mi", "tu", "es", "son", "puede", "puedes"}
_WORD = re.compile(r"[^\W\d_']+(?:'[^\W\d_]+)?", re.UNICODE)


def normalize_speech(text):
    """Repair a few high-confidence Cebuano phrases commonly mangled by speech recognition."""
    text = str(text or "")
    fixes = (
        (r"\b(?:na|naa)\s+ako['’]?y\s+konsens(?:ya|iya)\b", "naa koy konsensya"),
        (r"\bkinsai\b", "kinsay"),
        (r"\bkinsay\s+creator\s+n[e]mo\b", "Kinsay creator nimo"),
        (r"\btaga\s+hainkaw\b", "Taga-hain ka"),
        (r"\btaga[\s-]*hain\s+ka\b", "Taga-hain ka"),
        (r"\btagakasa\s+daika\b", "Taga-asa diay ka"),
        (r"\btaga[,\s]+asa[,\s]+diay[,\s]+ka\b", "Taga-asa diay ka"),
        (r"\bmaka\s+(?:sebut|sabut|sabot)\s+(?:ka\s+ug\s+bisaya|kau?\s*(?:ug\s*)?bisa(?:,\s*|\s+)ya)\b", "Makasabot ka ug Bisaya"),
        (r"\bkesebut\s+ka\s+uggisaya\b", "kasabot ka ug bisaya"),
        (r"\bmota\s+bang\b", "motabang"),
        (r"\bkong\s+asa\b", "kung asa"),
        (r"\bo\s+concern\b", "ug concern"),
        (r"\bpilei\s+akyurit\s+n[ií]mo\b", "pila ka accurate nimo"),
        (r"\bpilei\s+accurate\s+n[ií]mo\b", "pila ka accurate nimo"),
        (r"\bpilei\s+accurate\s+nemu\b", "pila ka accurate nimo"),
        (r"\bi\s+am\s+bor\s+nemo\b", "ay ambut nimo"),
        (r"\bas[a]?\s+labit\s+ang\s+n[e]?m\s+sumihin\b", "asa dapit ang nemsu main"),
    )
    for pattern, replacement in fixes:
        text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)
    return text


def detect(text):
    """'en', 'tl' (Tagalog), 'ceb' (Bisaya) or 'other'."""
    words = [w.lower() for w in _WORD.findall(normalize_speech(text))]
    # Speech transcription sometimes joins short Cebuano words (for example,
    # "kinsa ka" -> "kinsaka" or "unsa ni" -> "unsan"). Normalize these
    # common joins for language detection without changing the user's question.
    speech_joins = {"kinsaka": ("kinsa", "ka"), "unsan": ("unsa", "ni"),
                    "kabay": ("ka", "bay")}
    words = [part for word in words for part in speech_joins.get(word, (word,))]
    if not words:
        return "en"
    # A language name by itself is commonly a request to continue in that language.
    if len(words) <= 2:
        if any(w in {"tagalog", "filipino"} for w in words):
            return "tl"
        if any(w in {"bisaya", "cebuano", "binisaya", "visaya"} for w in words):
            return "ceb"
    letters = [c for c in (text or "") if c.isalpha()]
    if letters and sum(1 for c in letters if ord(c) > 0x24F) / len(letters) > 0.3:
        return "other"                                   # Chinese, Korean, Arabic, Russian, ...
    ceb = sum(1 for w in words if w in BISAYA)
    tl = sum(1 for w in words if w in TAGALOG)
    en = sum(1 for w in words if w in ENGLISH)
    es = sum(1 for w in words if w in SPANISH and w not in ENGLISH)
    if es >= 2 and es > en and es > ceb + tl:
        return "other"                                   # Spanish
    local = sum(1 for w in words if w in LOCAL)
    # Mixed English + local particles (e.g. "room sa CITE", "room po sa CITE")
    # should retain the local language instead of silently switching to English.
    if local and en and (ceb + tl == 0 or local >= ceb + tl):
        return "tl" if any(w in {"po", "opo", "paki", "pakiusap"} for w in words) else "ceb"
    if ceb + tl == 0:
        return "ceb" if local and not en else "en"      # e.g. "nawala akong phone"
    if en > ceb + tl:
        return "en"
    if ceb == tl:
        return "ceb"                                     # Tandag is Bisaya-speaking
    return "ceb" if ceb > tl else "tl"


def localize(result, lang, question=None, ask=None):
    """Use fixed translations where available; translate remaining English replies."""
    if lang in ("tl", "ceb") and isinstance(result.get("answer"), str):
        translated = texts.translate(result["answer"], lang)
        if translated:
            result["answer"] = translated
        elif not result.get("english") and ask:
            answer_language = detect(result["answer"])
            if answer_language != lang:
                result = from_english(result, question or "", ask)
    return result


# ------------------------------------------------- any other language: via the model
TO_ENGLISH = ("Translate the user's message into English. It is a question to a university campus "
              "assistant. Output ONLY the English translation, nothing else. Keep names, room "
              "codes and acronyms unchanged.")
FROM_ENGLISH = ("Translate the following chat reply into natural {language}, matching the person's "
                "message: \"{sample}\". Use everyday wording, not a word-for-word translation. "
                "For Bisaya, use simple, everyday Cebuano as spoken in Mindanao. Do not switch to "
                "Tagalog or use stiff/formal wording. Keep official names, job titles, and technical "
                "terms in English when that is clearer than a forced translation. Do not add greetings, "
                "offers, explanations, or facts that are not in the original reply. "
                "Preserve the exact meaning and polarity: never turn 'near' into 'not at', or add/remove "
                "a negation. Prefer natural Cebuano sentence order over English word order. For example, "
                "'The building is near the gate' can be 'Duol ang building sa gate'; 'There is a room' "
                "can be 'Naa'y room.' Keep the wording conversational and clear to a Cebuano speaker. "
                "room codes, acronyms, numbers, line breaks, URLs and markdown links exactly as they are. "
                "Output ONLY the translation.")
MAX_TRANSLATE = 4000


def to_english(question, ask):
    try:
        english = ask(TO_ENGLISH, question)
    except Exception:
        english = None
    return (english or "").strip() or None


def from_english(result, question, ask):
    answer = result.get("answer")
    if not isinstance(answer, str) or not answer or len(answer) > MAX_TRANSLATE:
        return result
    lang = detect(question)
    language_name = "Tagalog/Filipino" if lang == "tl" else "Bisaya/Cebuano" if lang == "ceb" else "the user's language"
    try:
        translated = ask(FROM_ENGLISH.format(language=language_name,
                                             sample=question[:120].replace('"', "'")), answer)
    except Exception:
        translated = None
    if translated and translated.strip():
        result["answer"] = translated.strip()
    return result
