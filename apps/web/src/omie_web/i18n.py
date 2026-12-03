"""Interface text in English and Arabic. Data (tickers, numbers) is never translated."""

from __future__ import annotations

from collections.abc import Callable

__all__ = ["TEXT", "translator"]

TEXT: dict[str, tuple[str, str]] = {
    "brand": ("OMIE — EGX Trader (local)", "أومي — متداول البورصة المصرية (محلي)"),
    "local_notice": ("Local, owner-only. Not published. Signals are statistics with their record, not certainties; nothing is executed.",
                     "محلي وللمالك فقط، غير منشور. الإشارات إحصاءات مع سجلّها وليست يقينًا، ولا يُنفَّذ أي أمر."),
    "nav_home": ("Scanner", "الماسح"),
    "nav_journal": ("Paper journal", "سجلّ التداول الورقي"),
    "nav_settings": ("Limits", "الحدود"),
    "run_scan": ("Run scan", "تشغيل المسح"),
    "no_scan": ("No scan yet.", "لا يوجد مسح بعد."),
    "latest_scan": ("Latest scan", "آخر مسح"),
    "securities": ("securities", "ورقة مالية"),
    "pairs_tested": ("stock–setup pairs tested", "زوجًا من السهم والنمط خضعت للاختبار"),
    "actionable": ("Actionable", "قابلة للتنفيذ"),
    "no_edge": ("No edge", "بلا أفضلية"),
    "insufficient_evidence": ("Insufficient evidence", "أدلة غير كافية"),
    "setup": ("Setup", "النمط"),
    "direction": ("Direction", "الاتجاه"),
    "worked": ("Worked before", "نجح سابقًا"),
    "base_rate": ("Base rate", "الاحتمال العادي"),
    "q_value": ("q (luck-adjusted)", "q (بعد احتساب الحظ)"),
    "evidence": ("Evidence", "الأدلة"),
    "occurrences": ("independent past occurrences", "مرة سابقة مستقلة"),
    "horizon": ("sessions ahead", "جلسة لاحقة"),
    "ci": ("90% interval", "مجال ٩٠٪"),
    "median": ("median outcome", "النتيجة الوسيطة"),
    "period": ("history", "الفترة"),
    "excluded": ("windows excluded for corporate actions", "فترات استُبعدت بسبب إجراءات الشركات"),
    "inputs": ("Inputs", "المدخلات"),
    "caveats": ("EGX rules and caveats", "قواعد البورصة وتنبيهات"),
    "suggested_plan": ("Suggested plan", "الخطة المقترحة"),
    "no_plan": ("No plan suggested.", "لا توجد خطة مقترحة."),
    "entry": ("Entry", "الدخول"),
    "stop": ("Stop", "الإيقاف"),
    "target": ("Target", "الهدف"),
    "build_plan": ("Build a plan", "إنشاء خطة"),
    "new_plan": ("New plan", "خطة جديدة"),
    "save_plan": ("Size and save plan", "احسب الحجم واحفظ الخطة"),
    "shares": ("Shares", "الأسهم"),
    "max_loss": ("Max loss at stop", "أقصى خسارة عند الإيقاف"),
    "position_value": ("Position value", "قيمة المركز"),
    "binding": ("Binding limit", "الحدّ المقيِّد"),
    "open_paper": ("Open paper trade", "فتح صفقة ورقية"),
    "close_trade": ("Close", "إغلاق"),
    "close_price": ("Close price", "سعر الإغلاق"),
    "status": ("Status", "الحالة"),
    "pnl": ("P&L (EGP)", "الربح/الخسارة (جنيه)"),
    "r": ("R", "R"),
    "track_record": ("Paper track record", "السجلّ الورقي"),
    "closed": ("closed", "مغلقة"),
    "wins": ("wins", "رابحة"),
    "avg_r": ("average R", "متوسط R"),
    "capital": ("Capital (EGP)", "رأس المال (جنيه)"),
    "max_loss_pct": ("Max loss per trade (% of capital)", "أقصى خسارة لكل صفقة (٪ من رأس المال)"),
    "position_cap_pct": ("Position cap (% of capital)", "الحدّ الأقصى للمركز (٪ من رأس المال)"),
    "save": ("Save", "حفظ"),
    "placeholder_limits": ("These limits are placeholders — set your own.", "هذه حدود مؤقتة — اضبط حدودك."),
    "open_trades": ("Open paper trades", "الصفقات الورقية المفتوحة"),
    "manual": ("manual", "يدوية"),
    "language": ("العربية", "English"),
}


def translator(lang: str) -> Callable[[str], str]:
    index = 1 if lang == "ar" else 0

    def t(key: str) -> str:
        pair = TEXT.get(key)
        return pair[index] if pair else key
    return t
