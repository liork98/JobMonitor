"""The words careers pages use, in the languages they are commonly written in.

They are only hints: page_reader.py also uses a page's structure, links and data, so a job title doesn't need to
contain any of these words to be found.
"""
import re


def words(pattern):
    """Whole-word match that also works next to non-Latin text."""
    return re.compile(rf"(?<![^\W_])(?:{pattern})(?![^\W_])", re.I)


# Whole names of pages that sit next to the jobs. Matched in full, so "Culture Manager" or "Benefits Analyst" stay jobs.
_TOPIC = (
    r"benefits|perks|culture|values|mission|vision|purpose|story|stories|history|life|people|team|teams|community|"
    r"diversity|inclusion|equity|belonging|dei|wellbeing|wellness|learning and development|rewards|compensation|"
    r"awards|sustainability|testimonials|events|offices|locations|departments|leadership|principles|workplace"
)
INFO_NAME_RE = re.compile(
    rf"(?:(?:our|the|company|employee) )?(?:{_TOPIC})(?:(?: and)? (?:{_TOPIC}))*|"
    r"life (?:at|in) .+|why (?:us|join.*|work.*)|(?:about|join|contact)(?: us)?|about careers|who we are|what we do|"
    r"how we (?:work|hire)|working (?:at|with) us|work with us|meet (?:the|our) (?:team|teams|people)|join (?:the|our) team|"
    r"join our talent (?:community|network|pool)|talent (?:community|network|pool)|"
    r"(?:our )?(?:hiring|recruitment|recruiting|interview|application) process|interview(?:ing)? tips|"
    r"students|students and graduates|graduates|internships|early careers|university|"
    r"(?:careers? )?(?:faqs?|blog|news)|privacy|privacy (?:policy|notice)|(?:candidate|applicant|recruitment) privacy.*|"
    r"equal (?:opportunity|opportunities|employment opportunity)|accessibility|accommodations?|terms|cookies?|"
    r"cookie policy|[a-z ]{3,40} policy|privacy notice.*|recruitment fraud|job scams?|job alerts?|login|log in|sign in|sign up|register|saved jobs|"
    r"apply|apply now|how to apply|general application|open application|spontaneous application|"
    r"הטבות|תרבות|ערכים|הערכים שלנו|החיים ב.+|אודות", re.I)
LISTING_NAME_RE = re.compile(
    r"(?:(?:all|open|current|view|see|browse|our|search|job|available) )*"
    r"(?:jobs|positions|openings|vacancies|roles|opportunities|careers)|"
    r"all|search|search results|results|job search|index|job board|job listings?|listings?", re.I)


def _plain_name(text):
    return " ".join(re.sub(r"[-_+/,.!?’']+", " ", text.replace("&", " and ")).split())


def is_info_name(text):
    """"Benefits", "our-values", "life-at-acme": a page about working there, not a role."""
    return bool(INFO_NAME_RE.fullmatch(_plain_name(text)))


def is_listing_name(text):
    """"open-positions", "all-jobs": a page that lists roles, not a role."""
    return bool(LISTING_NAME_RE.fullmatch(_plain_name(text)))


# ---------------------------------------------------------------- job titles

ROLE_RE = words(
    # English
    r"engineer|developer|programmer|architect|scientist|researcher|technologist|technician|analyst|manager|director|"
    r"head of|head|team lead(?:er)?|lead|leader|officer|specialist|coordinator|administrator|admin|assistant|associate|"
    r"operator|designer|accountant|controller|bookkeeper|recruiter|representative|consultant|supervisor|planner|buyer|"
    r"counsel|lawyer|intern|internship|student|postdoc|chemist|biologist|microbiologist|biotechnologist|economist|"
    r"executive|vp|svp|vice president|chief|cto|cfo|coo|cmo|ciso|expert|inspector|auditor|writer|editor|marketer|"
    r"strategist|worker|electrician|mechanic|owner|partner|tester|investigator|generalist|hrbp|sdr|bdr|nurse|driver|"
    r"chef|cook|barista|cashier|teacher|trainer|advisor|adviser|agent|clerk|receptionist|producer|photographer|artist|"
    r"copywriter|translator|physician|pharmacist|dietitian|nutritionist|brewer|baker|welder|machinist|fellow|apprentice|"
    r"trainee|devops|sre|dba|qa|steward|curator|evangelist|advocate|principal|foreman|installer|picker|packer|cleaner|"
    r"guard|attorney|paralegal|statistician|geologist|physicist|mathematician|toxicologist|veterinarian|professor|"
    # French, Spanish, Portuguese, Italian
    r"ingénieur(?:e)?|développeu(?:r|se)|technicien(?:ne)?|responsable|chargée?|chef(?:fe)?|directeur|directrice|"
    r"chercheu(?:r|se)|comptable|stagiaire|alternant|commercial(?:e)?|assistante?|vendeu(?:r|se)|opérateur|opératrice|"
    r"ingenier[oa]|desarrollador[a]?|técnic[oa]|gerente|jef[ea]|director[a]?|analista|científic[oa]|investigador[a]?|"
    r"contador[a]?|becari[oa]|vendedor[a]?|operari[oa]|diseñador[a]?|especialista|coordinador[a]?|engenheir[oa]|"
    r"desenvolvedor[a]?|estagiári[oa]|coordenador[a]?|operador[a]?|ingegnere|sviluppat(?:ore|rice)|tecnico|"
    r"responsabile|stagista|addett[oa]|impiegat[oa]|"
    # Dutch, Nordic, Turkish
    r"medewerker|ontwikkelaar|monteur|ingenjör|utvecklare|tekniker|mühendis(?:i)?|uzman(?:ı)?|geliştirici")
ROLE_STEM_RE = re.compile(
    # languages that join words together, or put prefixes and suffixes on them
    r"ingenieur|entwickler|techniker|leiter(?:in)?\b|mitarbeiter|wissenschaftler|manager(?:in)?\b|berater(?:in)?\b|"
    r"sachbearbeit|werkstudent|praktik(?:um|ant)|kaufmann|kauffrau|technolog[ei]n?\b|laborant|referent|inżynier|"
    r"programist|specjalist|kierownik|инженер|разработчик|менеджер|специалист|аналитик|технолог|руководитель|інженер|"
    r"(?:^|[\s/])[הול]?(?:מהנדס|מפתח|טכנולוג|טכנאי|חוקר|מדען|מנהל|ראש צוות|רכז|אנליסט|מפעיל|חשב|סטודנט|לבורנט|עוזר|"
    r"נציג|מעצב|בודק|אחראי|מגייס|כימאי|ביולוג|יועץ|יועצ|מתכנת|ארכיטקט|סמנכ|עובד|נהג|מחסנאי|מומחה|מתאמ)|"
    r"エンジニア|マネージャー|デザイナー|研究員|開発者|営業|担当|アナリスト|スタッフ|職$|工程师|经理|研究员|设计师|专员|"
    r"분석가|엔지니어|매니저|개발자|연구원|مهندس|مدير|مطور|محلل|باحث|فني", re.I)
TITLE_TAG_RE = re.compile(r"\((?:[mwfdxh]\s*[/|]\s*){1,3}[mwfdxh*]\)|\bm/[wf]/[dx]\b|\((?:H/F|F/H)\)|\bH/F\b|ז/נ|מ/ז", re.I)
SLOGAN_RE = re.compile(
    r"^(?:be (?:a|an|the|part) |become |engineer (?:the|your|a) |lead (?:the|with|by) |meet |grow (?:with|your) |"
    r"help (?:us|shape|build) |shape |build (?:the|your) |we |you |our |your )", re.I)


ROLE_LAST_RE = re.compile(
    r"^[^\W\d_]*(?:\s+(?:[ivx]+|\d))?(?:\s*[-–—,(|/:&].*|\s+(?:for|of|de|du|für)\s.*)?$|^\s*$", re.I)


def is_plain_role(text):
    """Stricter, for text with nothing else to go on: "Process Engineer", but not "Engineer the future of milk"."""
    if not reads_like_role(text) or len(text.split()) > 10:
        return False
    if ROLE_STEM_RE.search(text) or TITLE_TAG_RE.search(text):
        return True
    return bool(re.match(r"(?:head of|vp|svp|director of|chef de|responsable)\b", text, re.I)
                or any(ROLE_LAST_RE.match(text[m.end():]) for m in ROLE_RE.finditer(text)))


def reads_like_role(text):
    return bool((ROLE_RE.search(text) or ROLE_STEM_RE.search(text) or TITLE_TAG_RE.search(text))
                and not SLOGAN_RE.search(text))


# ---------------------------------------------------------------- controls and sections

OPENINGS_RE = re.compile(
    r"^(?:(?:our|see|view|all|current|currently|open|available|explore|browse|latest|job|career|the|search|discover|"
    r"check out|find|featured|show|join us|\d+|\(\d+\)) )*"
    r"(?:openings|open positions|open roles|open jobs|open vacancies|positions|vacancies|roles|job opportunities|"
    r"career opportunities|opportunities|opportunity|jobs|job openings|job board|job list(?:ings?)?|job offers|"
    r"open position|open role|we(?:'|’)re hiring|we are hiring|now hiring|hiring now)"
    r"(?:\s+(?:at|in|with|@) .+)?\s*(?:\(?\d+\)?)?[\s:!→>»›]*$|"
    r"^(?:לכל |כל |ל)?(?:ה)?(?:משרות|תפקידים)(?: (?:ה)?(?:פתוחות|פתוחים|פנויות|שלנו))?(?: ב.+)?[\s:!←<«]*$|^דרושים(?:/ות)?:?$|"
    r"^(?:(?:unsere|aktuelle|alle|zu den|zur) )*(?:offene[n]? stellen|stellenangebote[n]?|stellenanzeigen|vakanzen|jobangebote)\W*$|"
    r"^(?:(?:nos|voir|toutes|les|découvrir|consulter) )*(?:offres(?: d(?:'|’)emploi)?|postes (?:ouverts|à pourvoir)|opportunités)\W*$|"
    r"^(?:(?:ver|todas|las|los|nuestras|as|nossas|nuestros) )*(?:ofertas(?: de (?:empleo|trabajo))?|vacantes|"
    r"puestos (?:abiertos|vacantes|disponibles)|posiciones abiertas|vagas(?: abertas| em aberto)?|empleos)\W*$|"
    r"^(?:le nostre )?(?:posizioni aperte|offerte di lavoro)\W*$|^(?:onze |openstaande )?vacatures\W*$|"
    r"^(?:lediga (?:tjänster|jobb)|ledige stillinger|åpne stillinger|avoimet työpaikat|aktualne oferty(?: pracy)?|"
    r"oferty pracy|açık pozisyonlar|открытые вакансии|вакансии|наши вакансии|вакансії)\W*$|"
    r"^(?:募集(?:職種|中の職種|要項|中のポジション|ポジション)|求人(?:一覧|情報)?|採用(?:職種|ポジション)|職種一覧|"
    r"职位(?:列表|空缺)?|招聘职位|社会招聘|在招职位|채용 ?(?:공고|중인 포지션)|모집 ?부문|الوظائف(?: الشاغرة| المتاحة)?)\W*$", re.I)
OPENINGS_HEADING_RE = re.compile(
    r"\b(?:open (?:positions|roles|vacancies|jobs|seats)|vacancies|job openings|current (?:openings|opportunities|positions)|"
    r"roles (?:we|you)|positions (?:we|available)|hiring for|recruiting for|we(?:'|’)?(?: a)?re (?:hiring|recruiting|looking for)|"
    r"offene stellen|stellenangebote|postes (?:ouverts|à pourvoir)|offres d(?:'|’)emploi|vacantes|vagas abertas|"
    r"posizioni aperte|vacatures)\b|משרות|募集職種|募集中|在招|채용 ?중", re.I)
NOW_OPEN_RE = re.compile(
    r"^(?:[\w-]+ to fill|current (?:jobs|posts|openings)|(?:posts|jobs|roles|positions|work|seats) (?:available|to fill|open|on offer)|"
    r"who we (?:need|(?:are|'re) (?:looking for|hiring))|now (?:recruiting|hiring)|employment(?: opportunities)?|recruitment|"
    r"staff (?:vacancies|recruitment)|posts currently advertised|open (?:now|seats|calls)|available (?:now|positions|posts)|"
    r"nous recrutons|emplois(?: et stages)?|on recrute|búsquedas (?:activas|abiertas)|bolsa de (?:trabajo|empleo)|"
    r"estamos (?:contratando|buscando)|cargos disponibles|wir suchen|jobs|aktuelle jobs|oferty|praca|rekrutacja|"
    r"採用情報|募集|招聘信息|诚聘|채용 ?정보)[\W\d]*$", re.I)
TITLE_HEADER_RE = re.compile(
    r"^(?:job|job title|title|position|role|post|vacancy|opening|classification|opportunity|plaza|puesto|cargo|vacante|"
    r"poste|intitulé|stelle|position/rolle|stanowisko|vaga|vacature|tjänst|תפקיד|משרה|שם המשרה|職種|募集職種|职位|岗位|직무|"
    r"вакансия|должность)\W*$", re.I)
OTHER_HEADER_RE = re.compile(
    r"^(?:location|office|city|where|department|division|team|type|hours|salary|pay|rate|grade|reference|ref\.?|no\.?|id|"
    r"closing|closing date|deadline|posted|date|status|apply|contract|schedule|folio|cierre|ubicación|departamento|lieu|"
    r"service|standort|abteilung|pensum|lokalizacja|dział|מספר|מיקום|מחלקה|היקף|מועד.*|勤務地|雇用形態|給与|地点|部门|근무지)\W*$", re.I)
OPENINGS_INTRO_RE = re.compile(
    r"\b(?:fill (?:these|the following)|these (?:are open|positions|roles|posts)|what is open|recruiting for|hiring for|looking for the following|following (?:positions|roles|posts|vacancies)|"
    r"(?:positions|roles|posts|vacancies|seats) (?:we(?:'re| are)|are listed|listed|below)|areas with an open)|"
    r"下記の(?:職種|ポジション)|以下の(?:職種|ポジション)|מחפשים את|המשרות הבאות|folgende stellen|postes suivants|siguientes (?:puestos|vacantes)", re.I)
CLOSED_RE = re.compile(
    r"^\W*(?:(?:position |role |now )?(?:closed|filled|expired)|no longer (?:open|available|accepting.*)|"
    r"המשרה אוישה|אויש(?:ה)?|besetzt|pourvue?|cubiert[oa]|募集終了|已关闭|마감)\W*$", re.I)
PAST_ROLES_RE = re.compile(
    r"^(?:recently |previously )?(?:filled|closed|past|expired|archived)(?: (?:roles|positions|jobs|vacancies|openings))?$|"
    r"^(?:past|previous|closed|expired|filled) ", re.I)
OTHER_SECTION_RE = re.compile(
    r"^(?:our [\w-]+$|(?:staff|employee|team|people|student|graduate) stories|board$|(?:advisory )?board\b|governance|advis[oe]rs|"
    r"how we (?:are|'re) organi[sz]ed|things we |what we (?:believe|do|make|stand for)|from the |(?:our )?branches|restaurants|"
    r"stores|clinics|units|expositions|en cours|trámites|מרפאות|סניפים|営業所|拠点|事業内容|unsere |nos |nuestr[oa]s |"
    r"(?:careers?|company|team|job) (?:news|events|stories|fairs?)|useful |downloads|documents|other ways|"
    r"sectors|services|(?:come and |come )meet|upcoming |life (?:at|in) |our (?:values|work|services|sectors|clients|shop|store|team|people|culture|story|leadership|benefits|investors|partners|mission|offices|"
    r"products|locations|customers|perks|founders|board|process|hiring process)|meet |testimonials?|hear (?:from|what)|"
    r"what (?:our|we offer|they say|people say|employees say|you(?:'|’)ll get)|why |benefits|perks|values|culture|"
    r"latest (?:news|posts|articles|stories)|news|blog|in the news|press|from (?:the|our) blog|leadership|management|"
    r"board of directors|(?:the )?team$|founders|offices|locations|contact|follow us|products|customers|awards|"
    r"how we (?:hire|work)|(?:hiring|interview|recruitment|application) process|faqs?|frequently asked|events|stories|"
    r"employee (?:stories|spotlight)|people stories|voices|insights|resources|related |you may also|case studies|"
    r"הצוות|הערכים|הטבות|חדשות|למה |החיים ב|מה אומרים|הנהלה|המוצרים|צור קשר|המשרדים|"
    r"unser(?:e)? (?:team|werte|vorteile|standorte|produkte)|das team|warum |wir bieten|aktuelles|neuigkeiten|"
    r"notre équipe|nos (?:valeurs|avantages|bureaux|produits)|pourquoi |actualités|témoignages|"
    r"nuestro equipo|nuestros (?:valores|productos)|beneficios|noticias|por qué |testimonios|nossa equipe|"
    r"社員|福利厚生|ニュース|お知らせ|チーム紹介|会社概要|我们的团队|新闻|员工福利|복리후생|команда|наши ценности|новости)", re.I)
NOT_JOB_CLASS_RE = re.compile(
    r"testimonial|quote|author|\bbio\b|person|member|staff-|leader(?:ship)?-|founder|blog|news|article-card|press-|"
    r"product-|benefit|perk|value-|values|faq|partner-|customer|logo|office-|stat-|event-|cookie|consent|breadcrumb", re.I)
JOB_CLASS_RE = re.compile(
    r"(?:^|[^a-z])(?:jobs?|positions?|openings?|vacanc(?:y|ies)|vacatures?|postings?|roles|opportunit(?:y|ies)|"
    r"role-(?:link|row|card|item|title|list|name)|puestos?|postes?|vacantes?|oferta-empleo|offre|"
    r"requisitions?|stellen?|offres?|vagas?|career-?(?:item|card|list|post|row)s?)(?:[^a-z]|$)")
APPLY_RE = re.compile(
    r"^[\W\d]*(?:how to apply|apply(?: now| here| today| online| by e-?mail| via [\w ]+| for (?:this |the )?(?:job|position|role)| to .+)?|"
    r"(?:view|see|open) (?:job|position|role|opening|posting|vacancy)(?: details| description)?|job details|"
    r"submit (?:cv|resume|application|your (?:cv|resume|application))|send (?:cv|resume|your cv)|i(?:'|’)m interested|"
    r"הגשת מועמדות|להגשת מועמדות|הגש(?:י|ו|/י)? מועמדות|הגישו מועמדות|שליחת קורות חיים|שלח(?:ו)? קו(?:\"|״)ח|למשרה|לפרטי המשרה|"
    r"(?:jetzt )?bewerben|zur stelle|stelle ansehen|postuler|voir (?:l(?:'|’)offre|le poste)|je postule|postular(?:se|me)?|"
    r"aplicar|solicitar|inscribirme|inscribirse|presentar candidatura|ver (?:oferta|puesto|vaga)|candidatar-se|candidatati|solliciteer(?: nu)?|bekijk vacature|ansök(?: nu)?|"
    r"søk|hae paikkaa|aplikuj|başvur|откликнуться|応募(?:する|はこちら)?|エントリー|詳細・応募|申请|投递简历|立即申请|"
    r"지원(?:하기)?|تقدم الآن|قدم الآن)[\W\d]*$", re.I)
CONTROL_RE = re.compile(
    r"^\W*(?:(?:learn|read|find out|see|view|show|load|discover) (?:more|all|details|less)|more(?: info| details)?|"
    r"details|info|share|back|next|previous|prev|close|open|filter|filters|search|reset|clear|all|sort.*|menu|home|"
    r"accept.*|decline|reject.*|skip to.*|submit|send|subscribe|sign up|log ?in|expand|collapse|print|copy link|"
    r"all (?:departments|locations|teams|offices|types|categories)|select .*|choose .*|"
    r"קרא עוד|קראו עוד|לפרטים|פרטים נוספים|עוד|הבא|הקודם|mehr(?: erfahren)?|weiterlesen|details ansehen|weiter|zurück|"
    r"en savoir plus|voir plus|suivant|précédent|saber más|leer más|ver más|siguiente|anterior|saiba mais|leggi di più|"
    r"lees meer|läs mer|подробнее|詳細(?:を見る)?|もっと見る|次へ|前へ|查看详情|更多|자세히 보기)\W*$", re.I)
FIELD_LABEL_RE = re.compile(
    r"^(?:requirements?|responsibilities|qualifications|(?:job )?description|about (?:the|this|you|us|our).*|"
    r"what you.*|who you.*|who we.*|what we.*|your (?:role|profile|tasks|responsibilities|impact)|the role|"
    r"skills|experience|education|location|department|team|type|category|employment type|job type|posted(?: on)?|date|"
    r"salary|reports? to.*|nice to have|must have|position|job title|title|role|apply by|closing date|job|"
    r"דרישות.*|תיאור.*|מיקום|מחלקה|היקף משרה|תפקיד|aufgaben|profil|ihr profil|dein profil|standort|abteilung|"
    r"missions?|profil recherché|lieu|requisitos|ubicación|departamento|勤務地|仕事内容|応募資格|部署|職種)\s*:?$", re.I)
DESCRIPTION_RE = re.compile(
    r"^(?:experience (?:with|in|as|of|working)|\d+\s*(?:\+|-\s*\d+)?\s*years|bachelor|master(?:'|’)?s degree|b\.?sc|m\.?sc|"
    r"degree in|proficien|knowledge of|ability to|able to|excellent |strong (?:communication|knowledge|background|understanding)|"
    r"proven |familiar|works? (?:closely|with)|working (?:closely|with)|reports? to|collaborat|responsible for|"
    r"ניסיון |תואר |erfahrung |expérience |experiencia )", re.I)
GENERAL_APPLICATION_RE = re.compile(
    r"general (?:application|applications|interest|submission)|open application|spontaneous application|"
    r"speculative application|(?:don(?:'|’)t|didn(?:'|’)t|can(?:'|’)t|do not|cannot|not) (?:see|find|seeing|finding) |"
    r"no (?:suitable|matching) (?:role|position)|talent (?:pool|community|network)|future (?:opportunities|openings|roles)|"
    r"^connect(?: with us)?$|^send (?:us )?(?:your )?(?:cv|resume)|join our team$|^(?:other|something else)\?|"
    r"initiativbewerbung|candidature spontanée|candidatura (?:espontánea|espontânea|spontanea)|open sollicitatie|"
    r"spontanansökan|לא מצאת|מועמדות כללית|קורות חיים כללי|オープンポジション応募|自由投递|인재풀", re.I)
NO_OPENINGS_RE = re.compile(
    r"\bno (?:open |current |currently |available |active |job |matching )*(?:positions?|openings?|vacancies|roles|jobs|"
    r"opportunities|postings)|(?:don(?:'|’)t|do not) (?:currently )?have (?:any )?(?:open|available|vacan|position)|"
    r"(?:are not|aren(?:'|’)t|not) (?:currently |actively )?(?:hiring|recruiting)|nothing (?:open|available) (?:right now|at)|"
    r"there are (?:currently )?no |\b0 (?:open )?(?:jobs|positions|openings|roles)\b|all (?:of our )?(?:positions|roles) are (?:currently )?filled|"
    r"אין (?:כרגע |כעת |לנו )*(?:משרות|תפקידים)|אין משרות|כרגע לא מגייסים|keine (?:offenen |aktuellen )*(?:stellen|positionen|vakanzen)|"
    r"(?:aucun|aucune|pas de|pas d(?:'|’)) ?(?:poste|offre)|no (?:hay|tenemos) (?:vacantes|ofertas|puestos|posiciones)|"
    r"(?:não há|sem) (?:vagas|posições)|nessuna posizione|geen (?:openstaande )?vacatures|inga lediga|ingen ledige|"
    r"recruit(?:ment|ing) (?:is )?(?:currently )?(?:paused|closed|on hold|frozen)|(?:nothing|no posts?) to advertise|"
    r"\bno (?:current |open )?(?:posts|seats) (?:available|open|at)|not (?:looking to hire|taking on)|"
    r"ne recrut(?:ons|e) pas|no se cuenta con (?:plazas|vacantes)|(?:sin|no hay|no existen) plazas|"
    r"no estamos (?:contratando|buscando)|stellen wir (?:derzeit )?nicht ein|nie prowadzimy rekrutacji|"
    r"(?:募集|採用)(?:は|を)?.{0,8}(?:停止|休止|ございません|行っておりません)|לא מגייסים|"
    r"brak (?:aktualnych )?ofert|açık pozisyon(?:umuz)? (?:yok|bulunmamaktadır)|(?:нет|отсутствуют) (?:открытых )?вакан|"
    r"現在.{0,12}(?:募集.{0,6}(?:ありません|おりません|していません)|求人.{0,6}ありません)|暂无(?:职位|岗位|招聘)|"
    r"채용 ?(?:중인 )?(?:공고|포지션)(?:가|이)? 없|لا توجد وظائف", re.I)
DETAIL_META_RE = words(
    r"full[- ]?time|part[- ]?time|contract|temporary|permanent|remote|hybrid|on-?site|freelance|"
    r"vollzeit|teilzeit|unbefristet|befristet|homeoffice|temps plein|temps partiel|cdi|cdd|télétravail|"
    r"jornada completa|tiempo completo|media jornada|remoto|híbrido|tempo integral|tempo pieno|voltijd|deeltijd|heltid|"
    r"pełny etat|полная занятость|удалённо|משרה מלאה|משרה חלקית|היברידי|מהבית")
CJK_META_RE = re.compile(r"正社員|パート|派遣社員|契約社員|アルバイト|リモート|全职|兼职|实习|远程|정규직|계약직|재택")
PLACE_RE = words(
    r"israel|tel[ -]aviv(?:-yafo)?|tlv|jerusalem|haifa|rehovot|herzliya|ra(?:'|’)?anana|netanya|yokne(?:'|’)?am|"
    r"beer[ -]sheva|petah tikva|kfar saba|caesarea|ramat gan|ness ziona|modi(?:'|’)?in|usa|united states|new york|"
    r"san francisco|boston|chicago|austin|seattle|los angeles|denver|atlanta|toronto|london|berlin|munich|münchen|"
    r"hamburg|zürich|zurich|paris|lyon|madrid|barcelona|lisbon|lisboa|amsterdam|copenhagen|stockholm|oslo|helsinki|"
    r"warsaw|prague|dublin|milan|milano|rome|singapore|tokyo|sydney|bangalore|bengaluru|mumbai|dubai|"
    r"germany|deutschland|france|spain|españa|netherlands|switzerland|denmark|united kingdom|uk|emea|worldwide|"
    r"ישראל|תל אביב|ירושלים|חיפה|רחובות|הרצליה|רעננה|נתניה|יקנעם|באר שבע|פתח תקווה|כפר סבא|רמת גן|נס ציונה|"
    r"東京|大阪|京都|福岡|北京|上海|深圳|서울|москва")

# ---------------------------------------------------------------- pages, links and buttons

CAREERS_RE = re.compile(
    r"career|\bjobs?\b|employment|emplois?\b|recrut|únete|unete|bolsa de trabajo|working here|work(?:ing)? (?:here|for us)|"
    r"\bcrew\b|come \w+ with us|oferty pracy|rekrutac|saiyo|\bwe need\b|\bjoin$|\bjoin (?:us|our|the)|hiring|vacanc|vacature|open (?:positions|roles)|openings|work (?:with|at|for) |"
    r"recruit|karriere|stellen|jobangebote|carrière|recrutement|rejoign|emploi|empleo|trabaja|carrera|carreira|vagas|"
    r"trabalhe|lavora|carriere|werken bij|karriär|lediga|ledige|kariera|praca w|kariyer|карьер|ваканс|קריירה|משרות|דרושים|"
    r"הצטרפו|採用|求人|募集|招聘|加入我们|채용|وظائف", re.I)
CAREERS_URL_RE = re.compile(
    r"career|jobs?\b|join|hiring|vacanc|vacature|position|opening|work(?:ing)?-?(?:with|here|for)|unete|crew\b|bolsa-de-trabajo|recrut|oferty|openings|recruit|karriere|stellen|emploi|empleo|"
    r"vagas|trabal|employment|opportunit|rejoindre|lavora|werken-bij|rekrytering|kariera|kariyer|saiyo|recruit", re.I)
JOB_URL_RE = re.compile(
    r"/(?:jobs?|job-?(?:detail|offer|opening|posting)s?|positions?|openings?|vacanc(?:y|ies)|vacatures?|roles?|careers?|"
    r"hiring|join(?:-us)?|employment|open-(?:roles|positions|jobs)|current-(?:vacancies|openings)|work-(?:with|for)-us|"
    r"recrutement|nous-rejoindre|trabaja-con-nosotros|trabalhe-conosco|lavora-con-noi|werken-bij|"
    r"postings?|opportunit(?:y|ies)|requisitions?|stellen(?:angebote?|anzeigen?)?|stelle|karriere|offres?(?:-emploi)?|"
    r"emplois?|empleos?|vagas?|oferta?s?|recruit|saiyo|o|p|j)/[^/?#]+|"
    r"/(?:job|vacancy|position|offre|stelle|posting|vacature|oferta)-\w*\d|[?&](?:id|job|jobid|job_id|gh_jid|jid|position|positionid|position_id|req|reqid|vacancy|opening|pipelineid)=", re.I)
HIRING_HOST_RE = re.compile(
    r"(?:^|\.)(?:greenhouse\.io|lever\.co|ashbyhq\.com|workable\.com|recruitee\.com|smartrecruiters\.com|comeet\.com?|"
    r"myworkdayjobs\.com|myworkdaysite\.com|bamboohr\.com|teamtailor\.com|personio\.(?:de|com)|breezy\.hr|icims\.com|"
    r"rippling\.com|oraclecloud\.com|successfactors\.(?:com|eu)|sapsf\.(?:com|eu)|eightfold\.ai|jobvite\.com|applytojob\.com|"
    r"pinpointhq\.com|gem\.com|join\.com|avature\.net|taleo\.net|ultipro\.com|ukg\.net|paylocity\.com|paycomonline\.net|"
    r"dayforcehcm\.com|csod\.com|phenompeople\.com|softgarden\.io|keka\.com|darwinbox\.(?:in|com)|gupy\.io|homerun\.co|"
    r"freshteam\.com|zohorecruit\.(?:com|eu)|hibob\.com|factorialhr\.com|jobs\.personio\.de|welcometothejungle\.com|"
    r"trinethire\.com|workforcenow\.adp\.com|hrmos\.co|herp\.careers|catsone\.com|recruiterbox\.com|hire\.trakstar\.com|"
    r"careers-page\.com|polymer\.co|dover\.com|notion\.site|hr-manager\.net|varbi\.com|jobylon\.com|adamtotal\.co\.il|"
    r"niloosoft\.com|civi\.co\.il)$", re.I)
FORM_HOST_RE = re.compile(
    r"^(?:forms\.gle|docs\.google\.com|forms\.office\.com|forms\.microsoft\.com|(?:[\w-]+\.)?typeform\.com|"
    r"(?:form\.)?jotform\.com|airtable\.com|tally\.so|(?:[\w-]+\.)?linkedin\.com)$", re.I)
DECLINE_COOKIES_RE = re.compile(
    r"^(?:reject|decline|refuse|deny)(?: all| optional| cookies| non-essential| all cookies)*$|"
    r"^(?:use |only |accept )?(?:necessary|essential|required)(?: cookies)?(?: only)?$|^continue without accepting$|"
    r"^(?:alle ablehnen|tout refuser|rechazar(?: todo)?|odrzuć|דחה|דחיית הכל|すべて拒否)$", re.I)
DONT_CLICK_RE = re.compile(
    r"buy|cart|checkout|donate|delete|subscribe|sign|log ?(?:in|out)|submit|send|share|print|language|english|search|"
    r"menu|cookie|accept|book|call|download|close|dismiss|apply|comprar|kaufen|acheter|רכישה|שלח", re.I)
LOAD_MORE_RE = re.compile(
    r"^\W*(?:(?:load|show|view|see) (?:more|all)(?: (?:jobs|positions|roles|openings|results|vacancies|open positions|open roles|\d+))*|"
    r"more (?:jobs|positions|roles|openings|results)|show \d+ more|טען עוד|הצג עוד|עוד משרות|הצג הכל|"
    r"mehr (?:laden|anzeigen|stellen)|alle anzeigen|voir plus(?: d(?:'|’)offres)?|afficher plus|charger plus|ver más|"
    r"cargar más|mostrar más|carregar mais|ver mais|mostra altro|meer laden|visa fler|показать (?:еще|ещё)|もっと見る|"
    r"さらに表示|加载更多|查看更多|더 ?보기)\W*(?:\(?\d+\)?)?\W*$", re.I)
NEXT_RE = re.compile(
    r"^\W*(?:next(?: page)?|older|›|»|→|>|הבא|לעמוד הבא|weiter|nächste(?: seite)?|suivant(?:e)?|page suivante|siguiente|"
    r"próxim[ao]|seguinte|successiv[ao]|volgende|nästa|neste|następna|далее|следующая|次へ|次のページ|下一页|다음)\W*$|^[›»→>]$", re.I)
BLOCKED_RE = re.compile(
    r"^(?:just a moment|access denied|attention required|are you a (?:robot|human)|403 forbidden|forbidden|"
    r"security check|verify(?:ing)? (?:you are|that you)|pardon our interruption|request blocked|bot verification)|"
    r"verify (?:that )?you are (?:a )?human|confirm you are not a robot|complete the (?:captcha|security check)|"
    r"unusual traffic from your|enable javascript and cookies to continue", re.I)
MISSING_RE = re.compile(
    r"^(?:error )?404\b|page (?:not found|doesn(?:'|’)t exist|does not exist)|^not found|הדף לא נמצא|העמוד לא נמצא|"
    r"seite nicht gefunden|page introuvable|página no encontrada|ページが見つかりません", re.I)
