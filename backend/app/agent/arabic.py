"""SPIDY's own sentences in Arabic, for a turn asked in Arabic (tracker W64).

The model already replies in the user's language (ADR 0037). These are the
sentences the server writes itself: the fixed replies when the model fails,
and the approval summaries of the proposals the agent can make in chat. A
request with any Arabic letter gets them in Arabic, as the Guardian's
refusals do. Names, titles and dates stay as the tools give them.

DRAFT Arabic, written by Claude; not reviewed by a native speaker (W53).
"""
from __future__ import annotations

import re
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.reminder import Reminder

_ARABIC = re.compile("[؀-ۿ]")


def language_of(text: str | None) -> str:
    """'ar' when the text has an Arabic letter, else 'en' (the Guardian's rule)."""
    return "ar" if text and _ARABIC.search(text) else "en"


FIXED = {
    "model_error": ("I couldn't reach my reasoning model just now. Nothing was changed; please try again.",
                    "لم أتمكن من الوصول إلى نموذج التفكير الآن. لم يتغيّر شيء؛ حاول مرة أخرى من فضلك."),
    "no_response": ("I don't have a response for that.",
                    "ليس لديّ رد على ذلك."),
    "rephrase": ("I'm having trouble finishing that -- could you rephrase?",
                 "أواجه صعوبة في إتمام ذلك. هل يمكنك إعادة صياغة طلبك؟"),
    "cancelled": ("Stopped. I didn't do anything more after you pressed Stop.",
                  "توقفت. لم أفعل أي شيء آخر بعد أن ضغطت على إيقاف."),
    "too_long": ("That was taking too long, so I stopped. Nothing more was changed; please try a simpler request.",
                 "استغرق ذلك وقتاً طويلاً فتوقفت. لم يتغيّر شيء آخر؛ جرّب طلباً أبسط من فضلك."),
    "web_unfinished": ("The web lookup did not finish in time, so this may be incomplete.",
                       "لم يكتمل البحث على الويب في الوقت المحدد، لذا قد تكون الإجابة ناقصة."),
    "already_prepared": ("{who}'s renewal pack is already approved, and its reminders are in Plan.",
                         "تمت الموافقة على حزمة تجديد {who} من قبل، وتذكيراتها موجودة في الخطة."),
    "all_prepared": ("{who} renewal packs are already approved, and their reminders are in Plan.",
                     "تمت الموافقة على حزم تجديد {who} من قبل، وتذكيراتها موجودة في الخطة."),
    "prepare_the_rest": ("Would you like me to prepare {who} renewals?", "هل تريد أن أجهّز تجديدات {who}؟"),
    "none_left": ("Nothing else is left to prepare for the family.", "لا يوجد ما يحتاج إلى تجهيز لبقية العائلة."),
    "nothing_waiting": ("Nothing is waiting for your approval right now.", "لا يوجد ما ينتظر موافقتك الآن."),
    "no_forecast": ("There is no weather forecast for those dates yet.", "لا تتوفر توقعات للطقس لتلك التواريخ بعد."),
    "news_unconfirmed": ("I couldn't confirm the details of this news. Please check the news site itself.",
                         "لم أتمكن من تأكيد تفاصيل هذا الخبر. يُرجى مراجعة موقع الأخبار نفسه."),
    "one_news": ("I found only one report that matches.", "لم أجد سوى خبر واحد مطابق."),
    "waiting_list": ("Waiting for your approval in the SPIDY app (nothing has been done yet):",
                     "بانتظار موافقتك في تطبيق SPIDY (لم يُنفَّذ شيء بعد):"),
}


# The waiting list as SPIDY writes it, in either language: its first line and the bullets under it.
_WAITING_LIST = re.compile(
    r"^[^\n]*(?:Waiting for your approval in the SPIDY app|بانتظار موافقتك في تطبيق SPIDY)[^\n]*(?:\n[ \t]*[•*-][^\n]*)*",
    re.MULTILINE)


def without_waiting_list(text: str) -> str:
    """A reply without its list of waiting approvals. Only code may add that list, from the approvals in the
    database: one kept in a chat, or copied by the model from the chat, says "waiting" after it was decided."""
    return re.sub(r"\n{3,}", "\n\n", _WAITING_LIST.sub("", text)).strip()


def fixed(key: str, lang: str) -> str:
    english, arabic = FIXED[key]
    return arabic if lang == "ar" else english


KIND_AR = {"task": "المهمة", "note": "الملاحظة", "chore": "العمل المنزلي", "bill": "الفاتورة",
           "subscription": "الاشتراك", "birthday": "عيد الميلاد", "routine": "الروتين", "school": "مهمة المدرسة"}


DOC_AR = {"passport": "جواز السفر", "residence visa": "تأشيرة الإقامة", "Emirates ID": "الهوية الإماراتية",
          "health insurance": "التأمين الصحي", "driving licence": "رخصة القيادة", "car insurance": "تأمين السيارة",
          "car registration": "تسجيل السيارة", "tenancy contract": "عقد الإيجار"}


def _first(name: str | None) -> str:
    return (name or "").split()[0] if name else ""


def _count(n: int, one: str, two: str, few: str, many: str) -> str:
    """Arabic number agreement: 1, 2, 3 to 10, 11 and above."""
    if n == 1:
        return one
    if n == 2:
        return two
    return f"{n} {few if 3 <= n % 100 <= 10 else many}"


def _quote(text: str) -> str:
    return f"«{text}»"


async def proposal_summary(tool_id: str, args: dict, db: AsyncSession) -> str | None:
    """The Arabic approval summary for a proposal the agent made, or None to
    keep the English one (a tool the agent cannot propose in chat)."""
    if tool_id == "task_create":
        who = f" لـ{_first(args.get('member'))}" if args.get("member") else ""
        when = f"، موعدها {args['due_at'][:10]}" if args.get("due_at") else ""
        kind = KIND_AR.get(args.get("kind") or "task", "المهمة")
        return f"هل أضيف {kind} {_quote(args['title'])}{who}{when}؟ ستكون مشتركة مع العائلة."
    if tool_id == "shopping_add":
        items = args.get("items") or []
        names = "، ".join(i["title"] for i in items[:6]) + ("…" if len(items) > 6 else "")
        return f"هل أضيف {names} إلى قائمة {_quote(args['list'])} المشتركة؟ يراها كل أفراد العائلة."
    if tool_id == "calendar_add":
        names = args.get("members") or []
        who = f" لـ{'، '.join(_first(n) for n in names)}" if names else ""
        starts = args["starts_at"]
        return f"هل أضيف {_quote(args['title'])}{who} يوم {starts[:10]} الساعة {starts[11:16]} إلى تقويم العائلة؟"
    if tool_id == "email_draft":
        if args.get("email_to"):
            return (f"مسودة بريد إلى {args['to']}: {_quote(args['subject'])}. إذا وافقت، يرسلها SPIDY إليك "
                    f"على {args['email_to']['masked']} لتعيد توجيهها. لا يُرسَل شيء إلى {args['to']}.")
        return (f"مسودة بريد إلى {args['to']}: {_quote(args['subject'])}. إذا وافقت، تُحفَظ لتنسخها أو "
                "تفتحها في تطبيق البريد. لا يرسلها SPIDY.")
    if tool_id == "prepare_renewal_pack":
        n = len(args.get("reminders") or [])
        items = _count(n, "تذكير واحد", "تذكيران", "تذكيرات", "تذكيرًا")
        if args.get("renewals"):  # the renewals on the card, in its order
            items = " ثم ".join(DOC_AR.get(r, r) for r in args["renewals"]) + "، مع " + items
        items += f"، وملف تقويم، ومسودة رسالة إلى {_first(args['draft_message']['to'])}" if args.get("draft_message") else " وملف تقويم"
        email, google = args.get("email_to"), args.get("calendar_to")
        if email:
            items += f"، وإرسال القائمة إلى بريدك {email['masked']}"
        if google:
            items += f"، وإضافة المواعيد إلى تقويم Google الخاص بك ({google['account']})"
        if email or google:
            return (f"جهّزت حزمة تجديد لـ{args['member']}: {items}. "
                    "لا يُدفع أي شيء ولا يُقدَّم، ولا يُرسَل شيء لأي شخص آخر. هل توافق عليها من هذا الجهاز؟")
        return (f"جهّزت حزمة تجديد لـ{args['member']}: {items}. "
                "لا يُرسَل أي شيء ولا يُدفع. هل توافق عليها من هذا الجهاز؟")
    if tool_id == "reminder_delete":
        try:
            reminder = await db.get(Reminder, uuid.UUID(str(args.get("reminder_id"))))
        except (TypeError, ValueError):
            reminder = None
        return f"هل أحذف التذكير {_quote(reminder.title)}؟" if reminder else "هل أحذف هذا التذكير؟"
    return None
