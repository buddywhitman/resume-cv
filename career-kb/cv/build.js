// node career-kb/cv/build.js  ->  renders master-cv.html to Pulkit_Kumar_CV.pdf (Chromium via Playwright)
const {chromium}=require('playwright');const path=require('path');
(async()=>{const b=await chromium.launch();const p=await b.newPage();
await p.goto('file://'+path.join(__dirname,'master-cv.html'));
await p.pdf({path:path.join(__dirname,'Pulkit_Kumar_CV.pdf'),preferCSSPageSize:true});await b.close()})();
