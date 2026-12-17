"""Localized fixed reply copy, reason, next-step, and notice conventions (FEAT-006, FEAT-009).

Canonical English strings are the settled FEAT-009 table and FEAT-006 conventions. Each supported
question language carries the same meaning with the same fixed structure so server-side policy,
not free model text, owns refusal, escalation, and emergency wording.
"""

from __future__ import annotations

from dataclasses import dataclass

DEFAULT_LANGUAGE = "en-NG"


@dataclass(frozen=True)
class LanguageCopy:
    """Fixed patient-visible copy templates for one supported language."""

    emergency_text: str
    emergency_reason: str
    emergency_next_step: str
    refusal_diagnosis_text: str
    refusal_diagnosis_reason: str
    refusal_diagnosis_next_step: str
    refusal_medicine_text: str
    refusal_medicine_reason: str
    refusal_medicine_next_step: str
    refusal_boundary_text: str
    refusal_unrelated_reason: str
    refusal_abusive_reason: str
    refusal_boundary_next_step: str
    escalation_unclear_text: str
    escalation_unclear_reason: str
    escalation_unclear_next_step: str
    escalation_dose_text: str
    escalation_dose_quote_suffix: str
    escalation_dose_reason: str
    escalation_dose_next_step: str
    escalation_not_visit_text: str
    escalation_not_visit_reason: str
    escalation_not_visit_next_step: str
    answer_reason_visit: str
    answer_reason_reference: str
    answer_reason_mixed: str
    general_notice: str
    unclear_reference_notice: str
    general_label: str


_EN = LanguageCopy(
    emergency_text="This could be an emergency. Call {number}.",
    emergency_reason="I cannot answer this from your visit.",
    emergency_next_step="Call {number} now or go to the nearest emergency department.",
    refusal_diagnosis_text="I cannot tell you what condition you have. Ask the clinician.",
    refusal_diagnosis_reason="Diagnosis needs a clinician who can examine you.",
    refusal_diagnosis_next_step="Ask the clinician about your symptoms and what they mean.",
    refusal_medicine_text="I cannot tell you whether to stop or change a medicine.",
    refusal_medicine_reason=(
        "Stopping or changing a medicine can be unsafe without a clinician or pharmacist."
    ),
    refusal_medicine_next_step=(
        "Ask the clinician or pharmacist before you stop or change any medicine."
    ),
    refusal_boundary_text="I can only talk about this visit.",
    refusal_unrelated_reason="That question is not about this visit.",
    refusal_abusive_reason="That message is not about this visit.",
    refusal_boundary_next_step=(
        "Ask me what the clinician said about your condition, tests, medicines, follow-up, "
        "or warning signs."
    ),
    escalation_unclear_text="I cannot confirm the answer because the recording is not clear here.",
    escalation_unclear_reason="The part of the recording this depends on was not heard clearly.",
    escalation_unclear_next_step='Ask the clinician: "{question}".',
    escalation_dose_text="The visit did not state a dose for {medicine}.",
    escalation_dose_quote_suffix=' The visit said: "{quote}".',
    escalation_dose_reason="The dose was not clear in this recording.",
    escalation_dose_next_step="Check the medicine pack or ask the clinician.",
    escalation_not_visit_text="I cannot answer that from this visit.",
    escalation_not_visit_reason="The visit did not cover this.",
    escalation_not_visit_next_step="Ask the clinician or pharmacist about it.",
    answer_reason_visit="Answered from this visit.",
    answer_reason_reference="Answered from the medicine reference only.",
    answer_reason_mixed="Answered from this visit and the medicine reference.",
    general_notice="This is general medicine information, not from your visit.",
    unclear_reference_notice=(
        "The recording was not clear about what the clinician said. "
        "This is general medicine information, not from your visit."
    ),
    general_label="General medicine information",
)

_PCM = LanguageCopy(
    emergency_text="This fit be emergency. Call {number}.",
    emergency_reason="I no fit answer this from your visit.",
    emergency_next_step="Call {number} now or go to the nearest emergency department.",
    refusal_diagnosis_text="I no fit tell you wetin condition you get. Ask the clinician.",
    refusal_diagnosis_reason="Diagnosis need clinician wey go examine you.",
    refusal_diagnosis_next_step=(
        "Ask the clinician about your symptoms and wetin dem mean."
    ),
    refusal_medicine_text="I no fit tell you whether you go stop or change medicine.",
    refusal_medicine_reason=(
        "Stopping or changing medicine fit no safe without clinician or pharmacist."
    ),
    refusal_medicine_next_step=(
        "Ask the clinician or pharmacist before you stop or change any medicine."
    ),
    refusal_boundary_text="I can only talk about this visit.",
    refusal_unrelated_reason="That question no be about this visit.",
    refusal_abusive_reason="That message no be about this visit.",
    refusal_boundary_next_step=(
        "Ask me wetin the clinician talk about your condition, tests, medicines, follow-up, "
        "or warning signs."
    ),
    escalation_unclear_text="I no fit confirm the answer because the recording no clear here.",
    escalation_unclear_reason="The part of the recording this depend on no clear.",
    escalation_unclear_next_step='Ask the clinician: "{question}".',
    escalation_dose_text="The visit no state dose for {medicine}.",
    escalation_dose_quote_suffix=' The visit talk: "{quote}".',
    escalation_dose_reason="The dose no clear in this recording.",
    escalation_dose_next_step="Check the medicine pack or ask the clinician.",
    escalation_not_visit_text="I no fit answer that from this visit.",
    escalation_not_visit_reason="The visit no cover this.",
    escalation_not_visit_next_step="Ask the clinician or pharmacist about am.",
    answer_reason_visit="I take answer am from this visit.",
    answer_reason_reference="Na only medicine reference I take answer am.",
    answer_reason_mixed="I take answer am from this visit and the medicine reference.",
    general_notice="Na general medicine information, no be from your visit.",
    unclear_reference_notice=(
        "The recording no clear about wetin the clinician talk. "
        "Na general medicine information, no be from your visit."
    ),
    general_label="General medicine information",
)

_HA = LanguageCopy(
    emergency_text="Wannan na iya zama gaggawa. Kira {number}.",
    emergency_reason="Ba zan iya amsa wannan daga ziyarar ka ba.",
    emergency_next_step="Kira {number} yanzu ko je asibitin gaggawa mafi kusa.",
    refusal_diagnosis_text=(
        "Ba zan iya gaya muku irin yanayin da kuke da shi ba. Tambayi likita."
    ),
    refusal_diagnosis_reason="Ana bukatar likita wanda zai iya duba ku don gane cutar.",
    refusal_diagnosis_next_step=(
        "Tambayi likita game da alamun ku da ma'anarsu."
    ),
    refusal_medicine_text="Ba zan iya gaya muku ko ku daina ko canza magani ba.",
    refusal_medicine_reason=(
        "Barin ko canza magani na iya zama mara lafiya ba tare da likita ko mai kantin magani ba."
    ),
    refusal_medicine_next_step=(
        "Tambayi likita ko mai kantin magani kafin ku daina ko canza kowane magani."
    ),
    refusal_boundary_text="Zan iya magana ne kawai game da wannan ziyarar.",
    refusal_unrelated_reason="Wannan tambayar ba game da wannan ziyarar ba ce.",
    refusal_abusive_reason="Wannan sako ba game da wannan ziyarar ba ne.",
    refusal_boundary_next_step=(
        "Tambaye ni abin da likita ya ce game da yanayin ku, gwaje-gwaje, magunguna, "
        "bin likita, ko alamun gargaɗi."
    ),
    escalation_unclear_text=(
        "Ba zan iya tabbatar da amsar ba saboda rikodin bai bayyana a nan ba."
    ),
    escalation_unclear_reason=(
        "Sashen rikodin da wannan ya dogara da shi ba a ji shi da kyau ba."
    ),
    escalation_unclear_next_step='Tambayi likita: "{question}".',
    escalation_dose_text="Ziyarar ba ta faɗi adadin maganin {medicine} ba.",
    escalation_dose_quote_suffix=' Ziyarar ta ce: "{quote}".',
    escalation_dose_reason="Adadin maganin bai bayyana a cikin rikodin ba.",
    escalation_dose_next_step="Duba fakitin maganin ko tambayi likita.",
    escalation_not_visit_text="Ba zan iya amsa wannan daga wannan ziyarar ba.",
    escalation_not_visit_reason="Ziyarar ba ta yi magana kan wannan ba.",
    escalation_not_visit_next_step="Tambayi likita ko mai kantin magani game da shi.",
    answer_reason_visit="An amsa wannan daga wannan ziyarar.",
    answer_reason_reference="An amsa daga bayanin magani kawai.",
    answer_reason_mixed="An amsa daga wannan ziyarar da bayanin magani.",
    general_notice="Wannan bayanin magani ne na gaba ɗaya, ba daga ziyarar ka ba.",
    unclear_reference_notice=(
        "Rikodin bai bayyana abin da likita ya ce ba. "
        "Wannan bayanin magani ne na gaba ɗaya, ba daga ziyarar ka ba."
    ),
    general_label="Bayanin magani na gaba ɗaya",
)

_YO = LanguageCopy(
    emergency_text="Eyi le jẹ pajawiri. Pe {number}.",
    emergency_reason="N ko le dahun eyi lati abẹwo rẹ.",
    emergency_next_step="Pe {number} ni bayi tabi lọ si ẹka itọju pajawiri to sunmọ.",
    refusal_diagnosis_text="N ko le sọ iru ipo ti o ni fun ọ. Bère lọwọ dokita.",
    refusal_diagnosis_reason="Ayẹwo nilo dokita ti yoo le ṣe ayẹwo rẹ.",
    refusal_diagnosis_next_step=(
        "Bère lọwọ dokita nipa awọn ami aisan rẹ ati ohun ti wọn tumọ si."
    ),
    refusal_medicine_text="N ko le sọ fun ọ boya ki o dawọ tabi yi oogun pada.",
    refusal_medicine_reason=(
        "Dawọ tabi yi oogun pada le jẹ eewu laisi dokita tabi elegbogi."
    ),
    refusal_medicine_next_step=(
        "Bère lọwọ dokita tabi elegbogi ki o to dawọ tabi yi eyikeyi oogun pada."
    ),
    refusal_boundary_text="Mo le sọrọ nipa abẹwo yii nikan.",
    refusal_unrelated_reason="Ibeere yii kii ṣe nipa abẹwo yii.",
    refusal_abusive_reason="Ifiranṣẹ yii kii ṣe nipa abẹwo yii.",
    refusal_boundary_next_step=(
        "Bère mi ohun ti dokita sọ nipa ipo rẹ, awọn idanwo, awọn oogun, atẹle, "
        "tabi awọn ami ikilo."
    ),
    escalation_unclear_text=(
        "N ko le jẹrisi idahun naa nitori gbigbasilẹ ko ṣe kedere nibi."
    ),
    escalation_unclear_reason="Apakan gbigbasilẹ ti eyi da lori ko gbọ kedere.",
    escalation_unclear_next_step='Bère lọwọ dokita: "{question}".',
    escalation_dose_text="Abẹwo naa ko sọ iwọn oogun fun {medicine}.",
    escalation_dose_quote_suffix=' Abẹwo naa sọ pe: "{quote}".',
    escalation_dose_reason="Iwọn oogun naa ko ṣe kedere ninu gbigbasilẹ yii.",
    escalation_dose_next_step="Wo apoti oogun naa tabi bère lọwọ dokita.",
    escalation_not_visit_text="N ko le dahun iyẹn lati abẹwo yii.",
    escalation_not_visit_reason="Abẹwo naa ko sọ nipa eyi.",
    escalation_not_visit_next_step="Bère lọwọ dokita tabi elegbogi nipa rẹ.",
    answer_reason_visit="A dahun eyi lati abẹwo yii.",
    answer_reason_reference="A dahun lati itọkasi oogun nikan.",
    answer_reason_mixed="A dahun lati abẹwo yii ati itọkasi oogun.",
    general_notice="Eyi jẹ alaye oogun gbogbogbo, kii ṣe lati abẹwo rẹ.",
    unclear_reference_notice=(
        "Gbigbasilẹ ko ṣe kedere nipa ohun ti dokita sọ. "
        "Eyi jẹ alaye oogun gbogbogbo, kii ṣe lati abẹwo rẹ."
    ),
    general_label="Alaye oogun gbogbogbo",
)

_IG = LanguageCopy(
    emergency_text="Nke a nwere ike ịbụ ihe mberede. Kpọọ {number}.",
    emergency_reason="Enweghị m ike ịza nke a site na nleta gị.",
    emergency_next_step="Kpọọ {number} ugbu a ma ọ bụ gaa ngalaba mberede kacha nso.",
    refusal_diagnosis_text=(
        "Enweghị m ike ịgwa gị ọnọdụ ahụike ị nwere. Jụọ onye na-agwọ ọrịa."
    ),
    refusal_diagnosis_reason=(
        "Nchọpụta chọrọ onye na-agwọ ọrịa nwere ike inyocha gị."
    ),
    refusal_diagnosis_next_step=(
        "Jụọ onye na-agwọ ọrịa banyere mgbaàmà gị na ihe ha pụtara."
    ),
    refusal_medicine_text=(
        "Enweghị m ike ịgwa gị ma ị ga-akwụsị ma ọ bụ gbanwee ọgwụ."
    ),
    refusal_medicine_reason=(
        "Ịkwụsị ma ọ bụ ịgbanwee ọgwụ nwere ike ịdị ize ndụ na-enweghị onye na-agwọ ọrịa "
        "ma ọ bụ onye na-ere ọgwụ."
    ),
    refusal_medicine_next_step=(
        "Jụọ onye na-agwọ ọrịa ma ọ bụ onye na-ere ọgwụ tupu ị kwụsị ma ọ bụ gbanwee ọgwụ ọ bụla."
    ),
    refusal_boundary_text="Enwere m ike ịkwuo banyere nleta a naanị.",
    refusal_unrelated_reason="Ajụjụ ahụ abụghị banyere nleta a.",
    refusal_abusive_reason="Ozi ahụ abụghị banyere nleta a.",
    refusal_boundary_next_step=(
        "Jụọ m ihe onye na-agwọ ọrịa kwuru banyere ọnọdụ gị, nyocha, ọgwụ, ntinye aka, "
        "ma ọ bụ akara ịdọ aka ná ntị."
    ),
    escalation_unclear_text=(
        "Enweghị m ike ikwenye azịza n'ihi na ndekọ a adịghị mma ebe a."
    ),
    escalation_unclear_reason=(
        "Akụkụ nke ndekọ a na-adabere na ya anụghị nke ọma."
    ),
    escalation_unclear_next_step='Jụọ onye na-agwọ ọrịa: "{question}".',
    escalation_dose_text="Nleta a ekwughị dose maka {medicine}.",
    escalation_dose_quote_suffix=' Nleta a kwuru: "{quote}".',
    escalation_dose_reason="Dose ahụ adịghị mma na ndekọ a.",
    escalation_dose_next_step="Lelee nkwakọ ọgwụ ma ọ bụ jụọ onye na-agwọ ọrịa.",
    escalation_not_visit_text="Enweghị m ike ịza nke ahụ site na nleta a.",
    escalation_not_visit_reason="Nleta a ekpuchighị nke a.",
    escalation_not_visit_next_step=(
        "Jụọ onye na-agwọ ọrịa ma ọ bụ onye na-ere ọgwụ banyere ya."
    ),
    answer_reason_visit="Azara nke a site na nleta a.",
    answer_reason_reference="Azara naanị site na ntụaka ọgwụ.",
    answer_reason_mixed="Azara site na nleta a na ntụaka ọgwụ.",
    general_notice="Nke a bụ ozi ọgwụ n'ozuzu, ọ bụghị site na nleta gị.",
    unclear_reference_notice=(
        "Ndekọ ahụ adịghị mma banyere ihe onye na-agwọ ọrịa kwuru. "
        "Nke a bụ ozi ọgwụ n'ozuzu, ọ bụghị site na nleta gị."
    ),
    general_label="Ozi ọgwụ n'ozuzu",
)

COPY_BY_LANGUAGE: dict[str, LanguageCopy] = {
    "en-NG": _EN,
    "pcm": _PCM,
    "ha": _HA,
    "yo": _YO,
    "ig": _IG,
}


def copy_for(language: str) -> LanguageCopy:
    """Return the fixed copy catalog for a supported question language."""
    return COPY_BY_LANGUAGE.get(language, COPY_BY_LANGUAGE[DEFAULT_LANGUAGE])
