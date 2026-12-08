"""Builds abroad-domains.csv: universities outside India with large international/Indian cohorts. Never includes Manipal or Amity campuses (on hold)."""
import csv, pathlib
here = pathlib.Path(__file__).parent
G = {
("AE","Gulf"): "bitspilani-dubai.ac.ae heriotwatt.ac.uk? aus.edu ud.ac.ae uaeu.ac.ae zu.ac.ae ku.ac.ae aud.edu rit.edu middlesex.ac.ae curtindubai.ac.ae ae.strathclyde.ac.uk shu.ac.ae ajman.ac.ae uowdubai.ac.ae sharjah.ac.ae skylineuniversity.ac.ae auis.edu.krd canadian.ac.ae mbzuai.ac.ae nyu.edu hbmsu.ac.ae rku.ac.ae bits-dubai.ac.ae dubaicollege.org mu.ac.ae",
("QA","Gulf"): "qu.edu.qa hbku.edu.qa qatar.northwestern.edu qatar-weill.cornell.edu qatar.tamu.edu qatar.cmu.edu qatar.georgetown.edu udst.edu.qa cnaq.edu.qa",
("SA","Gulf"): "kfupm.edu.sa kaust.edu.sa ksu.edu.sa kau.edu.sa pmu.edu.sa alfaisal.edu effatuniversity.edu.sa uj.edu.sa iau.edu.sa",
("OM","Gulf"): "squ.edu.om gutech.edu.om utas.edu.om mu.edu.om",
("GB","UK"): "ox.ac.uk cam.ac.uk imperial.ac.uk ucl.ac.uk kcl.ac.uk lse.ac.uk ed.ac.uk manchester.ac.uk bristol.ac.uk warwick.ac.uk leeds.ac.uk sheffield.ac.uk birmingham.ac.uk nottingham.ac.uk southampton.ac.uk glasgow.ac.uk liverpool.ac.uk newcastle.ac.uk durham.ac.uk exeter.ac.uk bath.ac.uk york.ac.uk lancaster.ac.uk surrey.ac.uk sussex.ac.uk reading.ac.uk leicester.ac.uk cardiff.ac.uk qub.ac.uk strath.ac.uk hw.ac.uk abdn.ac.uk dundee.ac.uk stir.ac.uk city.ac.uk brunel.ac.uk westminster.ac.uk gre.ac.uk uel.ac.uk mdx.ac.uk kingston.ac.uk roehampton.ac.uk coventry.ac.uk dmu.ac.uk ntu.ac.uk shu.ac.uk mmu.ac.uk salford.ac.uk hud.ac.uk bradford.ac.uk leedsbeckett.ac.uk northumbria.ac.uk sunderland.ac.uk tees.ac.uk teesside.ac.uk lboro.ac.uk aston.ac.uk bcu.ac.uk uwe.ac.uk plymouth.ac.uk port.ac.uk bournemouth.ac.uk herts.ac.uk beds.ac.uk anglia.ac.uk essex.ac.uk uea.ac.uk lincoln.ac.uk hull.ac.uk keele.ac.uk swansea.ac.uk southwales.ac.uk napier.ac.uk gcu.ac.uk rgu.ac.uk ulster.ac.uk",
("IE","Ireland"): "tcd.ie ucd.ie universityofgalway.ie ucc.ie ul.ie dcu.ie mu.ie tudublin.ie setu.ie atu.ie mtu.ie rcsi.com ncirl.ie dkit.ie tus.ie",
("AU","Australia"): "unimelb.edu.au sydney.edu.au unsw.edu.au anu.edu.au monash.edu uq.edu.au adelaide.edu.au uwa.edu.au uts.edu.au rmit.edu.au qut.edu.au mq.edu.au deakin.edu.au curtin.edu.au latrobe.edu.au griffith.edu.au swinburne.edu.au uow.edu.au newcastle.edu.au utas.edu.au flinders.edu.au unisa.edu.au jcu.edu.au westernsydney.edu.au ecu.edu.au murdoch.edu.au vu.edu.au acu.edu.au cqu.edu.au usc.edu.au scu.edu.au une.edu.au federation.edu.au cdu.edu.au",
("NZ","Australia"): "auckland.ac.nz otago.ac.nz canterbury.ac.nz vuw.ac.nz waikato.ac.nz massey.ac.nz aut.ac.nz lincoln.ac.nz",
("SG","Singapore and Malaysia"): "nus.edu.sg ntu.edu.sg smu.edu.sg sutd.edu.sg sit.singaporetech.edu.sg suss.edu.sg np.edu.sg tp.edu.sg sp.edu.sg nyp.edu.sg rp.edu.sg jcu.edu.sg kaplan.com.sg",
("MY","Singapore and Malaysia"): "um.edu.my ukm.my upm.edu.my usm.my utm.my taylors.edu.my sunway.edu.my monash.edu.my nottingham.edu.my curtin.edu.my swinburne.edu.my utar.edu.my mmu.edu.my apu.edu.my uniten.edu.my utp.edu.my limkokwing.net help.edu.my",
("CA","Canada"): "utoronto.ca ubc.ca mcgill.ca ualberta.ca ucalgary.ca uwaterloo.ca queensu.ca yorku.ca uottawa.ca mcmaster.ca dal.ca sfu.ca uvic.ca usask.ca umanitoba.ca concordia.ca torontomu.ca uwindsor.ca uoguelph.ca carleton.ca unb.ca mun.ca uregina.ca lakeheadu.ca brocku.ca tru.ca humber.ca senecapolytechnic.ca georgebrown.ca centennialcollege.ca sheridancollege.ca conestogac.on.ca fanshawec.ca langara.ca douglascollege.ca bcit.ca sait.ca nait.ca algonquincollege.com mohawkcollege.ca durhamcollege.ca fleming.ca",
("US","United States"): "mit.edu stanford.edu cmu.edu gatech.edu illinois.edu umich.edu berkeley.edu ucla.edu ucsd.edu utexas.edu purdue.edu tamu.edu asu.edu usc.edu nyu.edu columbia.edu cornell.edu northeastern.edu bu.edu umd.edu wisc.edu osu.edu psu.edu rutgers.edu uci.edu ucdavis.edu ucsb.edu ufl.edu vt.edu ncsu.edu unc.edu duke.edu uw.edu umn.edu uiowa.edu iastate.edu ku.edu utdallas.edu uta.edu uh.edu unt.edu gmu.edu stevens.edu njit.edu pace.edu depaul.edu iit.edu clemson.edu uc.edu cwru.edu rit.edu wpi.edu syr.edu buffalo.edu stonybrook.edu binghamton.edu tamucc.edu fiu.edu usf.edu ucf.edu gwu.edu american.edu sdsu.edu sjsu.edu csuf.edu calstatela.edu csulb.edu fullerton.edu cpp.edu lamar.edu uncc.edu odu.edu vcu.edu wsu.edu oregonstate.edu colostate.edu utah.edu unm.edu uark.edu okstate.edu ou.edu ttu.edu uic.edu niu.edu siu.edu wright.edu kent.edu akron.edu toledo.edu",
}
seen,rows=set(),[]
for (cc,reg),doms in G.items():
    for d in doms.split():
        d=d.rstrip("?")
        if d in seen or "." not in d: continue
        seen.add(d); rows.append({"segment":"edu","country":cc,"city":reg,"domain":d})
w=csv.DictWriter(open(here/"abroad-domains.csv","w",newline="",encoding="utf-8"),["segment","country","city","domain"]);w.writeheader();w.writerows(rows)
from collections import Counter
print(len(rows),Counter(r["country"] for r in rows))
