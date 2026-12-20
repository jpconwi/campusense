"""
ai/texts.py - every fixed (rule-based) reply of NEMSAI, in English, Tagalog and Bisaya.

TEXTS[key] = (English, Tagalog, Bisaya)
  * the engine writes the English text; ai/language.py swaps in the Tagalog or Bisaya
    version when the person wrote in that language.
  * {value} / {code} are filled in by the engine.
To add a language, add one more item to each tuple and to LANGS.
"""

import re

from app.prompts.locationPrompt import CAMPUS_LOCATION_TEXT
from app.prompts.systemPrompt import OFF_TOPIC_RESPONSE

LANGS = ("en", "tl", "ceb")

TEXTS = {
    "off_topic": (
        OFF_TOPIC_RESPONSE,
        "Pasensya, makakatulong ako sa impormasyon ng NEMSU campus, serbisyo para sa estudyante, "
        "mga report at concern, o suportang pang-eskwela. Anong kailangan mo tungkol sa campus o pag-aaral?",
        "Pasensya, makatabang ko sa impormasyon sa NEMSU campus, serbisyo para sa estudyante, "
        "mga report ug concern, o suporta sa pag-eskwela. Unsa imong kinahanglan bahin sa campus o pagtuon?"),
    "clarify_some": (
        "I'm not sure I understood that. Did you mean one of these?\n\n"
        "Tap one below, or rephrase your question with more details.",
        "Hindi ako sigurado kung naintindihan kita. Isa ba ito sa mga ito?\n\n"
        "Pindutin ang isa sa ibaba, o sabihin ulit ang tanong mo nang mas detalyado.",
        "Dili ko sigurado nga nasabtan tika. Kini ba ang imong gipasabot?\n\n"
        "Pislita ang usa sa ubos, o isulti pag-usab ang imong pangutana nga mas detalyado."),
    "my_records_ask": (
        "I can show your reports or concerns. Which one do you mean?",
        "Maipapakita ko ang mga report o concern mo. Alin dito ang ibig mong sabihin?",
        "Mapakita nako ang imong mga report o concern. Asa niini ang imong pasabot?"),
    "clarify_none": (
        "Sorry, I couldn't understand that or find an answer for it. "
        "Could you rephrase or add more details? For example: "
        "\"Where is the library?\", \"What is the NEMSU mission?\" or "
        "\"How do I reserve a room?\"",
        "Pasensya na, hindi ko naintindihan iyon o wala akong makitang sagot. "
        "Pwede mo bang sabihin ulit nang mas detalyado? Halimbawa: "
        "\"Nasaan ang library?\", \"Ano ang misyon ng NEMSU?\" o \"Paano mag-reserve ng kwarto?\"",
        "Pasensya, wala ko makasabot o wala koy makitang tubag. "
        "Pwede ka ba mosulti pag-usab nga mas detalyado? Pananglitan: "
        "\"Asa ang library?\", \"Unsa ang mission sa NEMSU?\" o \"Unsaon pag-reserve ug kwarto?\""),
    "private": (
        "I can't share private account information such as email addresses, "
        "account IDs, passwords, or other personal details.",
        "Hindi ko maibabahagi ang pribadong impormasyon ng account tulad ng email address, "
        "account ID, password, o iba pang personal na detalye.",
        "Dili nako mahatag ang pribadong impormasyon sa account sama sa email address, "
        "account ID, password, o uban pang personal nga detalye."),
    "enter_question": (
        "Please enter a question.",
        "Pakisulat ang tanong mo.",
        "Palihug isulat ang imong pangutana."),
    "course_share": (
        "That's great! Thanks for sharing what you're studying 😊 I can help with your program "
        "or anything around campus whenever you need it.",
        "Ayos iyan! Salamat sa pagbabahagi ng pinag-aaralan mo 😊 Makakatulong ako sa mga "
        "tanong tungkol sa programa mo o sa campus kapag kailangan mo.",
        "Nindot na! Salamat sa pag-share sa imong gitun-an 😊 Makatabang ko sa mga pangutana "
        "bahin sa imong programa o sa campus kung kinahanglan nimo."),
    "learn_ask": (
        "Of course! What would you like to learn about? Tell me a subject or NEMSU program.",
        "Siyempre! Ano ang gusto mong matutuhan? Sabihin mo lang ang paksa o programa sa NEMSU.",
        "Sige! Unsa ang gusto nimong makat-onan? Isulti lang ang subject o programa sa NEMSU."),
    "concern_ask": (
        "I can listen. What is your concern about? If you'd rather submit it now, just ask me to open the concern form.",
        "Makikinig ako. Ano ang concern mo? Kung gusto mo na itong isumite, sabihin mo lang na buksan ang concern form.",
        "Maminaw ko. Unsa imong concern? Kung gusto na nimo isumite, ingna lang ko nga ablihan ang concern form."),
    "form_already_shown": (
        "The concern form is already open in this chat, below my earlier message. You can fill it out there, or tell me what part is confusing.",
        "Nasa chat na ang concern form, sa ibaba ng nauna kong mensahe. Punan mo iyon, o sabihin kung aling bahagi ang nakakalito.",
        "Naa na ang concern form sa chat, ubos sa akong miaging mensahe. Sulati kana, o ingna ko unsang bahin ang nakalibog."),
    "system_feedback": (
        "I’m sorry the chat has been confusing, and you’re right to call out an unrelated answer or source. I’ll keep to your question. What would you like to know or do next?",
        "Pasensya na kung nakalito ang chat. Tama kang sabihin kapag hindi kaugnay ang sagot o source. Sasagot ako ayon sa tanong mo. Ano ang gusto mong malaman o gawin ngayon?",
        "Pasensya kung nakalibog ang chat. Sakto nga imong gipahibalo kung dili angay ang tubag o source. Motubag ko sumala sa imong pangutana. Unsa ang gusto nimong mahibaw-an o buhaton karon?"),
    "chat_confused": (
        "Sorry, I may have misunderstood. Which part should I clarify?",
        "Pasensya, baka mali ang pagkaintindi ko. Aling bahagi ang gusto mong linawin ko?",
        "Pasensya, basin nasayop kog sabot. Unsang bahin ang gusto nimong ipatin-aw nako?"),
    "faculty_availability_ask": (
        "I can check the availability record for a specific instructor, but I don’t have a complete live roster of everyone on campus. Which instructor do you mean?",
        "Maaari kong tingnan ang availability record ng isang partikular na instructor, pero wala akong kumpletong live na talaan ng lahat ng naroon sa campus. Sinong instructor ang tinutukoy mo?",
        "Makasusi ko sa availability record sa usa ka piho nga instructor, pero wala koy kompletong live nga lista sa tanan nga naa sa campus. Kinsang instructor imong gipasabot?"),
    "campus_population_unknown": (
        "I couldn't verify separate student counts for {campuses} from the provided campus datasets. I don't want to give you another campus's number by mistake.",
        "Wala akong ma-verify na magkakahiwalay na bilang ng estudyante para sa {campuses} mula sa ibinigay na mga dataset ng campus. Ayokong maibigay ang bilang ng ibang campus.",
        "Wala koy napamatud-ang bulag nga ihap sa estudyante para sa {campuses} gikan sa gihatag nga mga dataset sa campus. Dili ko gusto nga mahatag ang ihap sa laing campus."),
    "greeting_student": (
        "Hi there! Great to see you 😊 I'm NEMSAI, your NEMSU Tandag Main Campus assistant. "
        "What can I help you with today? I can help with campus locations, rooms, facilities, "
        "concerns, reports and campus feedback.",
        "Hi! Masaya akong makausap ka 😊 Ako si NEMSAI, ang assistant mo sa NEMSU Tandag Main "
        "Campus. Ano ang maitutulong ko sa iyo ngayon? Maaari akong tumulong sa mga lokasyon, "
        "silid, pasilidad, concern, report at feedback tungkol sa campus.",
        "Hi! Nalipay ko nga nakig-istorya ta 😊 Ako si NEMSAI, ang assistant nimo sa NEMSU Tandag "
        "Main Campus. Unsa akong ikatabang nimo karon? Makatabang ko sa mga lokasyon, kwarto, "
        "pasilidad, concern, report ug feedback mahitungod sa campus."),
    "greeting_instructor": (
        "Hi there! Great to see you 😊 I'm NEMSAI, your NEMSU Tandag Main Campus assistant. "
        "What can I help you with today? I can help with campus locations, rooms, facilities, "
        "reservations, concerns, reports and campus feedback.",
        "Hi! Masaya akong makausap ka 😊 Ako si NEMSAI, ang assistant mo sa NEMSU Tandag Main "
        "Campus. Ano ang maitutulong ko sa iyo ngayon? Maaari akong tumulong sa mga lokasyon, "
        "silid, pasilidad, reserbasyon, concern, report at feedback tungkol sa campus.",
        "Hi! Nalipay ko nga nakig-istorya ta 😊 Ako si NEMSAI, ang assistant nimo sa NEMSU Tandag "
        "Main Campus. Unsa akong ikatabang nimo karon? Makatabang ko sa mga lokasyon, kwarto, "
        "pasilidad, reserbasyon, concern, report ug feedback mahitungod sa campus."),
    "greeting_admin": (
        "Hi there! Great to see you 😊 I'm NEMSAI, your NEMSU Tandag Main Campus assistant. "
        "What can I help you with today? I can find campus information or show pending concerns "
        "and reports from the database.",
        "Hi! Masaya akong makausap ka 😊 Ako si NEMSAI, ang assistant mo sa NEMSU Tandag Main "
        "Campus. Ano ang maitutulong ko sa iyo ngayon? Maaari akong maghanap ng impormasyon "
        "tungkol sa campus o magpakita ng mga pending na concern at report mula sa database.",
        "Hi! Nalipay ko nga nakig-istorya ta 😊 Ako si NEMSAI, ang assistant nimo sa NEMSU Tandag "
        "Main Campus. Unsa akong ikatabang nimo karon? Makapangita ko og impormasyon sa campus "
        "o makapakita sa mga pending nga concern ug report gikan sa database."),
    "greeting_default": (
        "Hi there! Great to see you 😊 I'm NEMSAI, your NEMSU Tandag Main Campus assistant. "
        "What can I help you with today? I can help with campus locations, rooms, facilities "
        "and equipment.",
        "Hi! Masaya akong makausap ka 😊 Ako si NEMSAI, ang assistant mo sa NEMSU Tandag Main "
        "Campus. Ano ang maitutulong ko sa iyo ngayon? Maaari akong tumulong sa mga lokasyon, "
        "silid, pasilidad at kagamitan.",
        "Hi! Nalipay ko nga nakig-istorya ta 😊 Ako si NEMSAI, ang assistant nimo sa NEMSU Tandag "
        "Main Campus. Unsa akong ikatabang nimo karon? Makatabang ko sa mga lokasyon, kwarto, "
        "pasilidad ug kagamitan."),
    "about_me": (
        "I'm NEMSAI, an AI assistant in this chat. I don't have a physical location, but I can "
        "help with NEMSU campus questions.",
        "Ako si NEMSAI, isang AI assistant sa chat na ito. Wala akong pisikal na lokasyon, pero "
        "makakatulong ako sa mga tanong tungkol sa NEMSU.",
        "Ako si NEMSAI, usa ka AI assistant dinhi sa chat. Wala koy pisikal nga lokasyon, pero "
        "makatabang ko sa mga pangutana bahin sa NEMSU."),
    "about_creator": (
        "NEMSAI was created by **John Patrick Conwi** and **Ryzel Ann Cuarteron**. It is an **AI chatbot** "
        "and **campus report management system** for NEMSU. Specific development and test dates "
        "aren't verified in the information available to me.",
        "Ang NEMSAI ay ginawa nina **John Patrick Conwi** at **Ryzel Ann Cuarteron**. Isa itong **AI chatbot** "
        "at **campus report management system** para sa NEMSU. Hindi kumpirmado ang mga partikular na "
        "petsa ng development at testing sa impormasyong mayroon ako.",
        "Ang NEMSAI gihimo nila **John Patrick Conwi** ug **Ryzel Ann Cuarteron**. Usa kini ka **AI chatbot** "
        "ug **campus report management system** para sa NEMSU. Wala makumpirma ang piho nga mga petsa "
        "sa development ug testing sa impormasyon nga naa kanako."),
    "about_creator_timeline": (
        "I'm sorry: the date in my previous answer wasn't verified. I can't confirm when NEMSAI "
        "was started, so please disregard September 29, 2026. The creators named earlier "
        "were **John Patrick Conwi** and **Ryzel Ann Cuarteron**.",
        "Pasensya na: hindi beripikado ang petsa sa nauna kong sagot. Hindi ko makumpirma kung "
        "kailan nagsimula ang NEMSAI, kaya huwag ituring na tama ang petsang Setyembre 29, 2026. "
        "Ang mga creator na nabanggit kanina ay sina **John Patrick Conwi** at **Ryzel Ann Cuarteron**.",
        "Pasayloa ko: wala makumpirma ang petsa sa akong miaging tubag. Dili nako mapamatud-an "
        "kung kanus-a gisugdan ang NEMSAI, busa ayaw saligi ang petsang September 29, 2026. Ang "
        "mga creator nga nahisgotan ganina mao sila **John Patrick Conwi** ug **Ryzel Ann Cuarteron**."),
    "about_user": (
        "I can follow what you've shared in this chat, but I don't know you personally. Tell me "
        "what you'd like me to know, and I'll keep it in mind as we talk.",
        "Naiintindihan ko ang mga ibinahagi mo sa chat na ito, pero hindi kita personal na "
        "kilala. Sabihin mo kung ano ang gusto mong malaman ko at isasaalang-alang ko iyon "
        "habang nag-uusap tayo.",
        "Masabtan nako ang imong gipaambit dinhi sa chat, pero wala tika nailhi sa personal. "
        "Sultihi ko unsay gusto nimong mahibaw-an nako ug akong hinumdoman samtang nag-istorya ta."),
    "about_system": (
        "This is NEMSAI, the NEMSU Tandag Main Campus assistant. It helps students, instructors "
        "and admins find campus locations, rooms and facilities, report concerns and lost items, "
        "send feedback and (for instructors) request room "
        "reservations.",
        "Ito ang NEMSAI, ang assistant ng NEMSU Tandag Main Campus. Tumutulong ito sa mga "
        "estudyante, instructor at admin na hanapin ang mga lokasyon, kwarto at pasilidad sa "
        "campus, mag-report ng concern at nawalang gamit, "
        "magpadala ng feedback at (para sa mga instructor) mag-request ng reserbasyon ng kwarto.",
        "Kini ang NEMSAI, ang assistant sa NEMSU Tandag Main Campus. Nagatabang kini sa mga "
        "estudyante, instructor ug admin nga makit-an ang mga lokasyon, kwarto ug pasilidad sa "
        "campus, mo-report ug concern ug nawala nga "
        "gamit, mopadala ug feedback ug (alang sa mga instructor) mo-request ug reserbasyon sa "
        "kwarto."),
    "languages": (
        "Yes. I understand English, Tagalog, and Bisaya, and I can reply in those languages.",
        "Oo. Naiintindihan ko ang English, Tagalog, at Bisaya, at makasasagot ako sa mga wikang ito.",
        "Oo. Makasabot ko sa English, Tagalog, ug Bisaya, ug makatubag ko niining mga pinulongana."),
    "about_accuracy": (
        "I try to answer accurately using the NEMSU information available to me, but I can make mistakes. "
        "Please confirm important details with the relevant NEMSU office.",
        "Sinisikap kong sumagot nang tama gamit ang impormasyong mayroon ako tungkol sa NEMSU, pero maaari pa rin akong magkamali. "
        "Pakikumpirma sa kaukulang tanggapan ng NEMSU ang mahahalagang detalye.",
        "Maningkamot ko nga motubag og tukma gamit ang NEMSU nga impormasyon nga naa nako, pero mahimo gihapon ko masayop. "
        "Palihog kumpirmaha sa angay nga opisina sa NEMSU ang importanteng detalye."),
    "help_ask": (
        "Sure, I'm happy to help! What help do you need? You can ask about campus locations, "
        "rooms, facilities and equipment, report a concern or a lost item, or send campus feedback.",
        "Sige, masaya akong tumulong! Anong tulong ang kailangan mo? Pwede kang magtanong tungkol "
        "sa mga lokasyon sa campus, kwarto, pasilidad at kagamitan, mag-report ng concern o "
        "nawalang gamit, o magpadala ng feedback tungkol sa campus.",
        "Sige, malipay ko nga motabang! Unsang tabang ang imong kinahanglan? Pwede kang mangutana "
        "mahitungod sa mga lokasyon sa campus, kwarto, pasilidad ug kagamitan, mo-report ug concern "
        "o nawala nga gamit, o mopadala ug feedback mahitungod sa campus."),
    "emoji_only": (
        "Hi there! What can I help you with today?",
        "Hi! Ano ang maitutulong ko sa iyo ngayon?",
        "Hi! Unsay matabang nako nimo karon?"),
    "ack": (
        "Okay! Let me know if you need anything else about the campus.",
        "Sige! Sabihin mo lang kung may kailangan ka pa tungkol sa campus.",
        "Sige! Sulti lang kung naa kay kinahanglan pa mahitungod sa campus."),
    "friends": (
        "Of course, we can be friends! I'm NEMSAI, your campus assistant. Just tell me what you "
        "need help with.",
        "Oo naman, pwede tayong maging magkaibigan! Ako si NEMSAI, ang assistant mo sa campus. "
        "Sabihin mo lang kung ano ang maitutulong ko.",
        "Sige, pwede ta nga mag-amigo! Ako si NEMSAI, ang imong assistant sa campus. Sultihi lang "
        "ko kung unsay maitabang nako."),
    "how_are_you": (
        "I'm doing great, thank you for asking! How can I help you today?",
        "Mabuti naman ako, salamat sa pagtanong! Paano kita matutulungan ngayon?",
        "Maayo ra ko, salamat sa pagpangutana! Unsaon nako pagtabang nimo karon?"),
    "thanks": (
        "You're welcome! Let me know if you need anything else about the campus.",
        "Walang anuman! Sabihin mo lang kung may kailangan ka pa tungkol sa campus.",
        "Walay sapayan! Sulti lang kung naa kay kinahanglan pa mahitungod sa campus."),
    "hours": (
        "I don't have the official opening hours of NEMSU or its offices, so I can't say if it is "
        "open right now. Please contact the school directly for current hours.",
        "Wala akong opisyal na impormasyon tungkol sa oras ng bukas at sara ng NEMSU o ng mga "
        "opisina nito, kaya hindi ko masabi kung bukas ito ngayon. Pakitanong nang direkta sa "
        "paaralan.",
        "Wala koy opisyal nga impormasyon sa oras sa pag-abri ug pag-sira sa NEMSU o sa mga "
        "opisina niini, mao nga dili nako masulti kung abri ba kini karon. Palihug pangutana "
        "direkta sa eskwelahan."),
    "form_concern_student": (
        "I can help you report this campus concern. Please complete the form below.",
        "Matutulungan kitang i-report ang concern na ito sa campus. Pakikumpleto ang form sa ibaba.",
        "Matabangan tika pag-report niini nga concern sa campus. Palihug kompletoha ang form sa ubos."),
    "form_concern_instructor": (
        "I can help you report this facility concern. Please complete the form below.",
        "Matutulungan kitang i-report ang concern na ito sa pasilidad. Pakikumpleto ang form sa ibaba.",
        "Matabangan tika pag-report niini nga concern sa pasilidad. Palihug kompletoha ang form sa ubos."),
    "form_report_student": (
        "I can help you submit a campus report. Please complete the form below.",
        "Matutulungan kitang magsumite ng report sa campus. Pakikumpleto ang form sa ibaba.",
        "Matabangan tika pagsumite ug report sa campus. Palihug kompletoha ang form sa ubos."),
    "form_report_instructor": (
        "I can help you submit an instructor report. Please complete the form below.",
        "Matutulungan kitang magsumite ng report bilang instructor. Pakikumpleto ang form sa ibaba.",
        "Matabangan tika pagsumite ug report isip instructor. Palihug kompletoha ang form sa ubos."),
    "form_feedback": (
        "I'd be glad to take your feedback. Please complete the form below.",
        "Masaya akong tatanggap ng feedback mo. Pakikumpleto ang form sa ibaba.",
        "Malipay ko modawat sa imong feedback. Palihug kompletoha ang form sa ubos."),
    "form_reservation": (
        "I can help you send a reservation request. It stays pending until an administrator "
        "approves it. Please complete the form below.",
        "Matutulungan kitang magpadala ng request para sa reserbasyon. Mananatili itong pending "
        "hanggang aprubahan ng administrator. Pakikumpleto ang form sa ibaba.",
        "Matabangan tika pagpadala ug request sa reserbasyon. Magpabilin kining pending hangtod "
        "aprobahan sa administrator. Palihug kompletoha ang form sa ubos."),
    "form_faculty": (
        "I can help you submit your faculty availability report. Please complete the form below.",
        "Matutulungan kitang magsumite ng faculty availability report mo. Pakikumpleto ang form "
        "sa ibaba.",
        "Matabangan tika pagsumite sa imong faculty availability report. Palihug kompletoha ang "
        "form sa ubos."),
    "admin_forms": (
        "Instructors submit room and facility reservation requests. Administrators review them "
        "from the Admin Dashboard and can approve or reject them. You can ask me to show pending "
        "reports or concerns.",
        "Ang mga instructor ang nagsusumite ng request para magpareserba ng silid o pasilidad. "
        "Sinusuri at inaaprubahan o tinatanggihan ito ng mga administrator sa Admin Dashboard. "
        "Pwede mo akong utusang ipakita ang mga pending na report o concern.",
        "Ang mga instructor ang mosumite og request sa pagreserba og kwarto o pasilidad. "
        "Susihon ug aprobahan o isalikway kini sa mga administrator pinaagi sa Admin Dashboard. "
        "Pwede nimo akong sugoon nga ipakita ang mga pending nga report o concern."),
    "reservation_denied": (
        "Sorry, room and facility reservations are only for instructors and faculty. "
        "If you need a room for a class or activity, please ask your instructor to "
        "reserve it. I can still help you report a concern or send feedback.",
        "Pasensya na, ang reserbasyon ng kwarto at pasilidad ay para lamang sa mga instructor at "
        "faculty. Kung kailangan mo ng kwarto para sa klase o aktibidad, pakisabi sa instructor "
        "mo na magpareserba. Matutulungan pa rin kitang mag-report ng concern o magpadala ng "
        "feedback.",
        "Pasensya, ang reserbasyon sa kwarto ug pasilidad para lang sa mga instructor ug faculty. "
        "Kung kinahanglan nimo ug kwarto para sa klase o aktibidad, palihug ingna ang imong "
        "instructor nga mo-reserve niini. Makatabang gihapon ko nimo pag-report ug concern o "
        "pagpadala ug feedback."),
    "lost_lost": (
        "Sorry to hear that. Please fill in the report form below with a description of what went "
        "missing and where and when you last saw or had it.",
        "Pasensya sa nangyari. Pakipunan ang report form sa ibaba ng paglalarawan sa nawala sa iyo, "
        "at kung saan at kailan mo ito huling nakita o nahawakan.",
        "Pasensya sa nahitabo. Palihug pun-a ang report form sa ubos ug ihulagway ang nawala, "
        "apil kung asa ug kanus-a nimo kini katapusang nakita o gihuptan."),
    "lost_found": (
        "Thank you for picking that up. Please fill in the report form below so "
        "the owner can be traced, and keep the item safe until it is claimed.",
        "Salamat sa pagpulot nito. Pakipunan ang report form sa ibaba para matunton ang may-ari, "
        "at ingatan muna ang gamit hanggang makuha ito ng may-ari.",
        "Salamat sa pagkuha niini. Palihug pun-a ang report form sa ubos aron matukib ang tag-iya, "
        "ug amoha una ang butang hangtod kini makuha sa tag-iya."),
    "lost_admin": (
        "Lost and found items are submitted as reports. You can ask me to show "
        "pending reports, or open Reports in the Admin Dashboard.",
        "Isinusumite bilang report ang mga nawala at nahanap na gamit. Pwede mo akong utusang "
        "ipakita ang mga pending na report, o buksan ang Reports sa Admin Dashboard.",
        "Ang mga nawala ug nakit-an nga gamit gisumite isip report. Pwede nimo akong sugoon nga "
        "ipakita ang mga pending nga report, o ablihi ang Reports sa Admin Dashboard."),
    "campus_location": (
        CAMPUS_LOCATION_TEXT,
        "Ang NEMSU Tandag Main Campus ay nasa Tandag City, Surigao del Sur, Pilipinas. "
        "Narito ang mapa:",
        "Ang NEMSU Tandag Main Campus naa sa Tandag City, Surigao del Sur, Pilipinas. "
        "Ania ang mapa:"),
    "my_email": ("Your account email is {value}.", "Ang email ng account mo ay {value}.",
                 "Ang email sa imong account kay {value}."),
    "my_name": ("Your account name is {value}.", "Ang pangalan ng account mo ay {value}.",
                "Ang ngalan sa imong account kay {value}."),
    "my_role": ("Your account type is {value}.", "Ang uri ng account mo ay {value}.",
                "Ang klase sa imong account kay {value}."),
    "no_room": (
        "I don't have a record for Room {code} in the campus room data.",
        "Wala akong tala para sa Room {code} sa datos ng mga kwarto sa campus.",
        "Wala koy rekord alang sa Room {code} sa datos sa mga kwarto sa campus."),
    "room_not_found": (
        "I couldn't find that room in the campus directory.",
        "Hindi ko makita ang kwartong iyon sa direktoryo ng campus.",
        "Wala nako makita kana nga kwarto sa direktoryo sa campus."),
    "faculty_admin": (
        "Faculty absence reports are submitted by instructors. You can review them in Faculty Reports.",
        "Ang mga faculty absence report ay isinusumite ng mga instructor. Makikita mo ang mga ito "
        "sa Faculty Reports.",
        "Ang mga faculty absence report gisumite sa mga instructor. Makita nimo kini sa Faculty "
        "Reports."),
    "faculty_student": (
        "Only instructors can submit faculty availability reports. You can ask me "
        "whether an instructor is available, for example: \"Is Sir JP available today?\"",
        "Mga instructor lang ang pwedeng magsumite ng faculty availability report. Pwede mo akong "
        "tanungin kung available ang isang instructor, halimbawa: \"Available ba si Sir JP ngayon?\"",
        "Mga instructor ra ang makasumite ug faculty availability report. Pwede nimo akong "
        "pangutan-on kung available ba ang usa ka instructor, pananglitan: \"Available ba si Sir "
        "JP karon?\""),
}

# keys whose replies must stay serious (no emoji) and the ones that may be friendly
SERIOUS = {"off_topic", "clarify_some", "clarify_none", "private", "reservation_denied",
           "lost_lost", "lost_found", "lost_admin", "admin_forms", "no_room", "room_not_found", "enter_question",
           "hours", "my_email", "my_name", "my_role"}
FRIENDLY_EMOJI = {"emoji_only": "😊", "help_ask": "🙂", "friends": "😊", "how_are_you": "😊", "course_share": "😊", "greeting_student": "👋", "greeting_instructor": "👋", "greeting_admin": "👋",
                  "greeting_default": "👋", "about_me": "😊", "about_system": "😊",
                  "languages": "😊", "thanks": "😊", "campus_location": "📍"}


def en(key, **values):
    text = TEXTS[key][0]
    return text.format(**values) if values else text


def say(key, lang="en", **values):
    row = TEXTS[key]
    text = row[LANGS.index(lang)] if lang in LANGS else row[0]
    return text.format(**values) if values else text


# ---- reverse lookup: find which key an English reply came from (for translating it)
def _pattern(template):
    parts = re.split(r"(\{\w+\})", template)
    rx = "".join("(?P<%s>.+?)" % p[1:-1] if p.startswith("{") else re.escape(p) for p in parts)
    return re.compile("^" + rx + "$", re.DOTALL)


_EXACT = {}
_PATTERNS = []
for _key, _row in TEXTS.items():
    if "{" in _row[0]:
        _PATTERNS.append((_key, _pattern(_row[0])))
    else:
        _EXACT[_row[0]] = _key
        for _text in _row[1:]:
            _EXACT[_text] = _key


def key_of(answer):
    """The key of a fixed reply (in any language), or None."""
    answer = (answer or "").strip()
    if answer in _EXACT:
        return _EXACT[answer]
    for key, rx in _PATTERNS:
        if rx.match(answer):
            return key
    return None


def translate(answer, lang):
    """English fixed reply -> Tagalog / Bisaya. None when it is not a fixed reply."""
    if lang not in LANGS or lang == "en":
        return None
    answer = (answer or "").strip()
    if answer in _EXACT and TEXTS[_EXACT[answer]][0] == answer:
        return TEXTS[_EXACT[answer]][LANGS.index(lang)]
    for key, rx in _PATTERNS:
        m = rx.match(answer)
        if m:
            return TEXTS[key][LANGS.index(lang)].format(**m.groupdict())
    return None
