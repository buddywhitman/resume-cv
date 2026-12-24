(function(){var K='guaq.consent',v=null;try{v=localStorage.getItem(K)}catch(e){}
function load(){
(function(w,d,s,l,i){w[l]=w[l]||[];w[l].push({'gtm.start':new Date().getTime(),event:'gtm.js'});var f=d.getElementsByTagName(s)[0],j=d.createElement(s),dl=l!='dataLayer'?'&l='+l:'';j.async=true;j.src='https://www.googletagmanager.com/gtm.js?id='+i+dl;f.parentNode.insertBefore(j,f);})(window,document,'script','dataLayer','GTM-N7Z3FWL4');
(function(c,l,a,r,i,t,y){c[a]=c[a]||function(){(c[a].q=c[a].q||[]).push(arguments)};t=l.createElement(r);t.async=1;t.src='https://www.clarity.ms/tag/'+i;y=l.getElementsByTagName(r)[0];y.parentNode.insertBefore(t,y);})(window,document,'clarity','script','yx1ahvib3e');}
if(v==='granted'){load();return}
if(v==='denied')return;
if(location.search.indexOf('e2e_bypass=1')>-1)return;  /* the fixed banner covers bottom controls at 360px and blocked every phone-width E2E click */
/* [phone sentence, full sentence, details, decline, accept] in every language the app offers. */
var T={
en:['Allow analytics and anonymised session replays?','Can we use analytics (Google Tag Manager, Microsoft Clarity) and record anonymised session replays (PostHog) to improve the site?','Details','Decline','Accept'],
fr:['Autoriser l’analyse d’audience et les relectures de session anonymisées ?','Pouvons-nous utiliser des outils d’analyse (Google Tag Manager, Microsoft Clarity) et enregistrer des sessions anonymisées (PostHog) pour améliorer le site ?','Détails','Refuser','Accepter'],
de:['Analyse und anonymisierte Sitzungsaufzeichnungen erlauben?','Dürfen wir Analysedienste (Google Tag Manager, Microsoft Clarity) nutzen und anonymisierte Sitzungen aufzeichnen (PostHog), um die Website zu verbessern?','Details','Ablehnen','Akzeptieren'],
es:['¿Permitir analíticas y grabaciones de sesión anonimizadas?','¿Podemos usar herramientas de analítica (Google Tag Manager, Microsoft Clarity) y grabar sesiones anonimizadas (PostHog) para mejorar el sitio?','Detalles','Rechazar','Aceptar'],
pt:['Permitir análises e gravações de sessão anonimizadas?','Podemos usar ferramentas de análise (Google Tag Manager, Microsoft Clarity) e gravar sessões anonimizadas (PostHog) para melhorar o site?','Detalhes','Recusar','Aceitar'],
it:['Consentire analisi e registrazioni di sessione anonimizzate?','Possiamo usare strumenti di analisi (Google Tag Manager, Microsoft Clarity) e registrare sessioni anonimizzate (PostHog) per migliorare il sito?','Dettagli','Rifiuta','Accetta'],
nl:['Analyse en geanonimiseerde sessie-opnamen toestaan?','Mogen we analysetools (Google Tag Manager, Microsoft Clarity) gebruiken en geanonimiseerde sessie-opnamen maken (PostHog) om de site te verbeteren?','Details','Weigeren','Accepteren'],
ja:['アクセス解析と匿名化したセッション記録を許可しますか？','サイト改善のため、アクセス解析（Google Tag Manager、Microsoft Clarity）と匿名化したセッション記録（PostHog）を許可しますか？','詳細','拒否','同意する'],
zh:['是否允许分析和匿名会话录制？','为改进网站，我们能否使用分析工具（Google Tag Manager、Microsoft Clarity）并录制匿名化的会话（PostHog）？','详情','拒绝','接受'],
ko:['분석과 익명 세션 녹화를 허용할까요?','사이트 개선을 위해 분석 도구(Google Tag Manager, Microsoft Clarity)를 사용하고 익명화된 세션을 녹화(PostHog)해도 될까요?','자세히','거부','동의'],
ru:['Разрешить аналитику и анонимную запись сеансов?','Можно ли использовать аналитику (Google Tag Manager, Microsoft Clarity) и записывать обезличенные сеансы (PostHog), чтобы улучшать сайт?','Подробнее','Отклонить','Принять'],
ar:['هل تسمح بالتحليلات وتسجيل الجلسات دون كشف الهوية؟','هل تسمح لنا باستخدام أدوات التحليل (Google Tag Manager وMicrosoft Clarity) وتسجيل جلسات مجهولة الهوية (PostHog) لتحسين الموقع؟','التفاصيل','رفض','قبول'],
id:['Izinkan analitik dan rekaman sesi anonim?','Bolehkah kami memakai analitik (Google Tag Manager, Microsoft Clarity) dan merekam sesi anonim (PostHog) untuk meningkatkan situs?','Detail','Tolak','Terima'],
vi:['Cho phép phân tích và ghi lại phiên ẩn danh?','Chúng tôi có thể dùng công cụ phân tích (Google Tag Manager, Microsoft Clarity) và ghi lại phiên ẩn danh (PostHog) để cải thiện trang web không?','Chi tiết','Từ chối','Đồng ý'],
tr:['Analitik ve anonim oturum kayıtlarına izin verilsin mi?','Siteyi geliştirmek için analitik araçlarını (Google Tag Manager, Microsoft Clarity) kullanıp anonim oturum kayıtları (PostHog) alabilir miyiz?','Ayrıntılar','Reddet','Kabul et'],
pl:['Zezwolić na analitykę i anonimowe nagrania sesji?','Czy możemy używać narzędzi analitycznych (Google Tag Manager, Microsoft Clarity) i nagrywać zanonimizowane sesje (PostHog), aby ulepszać stronę?','Szczegóły','Odrzuć','Akceptuj']};
function lang(){var l=(document.documentElement.lang||'').slice(0,2).toLowerCase(),s='';
if(l&&l!=='en'&&T[l])return l;try{s=localStorage.getItem('guaq_lang')||''}catch(e){}return T[s]?s:'en'}
function ask(){var b=document.createElement('div');b.setAttribute('role','dialog');b.id='guaq-consent';
var dk=window.matchMedia&&matchMedia('(prefers-color-scheme: dark)').matches,bg=dk?'#1b1916':'#FFF9EC',fg=dk?'#FFF9EC':'#14120f';
b.style.cssText='position:fixed;left:12px;right:12px;bottom:12px;z-index:2147483000;max-width:560px;max-height:45vh;overflow:auto;margin:0 auto;padding:10px 12px;background:'+bg+';color:'+fg+';border:2px solid '+fg+';border-radius:10px;box-shadow:4px 4px 0 '+fg+';font-size:14px;line-height:1.4;font-family:inherit;display:flex;gap:8px;flex-wrap:wrap;align-items:center;box-sizing:border-box';
var sm=window.matchMedia&&matchMedia('(max-width:640px)').matches;if(sm){var t=b.style;t.left=t.right=t.bottom='0';t.maxWidth='none';t.borderRadius='0';t.borderWidth='2px 0 0';t.boxShadow='none';t.padding='8px 12px';t.fontSize='13px';t.gap='8px 10px'}
var bs='padding:'+(sm?'6px 12px':'7px 14px')+';font:inherit;font-weight:700;cursor:pointer;border-radius:8px;border:2px solid '+fg+';min-height:36px;';
/* A long translation wraps inside its own column, and the buttons drop to their own row
   before the text is squeezed under 180px. The banner takes its direction from its own
   language, so an English sentence in a right-to-left page does not scramble. */
function fill(){var l=lang(),s=T[l];b.setAttribute('lang',l);b.setAttribute('dir',l==='ar'?'rtl':'ltr');b.setAttribute('aria-label',s[0]);
b.innerHTML='<span style="flex:1 1 '+(sm?'180px':'260px')+';min-width:0;overflow-wrap:anywhere">'+(sm?s[0]:s[1])+' <a href="/cookie-policy" style="color:inherit;text-decoration:underline">'+s[2]+'</a></span><span style="display:flex;gap:8px;margin-inline-start:auto;flex:none"><button type="button" data-c="denied" style="'+bs+'background:'+bg+';color:'+fg+'">'+s[3]+'</button><button type="button" data-c="granted" style="'+bs+'background:#CCFF33;color:#14120f">'+s[4]+'</button></span>'}
fill();
var pad=document.body.style.paddingBottom;
function room(){document.body.style.paddingBottom=(b.offsetHeight+24)+'px'}
function relang(){if(!b.parentNode)return;fill();room()}
b.onclick=function(e){var c=e.target.getAttribute&&e.target.getAttribute('data-c');if(!c)return;try{localStorage.setItem(K,c)}catch(x){}b.remove();document.body.style.paddingBottom=pad;window.removeEventListener('guaq:lang',relang);if(c==='granted'){load();try{window.dispatchEvent(new Event('guaq:consent'))}catch(x){}}};
document.body.appendChild(b);room();window.addEventListener('guaq:lang',relang)}
if(document.body)ask();else document.addEventListener('DOMContentLoaded',ask);})();
