"""
Domain vocabulary for Islamic lecture transcription.

Provides a curated hotwords string passed to faster-whisper's `hotwords=`
parameter (and injected into mlx_whisper's initial_prompt), which applies a
logit bias during decoding on every segment — independently of the rolling
context prompt.

Three tiers (transliteration):
  1. Core Arabic/Islamic phrases (greetings, praises, theological terms)
  2. All 114 Surah names in standard transliteration
  3. Islamic scholarly & jurisprudence terminology

Arabic-script tier (Option C):
  4. Same key terms in Arabic Unicode — prevents Whisper from transcribing
     heard Arabic words as phonetic English approximations ("Russia" → "الرأي")
"""
from __future__ import annotations

# ── Tier 1: Core Arabic Islamic phrases (transliteration) ─────────────────────

_CORE_PHRASES: list[str] = [
    # Greetings & responses
    "Assalamu Alaikum", "Wa Alaikum Assalam",
    "Assalamu Alaikum Wa Rahmatullahi Wa Barakatuh",
    # Praises
    "Bismillah", "Bismillah ir-Rahman ir-Raheem",
    "Alhamdulillah", "Alhamdulillahi Rabbil Alameen",
    "Subhanallah", "SubhanAllah",
    "Allahu Akbar",
    "La ilaha illallah", "La ilaha illallah Muhammadur Rasulullah",
    "MashaAllah", "InshaAllah", "Inshallah",
    "Jazakallah", "Jazakallah Khair", "Jazakallahu Khayran",
    "Barakallah", "Barakallahu Feekum",
    "Astaghfirullah", "Auzubillah",
    "Ameen",
    # Prophetic phrases
    "Sallallahu Alaihi Wasallam", "Peace be upon him",
    "Alaihi Salam", "Radiallahu Anhu", "Radiallahu Anha",
    "Rahimahullah",
    # Key names
    "Rasulullah", "Prophet Muhammad", "Prophet Ibrahim",
    "Prophet Isa", "Prophet Musa", "Prophet Nuh",
    "Jibreel", "Israfeel", "Mikaaeel",
    "Abu Bakr", "Umar ibn Khattab", "Umar ibn al-Khattab",
    "Uthman ibn Affan", "Ali ibn Abi Talib",
    "Aisha", "Khadijah", "Fatimah",
    "Abu Hurairah", "Ibn Abbas", "Ibn Umar", "Anas ibn Malik",
    # Scripture
    "Quran", "Quraan", "Quran Kareem",
    "Hadith", "Sunnah",
    "Sahih Bukhari", "Sahih Muslim",
    "Sunan Abu Dawud", "Tirmidhi", "Ibn Majah", "Nasai",
    "Musnad Ahmad",
    "Tafsir", "Tajweed", "Tarteel",
    "Ayah", "Ayat", "Surah", "Juz", "Manzil",
    "Makki", "Madani",
]

# ── Tier 2: All 114 Surah names ───────────────────────────────────────────────

_SURAH_NAMES: list[str] = [
    "Al-Fatiha", "Al-Baqarah", "Al-Imran", "An-Nisa", "Al-Maidah",
    "Al-Anam", "Al-Araf", "Al-Anfal", "At-Tawbah", "Yunus",
    "Hud", "Yusuf", "Ar-Rad", "Ibrahim", "Al-Hijr",
    "An-Nahl", "Al-Isra", "Al-Kahf", "Maryam", "Ta-Ha",
    "Al-Anbiya", "Al-Hajj", "Al-Muminun", "An-Nur", "Al-Furqan",
    "Ash-Shuara", "An-Naml", "Al-Qasas", "Al-Ankabut", "Ar-Rum",
    "Luqman", "As-Sajdah", "Al-Ahzab", "Saba", "Fatir",
    "Ya-Sin", "As-Saffat", "Sad", "Az-Zumar", "Ghafir",
    "Fussilat", "Ash-Shura", "Az-Zukhruf", "Ad-Dukhan", "Al-Jathiyah",
    "Al-Ahqaf", "Muhammad", "Al-Fath", "Al-Hujurat", "Qaf",
    "Adh-Dhariyat", "At-Tur", "An-Najm", "Al-Qamar", "Ar-Rahman",
    "Al-Waqiah", "Al-Hadid", "Al-Mujadila", "Al-Hashr", "Al-Mumtahanah",
    "As-Saf", "Al-Jumuah", "Al-Munafiqun", "At-Taghabun", "At-Talaq",
    "At-Tahrim", "Al-Mulk", "Al-Qalam", "Al-Haqqah", "Al-Maarij",
    "Nuh", "Al-Jinn", "Al-Muzzammil", "Al-Muddaththir", "Al-Qiyamah",
    "Al-Insan", "Al-Mursalat", "An-Naba", "An-Naziat", "Abasa",
    "At-Takwir", "Al-Infitar", "Al-Mutaffifin", "Al-Inshiqaq", "Al-Buruj",
    "At-Tariq", "Al-Ala", "Al-Ghashiyah", "Al-Fajr", "Al-Balad",
    "Ash-Shams", "Al-Layl", "Ad-Duha", "Ash-Sharh", "At-Tin",
    "Al-Alaq", "Al-Qadr", "Al-Bayyinah", "Az-Zalzalah", "Al-Adiyat",
    "Al-Qariah", "At-Takathur", "Al-Asr", "Al-Humazah", "Al-Fil",
    "Quraysh", "Al-Maun", "Al-Kawthar", "Al-Kafirun", "An-Nasr",
    "Al-Masad", "Al-Ikhlas", "Al-Falaq", "An-Nas",
]

# ── Tier 3: Islamic scholarly & jurisprudence terms (transliteration) ─────────

_SCHOLARLY_TERMS: list[str] = [
    # Theology
    "Tawheed", "Tawhid", "Aqeedah", "Aqidah",
    "Shirk", "Kufr", "Nifaq", "Riddah",
    "Iman", "Islam", "Ihsan",
    "Tawakkul", "Tawbah", "Istighfar",
    "Taqwa", "Khushoo", "Zuhd",
    # Kalam / rationalist theology — commonly misheard
    "Kalam", "Ilm al-Kalam", "Mutakallimun",
    "Ahl al-Kalam", "ahl al-Kalam",
    "Ahl al-Ra'y", "ahl al-ra'y", "people of opinion", "people of ra'y",
    "Ahl al-Hadith", "ahl al-Hadith", "people of Hadith",
    "Nusus", "Nass", "Nusoos",
    "Salaf", "Salafi", "Salafiyyah",
    "Bid'ah", "Bidah",
    "Umar ibn al-Khattab", "Umar ibn Khattab",
    "Iyakum", "Iyyakum",
    "Faddalu wa addallu", "faddalu", "addallu",
    "Nusus al-Quran", "Nusus al-Sunnah",
    "Juhud", "Mujahadah",
    # Jurisprudence
    "Fiqh", "Shariah", "Usul al-Fiqh",
    "Halal", "Haram", "Makruh", "Mustahabb", "Wajib", "Fard",
    "Fatwa", "Ijtihad", "Ijmaa", "Qiyas",
    "Hanafi", "Maliki", "Shafii", "Hanbali",
    # Pillars & worship
    "Salah", "Salat", "Namaz",
    "Zakat", "Sadaqah",
    "Sawm", "Ramadan", "Iftar", "Suhoor",
    "Hajj", "Umrah", "Tawaf", "Sai",
    "Shahada",
    # Quran sciences
    "Ijaz", "Mutawatir", "Ahad",
    "Nasikh", "Mansukh",
    "Asbab al-Nuzul", "Makkiyyah", "Madaniyyah",
    # Hadith sciences
    "Isnad", "Sanad", "Matn",
    "Sahih", "Hasan", "Daif", "Mawdu",
    "Mursal", "Muttasil",
    "Narrator", "Muhaddith", "Imam",
    # Worship & devotion — frequently misheard in lectures
    "Ibadah", "Ibaadah", "ibadah",    # worship — was "Abdullah" or silent
    "Ilm", "ilm",                      # knowledge — was "Ilm" / "elm" / "elm"
    "Ikhlas", "ikhlas",                # sincerity — was "a class" / "iclass"
    "Tawbah", "tawbah",
    "Yani", "yani",                    # Arabic filler "i.e." — common in code-switch
    # Scholars & historical figures — commonly butchered in transcription
    "Ibn Abi Hatim", "Ibn Abi Haatim", "Ibn Abi Hatim al-Razi",
    "Ibn Hazm", "Ibn Taymiyyah", "Ibn al-Qayyim", "Ibn Kathir",
    "Imam Malik", "Imam Abu Hanifa", "Imam Shafii", "Imam Ahmad",
    "Imam Nawawi", "Imam Bukhari", "Imam Muslim",
    "Imam Dar al-Hijrah", "Dar al-Hijrah",   # epithet of Imam Malik
    "Ibn Qayyim", "Ibn Rajab", "Ibn Hajar",
    "Al-Albani", "Al-Uthaymin", "Ibn Baz",
    # Concepts commonly misheard
    "Rahimahullah", "Rahimahullahu Taala",
    "Rahimahu Allah", "Rahimahu Llah",
    # Sufism / spirituality
    "Dhikr", "Wird", "Muraqaba",
    "Niyyah", "Intention",
    # Common lecture phrases
    "Brothers and sisters", "Dear brothers", "Dear sisters",
    "As Allah says", "As the Prophet said",
    "In the name of Allah", "Praise be to Allah",
    "May Allah", "May Allah bless", "May Allah forgive",
]

# ── Tier 4: Arabic-script terms (Option C) ───────────────────────────────────
#
# These are the same key concepts in Arabic Unicode. When Whisper detects a
# window as lang=ar (or code-switched), the presence of these tokens in the
# logit bias causes it to output proper Arabic script rather than phonetic
# English transliteration (e.g. "الرأي" instead of "Russia").

_ARABIC_TERMS: list[str] = [
    # Basmalah & core praises
    "بسم الله الرحمن الرحيم",
    "الحمد لله رب العالمين",
    "سبحان الله",
    "الله أكبر",
    "لا إله إلا الله",
    "لا إله إلا الله محمد رسول الله",
    "إن شاء الله",
    "ما شاء الله",
    "جزاك الله خيرا",
    "بارك الله فيك",
    "أستغفر الله",
    "الصلاة والسلام على رسول الله",
    "صلى الله عليه وسلم",
    "رضي الله عنه",
    "رضي الله عنها",
    "رحمه الله",
    "عليه السلام",
    # Key theological phrases — the most commonly misheard
    "أهل الرأي",            # people of opinion — was heard as "Russia"
    "أهل الحديث",           # people of hadith
    "أهل الكلام",           # people of kalam
    "النصوص",               # the texts (of Quran/Sunnah) — was "Nusul"
    "نصوص القرآن",
    "نصوص السنة",
    "الاجتهاد",             # independent legal reasoning
    "إياكم وأهل الرأي",     # "beware of the people of opinion" (Umar hadith)
    "فضلوا وأضلوا",         # "they strayed and led others astray"
    "ضلوا وأضلوا",
    "أضلوا",
    # Theology
    "التوحيد",
    "العقيدة",
    "الإيمان",
    "الإسلام",
    "الإحسان",
    "الشرك",
    "الكفر",
    "النفاق",
    "الردة",
    "التوكل",
    "التوبة",
    "الاستغفار",
    "التقوى",
    "علم الكلام",
    "البدعة",
    "السلف",
    "السلفية",
    # Companions & scholars
    "عمر بن الخطاب",        # Umar ibn al-Khattab
    "أبو بكر الصديق",
    "عثمان بن عفان",
    "علي بن أبي طالب",
    "أبو هريرة",
    "ابن عباس",
    "ابن عمر",
    "أنس بن مالك",
    "عائشة رضي الله عنها",
    "خديجة رضي الله عنها",
    # Jurisprudence
    "الفقه",
    "الشريعة",
    "أصول الفقه",
    "الحلال",
    "الحرام",
    "المكروه",
    "الواجب",
    "الفرض",
    "الفتوى",
    "القياس",
    "الإجماع",
    # Worship
    "الصلاة",
    "الزكاة",
    "الصوم",
    "رمضان",
    "الحج",
    "العمرة",
    "الشهادة",
    # Quran & Hadith sciences
    "القرآن الكريم",
    "السنة النبوية",
    "الحديث الشريف",
    "صحيح البخاري",
    "صحيح مسلم",
    "الإسناد",
    "السند",
    "المتن",
    "الصحيح",
    "الحسن",
    "الضعيف",
    "الموضوع",
    "التفسير",
    "التجويد",
    "الآية",
    "السورة",
    "الجزء",
    # Common phrases in lectures
    "قال رسول الله",
    "قال الله تعالى",
    "كما قال الله",
    "يا إخوة",
    "يا إخوتي",
    "أيها الإخوة",
    "رحمكم الله",
    "هداكم الله",
    "وفقنا الله وإياكم",
    # Commonly misheard phrases from logs
    "الجهود",               # juhud/efforts — was "juhud"
    "المجاهدة",
    "الراي",                # ra'y — was heard as "Russia"
    "الرأي",
    # Worship & knowledge terms — misheard as unrelated English words
    "العبادة",              # al-ibadah / worship — was "Abdullah"
    "الإخلاص",              # al-ikhlas / sincerity — was "a class"
    "العلم",                # al-ilm / knowledge — was "elm" or "alarm"
    "ابتغوا",               # they sought — key verb in the Malik narration
    "أضاعوا",               # they neglected — key verb in the Malik narration
    "ابتغوا العبادة",        # "they sought worship" (Malik narration phrase)
    "وأضاعوا العلم",         # "and neglected knowledge" (Malik narration phrase)
    "يعني",                 # yani — Arabic filler "i.e."
    # Scholars frequently mentioned in Islamic lectures
    "ابن أبي حاتم",          # Ibn Abi Hatim
    "ابن أبي حاتم الرازي",
    "إمام دار الهجرة",       # Imam Dar al-Hijrah (epithet of Imam Malik)
    "الإمام مالك",
    "الإمام أحمد",
    "الإمام الشافعي",
    "الإمام أبو حنيفة",
    "ابن تيمية",
    "ابن القيم",
    "ابن كثير",
    "رحمه الله تعالى",       # rahimahullahu ta'ala — common honorific after scholars
    "رحمه الله وتعالى",
]


# ── Public API ────────────────────────────────────────────────────────────────

class DomainVocabulary:
    """Builds hotwords strings and Arabic prompt seeds for Islamic transcription."""

    def build_hotwords_string(self, domain: str = "islamic_lecture") -> str:
        """
        Return a newline-joined hotwords string for faster-whisper's `hotwords=` param.
        Includes all four tiers for islamic/quran domains.
        For mlx_whisper (no native hotwords), inject into initial_prompt instead.
        """
        if "islamic" not in domain.lower() and "quran" not in domain.lower():
            return ""

        all_terms = _CORE_PHRASES + _SURAH_NAMES + _SCHOLARLY_TERMS + _ARABIC_TERMS
        return "\n".join(all_terms)

