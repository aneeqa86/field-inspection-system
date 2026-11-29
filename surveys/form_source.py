"""Single source of truth for the inspection XLSForms. Demo data.

scripts/build_forms.py turns this into two Survey123 Connect-compatible survey folders:

  surveys/inspection/        crew form (signed-in crews, submits to FieldInspections, Inbox, custom JS scoring)
  surveys/inspection-demo/   public demo form (anonymous, submits to the add-only sandbox view, XPath scoring)

Each folder holds the TEMPLATE XLSForm (layer URLs as {{PLACEHOLDERS}}, committed), media/ and scripts/.
`build_forms.py --render` fills the placeholders from content-manifest.json into surveys/<form>/build/ (git-ignored).

Why two variants: Survey123 custom JavaScript "is not supported for public surveys" (doc.esri.com, pulldata
JavaScript), and search() is a field-app feature. The demo form uses an XPath formula with the same rules, and
tests/xpath-parity.test.ts proves both give the same score for every input.

Edit THIS file, then run `python scripts/build_forms.py` to regenerate the templates (CI fails if they are stale).
"""
from __future__ import annotations

from dataclasses import dataclass, field

LANGS = [("English", "en"), ("Arabic", "ar"), ("Urdu", "ur")]
DEFAULT_LANGUAGE = "English (en)"
FORMS = {
    "inspection": {"variant": "crew", "form_id": "inspection_submissions", "submission_url": "{{SUBMISSIONS_URL}}",
                   "title": "Water asset inspection"},
    "inspection-demo": {"variant": "demo", "form_id": "inspection_submissions", "submission_url": "{{DEMO_SUBMIT_URL}}",
                        "title": "Water asset inspection (public demo)"},
}

# ---------------------------------------------------------------- strings: key -> (English, Arabic, Urdu)
# Arabic and Urdu are machine-drafted (see docs/I18N.md) and must be reviewed by native speakers.
S: dict[str, tuple[str, str, str]] = {
    "form_title": ("Water asset inspection (Demo data)", "فحص أصول شبكة المياه (بيانات تجريبية)", "واٹر نیٹ ورک اثاثہ جات کا معائنہ (ڈیمو ڈیٹا)"),
    "submit_text": ("Send inspection", "إرسال الفحص", "معائنہ بھیجیں"),
    "demo_notice": ("Demo data. This form uses a synthetic water network for demonstration. It is not a real utility.",
                    "بيانات تجريبية. يستخدم هذا النموذج شبكة مياه افتراضية لأغراض العرض فقط، وليست شبكة حقيقية.",
                    "ڈیمو ڈیٹا۔ یہ فارم مظاہرے کے لیے ایک فرضی واٹر نیٹ ورک استعمال کرتا ہے۔ یہ کوئی حقیقی یوٹیلٹی نہیں ہے۔"),
    "public_notice": ("Public demo: anyone can submit. Records go to a sandbox and are cleared regularly. Do not enter personal information.",
                      "عرض عام: يمكن لأي شخص الإرسال. تُحفظ السجلات في بيئة تجريبية وتُحذف بانتظام. لا تُدخل أي معلومات شخصية.",
                      "عوامی ڈیمو: کوئی بھی جمع کرا سکتا ہے۔ ریکارڈ ایک سینڈ باکس میں جاتے ہیں اور باقاعدگی سے حذف کر دیے جاتے ہیں۔ کوئی ذاتی معلومات درج نہ کریں۔"),
    "intro": ("Record the condition of one pipe, valve or hydrant. Failed inspections and high-severity defects raise a work order automatically.",
              "سجّل حالة أنبوب أو صمام أو حنفية حريق واحدة. يُنشأ أمر عمل تلقائيًا عند فشل الفحص أو وجود عيوب عالية الخطورة.",
              "کسی ایک پائپ، والو یا فائر ہائیڈرنٹ کی حالت درج کریں۔ ناکام معائنے یا شدید نوعیت کے نقائص پر ورک آرڈر خودبخود بن جاتا ہے۔"),
    "grp_find": ("Find an asset (optional)", "البحث عن أصل (اختياري)", "اثاثہ تلاش کریں (اختیاری)"),
    "asset_type": ("Asset type", "نوع الأصل", "اثاثے کی قسم"),
    "pressure_zone": ("Pressure zone", "منطقة الضغط", "پریشر زون"),
    "pick_asset": ("Asset", "الأصل", "اثاثہ"),
    "pick_hint": ("Lists assets in the chosen zone from the network layer.", "يعرض الأصول في المنطقة المختارة من طبقة الشبكة.",
                  "منتخب زون کے اثاثے نیٹ ورک لیئر سے دکھاتا ہے۔"),
    "grp_asset": ("Asset", "الأصل", "اثاثہ"),
    "asset_id": ("Asset ID", "رقم الأصل", "اثاثہ نمبر"),
    "asset_id_hint": ("Scan the tag or type the ID, for example VALV-000123.", "امسح الملصق أو اكتب الرقم، مثل VALV-000123.",
                      "ٹیگ اسکین کریں یا نمبر لکھیں، مثلاً VALV-000123۔"),
    "asset_id_constraint": ("Use the format PIPE-000123, VALV-000123 or HYDR-000123.", "استخدم الصيغة PIPE-000123 أو VALV-000123 أو HYDR-000123.",
                            "یہ فارمیٹ استعمال کریں: PIPE-000123، VALV-000123 یا HYDR-000123۔"),
    "asset_not_found": ("This ID was not found in the network. Check it, or continue if you are offline.",
                        "لم يُعثر على هذا الرقم في الشبكة. تحقّق منه، أو تابع إذا كنت غير متصل.",
                        "یہ نمبر نیٹ ورک میں نہیں ملا۔ اسے چیک کریں، یا اگر آپ آف لائن ہیں تو جاری رکھیں۔"),
    "material": ("Material", "المادة", "میٹیریل"),
    "asset_subtype": ("Valve or hydrant type", "نوع الصمام أو الحنفية", "والو یا ہائیڈرنٹ کی قسم"),
    "diameter_mm": ("Diameter (mm)", "القطر (مم)", "قطر (ملی میٹر)"),
    "install_year": ("Install year", "سنة التركيب", "تنصیب کا سال"),
    "last_inspected_on": ("Previous inspection", "الفحص السابق", "پچھلا معائنہ"),
    "asset_age_years": ("Asset age (years)", "عمر الأصل (سنوات)", "اثاثے کی عمر (سال)"),
    "days_since_last": ("Days since previous inspection", "أيام منذ الفحص السابق", "پچھلے معائنے کے بعد دن"),
    "overdue_note": ("Inspection is overdue for this asset.", "فحص هذا الأصل متأخر عن موعده.", "اس اثاثے کا معائنہ مقررہ وقت سے تاخیر کا شکار ہے۔"),
    "risk_note": ("Risk band (asset platform): ${risk_band}", "فئة الخطورة (منصة الأصول): ${risk_band}", "رسک بینڈ (اثاثہ پلیٹ فارم): ${risk_band}"),
    "grp_visit": ("Visit", "الزيارة", "دورہ"),
    "visit_type": ("Visit type", "نوع الزيارة", "دورے کی قسم"),
    "inspected_on": ("Date and time", "التاريخ والوقت", "تاریخ اور وقت"),
    "inspected_on_constraint": ("The inspection time cannot be in the future.", "لا يمكن أن يكون وقت الفحص في المستقبل.",
                                "معائنے کا وقت مستقبل کا نہیں ہو سکتا۔"),
    "inspector": ("Inspector", "المفتش", "معائنہ کار"),
    "location": ("Location", "الموقع", "مقام"),
    "location_hint": ("Stand at the asset. Wait for good GPS accuracy.", "قف عند الأصل وانتظر دقة جيدة لنظام GPS.",
                      "اثاثے کے پاس کھڑے ہوں اور GPS کی اچھی درستگی کا انتظار کریں۔"),
    "accuracy_warning": ("Location accuracy is worse than 15 m. Move to open sky or wait, then capture again.",
                         "دقة الموقع أسوأ من 15 م. انتقل إلى مكان مكشوف أو انتظر ثم أعد الالتقاط.",
                         "مقام کی درستگی 15 میٹر سے کم ہے۔ کھلی جگہ پر جائیں یا انتظار کریں، پھر دوبارہ لیں۔"),
    "grp_condition": ("Condition", "الحالة", "حالت"),
    "observed_condition": ("Overall condition you observed", "الحالة العامة التي لاحظتها", "آپ کی دیکھی گئی مجموعی حالت"),
    "defects": ("Defects", "العيوب", "نقائص"),
    "defects_hint": ("Add one entry per defect. Leave empty if none.", "أضف إدخالًا لكل عيب. اتركه فارغًا إن لم توجد عيوب.",
                     "ہر نقص کے لیے ایک اندراج شامل کریں۔ اگر کوئی نہ ہو تو خالی چھوڑ دیں۔"),
    "defect_component": ("Component", "المكوّن", "حصہ"),
    "defect_type": ("Defect", "العيب", "نقص"),
    "severity": ("Severity", "الخطورة", "شدت"),
    "defect_location": ("Defect location", "موقع العيب", "نقص کا مقام"),
    "defect_photo": ("Photo (optional)", "صورة (اختياري)", "تصویر (اختیاری)"),
    "defect_photo_hint": ("Photos are resized to 1024 px to keep storage small.", "يُصغَّر حجم الصور إلى 1024 بكسل لتقليل مساحة التخزين.",
                          "اسٹوریج کم رکھنے کے لیے تصاویر 1024 پکسل تک چھوٹی کی جاتی ہیں۔"),
    "defect_note": ("Note", "ملاحظة", "نوٹ"),
    "score_note": ("Condition score: ${condition_score} of 5. Result: ${result}.", "درجة الحالة: ${condition_score} من 5. النتيجة: ${result}.",
                   "حالت کا اسکور: 5 میں سے ${condition_score}۔ نتیجہ: ${result}۔"),
    "score_basis": ("Based on: ${score_basis}", "بناءً على: ${score_basis}", "بنیاد: ${score_basis}"),
    "fail_note": ("This inspection fails. A work order will be raised (priority ${priority}).",
                  "هذا الفحص غير ناجح. سيُنشأ أمر عمل (الأولوية ${priority}).",
                  "یہ معائنہ ناکام ہے۔ ورک آرڈر بنایا جائے گا (ترجیح ${priority})۔"),
    "grp_followup": ("Follow-up", "المتابعة", "فالو اپ"),
    "follow_up_required": ("Follow-up visit needed?", "هل تلزم زيارة متابعة؟", "کیا فالو اپ دورہ ضروری ہے؟"),
    "follow_up_due": ("Follow-up due", "موعد المتابعة", "فالو اپ کی تاریخ"),
    "follow_up_due_constraint": ("The due date cannot be in the past.", "لا يمكن أن يكون الموعد في الماضي.", "مقررہ تاریخ ماضی کی نہیں ہو سکتی۔"),
    "follow_up_status": ("Follow-up status", "حالة المتابعة", "فالو اپ کی کیفیت"),
    "follow_up_status_hint": ("Set to Done when you close this item from the Inbox.", "اختر «تمّت» عند إغلاق هذا البند من صندوق الوارد.",
                              "ان باکس سے یہ آئٹم بند کرتے وقت 'مکمل' منتخب کریں۔"),
    "notes": ("Notes", "ملاحظات", "نوٹس"),
    "grp_signoff": ("Sign-off", "الاعتماد", "تصدیق"),
    "signature": ("Signature (optional)", "التوقيع (اختياري)", "دستخط (اختیاری)"),
    "sign_off_name": ("Signed off by", "اعتمده", "تصدیق کنندہ"),
    "report_requested": ("Request an inspection certificate (PDF)?", "هل تطلب شهادة فحص (PDF)؟", "کیا معائنہ سرٹیفکیٹ (PDF) درکار ہے؟"),
    "report_requested_hint": ("Only for passed inspections. Certificates use ArcGIS credits and are capped per day.",
                              "للفحوص الناجحة فقط. تستهلك الشهادات أرصدة ArcGIS ولها حد يومي.",
                              "صرف کامیاب معائنوں کے لیے۔ سرٹیفکیٹ ArcGIS کریڈٹس استعمال کرتے ہیں اور ان کی یومیہ حد ہے۔"),
    "thank_you": ("Thank you. Your inspection has been sent. If it failed or found a high-severity defect, a work order is raised in the "
                  "asset platform within a few minutes and the supervisor is notified. Open follow-ups appear in your Inbox.",
                  "شكرًا لك. تم إرسال الفحص. إذا كان غير ناجح أو وُجد عيب عالي الخطورة، يُنشأ أمر عمل في منصة الأصول خلال دقائق "
                  "ويُبلَّغ المشرف. تظهر المتابعات المفتوحة في صندوق الوارد.",
                  "شکریہ۔ آپ کا معائنہ بھیج دیا گیا ہے۔ اگر یہ ناکام ہوا یا کوئی شدید نقص ملا تو چند منٹ میں اثاثہ پلیٹ فارم میں ورک آرڈر "
                  "بن جائے گا اور سپروائزر کو اطلاع دی جائے گی۔ کھلے فالو اپ آپ کے ان باکس میں نظر آئیں گے۔"),
    "thank_you_demo": ("Thank you. Your demo inspection was saved to the sandbox. If it failed, a demo work order is raised in the sandbox "
                       "within a few minutes (up to a daily limit). Demo data only; records are cleared regularly.",
                       "شكرًا لك. حُفظ الفحص التجريبي في البيئة التجريبية. إذا كان غير ناجح، يُنشأ أمر عمل تجريبي خلال دقائق "
                       "(ضمن حد يومي). بيانات تجريبية فقط، وتُحذف السجلات بانتظام.",
                       "شکریہ۔ آپ کا ڈیمو معائنہ سینڈ باکس میں محفوظ ہو گیا ہے۔ اگر یہ ناکام ہوا تو چند منٹ میں ڈیمو ورک آرڈر بن جائے گا "
                       "(یومیہ حد تک)۔ صرف ڈیمو ڈیٹا؛ ریکارڈ باقاعدگی سے حذف کیے جاتے ہیں۔"),
}

# ---------------------------------------------------------------- choices: list -> [(name, label key or literal tuple, extra columns)]
C: dict[str, list[tuple[str, tuple[str, str, str], dict]]] = {
    "asset_type": [
        ("PIPE", ("Pipe", "أنبوب", "پائپ"), {}),
        ("VALVE", ("Valve", "صمام", "والو"), {}),
        ("HYDRANT", ("Hydrant", "حنفية حريق", "فائر ہائیڈرنٹ"), {}),
    ],
    "zone": [
        ("PZ-NW", ("Malqa North-West", "الملقا الشمالية الغربية", "ملقا شمال مغرب"), {}),
        ("PZ-NE", ("Malqa North-East", "الملقا الشمالية الشرقية", "ملقا شمال مشرق"), {}),
        ("PZ-SW", ("Malqa South-West", "الملقا الجنوبية الغربية", "ملقا جنوب مغرب"), {}),
        ("PZ-SE", ("Malqa South-East", "الملقا الجنوبية الشرقية", "ملقا جنوب مشرق"), {}),
    ],
    # Cascade 1: asset type -> component (choice_filter on the asset_type column).
    "component": [
        ("P_BARREL", ("Pipe barrel", "جسم الأنبوب", "پائپ کا جسم"), {"asset_type": "PIPE"}),
        ("P_JOINT", ("Joint", "الوصلة", "جوڑ"), {"asset_type": "PIPE"}),
        ("P_SERVICE", ("Service connection", "وصلة الخدمة", "سروس کنکشن"), {"asset_type": "PIPE"}),
        ("P_SURFACE", ("Surface and reinstatement", "السطح والردم", "سطح اور بحالی"), {"asset_type": "PIPE"}),
        ("V_BODY", ("Valve body", "جسم الصمام", "والو کا جسم"), {"asset_type": "VALVE"}),
        ("V_SPINDLE", ("Spindle and operator", "عمود التشغيل", "اسپنڈل اور آپریٹر"), {"asset_type": "VALVE"}),
        ("V_CHAMBER", ("Valve chamber", "غرفة الصمام", "والو چیمبر"), {"asset_type": "VALVE"}),
        ("V_COVER", ("Cover and marker", "الغطاء والعلامة", "ڈھکن اور نشان"), {"asset_type": "VALVE"}),
        ("H_BARREL", ("Hydrant barrel", "جسم الحنفية", "ہائیڈرنٹ کا جسم"), {"asset_type": "HYDRANT"}),
        ("H_OUTLET", ("Outlet and cap", "المخرج والغطاء", "آؤٹ لیٹ اور کیپ"), {"asset_type": "HYDRANT"}),
        ("H_CHAMBER", ("Hydrant chamber", "غرفة الحنفية", "ہائیڈرنٹ چیمبر"), {"asset_type": "HYDRANT"}),
        ("H_MARKER", ("Marker post", "عمود العلامة", "نشان والا کھمبا"), {"asset_type": "HYDRANT"}),
    ],
    # Cascade 2: component -> defect type. Codes are App 2's Defect codes; `components` lists where each applies
    # (choice names must be unique in a multilingual survey, so one row per code with a space-separated list).
    "defect": [
        ("LEAK", ("Leak", "تسرّب", "رساؤ"), {"components": "P_BARREL P_JOINT P_SERVICE V_BODY H_BARREL H_OUTLET"}),
        ("CORROSION", ("Corrosion", "تآكل", "زنگ"), {"components": "P_BARREL P_JOINT V_BODY V_SPINDLE H_BARREL H_OUTLET"}),
        ("SEIZED", ("Seized (will not operate)", "متعطّل (لا يعمل)", "جام (کام نہیں کرتا)"), {"components": "V_SPINDLE H_OUTLET"}),
        ("DAMAGED_COVER", ("Damaged cover", "غطاء تالف", "خراب ڈھکن"), {"components": "V_COVER V_CHAMBER H_CHAMBER P_SURFACE"}),
        ("MISSING_MARKER", ("Missing marker", "علامة مفقودة", "غائب نشان"), {"components": "V_COVER H_MARKER"}),
        ("OBSTRUCTED", ("Obstructed", "مسدود", "رکاوٹ زدہ"), {"components": "V_CHAMBER H_CHAMBER H_OUTLET P_SURFACE"}),
        ("LOW_FLOW", ("Low flow", "تدفق منخفض", "کم بہاؤ"), {"components": "H_OUTLET P_SERVICE"}),
    ],
    # Cascade 3: defect type -> allowed severities (rank <= max rank for that defect, from media/defect_rules.csv).
    "severity": [
        ("LOW", ("Low", "منخفضة", "کم"), {"rank": "1"}),
        ("MEDIUM", ("Medium", "متوسطة", "درمیانی"), {"rank": "2"}),
        ("HIGH", ("High", "عالية", "زیادہ"), {"rank": "3"}),
        ("CRITICAL", ("Critical", "حرجة", "انتہائی سنگین"), {"rank": "4"}),
    ],
    "condition": [
        ("1", ("1 Very good", "1 جيدة جدًا", "1 بہت اچھی"), {}),
        ("2", ("2 Good", "2 جيدة", "2 اچھی"), {}),
        ("3", ("3 Fair", "3 مقبولة", "3 درمیانی"), {}),
        ("4", ("4 Poor", "4 سيئة", "4 خراب"), {}),
        ("5", ("5 Very poor", "5 سيئة جدًا", "5 بہت خراب"), {}),
    ],
    "visit_type": [
        ("ROUTINE", ("Routine", "دورية", "معمول کا"), {}),
        ("FOLLOW_UP", ("Follow-up", "متابعة", "فالو اپ"), {}),
        ("REACTIVE", ("Reactive", "استجابة لبلاغ", "شکایت پر"), {}),
    ],
    "yes_no": [("yes", ("Yes", "نعم", "ہاں"), {}), ("no", ("No", "لا", "نہیں"), {})],
    "followup_status": [("OPEN", ("Open", "مفتوحة", "کھلا"), {}), ("DONE", ("Done", "تمّت", "مکمل"), {})],
    # search() lists: the single row names the layer field to use for choice name and label (doc.esri.com, search appearance).
    "pipes_lookup": [("asset_id", ("asset_id", "asset_id", "asset_id"), {})],
    "valves_lookup": [("asset_id", ("asset_id", "asset_id", "asset_id"), {})],
    "hydrants_lookup": [("asset_id", ("asset_id", "asset_id", "asset_id"), {})],
}

# Media: CSV for pulldata(). Max severity rank per defect type (cascade 3). Demo rules, illustrative.
DEFECT_RULES = [("code", "max_rank"), ("LEAK", "4"), ("CORROSION", "4"), ("SEIZED", "3"), ("DAMAGED_COVER", "3"),
                ("MISSING_MARKER", "2"), ("OBSTRUCTED", "3"), ("LOW_FLOW", "3")]

# Inspection intervals (days) from App 2's risk config (illustrative): pipes 5 years, valves 2, hydrants 1.
INTERVAL = "if(${asset_type}='PIPE', 1826, if(${asset_type}='VALVE', 730, 365))"

# ---------------------------------------------------------------- scoring formulas
# Crew form: the shared JavaScript file. Demo form: the same rules in XPath (tests/xpath-parity.test.ts).
JS = 'pulldata("@javascript", "condition_score.js", "{fn}", ${{observed_condition}}, ${{max_severity}}, ${{high_defect_count}}, ${{asset_age_years}})'
XPATH = {
    "sev_score": "if(${max_severity} = 0, 1, ${max_severity} + 1)",
    "base_score": "if(${observed_condition} >= ${sev_score}, ${observed_condition}, ${sev_score})",
    "score_high": "if(${high_defect_count} >= 2 and ${base_score} < 5, ${base_score} + 1, ${base_score})",
    "condition_score": "if(${observed_condition} = '', '', if(${asset_age_years} >= 50 and ${score_high} >= 3 and ${score_high} < 5, "
                       "${score_high} + 1, ${score_high}))",
}
RESULT = "if(${condition_score} = '', '', if(${condition_score} >= 4 or ${max_severity} >= 4, 'FAIL', 'PASS'))"
PRIORITY = ("if(${condition_score} = '', '', if(${condition_score} >= 5 or ${max_severity} >= 4, 'P1', if(${condition_score} = 4, 'P2', "
            "if(${condition_score} = 3, 'P3', 'P4'))))")


@dataclass
class Row:
    type: str
    name: str
    label: str | None = None          # key into S
    hint: str | None = None
    constraint_message: str | None = None
    appearance: str = ""
    required: str = ""
    relevant: str = ""
    constraint: str = ""
    calculation: str = ""
    default: str = ""
    readonly: str = ""
    choice_filter: str = ""
    parameters: str = ""
    field_type: str = ""              # bind::esri:fieldType ("null" = not stored)
    field_length: str = ""
    esri_parameters: str = ""         # bind::esri:parameters
    accuracy_threshold: str = ""      # body::accuracyThreshold
    warning: str = ""                 # bind::esri:warning
    warning_message: str | None = None
    variant: str = ""                 # "", "crew" or "demo"
    extra: dict = field(default_factory=dict)


def lookup(attr: str) -> str:
    return f'pulldata("@json", ${{asset_record}}, "attributes.{attr}")'


ASSET_URL = "if(${asset_type}='PIPE', '{{APP2_PIPES_PUBLIC_URL}}', if(${asset_type}='VALVE', '{{APP2_VALVES_PUBLIC_URL}}', '{{APP2_HYDRANTS_PUBLIC_URL}}'))"
ID_REGEX = "regex(., '^(PIPE|VALV|HYDR)-[0-9]{6}$')"
NULL = "null"

ROWS: list[Row] = [
    Row("note", "generated_note_form_title", "form_title"),
    Row("note", "generated_note_form_submit_text", "submit_text"),
    Row("note", "demo_notice", "demo_notice", extra={"body::esri:style": "backgroundColor=#FFF4CE"}),
    Row("note", "public_notice", "public_notice", variant="demo"),
    Row("note", "intro", "intro"),

    # ---- find an asset by zone (search() appearance populates the list from App 2's public layer; field app only)
    Row("begin group", "grp_find", "grp_find", appearance="field-list", variant="crew"),
    Row("select_one asset_type", "asset_type_pick", "asset_type", appearance="minimal", field_type=NULL, variant="crew"),
    Row("select_one zone", "zone_pick", "pressure_zone", appearance="minimal", field_type=NULL, variant="crew"),
    Row("select_one pipes_lookup", "pick_pipe", "pick_asset", hint="pick_hint", field_type=NULL, variant="crew",
        relevant="${asset_type_pick} = 'PIPE' and ${zone_pick} != ''",
        appearance="search(\"pipes?url={{APP2_PIPES_PUBLIC_URL}}&resultRecordCount=500\", \"matches\", \"pressure_zone\", ${zone_pick})"),
    Row("select_one valves_lookup", "pick_valve", "pick_asset", hint="pick_hint", field_type=NULL, variant="crew",
        relevant="${asset_type_pick} = 'VALVE' and ${zone_pick} != ''",
        appearance="search(\"valves?url={{APP2_VALVES_PUBLIC_URL}}&resultRecordCount=500\", \"matches\", \"pressure_zone\", ${zone_pick})"),
    Row("select_one hydrants_lookup", "pick_hydrant", "pick_asset", hint="pick_hint", field_type=NULL, variant="crew",
        relevant="${asset_type_pick} = 'HYDRANT' and ${zone_pick} != ''",
        appearance="search(\"hydrants?url={{APP2_HYDRANTS_PUBLIC_URL}}&resultRecordCount=500\", \"matches\", \"pressure_zone\", ${zone_pick})"),
    Row("end group", "grp_find_end", variant="crew"),

    # ---- asset: ID (scan, type, deep link or picked above) and lookups from App 2's public view
    Row("begin group", "grp_asset", "grp_asset", appearance="field-list"),
    # Deep links (App 2, Field Maps, QuickCapture) pre-fill asset_id with field:asset_id=...; whenEmpty keeps a scanned,
    # typed or pre-filled ID, and only fills from the finder above when the question is still empty.
    Row("barcode", "asset_id", "asset_id", hint="asset_id_hint", constraint_message="asset_id_constraint", required="yes",
        constraint=ID_REGEX, field_length="20",
        calculation="coalesce(${pick_pipe}, coalesce(${pick_valve}, ${pick_hydrant}))", esri_parameters="calculationMode=whenEmpty",
        variant="crew"),
    Row("text", "asset_id", "asset_id", hint="asset_id_hint", constraint_message="asset_id_constraint", required="yes",
        constraint=ID_REGEX, field_length="20", variant="demo"),
    Row("select_one asset_type", "asset_type", "asset_type", appearance="minimal", readonly="yes", required="yes",
        calculation="if(starts-with(${asset_id}, 'PIPE'), 'PIPE', if(starts-with(${asset_id}, 'VALV'), 'VALVE', "
                    "if(starts-with(${asset_id}, 'HYDR'), 'HYDRANT', '')))"),
    Row("calculate", "asset_layer_url", calculation=ASSET_URL, field_type=NULL),
    Row("calculate", "asset_record", field_type=NULL, relevant="${asset_type} != ''",
        calculation="pulldata(\"@layer\", \"getRecord\", ${asset_layer_url}, concat(\"asset_id='\", ${asset_id}, \"'\"))"),
    Row("calculate", "asset_found", field_type=NULL, calculation=f"if(string-length({lookup('asset_id')}) > 0, 'yes', 'no')"),
    Row("note", "asset_not_found", "asset_not_found", relevant="${asset_type} != '' and ${asset_found} = 'no'"),
    Row("calculate", "asset_guid", calculation=lookup("GlobalID"), field_type="esriFieldTypeGUID"),
    Row("text", "material", "material", readonly="yes", calculation=lookup("material"), relevant="${asset_type} = 'PIPE'"),
    Row("text", "asset_subtype", "asset_subtype", readonly="yes", field_length="12",
        calculation=f"if(${{asset_type}} = 'VALVE', {lookup('valve_type')}, {lookup('hydrant_type')})",
        relevant="${asset_type} = 'VALVE' or ${asset_type} = 'HYDRANT'"),
    Row("integer", "diameter_mm", "diameter_mm", readonly="yes", calculation=lookup("diameter_mm"), field_type="esriFieldTypeSmallInteger"),
    Row("integer", "install_year", "install_year", readonly="yes", calculation=lookup("install_year"), field_type="esriFieldTypeSmallInteger"),
    Row("text", "pressure_zone", "pressure_zone", readonly="yes", calculation=lookup("pressure_zone")),
    Row("calculate", "risk_band", calculation=lookup("risk_band"), field_type=NULL),
    Row("note", "risk_note", "risk_note", relevant="${risk_band} != ''"),
    # Dates come back from the layer as epoch milliseconds; XLSForm dates count days since 1970.
    Row("calculate", "last_inspected_ms", calculation=lookup("last_inspected_on"), field_type=NULL),
    Row("date", "last_inspected_on", "last_inspected_on", readonly="yes",
        calculation="if(${last_inspected_ms} != '', date(int(${last_inspected_ms} div 86400000)), '')"),
    Row("integer", "asset_age_years", "asset_age_years", readonly="yes", field_type="esriFieldTypeSmallInteger",
        calculation="if(${install_year} != '', int(format-date(today(), '%Y')) - ${install_year}, '')"),
    Row("integer", "days_since_last", "days_since_last", readonly="yes",
        calculation="if(${last_inspected_ms} != '', int(decimal-date-time(now()) - ${last_inspected_ms} div 86400000), '')"),
    Row("calculate", "interval_days", calculation=INTERVAL, field_type=NULL),
    Row("calculate", "overdue", calculation="if(${asset_found} != 'yes', '', if(${days_since_last} = '' or ${days_since_last} > ${interval_days}, 'yes', 'no'))"),
    Row("note", "overdue_note", "overdue_note", relevant="${overdue} = 'yes'", extra={"body::esri:style": "backgroundColor=#FDE7E9"}),
    Row("end group", "grp_asset_end"),

    # ---- visit
    Row("begin group", "grp_visit", "grp_visit", appearance="field-list"),
    Row("select_one visit_type", "visit_type", "visit_type", appearance="horizontal", required="yes", default="ROUTINE"),
    Row("dateTime", "inspected_on", "inspected_on", required="yes", default="now()",
        constraint="decimal-date-time(.) <= decimal-date-time(now()) + 0.01", constraint_message="inspected_on_constraint"),
    Row("text", "inspector", "inspector", required="yes", field_length="60", calculation="pulldata(\"@property\", \"username\")",
        esri_parameters="calculationMode=whenEmpty", variant="crew"),
    Row("calculate", "inspector", calculation="'Demo visitor'", field_length="60", variant="demo"),
    Row("geopoint", "location", "location", hint="location_hint", required="yes", accuracy_threshold="10", variant="crew",
        warning="pulldata(\"@geopoint\", ., \"horizontalAccuracy\") <= 15", warning_message="accuracy_warning"),
    Row("geopoint", "location", "location", hint="location_hint", required="yes", variant="demo"),
    Row("calculate", "location_accuracy_m", calculation="pulldata(\"@geopoint\", ${location}, \"horizontalAccuracy\")",
        field_type="esriFieldTypeDouble"),
    Row("end group", "grp_visit_end"),

    # ---- condition and defects (repeat -> related defects layer, one record per defect)
    Row("begin group", "grp_condition", "grp_condition", appearance="field-list"),
    Row("select_one condition", "observed_condition", "observed_condition", appearance="likert", required="yes",
        field_type="esriFieldTypeSmallInteger"),
    Row("begin repeat", "defects", "defects", hint="defects_hint", esri_parameters="allowUpdates=true", variant="crew"),
    Row("begin repeat", "defects", "defects", hint="defects_hint", variant="demo"),
    Row("select_one component", "defect_component", "defect_component", required="yes", appearance="minimal",
        choice_filter="asset_type = ${asset_type}"),
    Row("select_one defect", "defect_type", "defect_type", required="yes", appearance="minimal",
        choice_filter="contains(components, ${defect_component})"),
    Row("calculate", "defect_max_rank", calculation="pulldata('defect_rules', 'max_rank', 'code', ${defect_type})", field_type=NULL),
    Row("select_one severity", "severity", "severity", required="yes", appearance="horizontal",
        choice_filter="${defect_max_rank} = '' or rank <= ${defect_max_rank}"),
    Row("calculate", "severity_rank", field_type="esriFieldTypeSmallInteger",
        calculation="if(${severity} = 'LOW', 1, if(${severity} = 'MEDIUM', 2, if(${severity} = 'HIGH', 3, if(${severity} = 'CRITICAL', 4, 0))))"),
    Row("calculate", "is_high", calculation="if(${severity_rank} >= 3, 1, 0)", field_type=NULL),
    Row("geopoint", "defect_location", "defect_location"),
    Row("image", "defect_photo", "defect_photo", hint="defect_photo_hint", parameters="max-pixels=1024"),
    Row("text", "defect_note", "defect_note", appearance="multiline", field_length="255"),
    Row("end repeat", "defects_end"),
    Row("calculate", "defect_count", calculation="count(${defect_type})", field_type="esriFieldTypeSmallInteger"),
    Row("calculate", "max_severity", calculation="if(${defect_count} > 0, max(${severity_rank}), 0)", field_type="esriFieldTypeSmallInteger"),
    Row("calculate", "high_defect_count", calculation="sum(${is_high})", field_type="esriFieldTypeSmallInteger"),
    Row("calculate", "defect_codes", calculation="if(${defect_count} > 0, join(',', ${defect_type}), 'NONE')", field_length="255"),
    Row("calculate", "condition_score", calculation=JS.format(fn="conditionScore"), field_type="esriFieldTypeSmallInteger", variant="crew"),
    Row("calculate", "score_basis", calculation=JS.format(fn="scoreExplanation"), field_type=NULL, variant="crew"),
    Row("calculate", "sev_score", calculation=XPATH["sev_score"], field_type=NULL, variant="demo"),
    Row("calculate", "base_score", calculation=XPATH["base_score"], field_type=NULL, variant="demo"),
    Row("calculate", "score_high", calculation=XPATH["score_high"], field_type=NULL, variant="demo"),
    Row("calculate", "condition_score", calculation=XPATH["condition_score"], field_type="esriFieldTypeSmallInteger", variant="demo"),
    Row("calculate", "result", calculation=RESULT),
    Row("calculate", "priority", calculation=PRIORITY),
    Row("note", "score_note", "score_note", relevant="${condition_score} != ''"),
    Row("note", "score_basis_note", "score_basis", relevant="${score_basis} != ''", variant="crew"),
    Row("note", "fail_note", "fail_note", relevant="${result} = 'FAIL'", extra={"body::esri:style": "backgroundColor=#FDE7E9"}),
    Row("end group", "grp_condition_end"),

    # ---- follow-up (the crew Inbox lists records with an open follow-up)
    Row("begin group", "grp_followup", "grp_followup", appearance="field-list"),
    Row("calculate", "form_mode", calculation="pulldata(\"@property\", \"mode\")", field_type=NULL, variant="crew"),
    Row("select_one yes_no", "follow_up_required", "follow_up_required", appearance="horizontal", required="yes",
        calculation="if(${result} = 'FAIL', 'yes', 'no')"),
    Row("date", "follow_up_due", "follow_up_due", relevant="${follow_up_required} = 'yes'", required="yes",
        constraint=". >= today()", constraint_message="follow_up_due_constraint",
        calculation="date(decimal-date-time(today()) + if(${priority} = 'P1', 2, if(${priority} = 'P2', 7, 30)))"),
    Row("select_one followup_status", "follow_up_status", "follow_up_status", hint="follow_up_status_hint", appearance="horizontal",
        relevant="${follow_up_required} = 'yes'", default="OPEN", readonly="${form_mode} = 'new'", variant="crew"),
    Row("calculate", "follow_up_status", calculation="if(${follow_up_required} = 'yes', 'OPEN', '')", variant="demo"),
    Row("text", "notes", "notes", appearance="multiline", field_length="1000"),
    Row("end group", "grp_followup_end"),

    # ---- sign-off (crew only)
    Row("begin group", "grp_signoff", "grp_signoff", appearance="field-list", variant="crew"),
    Row("image", "signature", "signature", appearance="signature", parameters="max-pixels=600", variant="crew"),
    Row("text", "sign_off_name", "sign_off_name", relevant="${signature} != ''", field_length="60", calculation="${inspector}",
        esri_parameters="calculationMode=whenEmpty", variant="crew"),
    Row("select_one yes_no", "report_requested", "report_requested", hint="report_requested_hint", appearance="horizontal",
        default="no", relevant="${result} = 'PASS'", variant="crew"),
    Row("end group", "grp_signoff_end", variant="crew"),

    # ---- hidden values
    Row("calculate", "inspection_id", field_length="24",
        calculation="once(concat('INS-', format-date(now(), '%Y%m%d%H%M'), '-', substr(uuid(), 0, 4)))"),
    Row("calculate", "is_demo", calculation="'no'", variant="crew"),
    Row("calculate", "is_demo", calculation="'yes'", variant="demo"),

    # ---- thank-you screen (overrides the web designer's text; doc.esri.com, XLSForm notes)
    Row("note", "generated_note_prompt_submitted", "thank_you", variant="crew"),
    Row("note", "generated_note_prompt_submitted", "thank_you_demo", variant="demo"),
]

# Column order of the survey sheet. Translated columns are expanded per language.
SURVEY_COLUMNS = [
    "type", "name", "label", "hint", "constraint", "constraint_message", "required", "relevant", "calculation", "default", "readonly",
    "appearance", "choice_filter", "parameters", "bind::esri:fieldType", "bind::esri:fieldLength", "bind::esri:parameters",
    "body::esri:style", "body::accuracyThreshold", "bind::esri:warning", "bind::esri:warning_message",
]
TRANSLATED = {"label", "hint", "constraint_message", "bind::esri:warning_message"}


def rows_for(variant: str) -> list[Row]:
    return [r for r in ROWS if r.variant in ("", variant)]
