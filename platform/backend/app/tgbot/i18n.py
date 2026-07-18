"""Bot UI string catalog + ``t()`` lookup — Uzbek-only, with a seam for a later locale.

CLAUDE.md rule: *UI matnlari o'zbekcha, sentence-case, qisqa.* Every user-facing message the funnel and File
Manager send is authored here in Uzbek so the copy lives in one warm, consistent place — the audience is cold
reel/TikTok visitors, so the tone is short and clear.

The handlers keep the tiny legacy-Markdown dialect (``**bold**`` / ``\\`code\\``` / ``__italic__``): the
templates below still carry those markers and :func:`app.tgbot.markup.md_to_html` converts them at the send
boundary. Interpolated *user* values (file/folder names, URLs) are still wrapped in
:func:`app.tgbot.markup.md_escape` **at the call site** — never escape the catalog template itself.

Second-locale seam (RU is a later PO decision, ADR-pending): :data:`_CATALOG` is keyed by locale and
:func:`t` takes a keyword-only ``locale``. Today only ``'uz'`` exists and it is the default; adding ``'ru'``
later is a drop-in — a second dict plus locale resolution — with **zero** handler changes.
"""

DEFAULT_LOCALE = "uz"

# Flat, dotted keys grouped by area. Braces are ``str.format`` placeholders; substituted values are inserted
# verbatim (str.format does not recurse into them), so a filename containing ``{`` cannot inject a field.
_UZ: dict[str, str] = {
    # ── auth allow-list ──────────────────────────────────────────────────────────────────────────────
    "auth.restricted": (
        "🚫 **Ruxsat cheklangan**\n\n"
        "Kechirasiz, bu bot faqat ruxsat berilgan foydalanuvchilar uchun.\n"
        "Telegram ID'ingiz: `{uid}`"
    ),
    # ── /start ───────────────────────────────────────────────────────────────────────────────────────
    "start.welcome": (
        "📺 **Tezkinoga xush kelibsiz!**\n\n"
        "Bu — shaxsiy media kutubxonangiz. Fayllarni shu yerga yuklang, "
        "web va TV'da tomosha qiling. Ommaviy filmlar Kinoteatrda.\n\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "🚀 **Tez boshlash**\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "1️⃣ Yuklash uchun istalgan media faylni yuboring\n"
        "2️⃣ Kutubxonani ochish uchun /web\n"
        "3️⃣ Tezkino TV ilovasida /login\n\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "📝 **Buyruqlar**\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "/myfiles — fayllaringiz va ID'lari\n"
        "/file `<id>` — faylni boshqarish\n"
        "/folders — jildlarni ko'rish\n"
        "/newfolder `<nom>` — yangi jild\n"
        "/help — to'liq yordam\n\n"
        "💡 Yuklagandan so'ng **fayl ID** olasiz.\n"
        "Nomini o'zgartirish, ko'chirish yoki o'chirish uchun `/file <id>`."
    ),
    # ── login (device / TV) ──────────────────────────────────────────────────────────────────────────
    "login.success_device": (
        "✅ **Muvaffaqiyatli!**\nQurilmangizga muvaffaqiyatli kirdingiz.\nEndi bemalol tomosha qilishingiz mumkin! 🍿"
    ),
    "login.success_tv": (
        "✅ **Muvaffaqiyatli!**\nTV'ga muvaffaqiyatli kirdingiz.\nEndi telefonni qo'yib, bemalol tomosha qiling! 🍿"
    ),
    "login.code_used": "⚠️ Bu kod allaqachon ishlatilgan.",
    "login.code_expired": "❌ Bu kodning muddati o'tgan.",
    "login.invalid": "❌ **Kod noto'g'ri.**\nTV ekranidagi kodni tekshiring.",
    "login.expired": "❌ **Kod muddati o'tgan.**\nTV'da yangi kod oling.",
    "login.already_used": "❌ **Kod allaqachon ishlatilgan.**",
    "login.code_generated": (
        "🔑 **Kirish kodingiz:**\n\n`{code}`\n\nBu kodni kirish oynasiga kiriting.\n__(5 daqiqada eskiradi)__"
    ),
    # ── /promo ───────────────────────────────────────────────────────────────────────────────────────
    "promo.usage": "Foydalanish: /promo <kod>",
    # ── Stars payments (ADR-018 step 4) ──────────────────────────────────────────────────────────────
    # Invoice title/description are PLAIN text (Telegram doesn't render markup here) — no ** markers.
    "stars.film_title": "Filmni sotib olish",
    "stars.film_desc": "Bu filmni cheksiz tomosha qilish uchun bir martalik to'lov.",
    "stars.premium_title": "Premium obuna",
    "stars.premium_desc": "Barcha filmlarni tomosha qilish uchun obuna.",
    "stars.price_label": "Tomosha",
    # pre_checkout error_message is PLAIN text shown by Telegram as-is — no markup markers.
    "stars.pre_checkout_failed": "To'lovni tasdiqlab bo'lmadi. Buyurtma topilmadi yoki eskirgan.",
    # These go via message.answer → markup is converted at send, so ** is fine.
    "stars.payment_ok": "✅ **To'lov qabul qilindi!**\nEndi tomosha qilishingiz mumkin. 🍿",
    "stars.payment_problem": "❌ To'lovda muammo bo'ldi.\nAgar hisobingizdan yechilgan bo'lsa, biz bilan bog'laning.",
    # ── /help ────────────────────────────────────────────────────────────────────────────────────────
    "help.guide": (
        "📖 **Tezkino yordam**\n\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "📤 **Fayl yuklash**\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "Istalgan video, audio, rasm yoki hujjatni menga yuboring.\n"
        "Men uni kutubxonangizga saqlayman.\n\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "📋 **Buyruqlar**\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "**Umumiy:**\n"
        "• /start — boshlang'ich xabar\n"
        "• /help — shu yordam\n"
        "• /web — web havola olish\n"
        "• /login — TV uchun kirish kodi\n"
        "• /logout_all — barcha seanslardan chiqish\n\n"
        "**Fayllar:**\n"
        "• /myfiles — so'nggi fayllar va ID'lar\n"
        "• /file `<id>` — faylni boshqarish\n"
        "  ↳ nomini o'zgartirish, ko'chirish, o'chirish, web'da ochish\n\n"
        "**Jildlar:**\n"
        "• /folders — barcha jildlar\n"
        "• /newfolder `<nom>` — jild yaratish\n"
        "• /deletefolder `<nom>` — jildni o'chirish\n\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "🎛 **Interaktiv amallar**\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "Tugmalarni bosganingizda men ma'lumot so'rayman:\n"
        "• **Nomini o'zgartirish** — yangi nomni yuboring\n"
        "• **Jild yaratish** — jild nomini yuboring\n"
        "• **O'chirish** — tasdiqlang yoki bekor qiling\n"
        "• **Ko'chirish** — jildni tanlang\n\n"
        "💡 Amalni bekor qilish uchun /cancel\n\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "📁 **Qo'llab-quvvatlanadigan fayllar**\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "• 🎬 Video: MP4, MKV, AVI, MOV, WEBM\n"
        "• 🎵 Audio: MP3, FLAC, AAC, OGG, WAV\n"
        "• 🖼 Rasm: JPG, PNG, GIF, WEBP\n"
        "• 📄 Hujjat: PDF, TXT, DOCX va h.k.\n"
        "• ⚠️ Maksimal hajm: har fayl 2GB\n\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "📺 **TV va web'da tomosha**\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "• Xavfsiz havola uchun /web\n"
        "• Ulanish uchun TV ilovada /login\n"
        "• Tomosha holati barcha qurilmalarda sinxron\n"
    ),
    # ── /web ─────────────────────────────────────────────────────────────────────────────────────────
    "web.link": (
        "🌐 **Web interfeys**\n\n"
        "Fayllaringizga kirish uchun havolani bosing:\n"
        "👉 {url}\n\n"
        "__(Havola 15 daqiqada eskiradi)__"
    ),
    "web.link_fallback": (
        "🌐 **Web interfeys**\n\n"
        "👉 {url}\n\n"
        "__(Havola 15 daqiqada eskiradi)__\n\n"
        "💡 To'g'ridan-to'g'ri ochish uchun pastdagi tugmani bosing:"
    ),
    # ── /logout_all ──────────────────────────────────────────────────────────────────────────────────
    "logout.confirm": (
        "⚠️ **Barcha qurilmalardan chiqish**\n\n"
        "Rostdan ham **barcha** qurilmalardan chiqmoqchimisiz?\n"
        "Bu quyidagilardagi seansni bekor qiladi:\n"
        "• Web ilova\n"
        "• Android TV\n"
        "• Mobil ilova"
    ),
    "logout.done": ("✅ **Barcha seanslar bekor qilindi!**\nWeb, TV va mobil qurilmalarning barchasidan chiqdingiz."),
    "logout.cancelled": "❌ **Chiqish bekor qilindi.**",
    "logout.user_not_found": "Foydalanuvchi topilmadi",
    # ── File Manager: /myfiles, /folders ─────────────────────────────────────────────────────────────
    "files.empty": "📭 Hali fayl yuklamagansiz.\n\nBoshlash uchun video, audio yoki hujjat yuboring!",
    "files.header": "📁 **So'nggi fayllaringiz:**\n\n",
    "files.manage_hint": "💡 Faylni boshqarish uchun /file <id>",
    "folders.empty": "📁 Hali jildlaringiz yo'q.\n\n/newfolder <nom> bilan yarating",
    "folders.header": "📁 **Jildlaringiz:**",
    "folder.open_header": "📂 **{name}**\n\n",
    "folder.open_empty": "__Bu jildda fayllar yo'q__\n",
    # ── /newfolder, folder create/rename ─────────────────────────────────────────────────────────────
    "newfolder.usage": "Foydalanish: /newfolder <jild_nomi>",
    "common.start_first": "Avval /start ni bosing.",
    "folder.exists": "❌ **{name}** jild allaqachon mavjud.",
    "folder.created": "✅ **{name}** jild yaratildi!",
    "folder.create_prompt": "📁 **Yangi jild**\n\nJild nomini yuboring:\n__(bekor qilish uchun /cancel)__",
    "folder.create_cancelled": "❌ Jild yaratish bekor qilindi.",
    "folder.invalid_name": "❌ Jild nomi noto'g'ri.",
    "folder.rename_prompt": (
        "✏️ **Jildni qayta nomlash**\n\nJoriy nom: `{name}`\n\nYangi nomni yuboring:\n__(bekor qilish uchun /cancel)__"
    ),
    "folder.renamed": "✅ Jild nomi **{name}** ga o'zgartirildi",
    "folder.not_found": "❌ Jild topilmadi.",
    "folder.not_found_named": "❌ **{name}** jild topilmadi.",
    "folder.delete_confirm": (
        "🗑 **Jildni o'chirasizmi?**\n\nJild: **{name}**\n\nJilddagi fayllar asosiy jildga ko'chiriladi."
    ),
    "folder.delete_confirm_base": "🗑 **Jildni o'chirasizmi?**\n\nJild: **{name}**\n",
    "folder.delete_confirm_count": "\n⚠️ Bu jildda **{count} ta fayl** bor.\nFayllar asosiy jildga ko'chiriladi.",
    "folder.deleted": "✅ **{name}** jildi o'chirildi!",
    # ── file upload ──────────────────────────────────────────────────────────────────────────────────
    "upload.photo_unsupported": "❌ Rasmlar hozircha qo'llab-quvvatlanmaydi.",
    "upload.processing": "📥 Fayl qayta ishlanmoqda...",
    "upload.saved": (
        "✅ **Fayl saqlandi!**\n\n{emoji} **{name}**\n🆔 Fayl ID: `{id}`\n📦 Hajmi: {size}\n🎭 Turi: {type}\n"
    ),
    "upload.folder_root": "\n📁 Jild: / (asosiy)\n\n",
    "upload.manage_hint": "💡 Boshqarish uchun `/file {id}`",
    "upload.failed": "❌ Faylni qayta ishlashda xatolik: {error}",
    "common.duration_line": "⏱ Davomiyligi: {duration}\n",
    # ── /file ────────────────────────────────────────────────────────────────────────────────────────
    "file.usage": "Foydalanish: /file <fayl_id>",
    "file.invalid_id": "❌ Fayl ID noto'g'ri.",
    "file.not_found_access": "❌ Fayl topilmadi yoki sizda ruxsat yo'q.",
    "file.detail": "{emoji} **{name}**\n\n📦 Hajmi: {size}\n🎭 Turi: {type}\n",
    "file.public_link": "\n🔗 **Ommaviy havola:**\n`{url}`\n",
    "file.rename_prompt": (
        "✏️ **Faylni qayta nomlash**\n\nJoriy nom: `{name}`\n\nYangi nomni yuboring:\n__(bekor qilish uchun /cancel)__"
    ),
    "file.renamed": "✅ Fayl nomi **{name}** ga o'zgartirildi",
    "file.not_found": "❌ Fayl topilmadi.",
    "file.delete_confirm": (
        "🗑 **Faylni o'chirasizmi?**\n\nRostdan ham o'chirmoqchimisiz:\n`{name}`\n\n⚠️ Bu amalni qaytarib bo'lmaydi!"
    ),
    "file.deleted": "✅ **{name}** fayli o'chirildi!",
    # ── rename FSM (shared cancel/invalid) ───────────────────────────────────────────────────────────
    "rename.cancelled": "❌ Nomni o'zgartirish bekor qilindi.",
    "rename.invalid_name": "❌ Nom noto'g'ri.",
    # ── /deletefolder ────────────────────────────────────────────────────────────────────────────────
    "deletefolder.usage": "Foydalanish: /deletefolder <jild_nomi>",
    # ── move ─────────────────────────────────────────────────────────────────────────────────────────
    "move.no_folders": "Hali jild yo'q. /newfolder bilan yarating",
    # ── share ────────────────────────────────────────────────────────────────────────────────────────
    "share.generated": (
        "🔗 **Ommaviy havola yaratildi!**\n\n"
        "Stream havolasi:\n"
        "`{url}`\n\n"
        "Bu havolaga ega har kim faylni tomosha qila oladi.\n"
        "Ruxsatni bekor qilish uchun pastdagi tugmani bosing."
    ),
    "share.revoked": (
        "🔗 **Havola bekor qilindi!**\n\nFayl endi ommaviy emas.\nIstalgan vaqtda yangi havola yaratishingiz mumkin."
    ),
    # ── generic cancel + stale-keyboard fallback ─────────────────────────────────────────────────────
    "cancel.deletion": "❌ O'chirish bekor qilindi.",
    "stale.button": "Bu tugma eskirgan. /start ni bosing.",
    # ── callback toasts (plain text — shown via callback.answer, not HTML-rendered) ──────────────────
    "toast.file_not_found": "Fayl topilmadi",
    "toast.folder_not_found": "Jild topilmadi",
    "toast.start_first": "Avval /start ni bosing",
    "toast.file_deleted": "Fayl o'chirildi",
    "toast.folder_deleted": "Jild o'chirildi",
    "toast.file_moved": "Fayl ko'chirildi!",
    "toast.share_created": "Ommaviy havola yaratildi!",
    "toast.share_revoked": "Havola bekor qilindi!",
    # ── inline-button labels ─────────────────────────────────────────────────────────────────────────
    "btn.my_library": "🌐 Mening kutubxonam",
    "btn.my_files": "📁 Fayllarim",
    "btn.my_folders": "📂 Jildlarim",
    "btn.open_web": "🌐 Web'da ochish",
    "btn.open_miniapp": "🚀 Mini ilovani ochish",
    "btn.watch": "🎬 Tomosha qilish",
    "btn.create_folder": "➕ Jild yaratish",
    "btn.rename": "✏️ Nomini o'zgartirish",
    "btn.move": "📂 Ko'chirish",
    "btn.delete": "🗑 O'chirish",
    "btn.share": "🔗 Ulashish",
    "btn.unshare": "🔗 Ulashishni bekor qilish",
    "btn.yes_delete": "✅ Ha, o'chirish",
    "btn.cancel": "❌ Bekor qilish",
    "btn.yes_logout": "✅ Ha, chiqish",
    "btn.back_folders": "« Jildlarga qaytish",
    "btn.root": "📁 Asosiy (jildsiz)",
}

_CATALOG: dict[str, dict[str, str]] = {"uz": _UZ}


def t(key: str, /, *, locale: str = DEFAULT_LOCALE, **params: object) -> str:
    """Look up a UI string by ``key`` and interpolate ``params`` via ``str.format``.

    Uzbek-only today (``locale`` defaults to ``'uz'``); the keyword-only ``locale`` is the seam for a later RU
    catalog. Raises ``KeyError`` on an unknown key so a missing string fails loudly in tests, never silently in
    production. Interpolate *user* values with :func:`app.tgbot.markup.md_escape` at the call site — the
    template itself is trusted author text and must not be escaped.
    """
    template = _CATALOG.get(locale, _UZ).get(key)
    if template is None:
        raise KeyError(f"unknown bot i18n key: {key!r} (locale={locale!r})")
    return template.format(**params) if params else template
