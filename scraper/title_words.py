"""What a job title says in Spanish, Portuguese, French, German, Italian, Dutch, Danish, Swedish, Norwegian and Polish.

taxonomy.py reads titles by phrase, and its phrases are English with the commonest foreign job names. Of 335 everyday titles
in these languages, 155 got no category on 1 January 2027: "Analista de Logística" was in nobody's feed. This module answers
only when the English reading found nothing, or nothing more than a broad field, so it cannot move a title that already has
a category.

    find("Coordenador(a) de Vendas") -> "business/sales"

One word usually settles it ("enfermagem", "lager...", "vendas"), whatever the rank in front of it. In these languages the job
comes first ("Profesor de Recursos Humanos" teaches), so the earliest word wins, and the longer of two that start together.
`FIRST` is tried before `LATER`: a general word such as "ingeniero" decides only when nothing says which kind.

Patterns are read against the title in lower case without accents (ø o, æ ae, ß ss, ł l), punctuation as spaces, endings for
either gender removed. A word that is also an English one with another meaning (pharmacy "apotek" is fine, "manager" is not)
stays out.
"""
from __future__ import annotations

import re
import unicodedata

FIRST = {
    "people": r"recursos humanos|rrhh|rr hh|capital humano|gestion humana|ressources humaines|(?:assistant\w*|charge\w*|responsable|gestionnaire|directeur) rh|risorse umane|personalwesen|personalabteilung|personalreferent\w*|"
              r"personalsachbearbeit\w*|personalleit\w*|personalentwick\w*|hr medewerker|hr medarbejder|hr konsulent|personeelszaken|personalhandlaggare|personalspecialist|personalechef|kadr|kadrow\w*|departamento pessoal",
    "people/hr_ops/payroll": r"folha de pagamento|nomina|nominas|gestionnaire (?:de )?paie|paie|lohnbuchhalt\w*|entgeltabrechn\w*|salarisadministrat\w*|lonekonsult|lonadministrator|lonassistent|lonningskonsulent|kadr i plac|buste paga",
    "people/recruiting": r"reclutador\w*|reclutamiento|seleccion de personal|adquisicion de talentos?|atracao (?:de|e) \w+|recrutador\w*|recrutamento|charge\w* de recrutement|recruteu\w*|personalgewinnung|recruteringsmedewerker|rekrytera\w*|rekruttering\w*|rekrutacj\w*|rekruter\w*|selezione del personale",
    "people/learning": r"formador|formadora|formateur|formatrice|capacitacion|capacitador\w*|treinamento|ausbilder\w*|formazione",

    "business/sales": r"ventas|venta|ventes|vendas|vendedor|vendedora|vendedores|vertrieb\w*|aussendienst\w*|verkaufsleit\w*|verkaufsberat\w*|verkaufsreprasent\w*|teamleit\w* verkauf|leit\w* verkauf|vendita|vendite|venditore|commerciale|commerciaux|commercial terrain|attache\w* commercia\w*|"
                      r"technico commercial\w*|(?:asesor|ejecutivo|gerente|director|analista|representante|agente|consultor|coordinador|coordenador|gestor|executivo|supervisor|assistente|auxiliar|tecnico|responsable|delegado|promotor) comercial|comerciales|"
                      r"saelger|saljare|salgskonsulent\w*|salgschef|salgs\w*|forsaljning\w*|innesaljare|utesaljare|saelg\w*|(?:account ?manager) (?:buiten|binnen)dienst|buitendienst\w*|binnendienst\w*|accountmanager|verkoopadvis\w*|verkoopleid\w*|verkoper|sprzedaz\w*|przedstawiciel\w*|handlow\w*",
    "business/sales/real_estate_sales": r"corretor de imoveis|agente inmobiliari\w*|asesor inmobiliari\w*|inmobiliari\w*|agent immobilier|immobilienmakler\w*|immobilienberat\w*|agente immobiliare|ejendomsmaegler\w*|fastighetsmaklare|makelaar\w*",
    "business/sales/insurance_sales": r"corretor de seguros|agente de seguros|asesor de seguros|versicherungsvertret\w*|versicherungskauf\w*",
    "business/customer": r"atencion al cliente|servicio al cliente|atendimento\w*|service client\w*|relation client\w*|service a la clientele|conseill\w+ client\w*|charge\w* de clientele|teleconseill\w*|teleoperador\w*|telefonista|operador de telemarketing|operador telefonico|"
                         r"kundenservice\w*|kundendienst\w*|kundenberat\w*|kundenbetreu\w*|assistenza clienti|servizio clienti|klantenservice\w*|klantadviseur\w*|klantcontact\w*|kundeservice\w*|kundtjanst\w*|kunderadgiver\w*|kundradgivare|kundekonsulent|kundebehandler|obslug\w+ klient\w*|doradca klienta|doradc\w*|reussite client|klantbehoud",
    "business/marketing": r"mercadeo|mercadotecnia|publicidad|publicidade|marketingassistent\w*|marketingmedewerker|marketingkoordinator|marknads\w*|marketingu|(?:analista|redator|redactor|produtor|creador) de conte(?:udo|nido)\w*|produktmarketing\w*",
    "business/comms": r"comunicacao|comunicacion|comunicaciones|communicatie\w*|(?:charge\w*|responsable|directeur|directrice|assistant\w*) (?:de |de la )?communication|offentlichkeitsarbeit|pressesprecher\w*|kommunikations\w*|kommunikator|prensa|comunicazione|ufficio stampa",
    "business/leadership/general_mgmt": r"geschaftsfuhr\w*|director general|gerente general|gerente geral|directeur general|direttore generale|verkstallande direktor|dyrektor",
    "business/leadership/branch_mgmt": r"filialleit\w*|gerente de (?:tienda|loja|sucursal|agencia)|(?:directeur|responsable) (?:de )?(?:magasin|agence)|butikschef|varuhuschef|filiaalmanager|marktleit\w*|kierownik sklepu|encarregad\w* de loja|responsable d agence|enhetschef",
    "business/marketing/market_research": r"encuestador\w*|entrevistador\w*|enqueteu\w*|pesquisador de mercado|interviewer telefon\w*",
    "business/bd_strategy/bd": r"desarrollo de (?:negocios?|socios|alianzas)|desenvolvimento de negocios|developpement commercial|geschaftsentwickl\w*|sviluppo commerciale",
    "business/consulting/it_consulting": r"(?:consultor\w*|berater\w*|consulente) (?:funcional |funzionale |tecnic[oa] )?(?:sap|salesforce|oracle|erp|crm|ti|it)",
    "business/bd_strategy/bids": r"licitaciones|licitacoes|appels d offres|ausschreibung\w*",

    "finance/accounting": r"contabil\w*|contable|contables|contabilidad|contabilidade|contador|contadora|comptab\w*|contabile|contabilita|buchhalt\w*|finanzbuchhalt\w*|bilanzbuchhalt\w*|boekhoud\w*|regnskab\w*|regnskaps\w*|redovisning\w*|ekonomiassistent\w*|bogholder\w*|bokholder|okonomiassistent\w*|okonomimedarbejder|ksiegow\w*|"
                          r"cuentas por (?:pagar|cobrar)|contas a (?:pagar|receber)|debitorenbuchhalt\w*|kreditorenbuchhalt\w*",
    "finance/accounting/audit": r"auditoria|auditor interno|controles internos|control interno|controle interne|revisor|revisorassistent|wirtschaftspruf\w*|revisionsassistent\w*|audytor\w*|commissaire aux comptes",
    "finance/tax": r"steuerfach\w*|steuerberat\w*|impuestos|tributari\w*|fiscaliste|belastingadvis\w*|podatk\w*|skattekonsulent|skattejurist|fiscale",
    "finance/corpfin": r"financeir\w*|financier\w*|finanzas|financas|finanziari\w*|finanzanalyst\w*|controleu\w+ de gestion|controller\w* di gestione|controle de gestion|kontrolling\w*|contralor\w*|controladoria|contraloria|tesoreria|tesouraria|finansow\w*|okonomichef|ekonomichef|ekonomicontroller|okonomikonsulent",
    "finance/fin_ops/branch": r"gerente de banco|cajero (?:de banco|bancario)|bankkauf\w*|bankberat\w*|conseiller bancaire|charge\w* de clientele banque|bankradgiver|bankrad\w*|bancari\w*",
    "finance/insurance": r"seguros|siniestros|sinistros|sachversicher\w*|versicherung\w*|assicura\w*|(?:conseill\w+|gestionnaire|charge\w*|souscripteu\w*|agent|courtier|expert)(?: \w+)? assurances?|forsikring\w*|forsakring\w*|ubezpiecz\w*",
    "finance/credit_risk/collections": r"cobranzas?|cobrancas?|recouvrement|inkasso\w*|windykat\w*|recupero crediti",

    "legal/counsel": r"abogad\w*|advogad\w*|avvocat\w*|juriste\w*|jurist|jurista|juristin|volljurist\w*|rechtsanwalt\w*|syndikus\w*|advokat\w*|advocaat|prawnik|radca prawny|juridic\w*|juridique|legale interno|(?:estagi\w+|pasante|practicas) (?:de |em |en )?(?:direito|derecho)",
    "legal/paralegal": r"rechtsanwaltsfach\w*|notarfach\w*|assistant\w* juridique|asistente legal|auxiliar juridico|notaris\w*|escribano|greffier",

    "operations/supply_chain": r"logistic[ao]s?|logistique|logisztika\w*|logistik\w*|logistiek\w*|logistyk\w*|cadena de suministro|cadeia de suprimentos|suprimentos|aduan\w*|aduaner\w*|arancelari\w*|douan\w*|zollabwick\w*|zollsach\w*|declarant\w*|disponent\w*|speditions\w*|spediteur\w*|spedytor\w*|expediteur|comercio exterior|transportplan\w*",
    "operations/supply_chain/warehouse": r"almacen\w*|bodegu?ero|bodega|estoque|estoquista|almoxarif\w*|expedicao|armazem|montacargas|empilhadeira|empilhadeirista|carretillero|manutentionnaire|preparateu\w+ de commandes?|magasinier\w*|cariste\w*|gestionnaire de stocks?|"
                                         r"lager\w*|kommission\w*|staplerfahr\w*|gabelstapler\w*|versandmitarbeit\w*|warenannahme|magazzin\w*|carrellist\w*|mulettist\w*|magazijn\w*|orderpicker|heftruck\w*|reachtruck\w*|logistiek medewerker|terminalarbetare|truckforare|truckforer|magazyn\w*|wozk\w* widlow\w*|operario de picking|estibador\w*|operador (?:de )?empilhadeira|montacarguista",
    "operations/supply_chain/procurement": r"compras|comprador|compradora|acheteu\w*|achats|approvision\w*|einkauf\w*|inkoper|inkoop\w*|indkob\w*|inkopare|innkjoper|innkjop\w*|ufficio acquisti|acquisti|zakup\w*|kupiec|abastecimiento|aprovisionamiento|kategorii produktow",
    "operations/supply_chain/lastmile": r"repartidor\w*|entregador\w*|mensajero|motoboy|zusteller\w*|paketzustell\w*|postbote\w*|briefzustell\w*|postbud|brevbarare|bezorger|pakketbezorger|postino|kurier\w*|facteur",
    "operations/manufacturing": r"produccion|producao|produzione|produktions\w*|produktion|productie\w*|operateu\w+ (?:de |sur )?(?:production|fabrication|ligne|machine|regleur)|agent de (?:production|fabrication)|operari[oa]s?(?: de)? (?:produccion|fabrica|planta|industrial)|operai[oa]|maschinenbedien\w*|maschinenfuhrer\w*|anlagenfuhrer\w*|"
                                r"maschinen und anlagen\w*|fertigungs\w*|mobelaufbau|montagemitarbeit\w*|montagearbeit\w*|fabriksarbejder|fabriksarbetare|maskinoperator\w*|maskinforer|procesoperat\w*|processoperat\w*|machineoperator|operator maszyn|operator linii|produkcji|produkcyjn\w*|operador de (?:maquina\w*|planta|linea|linha|envase)|maquinista|montador\w*|moldeador|prensista|chemikant\w*|operador de caldeira|operador caldeira|skiftchef\w*|skiftledare|operatore di montaggio|testoperator\w*|produksjonstekniker\w*",
    "operations/manufacturing/quality": r"calidad|qualidade|qualitats\w*|qualita|(?:responsable|technicien\w*|ingenieu\w*|controleu\w*|assistant\w*|animateu\w*|agent|charge\w*) (?:de la |de |controle )?qualite|kwaliteits\w*|kvalitet\w*|jakosci|inspetor de qualidade|controleu\w* qualite",
    "operations/manufacturing/ehs": r"seguranca do trabalho|seguridad (?:industrial|ocupacional|laboral|y salud)|arbeitssicherheit\w*|sicherheitsfachkraft|(?:charge\w*|responsable|animateu\w*|technicien\w*|ingenieu\w*) (?:qse|hse|qhse|securite)|prevencionista|prevencion de riesgos|arbejdsmiljo\w*|arbetsmiljo\w*|bhp|rspp|veiligheidskund\w*|prl|prevencion de riesgos\w*|seguranca no trabalho|sikkerhet og beredskap",
    "operations/manufacturing/maintenance": r"mantenimiento|manutencao|manutenzione|manutentore|manutentori|instandhalt\w*|betriebstechnik\w*|betriebsschlosser\w*|(?:technicien\w*|agent|responsable|mecanicien\w*|electromecanicien\w*) (?:de )?maintenance|onderhouds\w*|underhalls\w*|vedligehold\w*|utrzymani\w+ ruchu|servicetekniker\w*|servicetechnik\w*|serwisant\w*|servicemonteur|drifttekniker\w*|underhall\w*|driftsspecialist|driftstekniker\w*|vedlikehold\w*",
    "operations/manufacturing/production_planning": r"pcp|planificador de produccion|planejamento de producao|ordonnanceur\w*|ordonnancement|arbeitsvorbereit\w*|fertigungsplan\w*|produktionsplan\w*",
    "operations/admin": r"administrativ[oa]s?|administratif|administrative?ve|amministrativ\w*|sachbearbeit\w*|burokauf\w*|buroassist\w*|burokraft|kauffrau fur buro\w*|administratief\w*|administratieve|kontorsassist\w*|kontormedarbejder|kontorist\w*|administrator\w* biura|asystent\w* biura|pracownik biurowy|auxiliar de oficina|auxiliar de escritorio|ufficio|sekretaria(?:t\w*)?|rozliczen",
    "operations/admin/secretarial": r"secretari[oa]|secretaire\w*|segretari[oa]|sekretar\w*|directiesecretar\w*|sekretaer\w*|sekreterare",
    "operations/admin/reception": r"recepcionista\w*|recepcja|recepcjonist\w*|receptionn?iste\w*|receptionista|empfangs\w*|receptiemedewerker|telefonist\w*|hotes\w* d accueil|agent d accueil|charge\w* d accueil|addett\w+ (?:alla )?reception",
    "operations/facilities": r"hausmeister\w*|gardien d immeuble|hausverwalt\w*|immobilienverwalt\w*|fastighetsskotare|vaktmester|vaktmastare|pedel|zelador\w*|conserje|huismeester|concierge immeuble|portineria|facilitair\w*|servicos gerais|servicios generales|ejendomsfunktionaer",
    "operations/maritime_aviation": r"marinero|marin|matros\w*|flugbegleit\w*|hotesse de l air|stewardess|tripulante\w*|comissari\w+ de (?:bordo|voo)|flugzeugmechanik\w*|fluggerat\w*|lokfuhrer\w*|triebfahrzeugfuhr\w*|conducteur de train|maquinista de tren|lokforare|lokforer|machinist spoor",

    "healthcare/nursing": r"enfermer\w*|enfermagem|enfermeria|infirmier\w*|infermier\w*|pflegefach\w*|pflegekraft\w*|pflegehelf\w*|pflegeassist\w*|pflegehilf\w*|krankenpfleg\w*|krankenschwester|altenpfleg\w*|verpleegkund\w*|verzorgende\w*|sygeplej\w*|sykeple\w*|sjukskoter\w*|underskoter\w*|vardbitrade|omvardnad\w*|helsefag\w*|helsearbeider|"
                          r"social og sundheds\w*|sosu\w*|plejehjemsassistent|personlig assistent|pielegni\w*|opiekun\w*|cuidador\w*|aide soignant\w*|operatore socio sanitario|oss|badante|gerontolog\w*",
    "healthcare/physician": r"medic[oa]s?|medecin\w*|arzt|arztin|arzte|assistenzarzt\w*|facharzt\w*|oberarzt\w*|chefarzt\w*|huisarts\w*|basisarts|specialistlakare|overlakare|lakare|lege|overlege|laege|overlaege|lekarz|lekarka|cirurgia[on]|cirujano|pediatra|anestesista|ginecolog\w*|medizinisch\w+ leitung",
    "healthcare/physician/psych": r"psycholog\w*|psycolog\w*|psicolog\w*|psykolog\w*|psychologue\w*|psychotherap\w*|psykiater|psychiater\w*|psiquiatr\w*",
    "healthcare/allied_health": r"fisioterap\w*|kinesi\w*|kinesitherap\w*|physiotherap\w*|fysiotherap\w*|fysioterap\w*|fizjoterap\w*|ergotherap\w*|ergoterap\w*|arbetsterapeut\w*|logopad\w*|logoped\w*|fonoaudiolog\w*|fonoaudiologo|orthophonist\w*|terapeuta ocupacional|nutricionista\w*|dietist\w*|diatassist\w*|podolog\w*|optometrista|optician\w*|optiker\w*|opticien\w*|"
                                r"radiolog\w*|mtra|mta|bioingeniero|bioanalista|laboratorista|technicien\w* de laboratoire|laborant\w*|chemielaborant\w*|(?:asistente|assistente|analista|auxiliar|tecnico) (?:de )?laboratorio|bioanalytiker|biomedicinsk\w* analytiker\w*|medizinisch\w+ fachangestellt\w*|mfa|zahnmedizinisch\w*|assistente de saude bucal|odontolog\w*|dentista|dentiste|zahnarzt\w*|tandlaege|tandlakare|tandarts\w*|dentystk?\w*|stomatolog\w*",
    "healthcare/emergency": r"ambulance\w*|ambulancie\w*|ambulans\w*|rettungs\w*|notfallsanit\w*|redder|reddere|autotransportredder\w*|paramedicin\w*|paramedic[oa]s?|ratownik med\w*|tecnico en emergencias|socorrista|ambulansforare",
    "healthcare/pharma": r"farmaceutic[oa]s?|farmacia|pharmacien\w*|preparateu\w+ en pharmacie|apotheker\w*|apotheek\w*|pharmazeut\w*|\bpta\b|farmacist[ai]|farmaceut\w*|apotekare|apoteks\w*|farmakonom\w*",
    "healthcare/veterinary": r"veterinari[oa]s?|veterinaire\w*|tierarzt\w*|tiermed\w*|dierenarts\w*|dyrlaege\w*|djursjuk\w*|weterynar\w*",

    "education": r"pedagog[oa]?|paedagog\w*|pedagogue|paedagogisk\w*",
    "education/school_teaching": r"profesor\w*|professor de|professora|docente\w*|docent|maestr[oa]s?|professeu\w*|enseignant\w*|instituteu\w*|lehrer\w*|lehrkraft\w*|insegnante\w*|maestr[ae]|leraar|leerkracht\w*|laerer\w*|larare|larar\w*|larer|underviser\w*|nauczyciel\w*|laerervikar\w*",
    "education/childcare": r"educador[ae]? (?:infantil|de infancia|de parvulos)|parvularia|auxiliar de creche|erzieher\w*|kinderpfleg\w*|kita|auxiliaire de puericulture|puericultric\w*|educatric\w+ de jeunes enfants|pedagogisch medewerker|barnskotare|forskol\w*|barnehage\w*|bornehave\w*|vuggestue\w*|paedagogmedhjaelper\w*|dagplejer|ninera|baba|babysitter",
    "public/community": r"trabajador\w* social|assistent\w* social\w*|assistente sociale|educateu\w+ specialis\w*|moniteu\w+ educateu\w*|sozialarbeit\w*|sozialpadagog\w*|heilerzieh\w*|maatschappelijk werk\w*|socialradgiver\w*|socionom\w*|sosionom|socialsekreterare|miljoterapeut|behandlingsassistent|stodassistent|boendestodjare|pracownik socjalny|integratore sociale",

    "trades/electrical_trade": r"electricista\w*|eletricista\w*|electricien\w*|elektriker\w*|elektroniker\w*|elektroinstall\w*|elektroanlagen\w*|elettricist\w*|elektricien\w*|elektromonteur\w*|elektryk\w*|montor el|elmontor|supervisor\w* de eletrica|elkraft\w*|elektrotechnik\w*|affaires en electricite",
    "trades/mech_trade": r"mecanic[oa]s?|mecanicien\w*|mechaniker\w*|mechatronik\w*|meccanic[oi]|mechanik|monteur|industriemechanik\w*|schlosser\w*|installateur\w*|anlagenmechanik\w*|fontaner[oa]|encanador|plombier\w*|chauffagist\w*|frigorist\w*|idraulic[oi]|hydraulik|vvs\w*|rorlegger|rormokare|blikkenslager|loodgieter|klempner\w*|smed|tornero|torneiro|fresador|ajustador|usinage|usineu\w*|zerspan\w*|cnc dreher",
    "trades/mech_trade/welding": r"soldador\w*|soudeu\w*|schweisser\w*|saldator\w*|lasser|svejser|svetsare|sveiser|spawacz\w*|chaudronn\w*|caldeireiro",
    "trades/construction": r"albanil\w*|pedreiro|macon|macons|maurer\w*|murator\w*|metselaar\w*|murarz|murare|murer|tomrer\w*|snickare|snekker|timmerman|schreiner\w*|tischler\w*|zimmerer|menuisier\w*|charpentier\w*|carpinter\w*|falegname|stolarz|ciesla|maler|malare|malermester|pintor\w*|peintre en batiment|bauleit\w*|bauhelf\w*|polier|conducteu\w+ de travaux|chef de chantier|ouvrier du batiment|obrero|"
                           r"mestre de obras|encargado de obra|jefe de obra|ayudante de obra|geometra|capocantiere|anlaggningsarbetare|betongarbetare|taglagger\w*|takleggare|dachdecker\w*|couvreu\w*|tiefbau\w*|strassenbau\w*|maskinforare|gravemaskin\w*|baggerfuhr\w*|gruista|grutier|kranfuhr\w*",
    "trades/driving": r"conductor\w*|motorista\w*|chauffeu\w*|chauffor\w*|sjafor\w*|sjofor|autista|autisti|chofer|camioner\w*|kraftfahr\w*|berufskraftfahr\w*|lkw fahrer\w*|busfahrer\w*|fahrer\w*|lastbils\w*|bussforare|buschauffor\w*|kierowc\w*|vrachtwagen\w*|buschauffeu\w*|taxista|entregador motorista|repartiteu\w*|dispatcher fahr\w*|coursier\w*",
    "trades/security_services": r"guardia\w* (?:de seguridad|giurat\w*)|vigilante\w*|vigilant\w*|guarda de seguranca|agent\w* de securite|agent\w* de surveillance|sicherheitsmitarbeit\w*|sicherheitsdienst\w*|wachmann|wachdienst|werkschutz\w*|beveilig\w*|vagter|vaegter|vekter\w*|vaktare|ordningsvakt\w*|ochron\w*|portiere notturno|objektschutz|portierdienst|portier\w*|hundforare|rondvakt",
    "trades/cleaning": r"limpieza|limpeza|limpiador\w*|faxineir\w*|agent\w* d entretien|agent\w* de (?:proprete|nettoyage)|femme de menage|valet de chambre|reinigungs\w*|gebaudereinig\w*|raumpfleg\w*|pulizi\w*|schoonma\w*|rengoring\w*|rengjoring\w*|renhold\w*|stadare|stader\w*|lokalvard\w*|sprzata\w*",
    "trades/landscaping": r"jardiner\w*|jardineir\w*|jardinier\w*|paysagiste\w*|gartner\w*|garten\w*|landschaftsbau\w*|giardinier\w*|hovenier\w*|anlaegsgartner\w*|tradgard\w*|ogrodnik",
    "trades/auto_trade": r"kfz\w*|mecanico automotri?z|mecanico automotivo|carrossier\w*|lanternagem|automechan\w*|autotechniek|bilmekaniker|lackierer\w*|fahrzeuglack\w*|karosserie\w*|bilmedarbejder|teknisk ansvarlig for kjoretoy",

    "hospitality/fnb": r"cociner[oa]s?|cozinheir[oa]s?|cocina|cozinha|cuisinier\w*|commis de cuisine|second de cuisine|chef de partie|plongeu\w*|kock|kockar|kok|kokk|kokke|koch|kochin|beikoch|jungkoch|kuchenhilf\w*|kuchenchef\w*|kuchenmitarbeit\w*|cuoc[oa]|aiuto cuoco|lavapiatti|pizzaiol\w*|pizzer[oa]|panader[oa]|padeir[oa]|pasteler[oa]|confeiteir[oa]|boulanger\w*|patissier\w*|backer\w*|konditor\w*|"
                       r"camarer[oa]s?|meser[oa]s?|garcom|garconete|copeir[oa]|cumim|serveu\w*|chef de rang|maitre d hotel|maitre d|sommelier\w*|barmaid|barman|cameriere|camerieri|banconist\w*|kellner\w*|servicekraft\w*|servicemitarbeiter gastro\w*|ober|bediening|horecamedewerker|servitor|servitris|tjener\w*|kelner\w*|kucharz|kucharka|pomoc kuchenna|restaurangbitrade|maltidsbitrade|kokkenmedhjaelper|koksbitrade|kokkenassistent|slakter|slagter|carnicer[oa]|acougueir[oa]|boucher\w*|metzger\w*|fleischer\w*|macellai\w*",
    "hospitality/hotel_ops": r"gouvernante d hotel|camarera de pisos|camareira|zimmermadchen|hotelfach\w*|hotelmanag\w*|hoteldirekt\w*|hotelleit\w*|directeur d hotel|gerente de hotel|housekeeping mitarbeiter|governanta|botones|bagagiste|veilleur de nuit|concierge d hotel",
    "hospitality/retail_ops": r"cajer[oa]s?|operador de caixa|caixa|caissier\w*|hote\w* de caisse|dependient[ea]|atendente de (?:loja|farmacia)|balconista|repositor\w*|reponedor\w*|employe\w* (?:libre service|de rayon|polyvalent\w*)|vendeu\w*|conseill\w+ de vente|verkaufer\w*|verkaufsmitarbeit\w*|aushilfe (?:im )?verkauf|mitarbeiter (?:im )?verkauf|verkaufshilf\w*|kassier\w*|kassenkraft|einzelhandel\w*|"
                              r"addett\w+ (?:alle? )?vendit\w*|commess[oa]|cassier[ea]|verkoopmedewerk\w*|winkelmedewerk\w*|kassamedewerk\w*|vakkenvuller|butiks\w*|butikk\w*|kassor\w*|kassemedarbejder|sprzedawc\w*|kasjer\w*|handlu detalicznego",
    "hospitality/beauty_wellness": r"peluquer[oa]|estilista|esteticista|estheticien\w*|coiffeu\w*|friseur\w*|friseurin|kosmetiker\w*|parrucchier\w*|estetista|kapper|schoonheidsspecialist\w*|frisor\w*|hudterapeut\w*|fryzjer\w*|manicurista|cabeleireir[oa]",
    "hospitality/casino": r"croupiere?s?|crupier",

    "engineering/software": r"desarrollador\w*|desenvolvedor\w*|developpeu\w*|entwickler\w*|softwareentwickl\w*|webentwickl\w*|anwendungsentwickl\w*|fachinformatik\w*|programador\w*|programmierer\w*|programmeu\w*|programista|sviluppator\w*|softwareontwikkel\w*|ontwikkelaar|systemudvikl\w*|systemutveckl\w*|softwareudvikl\w*|udvikler|utvecklare|utvikler|systemutvikler|"
                            r"ingenie\w+ (?:de |en )?(?:software|logiciel|sistemas|developpement)|engenheir\w+ de software|ingegnere (?:del )?software",
    "engineering/it_support": r"soporte (?:tecnico|ti|it)|suporte (?:tecnico|de ti|ti)|tecnico de (?:informatica|ti|sistemas)|technicien\w* (?:informatique|support|helpdesk)|systemadministrator\w*|administrador de (?:sistemas|redes)|administrateu\w+ (?:systeme\w*|reseau\w*)|it systemelektroniker|it supporter|it tekniker|informatico|poste de travail|techlead informatique|systeembeheerder|helpdesk medewerker|informatyk|systemes et reseaux|administrateur mdm|it drift",
    "engineering/infra": r"(?:architecte|ingenieur|administrateur) (?:reseaux?|infrastructures?|systemes?)|(?:ingenier[oa]|engenheir[oa]|arquitect[oa]|arquitet[oa]) de (?:redes|infraestructura|infraestrutura|nube|nuvem)|netzwerk\w*|natverks\w*",
    "data_ai/data": r"(?:analista|cientista|engenheir[oa]|cientifico|ingeniero) de datos|(?:analista|cientista|engenheir[oa]) de dados|ciencia de dados|ciencia de datos|engenharia de dados|datenanaly\w*|datenwissenschaft\w*|analyste (?:de )?donnees|ingenieu\w+ (?:de )?donnees|inteligencia de negocios|inteligencia de mercado|analityk danych|dataanalytiker|dataanalist|analista dati",
    "data_ai/research": r"investigador\w*|pesquisador\w*|chercheu\w*|wissenschaftliche\w* mitarbeiter\w*|ricercator\w*|onderzoeker|forsker|forskare|adiunkt|doktorand\w*|ph d stipendiat",

    "engineering/core_eng/civil": r"ingenier[oa] (?:civil|de obra|estructural)|engenheir[oa] civil|ingenieu\w+ (?:genie )?civil|bauingenieur\w*|ingegnere civile|byggingenior|byggnadsingenjor|bygningsingenior|topograf[oa]?|geometre\w*|vermessung\w*|landmaler|landinspektor",
    "engineering/core_eng/mechanical": r"ingenier[oa] mecanic[oa]|engenheir[oa] mecanic[oa]|ingenieu\w+ mecanique|maschinenbauingenieur\w*|konstrukteur\w*|dessinateu\w+ projeteu\w*|proyectista|projetista|ingegnere meccanico|maskiningenior|konstruktor|maskinkonstruktor|mekanikkonstrukt\w*|mekanisk konstruktion|projektant\w* instalacji|desenhista",
    "engineering/hardware": r"ingenier[oa] (?:electric[oa]|electronic[oa])|engenheir[oa] eletric\w*|ingenieu\w+ electri\w*|elektroingenieur\w*|ingegnere elettr\w*|elkraftsingenjor|elektroingenior|elkonstrukt\w*|controle commande|technischer systemplaner elektrotechnik|anslutningsingenjor",
    "operations/manufacturing/mfg_eng": r"ingenier[oa] (?:de )?(?:procesos?|industrial|produccion|planta)|engenheir[oa] de (?:processos?|producao)|engenharia de processos|ingenieu\w+ (?:de )?(?:procedes?|production|industrialisation|methodes)|prozessingenieur\w*|verfahrens\w*|ingegnere di processo|procesingenior\w*|processingenjor|inzynier procesu|control de procesos?|automacao|automasjon|automatiseringstekn\w*|processdesign",

    "design/graphic": r"disenador\w* (?:grafic[oa]s?|web|visual)|disenador\w*|designer grafico|graphiste\w*|infographiste\w*|grafikdesign\w*|grafiker\w*|mediengestalt\w*|grafico|grafica pubblicitaria|grafisch\w* (?:ontwerper|vormgever)|vormgever|grafisk\w* designer",
    "design/industrial_design": r"arquitect[oa]s?|arquitet[oa]s?|architecte\w*|architekt\w*|architett[oi]|arkitekt\w*|innenarchitekt\w*|landschaftsarchitekt\w*|urbanista",
    "product/program": r"(?:coordinador|coordenador|gerente|jefe|director|lider|analista|gestor|encargad[oa])\w* de (?:proyectos?|projetos?|obras?)|escritorio de projetos|projektleit\w*|projektmanag\w*|projektkoordinat\w*|projectleider|projectmanager|projektleder|projektledare|prosjektleder|projektkoordinator|kierownik projektu|chef\w* de projets?|responsabile di progetto|capo progetto|programmes et projets",

    "media/language": r"traductor\w*|tradutor\w*|traducteu\w*|ubersetz\w*|traduttor\w*|dolmetsch\w*|vertaler|tolk|oversaetter|oversetter|oversattare|interprete|tlumacz\w*|redacteu\w+ traduct\w*",
    "media/journalism": r"periodista|jornalista|journaliste|journalist|redakteur\w*|giornalista|redaktor|redaktionssekretaer|dziennikarz",

    "environment/env_science": r"medio ?ambient\w*|meio ambiente|ambiental|(?:charge\w*|responsable|technicien\w*|ingenieu\w*) (?:d |de l )?environnement|umweltschutz\w*|umwelt\w*|miljo(?:konsulent|ingenior|medarbejder|chef)|ochrony srodowiska|milieukundig\w*|hydrogeolog\w*",
    "environment/sustainability": r"sustentabilidade|sostenibilidad|nachhaltigkeit\w*|duurzaamheid\w*|baeredygtighed\w*|hallbarhet\w*|developpement durable|sostenibilita|zrownowazon\w*",
    "environment/farming": r"agronom\w*|agricol\w*|agropecuari\w*|agricultor\w*|agricultura|agriculteu\w*|tratorista|tractorista|ordenad\w*|landwirt\w*|erntehelf\w*|landmand|lantbruk\w*|djurskotare|ouvrier viticole|viticult\w*|zootecn\w*|rolnik|fodermester|melkrobots?",
    "environment/forestry_fishing": r"forstwirt\w*|forster|forestier|bucheron|skogs\w*|skovarbejder|acuicultura|piscicultur\w*|silvicultur\w*",
    "environment/mining": r"miner[oa]s?|mina|minas(?! gerais)|mineria|mineracao|geolog[oa]|geologue|perforista|tajo abierto|lavra|gornik",
    "hospitality/fnb/cooks": r"mitarbeit\w* kuche\w*|kjokkenassistent",
    "hospitality/fnb/chefs": r"(?:assisterende )?kjokkensjef|capo partita|koksmester|kokschef",
    "hospitality/fnb/servers": r"mitarbeit\w* service|servicemitarbeiter|commis de (?:salle|rang)|ajudante de garcom|anfitria\w* de alimentos|ontbijtmedewerker|fruhstucksmitarbeit\w*|frukostvard\w*",
    "hospitality/fnb/barista": r"mitarbeit\w* mccafe",
    "hospitality/fnb/bar": r"barkeeper\w*",
    "hospitality/fnb/restaurant_mgmt": r"jefe de banquetes|(?:supervisor|gerente|encargad[oa]|jefe) de restaurante",
    "hospitality/fnb/quick_service": r"fachkraft in der systemgastronomie|systemgastronom\w*",
    "hospitality/hotel_ops/hotel_housekeeping": r"arrumadeir\w*|arrumador\w*|(?:ayudante|auxiliar) de habitaciones|(?:supervisor\w*|coordenador\w*) de governanca",
    "hospitality/hotel_ops/reservations": r"(?:analista|assistente|agente|asistente) de reservas",
    "hospitality/hotel_ops/front_office": r"(?:coordenador\w*|supervisor\w*|chefe) de recepcao|atendente (?:de )?hospedagem|anfitria\w* de hospedagem|jefe de recepcion",
    "hospitality/hotel_ops/valet_bell": r"bagageiro",
    "hospitality/hotel_ops/leisure": r"guardavidas|salva ?vidas|socorrista\w*|badmeister\w*|badvakt",
    "hospitality/retail_ops/store_associates": r"(?:medewerker|meewerkstage) \w+ winkel|detailhandelsfach\w*|sach? ?verkauf\w*|asesor\w* (?:de )?(?:frutas|tienda)|reparto pescheria|soker elever",
    "hospitality/retail_ops/store_mgmt": r"(?:zastepca|kierownik\w*|zastepczyni) \w*(?: \w+){0,4} ?sklepu\w*|kierownik sklepu|assistent bedrijfsleider|bedrijfsleider|butiks(?:chef|sjef)|butikksjef|filialleit\w*",
    "hospitality/beauty_wellness/spa_massage": r"masazyst\w*|masajista|massagista|masseu\w*|massor",
    "operations/manufacturing/textiles": r"\w*vaskeri\w*",
    "trades/construction/equipment_ops": r"operador (?:de )?pa carregadeira|operador (?:de )?(?:retroescavadeira|escavadeira|maquina pesada|maquinaria)|operator (?:ladowarki|zurawia|koparki)|zurawi\w*|ladowark\w*|koparkow\w*",
    "trades/mech_trade/hvac": r"(?:tecnic[oa] (?:de )?)?refrigeracao|refrigeracion",
    "engineering/infra/cloud": r"skykonsulent|molnkonsult|cloudkonsult",
    "engineering/security": r"sikkerhetsarkitekt|sakerhetsarkitekt|cybersakerhet",
    "engineering/software/qa": r"testeur\w*|testledare|testleder",
    "healthcare/allied_health/lab": r"laboratoriemedhjaelper\w*|laboratoriemedarbejder|probeneingang|probenregistrierung|registrazione campioni",
    "healthcare/allied_health/dental_team": r"assistant\w* dentaire\w*|asistente dental|zahnmedizinisch\w*|zahnarzthelf\w*|tandlaegeassistent|tandskoterska",
    "finance/insurance/claims": r"schadensabwicklung|schadenregulier\w*|gebaudeschaden\w*|siniestros|sinistros",
    "product/pm/product_owner": r"produktagare|produkteier|produktejer",
    "operations/supply_chain/planning": r"trafikplanerare",
    "trades/construction/estimating": r"kalkylingenjor|kalkylator",
    "operations/maritime_aviation/ground_ops": r"bezpieczenstwa lotniczego",
}

LATER = {
    "engineering": r"ingenier[oa]s?|engenheir[oa]s?|engenharia|ingenieu\w*|ingegnere|ingegneri|ingenior\w*|ingenjor\w*|inzynier",
    "operations/manufacturing": r"operario|operaria|operarios|ouvrier\w*|arbeiter\w*|ayudante general|ajudante geral",
    "operations/supply_chain": r"transportista|transportes?",
    "hospitality/retail_ops": r"tienda|loja|magasin",
    "trades": r"tecnico|tecnica|technicien\w*|techniker\w*|tecnico instalador|tekniker\w*|technik",
}

_LETTERS = str.maketrans({"ø": "o", "Ø": "o", "æ": "ae", "Æ": "ae", "ß": "ss", "ł": "l", "Ł": "l", "œ": "oe", "Œ": "oe", "đ": "d", "ð": "d"})
# "(a)", "(m/w/d)", "(e)", "/-in", ":in", "*in", "/a", "·a": the other gender's ending, not a word.
_GENDER = re.compile(r"\((?:a|o|ã|eira|-?tka|as|os|e|es|in|innen|ne|euse|rice|trice|ra|re|r|m|f|w|h|d|k|x|v|/|\s|\*|,|\.|-|:in)+\)|[*:·_](?:innen|in|a|e)\b|/-?(?:innen|in|a|o|e|ra|euse|rice|trice|ne)\b", re.I)


def fold(title: str) -> str:
    t = _GENDER.sub("", (title or "").translate(_LETTERS))
    t = "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c)).lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())


_TABLES = [[(path, re.compile(rf"\b(?:{rx})\b")) for path, rx in table.items()] for table in (FIRST, LATER)]


def find(title: str) -> str:
    """The category a non-English title names, or ""."""
    t = fold(title)
    for table in _TABLES:
        best = None
        for path, rx in table:
            m = rx.search(t)
            if m:
                at = (m.start(), -(m.end() - m.start()), -path.count("/"))
                if best is None or at < best[0]:
                    best = (at, path)
        if best:
            return best[1]
    return ""
