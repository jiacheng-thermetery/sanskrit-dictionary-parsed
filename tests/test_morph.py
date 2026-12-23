"""Hand-checked forms for `sktwords.morph`.

Each row of `FORMS` is a word with the reading a grammar gives it. The test
asserts that reading is among those returned and, for rows marked ``1``, that
it is the first one.
"""

from __future__ import annotations

import pytest

from sktwords import paths
from sktwords.labels import KRT_INFO
from sktwords.morph import (
    Morph,
    bare_root,
    canonical_prefixes,
    compound_form,
    join_prefixes,
    lookup_forms,
    peel_prefix,
    split_indefinite,
)
from sktwords.types import CASE, GENDER, NUMBER, PADA_TYPE, PERSON, POS, TENSE, VOICE

needs_data = pytest.mark.skipif(
    not (paths.vidyut_dir() / "kosha").exists(),
    reason="vidyut data is not installed (run `skt setup`)")

_KEYS = {"t": "tense", "p": "person", "n": "number", "v": "voice", "pt": "pada_type",
         "g": "gender", "c": "case", "k": "krt", "gana": "gana", "s": "secondary",
         "pre": "prefixes", "stem": "stem", "root": "root"}

# word | lemma | part of speech | features | 1 = must be the first reading
FORMS = """
# --- the ten classes, present ---
Bavati      | BU     | verb | t=lat p=3 n=sg v=active pt=P gana=1 | 1
gacCati     | gam    | verb | t=lat p=3 n=sg v=active pt=P gana=1 | 1
tizWati     | sTA    | verb | t=lat p=3 n=sg v=active pt=P gana=1 | 1
pibati      | pA     | verb | t=lat p=3 n=sg v=active pt=P gana=1 | 1
paSyati     | dfS    | verb | t=lat p=3 n=sg v=active pt=P gana=1 | 1
laBate      | laB    | verb | t=lat p=3 n=sg v=active pt=A gana=1 | 1
atti        | ad     | verb | t=lat p=3 n=sg v=active pt=P gana=2 | 1
asti        | as     | verb | t=lat p=3 n=sg v=active pt=P gana=2 | 1
santi       | as     | verb | t=lat p=3 n=pl v=active pt=P gana=2 | 1
asmi        | as     | verb | t=lat p=1 n=sg v=active pt=P gana=2 | 1
eti         | i      | verb | t=lat p=3 n=sg v=active pt=P gana=2 | 1
hanti       | han    | verb | t=lat p=3 n=sg v=active pt=P gana=2 | 1
Sete        | SI     | verb | t=lat p=3 n=sg v=active pt=A gana=2 | 1
bravIti     | brU    | verb | t=lat p=3 n=sg v=active pt=P gana=2 | 1
juhoti      | hu     | verb | t=lat p=3 n=sg v=active pt=P gana=3 | 1
dadAti      | dA     | verb | t=lat p=3 n=sg v=active pt=P gana=3 | 1
biBarti     | Bf     | verb | t=lat p=3 n=sg v=active pt=P gana=3 | 1
dIvyati     | div    | verb | t=lat p=3 n=sg v=active pt=P gana=4 | 1
manyate     | man    | verb | t=lat p=3 n=sg v=active pt=A gana=4 | 1
naSyati     | naS    | verb | t=lat p=3 n=sg v=active pt=P gana=4 | 1
sunoti      | su     | verb | t=lat p=3 n=sg v=active pt=P gana=5 | 1
Apnoti      | Ap     | verb | t=lat p=3 n=sg v=active pt=P gana=5 | 1
Saknoti     | Sak    | verb | t=lat p=3 n=sg v=active pt=P gana=5 | 1
tudati      | tud    | verb | t=lat p=3 n=sg v=active pt=P gana=6 | 1
icCati      | iz     | verb | t=lat p=3 n=sg v=active pt=P gana=6 | 1
pfcCati     | pracC  | verb | t=lat p=3 n=sg v=active pt=P gana=6 | 1
mriyate     | mf     | verb | t=lat p=3 n=sg v=active pt=A gana=6 | 1
ruRadDi     | ruD    | verb | t=lat p=3 n=sg v=active pt=P gana=7 | 1
yunakti     | yuj    | verb | t=lat p=3 n=sg v=active pt=P gana=7 | 1
BuNkte      | Buj    | verb | t=lat p=3 n=sg v=active pt=A gana=7 | 1
tanoti      | tan    | verb | t=lat p=3 n=sg v=active pt=P gana=8 | 1
karoti      | kf     | verb | t=lat p=3 n=sg v=active pt=P gana=8 | 1
kurute      | kf     | verb | t=lat p=3 n=sg v=active pt=A gana=8 | 1
kurvanti    | kf     | verb | t=lat p=3 n=pl v=active pt=P gana=8 | 1
krIRAti     | krI    | verb | t=lat p=3 n=sg v=active pt=P gana=9 | 1
jAnAti      | jYA    | verb | t=lat p=3 n=sg v=active pt=P gana=9 | 1
gfhRAti     | grah   | verb | t=lat p=3 n=sg v=active pt=P gana=9 | 1
corayati    | cur    | verb | t=lat p=3 n=sg v=active pt=P gana=10 | 1
cintayati   | cint   | verb | t=lat p=3 n=sg v=active pt=P gana=10 | 1
kaTayati    | kaT    | verb | t=lat p=3 n=sg v=active pt=P gana=10 | 1
# --- persons and numbers ---
gacCAmi     | gam    | verb | t=lat p=1 n=sg v=active pt=P | 1
gacCasi     | gam    | verb | t=lat p=2 n=sg v=active pt=P | 1
gacCanti    | gam    | verb | t=lat p=3 n=pl v=active pt=P | 1
gacCAmaH    | gam    | verb | t=lat p=1 n=pl v=active pt=P | 1
gacCataH    | gam    | verb | t=lat p=3 n=du v=active pt=P |
laBante     | laB    | verb | t=lat p=3 n=pl v=active pt=A | 1
laBe        | laB    | verb | t=lat p=1 n=sg v=active pt=A | 1
# --- imperfect ---
aBavat      | BU     | verb | t=lan p=3 n=sg v=active pt=P | 1
agacCat     | gam    | verb | t=lan p=3 n=sg v=active pt=P | 1
akarot      | kf     | verb | t=lan p=3 n=sg v=active pt=P gana=8 | 1
AsIt        | as     | verb | t=lan p=3 n=sg v=active pt=P | 1
abravIt     | brU    | verb | t=lan p=3 n=sg v=active pt=P | 1
apaSyam     | dfS    | verb | t=lan p=1 n=sg v=active pt=P |
alaBata     | laB    | verb | t=lan p=3 n=sg v=active pt=A | 1
# --- imperative ---
Bavatu      | BU     | verb | t=lot p=3 n=sg v=active pt=P | 1
gacCa       | gam    | verb | t=lot p=2 n=sg v=active pt=P | 1
kuru        | kf     | verb | t=lot p=2 n=sg v=active pt=P gana=8 | 1
astu        | as     | verb | t=lot p=3 n=sg v=active pt=P | 1
jahi        | han    | verb | t=lot p=2 n=sg v=active pt=P | 1
SfRu        | Sru    | verb | t=lot p=2 n=sg v=active pt=P | 1
brUhi       | brU    | verb | t=lot p=2 n=sg v=active pt=P | 1
laBasva     | laB    | verb | t=lot p=2 n=sg v=active pt=A | 1
# --- optative ---
Bavet       | BU     | verb | t=vidhilin p=3 n=sg v=active pt=P | 1
syAt        | as     | verb | t=vidhilin p=3 n=sg v=active pt=P | 1
kuryAt      | kf     | verb | t=vidhilin p=3 n=sg v=active pt=P gana=8 | 1
dadyAt      | dA     | verb | t=vidhilin p=3 n=sg v=active pt=P | 1
laBeta      | laB    | verb | t=vidhilin p=3 n=sg v=active pt=A | 1
# --- perfect ---
baBUva      | BU     | verb | t=lit p=3 n=sg v=active pt=P | 1
cakAra      | kf     | verb | t=lit p=3 n=sg v=active pt=P gana=8 | 1
jagAma      | gam    | verb | t=lit p=3 n=sg v=active pt=P | 1
dadarSa     | dfS    | verb | t=lit p=3 n=sg v=active pt=P | 1
uvAca       | vac    | verb | t=lit p=3 n=sg v=active pt=P | 1
cakre       | kf     | verb | t=lit p=3 n=sg v=active pt=A |
jajYe       | jan    | verb | t=lit p=3 n=sg v=active pt=A |
cintayAmAsa | cint   | verb | t=lit p=3 n=sg v=active pt=P | 1
# --- aorist ---
aBUt        | BU     | verb | t=lun p=3 n=sg v=active pt=P | 1
agamat      | gam    | verb | t=lun p=3 n=sg v=active pt=P | 1
akArzIt     | kf     | verb | t=lun p=3 n=sg v=active pt=P gana=8 | 1
adAt        | dA     | verb | t=lun p=3 n=sg v=active pt=P | 1
avocat      | vac    | verb | t=lun p=3 n=sg v=active pt=P | 1
aSrOzIt     | Sru    | verb | t=lun p=3 n=sg v=active pt=P | 1
adrAkzIt    | dfS    | verb | t=lun p=3 n=sg v=active pt=P | 1
# --- future, periphrastic future, conditional, benedictive ---
Bavizyati   | BU     | verb | t=lrt p=3 n=sg v=active pt=P | 1
karizyati   | kf     | verb | t=lrt p=3 n=sg v=active pt=P gana=8 | 1
gamizyati   | gam    | verb | t=lrt p=3 n=sg v=active pt=P | 1
dAsyati     | dA     | verb | t=lrt p=3 n=sg v=active pt=P | 1
drakzyati   | dfS    | verb | t=lrt p=3 n=sg v=active pt=P | 1
vakzyati    | vac    | verb | t=lrt p=3 n=sg v=active pt=P |
lapsyate    | laB    | verb | t=lrt p=3 n=sg v=active pt=A | 1
BavitA      | BU     | verb | t=lut p=3 n=sg v=active pt=P |
gantAsmi    | gam    | verb | t=lut p=1 n=sg v=active pt=P | 1
aBavizyat   | BU     | verb | t=lrn p=3 n=sg v=active pt=P | 1
akarizyat   | kf     | verb | t=lrn p=3 n=sg v=active pt=P |
BUyAt       | BU     | verb | t=ashirlin p=3 n=sg v=active pt=P |
kriyAt      | kf     | verb | t=ashirlin p=3 n=sg v=active pt=P |
# --- passive ---
kriyate     | kf     | verb | t=lat p=3 n=sg v=passive pt=A | 1
gamyate     | gam    | verb | t=lat p=3 n=sg v=passive pt=A | 1
dfSyate     | dfS    | verb | t=lat p=3 n=sg v=passive pt=A | 1
ucyate      | vac    | verb | t=lat p=3 n=sg v=passive pt=A | 1
dIyate      | dA     | verb | t=lat p=3 n=sg v=passive pt=A |
SrUyate     | Sru    | verb | t=lat p=3 n=sg v=passive pt=A | 1
hanyate     | han    | verb | t=lat p=3 n=sg v=passive pt=A | 1
akAri       | kf     | verb | t=lun p=3 n=sg v=passive pt=A |
# --- causative, desiderative, intensive ---
kArayati    | kf     | verb | t=lat p=3 n=sg v=active s=causative | 1
gamayati    | gam    | verb | t=lat p=3 n=sg v=active s=causative | 1
darSayati   | dfS    | verb | t=lat p=3 n=sg v=active s=causative | 1
sTApayati   | sTA    | verb | t=lat p=3 n=sg v=active s=causative | 1
BAvayati    | BU     | verb | t=lat p=3 n=sg v=active s=causative | 1
jigamizati  | gam    | verb | t=lat p=3 n=sg v=active s=desiderative | 1
cikIrzati   | kf     | verb | t=lat p=3 n=sg v=active s=desiderative | 1
pipAsati    | pA     | verb | t=lat p=3 n=sg v=active s=desiderative | 1
jijYAsate   | jYA    | verb | t=lat p=3 n=sg v=active s=desiderative pt=A | 1
boBUyate    | BU     | verb | t=lat p=3 n=sg v=active s=intensive | 1
jaNgamyate  | gam    | verb | t=lat p=3 n=sg v=active s=intensive | 1
dedIpyate   | dIp    | verb | t=lat p=3 n=sg v=active s=intensive | 1
# --- prefixed verbs: the lemma is the dictionary form ---
AgacCati    | Agam   | verb | t=lat p=3 n=sg pre=A | 1
upagacCati  | upagam | verb | t=lat p=3 n=sg pre=upa | 1
nirgacCati  | nirgam | verb | t=lat p=3 n=sg pre=nis | 1
anveti      | anvi   | verb | t=lat p=3 n=sg pre=anu | 1
saMskaroti  | saMskf | verb | t=lat p=3 n=sg pre=sam | 1
pratyAgacCati | pratyAgam | verb | t=lat p=3 n=sg pre=prati,A | 1
uttizWati   | utTA   | verb | t=lat p=3 n=sg pre=ud | 1
prahasati   | prahas | verb | t=lat p=3 n=sg pre=pra | 1
anvapaSyat  | anudfS | verb | t=lan p=3 n=sg pre=anu | 1
# --- past participles ---
gataH       | gam    | participle | k=kta g=m c=nom n=sg stem=gata | 1
kftam       | kf     | participle | k=kta g=n c=nom n=sg stem=kfta |
uktam       | vac    | participle | k=kta g=n c=nom n=sg stem=ukta |
dfzwaH      | dfS    | participle | k=kta g=m c=nom n=sg stem=dfzwa | 1
sTitaH      | sTA    | participle | k=kta g=m c=nom n=sg stem=sTita | 1
hatAH       | han    | participle | k=kta g=m c=nom n=pl stem=hata | 1
dattam      | dA     | participle | k=kta g=n c=nom n=sg stem=datta |
AgataH      | Agam   | participle | k=kta g=m c=nom n=sg stem=Agata pre=A | 1
samavetAH   | samave | participle | k=kta g=m c=nom n=pl stem=samaveta pre=sam,ava | 1
gatavAn     | gam    | participle | k=ktavatu g=m c=nom n=sg stem=gatavat | 1
kftavAn     | kf     | participle | k=ktavatu g=m c=nom n=sg stem=kftavat | 1
uktavatI    | vac    | participle | k=ktavatu g=f c=nom n=sg | 1
# --- present participles ---
gacCan      | gam    | participle | k=Satf t=lat v=active g=m c=nom n=sg stem=gacCat | 1
kurvan      | kf     | participle | k=Satf t=lat v=active g=m c=nom n=sg stem=kurvat | 1
paSyantam   | dfS    | participle | k=Satf t=lat v=active g=m c=acc n=sg stem=paSyat | 1
santam      | as     | participle | k=Satf t=lat v=active g=m c=acc n=sg stem=sat |
gacCantI    | gam    | participle | k=Satf t=lat v=active g=f c=nom n=sg | 1
laBamAnaH   | laB    | participle | k=SAnac t=lat v=active g=m c=nom n=sg stem=laBamAna | 1
vartamAnaH  | vft    | participle | k=SAnac t=lat v=active g=m c=nom n=sg stem=vartamAna | 1
kurvARaH    | kf     | participle | k=SAnac t=lat v=active g=m c=nom n=sg stem=kurvARa | 1
kriyamARaH  | kf     | participle | k=SAnac t=lat v=passive g=m c=nom n=sg stem=kriyamARa | 1
dfSyamAnam  | dfS    | participle | k=SAnac t=lat v=passive g=n c=nom n=sg stem=dfSyamAna |
ucyamAnaH   | vac    | participle | k=SAnac t=lat v=passive g=m c=nom n=sg stem=ucyamAna | 1
# --- future and perfect participles ---
karizyan    | kf     | participle | k=Satf t=lrt v=active g=m c=nom n=sg stem=karizyat | 1
gamizyantam | gam    | participle | k=Satf t=lrt v=active g=m c=acc n=sg stem=gamizyat | 1
karizyamARaH | kf    | participle | k=SAnac t=lrt g=m c=nom n=sg stem=karizyamARa | 1
vidvAn      | vid    | participle | g=m c=nom n=sg stem=vidvas |
cakfvAn     | kf     | participle | k=kvasu t=lit g=m c=nom n=sg |
jagmivAn    | gam    | participle | k=kvasu t=lit g=m c=nom n=sg | 1
cakrARaH    | kf     | participle | k=kAnac t=lit g=m c=nom n=sg | 1
# --- gerundives ---
kartavyam   | kf     | participle | k=tavya g=n c=nom n=sg stem=kartavya gana=8 | 1
gantavyam   | gam    | participle | k=tavya g=n c=nom n=sg stem=gantavya | 1
karaRIyam   | kf     | participle | k=anIyar g=n c=nom n=sg stem=karaRIya | 1
kAryam      | kf     | participle | k=Ryat g=n c=nom n=sg stem=kArya |
deyam       | dA     | participle | k=yat g=n c=nom n=sg stem=deya |
vAcyam      | vac    | participle | k=Ryat g=n c=nom n=sg stem=vAcya |
stutyaH     | stu    | participle | k=kyap g=m c=nom n=sg stem=stutya | 1
# --- absolutives and infinitive ---
gatvA       | gam    | absolutive | k=ktvA | 1
kftvA       | kf     | absolutive | k=ktvA gana=8 | 1
dfzwvA      | dfS    | absolutive | k=ktvA | 1
uktvA       | vac    | absolutive | k=ktvA | 1
BUtvA       | BU     | absolutive | k=ktvA | 1
Agamya      | Agam   | absolutive | k=lyap pre=A | 1
Agatya      | Agam   | absolutive | k=lyap pre=A | 1
saMskftya   | saMskf | absolutive | k=lyap pre=sam | 1
praRamya    | praRam | absolutive | k=lyap pre=pra | 1
AdAya       | AdA    | absolutive | k=lyap pre=A | 1
utTAya      | utTA   | absolutive | k=lyap pre=ud | 1
upasaMgamya | upasaMgam | absolutive | k=lyap pre=upa,sam | 1
prahasya    | prahas | absolutive | k=lyap pre=pra | 1
gantum      | gam    | infinitive | k=tumun | 1
kartum      | kf     | infinitive | k=tumun gana=8 | 1
drazwum     | dfS    | infinitive | k=tumun | 1
vaktum      | vac    | infinitive | k=tumun |
sTAtum      | sTA    | infinitive | k=tumun | 1
# --- nouns in a ---
devaH       | deva   | nominal | g=m c=nom n=sg | 1
devam       | deva   | nominal | g=m c=acc n=sg | 1
devena      | deva   | nominal | g=m c=ins n=sg | 1
devAya      | deva   | nominal | g=m c=dat n=sg | 1
devAt       | deva   | nominal | g=m c=abl n=sg | 1
devasya     | deva   | nominal | g=m c=gen n=sg | 1
deve        | deva   | nominal | g=m c=loc n=sg | 1
devO        | deva   | nominal | g=m c=nom n=du | 1
devAH       | deva   | nominal | g=m c=nom n=pl | 1
devAn       | deva   | nominal | g=m c=acc n=pl | 1
devEH       | deva   | nominal | g=m c=ins n=pl | 1
deveByaH    | deva   | nominal | g=m c=dat n=pl | 1
devAnAm     | deva   | nominal | g=m c=gen n=pl | 1
devezu      | deva   | nominal | g=m c=loc n=pl | 1
Palam       | Pala   | nominal | g=n c=nom n=sg | 1
PalAni      | Pala   | nominal | g=n c=nom n=pl | 1
vanAt       | vana   | nominal | g=n c=abl n=sg | 1
# --- nouns in A, i, I, u, U ---
senA        | senA   | nominal | g=f c=nom n=sg | 1
senAm       | senA   | nominal | g=f c=acc n=sg | 1
senayA      | senA   | nominal | g=f c=ins n=sg | 1
senAyAH     | senA   | nominal | g=f c=gen n=sg | 1
senAyAm     | senA   | nominal | g=f c=loc n=sg | 1
agniH       | agni   | nominal | g=m c=nom n=sg | 1
agninA      | agni   | nominal | g=m c=ins n=sg | 1
agnaye      | agni   | nominal | g=m c=dat n=sg | 1
agneH       | agni   | nominal | g=m c=gen n=sg | 1
agnO        | agni   | nominal | g=m c=loc n=sg | 1
agnayaH     | agni   | nominal | g=m c=nom n=pl | 1
matiH       | mati   | nominal | g=f c=nom n=sg | 1
matyA       | mati   | nominal | g=f c=ins n=sg | 1
vAriRA      | vAri   | nominal | g=n c=ins n=sg | 1
nadI        | nadI   | nominal | g=f c=nom n=sg | 1
nadIm       | nadI   | nominal | g=f c=acc n=sg | 1
nadyA       | nadI   | nominal | g=f c=ins n=sg | 1
nadyAH      | nadI   | nominal | g=f c=gen n=sg | 1
nadyAm      | nadI   | nominal | g=f c=loc n=sg | 1
nadyaH      | nadI   | nominal | g=f c=nom n=pl | 1
guruH       | guru   | nominal | g=m c=nom n=sg | 1
guruRA      | guru   | nominal | g=m c=ins n=sg | 1
gurave      | guru   | nominal | g=m c=dat n=sg | 1
guroH       | guru   | nominal | g=m c=gen n=sg | 1
guravaH     | guru   | nominal | g=m c=nom n=pl | 1
DenuH       | Denu   | nominal | g=f c=nom n=sg |
maDunA      | maDu   | nominal | g=n c=ins n=sg |
vaDUH       | vaDU   | nominal | g=f c=nom n=sg | 1
vaDUm       | vaDU   | nominal | g=f c=acc n=sg | 1
vaDvA       | vaDU   | nominal | g=f c=ins n=sg |
Sriyam      | SrI    | nominal | g=f c=acc n=sg | 1
Buvi        | BU     | nominal | g=f c=loc n=sg | 1
# --- nouns in f ---
pitA        | pitf   | nominal | g=m c=nom n=sg | 1
pitaram     | pitf   | nominal | g=m c=acc n=sg | 1
pitrA       | pitf   | nominal | g=m c=ins n=sg | 1
pituH       | pitf   | nominal | g=m c=gen n=sg |
pitari      | pitf   | nominal | g=m c=loc n=sg | 1
pitaraH     | pitf   | nominal | g=m c=nom n=pl | 1
pitFn       | pitf   | nominal | g=m c=acc n=pl | 1
mAtaram     | mAtf   | nominal | g=f c=acc n=sg | 1
kartAram    | kf     | nominal | k=tfc g=m c=acc n=sg stem=kartf |
dAtA        | dA     | nominal | k=tfc g=m c=nom n=sg stem=dAtf |
# --- consonant stems ---
rAjA        | rAjan  | nominal | g=m c=nom n=sg | 1
rAjAnam     | rAjan  | nominal | g=m c=acc n=sg | 1
rAjYA       | rAjan  | nominal | g=m c=ins n=sg | 1
rAjYaH      | rAjan  | nominal | g=m c=gen n=sg | 1
AtmA        | Atman  | nominal | g=m c=nom n=sg | 1
AtmAnam     | Atman  | nominal | g=m c=acc n=sg | 1
AtmanA      | Atman  | nominal | g=m c=ins n=sg | 1
nAma        | nAman  | nominal | g=n c=nom n=sg |
nAmnA       | nAman  | nominal | g=n c=ins n=sg | 1
karmaRA     | karman | nominal | g=n c=ins n=sg | 1
manaH       | manas  | nominal | g=n c=nom n=sg | 1
manasA      | manas  | nominal | g=n c=ins n=sg | 1
manasi      | manas  | nominal | g=n c=loc n=sg | 1
cakzuH      | cakzus | nominal | g=n c=nom n=sg | 1
vAk         | vAc    | nominal | g=f c=nom n=sg | 1
vAcam       | vAc    | nominal | g=f c=acc n=sg |
marutaH     | marut  | nominal | g=m c=nom n=pl |
BagavAn     | Bagavat | nominal | g=m c=nom n=sg | 1
Bagavantam  | Bagavat | nominal | g=m c=acc n=sg | 1
BagavatA    | Bagavat | nominal | g=m c=ins n=sg | 1
mahAn       | mahat  | nominal | g=m c=nom n=sg | 1
mahAntam    | mahat  | nominal | g=m c=acc n=sg |
balI        | balin  | nominal | g=m c=nom n=sg |
yoginaH     | yogin  | nominal | g=m c=nom n=pl |
dik         | diS    | nominal | g=f c=nom n=sg | 1
ApaH        | ap     | nominal | g=f c=nom n=pl |
gOH         | go     | nominal | c=nom n=sg | 1
gavAm       | go     | nominal | c=gen n=pl |
pumAn       | puMs   | nominal | g=m c=nom n=sg | 1
SreyAn      | Sreyas | nominal | g=m c=nom n=sg | 1
# --- pronouns ---
aham        | asmad  | nominal | c=nom n=sg | 1
mAm         | asmad  | nominal | c=acc n=sg | 1
mayA        | asmad  | nominal | c=ins n=sg | 1
mahyam      | asmad  | nominal | c=dat n=sg | 1
mama        | asmad  | nominal | c=gen n=sg | 1
mayi        | asmad  | nominal | c=loc n=sg | 1
vayam       | asmad  | nominal | c=nom n=pl | 1
asmAkam     | asmad  | nominal | c=gen n=pl | 1
tvam        | yuzmad | nominal | c=nom n=sg | 1
tvayA       | yuzmad | nominal | c=ins n=sg | 1
tava        | yuzmad | nominal | c=gen n=sg | 1
yUyam       | yuzmad | nominal | c=nom n=pl | 1
saH         | tad    | nominal | g=m c=nom n=sg | 1
tam         | tad    | nominal | g=m c=acc n=sg | 1
tena        | tad    | nominal | g=m c=ins n=sg | 1
tasmE       | tad    | nominal | g=m c=dat n=sg | 1
tasmAt      | tad    | nominal | g=m c=abl n=sg | 1
tasya       | tad    | nominal | g=m c=gen n=sg | 1
tasmin      | tad    | nominal | g=m c=loc n=sg | 1
te          | tad    | nominal | g=m c=nom n=pl | 1
tAn         | tad    | nominal | g=m c=acc n=pl | 1
tezAm       | tad    | nominal | g=m c=gen n=pl | 1
sA          | tad    | nominal | g=f c=nom n=sg | 1
tAm         | tad    | nominal | g=f c=acc n=sg | 1
tat         | tad    | nominal | g=n c=nom n=sg | 1
ayam        | idam   | nominal | g=m c=nom n=sg | 1
iyam        | idam   | nominal | g=f c=nom n=sg | 1
anena       | idam   | nominal | g=m c=ins n=sg | 1
imAni       | idam   | nominal | g=n c=nom n=pl | 1
ezaH        | etad   | nominal | g=m c=nom n=sg | 1
yaH         | yad    | nominal | g=m c=nom n=sg | 1
yena        | yad    | nominal | g=m c=ins n=sg | 1
kaH         | kim    | nominal | g=m c=nom n=sg | 1
kena        | kim    | nominal | g=m c=ins n=sg | 1
sarve       | sarva  | nominal | g=m c=nom n=pl | 1
sarvezAm    | sarva  | nominal | g=m c=gen n=pl | 1
asO         | adas   | nominal | g=m c=nom n=sg | 1
enam        | ena    | nominal | g=m c=acc n=sg | 1
mattaH      | asmad  | nominal | c=abl n=sg | 1
kaScit      | kim    | nominal | g=m c=nom n=sg | 1
# --- numerals ---
ekaH        | eka    | nominal | g=m c=nom n=sg | 1
dvO         | dvi    | nominal | g=m c=nom n=du | 1
trayaH      | tri    | nominal | g=m c=nom n=pl | 1
tisraH      | tri    | nominal | g=f c=nom n=pl | 1
catvAraH    | catur  | nominal | g=m c=nom n=pl | 1
paYca       | paYcan | nominal | c=nom n=pl | 1
zaw         | zaz    | nominal | c=nom n=pl | 1
sapta       | saptan | nominal | c=nom n=pl | 1
daSa        | daSan  | nominal | c=nom n=pl | 1
Satam       | Sata   | nominal | g=n c=nom n=sg | 1
# --- indeclinables ---
ca          | ca     | indeclinable | | 1
eva         | eva    | indeclinable | | 1
na          | na     | indeclinable | | 1
tu          | tu     | indeclinable | | 1
hi          | hi     | indeclinable | | 1
api         | api    | indeclinable | | 1
iti         | iti    | indeclinable | | 1
iva         | iva    | indeclinable | | 1
yadi        | yadi   | indeclinable | | 1
tatra       | tatra  | indeclinable | | 1
atra        | atra   | indeclinable | | 1
yaTA        | yaTA   | indeclinable | | 1
taTA        | taTA   | indeclinable | | 1
adya        | adya   | indeclinable | | 1
punaH       | punar  | indeclinable | | 1
evam        | evam   | indeclinable | | 1
aTa         | aTa    | indeclinable | | 1
vinA        | vinA   | indeclinable | | 1
SanEH       | SanEs  | indeclinable | | 1
kadAcit     | kadAcit | indeclinable | | 1
"""


def _rows():
    for line in FORMS.strip().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        pada, lemma, pos, features, first = (cell.strip() for cell in line.split("|"))
        want = {"lemma": lemma, "pos": pos}
        for item in features.split():
            key, _, value = item.partition("=")
            name = _KEYS[key]
            if name == "gana":
                want[name] = int(value)
            elif name in ("secondary", "prefixes"):
                want[name] = tuple(value.split(","))
            else:
                want[name] = value
        yield pytest.param(pada, want, first == "1", id=pada)


ROWS = list(_rows())


@pytest.fixture(scope="module")
def morph():
    return Morph()


def _matches(a, want) -> bool:
    return all(getattr(a, name) == value for name, value in want.items())


def test_enough_forms():
    assert len(ROWS) >= 80


@needs_data
@pytest.mark.parametrize("pada, want, first", ROWS)
def test_form(morph, pada, want, first):
    readings = morph.analyze(pada)
    assert readings, f"no reading for {pada}"
    hits = [i for i, a in enumerate(readings) if _matches(a, want)]
    got = [(a.lemma, a.label_en) for a in readings[:6]]
    assert hits, f"{pada}: expected {want}, got {got}"
    if first:
        assert hits[0] == 0, f"{pada}: expected {want} first, got {got}"


@needs_data
@pytest.mark.parametrize("pada, want, first", ROWS)
def test_fields_are_canonical(morph, pada, want, first):
    scores = []
    for a in morph.analyze(pada):
        assert a.pos in POS and a.pos != "stem"
        assert a.gender is None or a.gender in GENDER
        assert a.case is None or a.case in CASE
        assert a.number is None or a.number in NUMBER
        assert a.person is None or a.person in PERSON
        assert a.tense is None or a.tense in TENSE
        assert a.voice is None or a.voice in VOICE
        assert a.pada_type is None or a.pada_type in PADA_TYPE
        assert a.krt is None or a.krt in KRT_INFO
        assert a.lemma and a.label_en and a.label_sa
        assert not a.glosses and not a.morphemes and not a.lexical
        if a.pos == "verb":
            assert a.root and a.gana and a.tense and a.person and a.number and a.voice
            assert a.pada_type in PADA_TYPE and a.stem is None
        if a.pos in ("nominal", "participle"):
            assert a.stem and a.case and a.number
        if a.pos in ("participle", "absolutive", "infinitive"):
            assert a.root and a.krt
        scores.append(a.score)
    assert scores == sorted(scores, reverse=True)
    assert all(-12.0 <= s <= 0.5 for s in scores)


# --- behaviour beyond single readings ---------------------------------------------------------


@needs_data
def test_visarga_and_anusvara_are_tolerated(morph):
    assert [a.pada for a in morph.analyze("devaH")][:1] == ["devas"]
    assert morph.analyze("punaH")[0].pada == "punar"
    assert morph.analyze("devaM")[0].pada == "devam"
    assert morph.analyze("ahaM")[0].lemma == "asmad"
    # anusvara for a class nasal inside the word
    assert morph.analyze("saMGaH")[0].lemma in ("saMGa", "saNGa")
    assert morph.is_pada("devaH") and morph.is_pada("punaH") and morph.is_pada("devaM")
    assert morph.is_pada("saMGaH")


@needs_data
def test_is_pada(morph):
    for pada in ("gacCati", "devasya", "tatra", "kftvA", "enam", "imAni"):
        assert morph.is_pada(pada), pada
    for pada in ("gacCatix", "devasyasya", "qqq", ""):
        assert not morph.is_pada(pada), pada
    # a prefix + root pair the kosha does not list is found only by derivation
    assert not morph.is_pada("anvapaSyat")
    assert morph.is_pada("anvapaSyat", derive=True)


@needs_data
def test_unknown_word_has_no_reading(morph):
    assert morph.analyze("qqq") == []
    assert morph.analyze("gacCatix") == []


@needs_data
def test_results_are_fresh_copies(morph):
    first = morph.analyze("gacCati")
    first[0].lemma = "changed"
    first[0].glosses.append("x")
    again = morph.analyze("gacCati")
    assert again[0].lemma == "gam" and again[0].glosses == []


@needs_data
def test_homonymous_roots_stay_apart(morph):
    # kf "do" (class 8) and kf "hurt" (class 5) share forms; both are real roots
    readings = morph.analyze("kftvA", full=True)
    classes = {a.gana for a in readings if a.root == "kf" and a.pos == "absolutive"}
    assert {5, 8} <= classes
    # roots that differ only in their Paninian markers are one reading
    seen = [(a.root, a.gana, a.tense, a.person, a.number, a.voice, a.pada_type, a.secondary)
            for a in morph.analyze("gacCati") if a.pos == "verb"]
    assert len(seen) == len(set(seen))


@needs_data
def test_junk_is_suppressed(morph):
    # the kosha declines every stem in all three genders; deva is masculine
    assert all(a.gender == "m" for a in morph.analyze("devas") if a.lemma == "deva")
    full = morph.analyze("devas", full=True)
    assert len(full) >= len(morph.analyze("devas"))
    # forms the defective roots as and brU borrow are read under BU and vac
    assert {a.root for a in morph.analyze("BUtvA")} == {"BU"}
    assert "brU" not in {a.root for a in morph.analyze("uvAca")}
    # few readings for a plain word
    assert len(morph.analyze("gacCati")) <= 4


@needs_data
def test_pada_type_follows_the_ending(morph):
    assert {a.pada_type for a in morph.analyze("kurute") if a.pos == "verb"} == {"A"}
    assert {a.pada_type for a in morph.analyze("karoti") if a.pos == "verb"} == {"P"}
    assert {a.pada_type for a in morph.analyze("yajate") if a.pos == "verb"} == {"A"}
    assert {a.pada_type for a in morph.analyze("yajati") if a.pos == "verb"} == {"P"}


@needs_data
def test_stems(morph):
    for stem in ("deva", "rAja", "mahA", "yogi", "vAk", "tat", "tad", "manas", "manaH",
                 "gata", "Agata", "kfta", "Darma", "kzetra", "pitf", "a", "su", "sarva"):
        assert morph.is_stem(stem), stem
    for stem in ("devasya", "gacCati", "qqq", "rAjYA"):
        assert not morph.is_stem(stem), stem
    best = morph.stem_analyses("rAja")
    assert best and all(a.pos == "stem" for a in best)
    assert "rAjan" in {a.lemma for a in best}
    assert morph.stem_analyses("mahA")[0].lemma == "mahat"
    gata = morph.stem_analyses("gata")[0]
    assert (gata.lemma, gata.krt, gata.stem) == ("gam", "kta", "gata")
    assert morph.stem_analyses("yogi")[0].lemma == "yogin"
    assert morph.stem_analyses("qqq") == []


@needs_data
def test_stem_cache_is_described(morph):
    import json
    meta = json.loads((morph.stem_cache_dir / "meta.json").read_text())
    assert meta["keys"] > 100_000 and meta["entries"] >= meta["keys"]


# --- pure helpers (no data needed) -------------------------------------------------------------


@pytest.mark.parametrize("prefixes, root, lemma", [
    (("sam", "ava"), "i", "samave"),
    (("prati", "A"), "gam", "pratyAgam"),
    (("upa", "sam"), "gam", "upasaMgam"),
    (("nis",), "gam", "nirgam"),
    (("anu",), "i", "anvi"),
    (("ud",), "sTA", "utTA"),
    (("A",), "i", "e"),
    (("upa",), "i", "upe"),
    (("vi", "A"), "hf", "vyAhf"),
    (("ni",), "sad", "nizad"),
    (("aBi",), "sic", "aBizic"),
    (("pra",), "Ap", "prAp"),
    (("ava",), "tF", "avatF"),
    (("dus",), "kf", "duzkf"),
    (("nis",), "kram", "nizkram"),
    (("sam",), "yam", "saMyam"),
    (("ud",), "hf", "udDf"),
])
def test_join_prefixes(prefixes, root, lemma):
    assert join_prefixes(prefixes, root) == lemma


def test_join_prefixes_retroflexes_a_root_taught_with_R():
    assert join_prefixes(("pra",), "nam", "Ra\\ma~") == "praRam"
    assert join_prefixes(("pra",), "nI", "RI\\Y") == "praRI"


def test_join_prefixes_with_inserted_s():
    assert join_prefixes(("sam",), "kf", sut=True) == "saMskf"
    assert join_prefixes(("sam",), "kf") == "saMkf"


@pytest.mark.parametrize("upadesha, root", [
    ("BU", "BU"), ("ga\\mx~", "gam"), ("qukf\\Y", "kf"), ("zWA\\", "sTA"), ("RI\\Y", "nI"),
    ("asa~", "as"), ("vida~", "vid"), ("ci\\Y", "ci"), ("wunadi~", "nand"), ("YiBI\\", "BI"),
    ("cura~", "cur"), ("zmi\\N", "smi"), ("df\\Si~r", "dfS"), ("qudA\\Y", "dA"),
])
def test_bare_root(upadesha, root):
    assert bare_root(upadesha) == root


def test_lookup_forms():
    assert lookup_forms("devaH") == ("devas", "devar")
    assert lookup_forms("devaM") == ("devam",)
    assert lookup_forms("deva") == ("deva",)
    assert "saNGas" in lookup_forms("saMGaH")
    assert "DanaYjaya" in lookup_forms("DanaMjaya")
    assert "sammohas" in lookup_forms("saMmohaH")


def test_canonical_prefixes():
    assert canonical_prefixes(["nir", "AN"]) == ("nis", "A")
    assert canonical_prefixes(["dur"]) == ("dus",)


def test_peel_prefix():
    assert ("pra", "hasati") in peel_prefix("prahasati")
    assert ("anu", "apaSyat") in peel_prefix("anvapaSyat")
    assert ("AN", "gacCati") in peel_prefix("AgacCati")
    assert ("upa", "eti") in peel_prefix("upEti")
    assert peel_prefix("gacCati") == []


def test_split_indefinite():
    assert split_indefinite("kaScit") == ("kas", "cit")
    assert split_indefinite("kiMcana") == ("kim", "cana")
    assert split_indefinite("kasmiMScid") == ("kasmin", "cid")
    assert split_indefinite("kenacit") == ("kena", "cit")
    assert split_indefinite("cit") is None
    assert split_indefinite("deva") is None


def test_compound_form():
    assert compound_form("rAjan") == "rAja"
    assert compound_form("yogin") == "yogi"
    assert compound_form("deva") == "deva"


# --------------------------------------------------------------------------- #
# Review fixes and the readings the kosha lacks
# --------------------------------------------------------------------------- #

def _first(morph, pada, **want):
    for a in morph.analyze(pada):
        if _matches(a, want):
            return a
    raise AssertionError(f"{pada}: no reading {want}: "
                         f"{[(a.lemma, a.label_en) for a in morph.analyze(pada)[:6]]}")


@needs_data
@pytest.mark.parametrize("pada, root, person, voice", [
    ("BUs", "BU", "2", "active"),           # mA BUH
    ("kfTAs", "kf", "2", "active"),         # mA kfTAH
    ("gamas", "gam", "2", "active"),        # mA gamaH
])
def test_injunctive_after_ma(morph, pada, root, person, voice):
    from sktwords.morph import INJUNCTIVE
    a = _first(morph, pada, pos="verb", root=root, tense="lun", person=person)
    assert a.label_en.endswith(INJUNCTIVE) and a.pada == pada and not a.prefixes


@needs_data
def test_injunctive_is_not_offered_beside_a_finite_verb(morph):
    from sktwords.morph import INJUNCTIVE
    assert not any(a.label_en.endswith(INJUNCTIVE) for a in morph.analyze("gacCati"))


@needs_data
@pytest.mark.parametrize("pada, lemma", [
    ("pituH", "pitf"), ("mahatA", "mahat"), ("karmaRi", "karman"), ("nadInAm", "nadI"),
    ("strIRAm", "strI"), ("apsu", "ap"), ("kuryAm", "kf"), ("cakrus", "kf"),
])
def test_unused_kosha_stems_rank_below_the_real_word(morph, pada, lemma):
    # pitu, mahatA, karmaRi ... are stems the corpus never uses
    assert morph.analyze(pada)[0].lemma == lemma


@needs_data
@pytest.mark.parametrize("pada, lemma", [
    ("kadAcit", "kadAcit"), ("kvacit", "kvacit"), ("kaTaYcit", "kaTaYcit"),
    ("kadAcana", "kadAcana"),
])
def test_indeclinable_indefinites_are_their_own_lemma(morph, pada, lemma):
    a = morph.analyze(pada)[0]
    assert a.lemma == lemma and a.pos == "indeclinable"
    assert _first(morph, "kaScit", lemma="kim").case == "nom"      # the declined kim keeps kim


@needs_data
@pytest.mark.parametrize("pada, lemma, case, number", [
    ("garIyasI", "garIyas", "nom", "sg"), ("garIyasIm", "garIyas", "acc", "sg"),
    ("BUyasI", "BUyas", "nom", "sg"), ("jyAyasI", "jyAyas", "nom", "sg"),
    ("tejomayI", "tejomaya", "nom", "sg"), ("manomayI", "manomaya", "nom", "sg"),
])
def test_feminines_of_comparatives_and_maya(morph, pada, lemma, case, number):
    a = morph.analyze(pada)[0]
    assert (a.lemma, a.gender, a.case, a.number) == (lemma, "f", case, number)


@needs_data
@pytest.mark.parametrize("pada, lemma, gender", [
    ("SrIs", "SrI", "f"), ("BUs", "BU", "f"), ("DIs", "DI", "f"),
    ("gAm", "go", "f"), ("gAvas", "go", "f"), ("dyOs", "div", "f"), ("divi", "div", "f"),
])
def test_genders_the_kosha_gets_wrong(morph, pada, lemma, gender):
    a = morph.analyze(pada)[0]
    assert (a.lemma, a.gender) == (lemma, gender)
    if lemma == "go":                       # the ox stays, after the cow
        assert any(r.lemma == "go" and r.gender == "m" for r in morph.analyze(pada))


@needs_data
def test_borrowed_forms_are_read_under_the_lender(morph):
    a = morph.analyze("aByuvAca")[0]
    assert (a.lemma, a.root, a.prefixes, a.tense) == ("aBivac", "vac", ("aBi",), "lit")
    assert all(r.root != "brU" for r in morph.analyze("aByuvAca"))
    u = morph.analyze("Uce")[0]
    assert (u.root, u.lemma, u.tense, u.pada_type) == ("vac", "vac", "lit", "A")
    assert morph.analyze("bravIti")[0].root == "brU"          # the present stays brU


@needs_data
@pytest.mark.parametrize("pada", ["kimu", "kimuta", "utAho"])
def test_particles(morph, pada):
    assert _first(morph, pada, pos="indeclinable", lemma=pada).score == 0.0


@needs_data
@pytest.mark.parametrize("pada", ["saMcintya", "vihAya", "smarati", "saMprApya", "upetya"])
def test_no_reading_is_shown_twice(morph, pada):
    shown = [(a.pos, a.lemma, a.root, a.gana, a.prefixes, a.secondary, a.krt, a.stem, a.tense,
              a.person, a.number, a.voice, a.gender, a.case, a.label_en)
             for a in morph.analyze(pada)]
    assert len(shown) == len(set(shown))


@needs_data
def test_edh_takes_vrddhi_after_a_prefix(morph):
    assert morph.analyze("prEDate")[0].lemma == "prED"
    assert morph.analyze("upEDate")[0].lemma == "upED"


@needs_data
@pytest.mark.parametrize("pada, lemma, case, gender, suffix", [
    ("guhyatamam", "guhyatama", "nom", "n", "tama"),
    ("durlaBataram", "durlaBatara", "nom", "n", "tara"),
    ("aDikataram", "aDikatara", "nom", "n", "tara"),
    ("AScaryavat", "AScaryavat", "nom", "n", "vat"),
    ("AScaryavAn", "AScaryavat", "nom", "m", "vat"),
    ("avivekitA", "avivekitA", "nom", "f", "tA"),
    ("suvarRamayI", "suvarRamaya", "nom", "f", "maya"),
])
def test_secondary_derivatives(morph, pada, lemma, case, gender, suffix):
    from sktwords.morph import Derived
    a = _first(morph, pada, lemma=lemma, case=case, gender=gender)
    assert a.pos == "nominal" and isinstance(a.raw, Derived) and a.raw.piece == suffix


@needs_data
def test_adverbs_in_tas_and_sas(morph):
    a = morph.analyze("Darmatas")[0]
    assert (a.pos, a.lemma) == ("indeclinable", "Darmatas")
    assert morph.analyze("qzqzqtas") == []


@needs_data
@pytest.mark.parametrize("pada, lemma, prefixes, root, pos", [
    ("alaMkaroti", "alaMkf", ("alam",), "kf", "verb"),
    ("alaMcakAra", "alaMkf", ("alam",), "kf", "verb"),
    ("namaskftya", "namaskf", ("namas",), "kf", "absolutive"),
    ("svIkftya", "svIkf", ("svI",), "kf", "absolutive"),
    ("svIkaroti", "svIkf", ("svI",), "kf", "verb"),
    ("AvirBavati", "AvirBU", ("Avis",), "BU", "verb"),
    ("AvirBUtas", "AvirBU", ("Avis",), "BU", "participle"),
    ("prAdurBUtas", "prAdurBU", ("prAdus",), "BU", "participle"),
    ("tirodaDe", "tiroDA", ("tiras",), "DA", "verb"),
    ("antardaDe", "antarDA", ("antar",), "DA", "verb"),
    ("BasmIBavati", "BasmIBU", ("BasmI",), "BU", "verb"),
    ("stamBIBUtas", "stamBIBU", ("stamBI",), "BU", "participle"),
    ("astaMgacCati", "astaMgam", ("astam",), "gam", "verb"),
    ("sAkzAtkftya", "sAkzAtkf", ("sAkzAt",), "kf", "absolutive"),
    ("satkftya", "satkf", ("sat",), "kf", "absolutive"),
])
def test_gati_and_cvi_verbs(morph, pada, lemma, prefixes, root, pos):
    a = _first(morph, pada, lemma=lemma)
    assert (a.prefixes, a.root, a.pos) == (prefixes, root, pos)


@needs_data
@pytest.mark.parametrize("pada, lemma, base", [
    ("putrIyati", "putrIy", "putra"), ("namasyati", "namasy", "namas"),
    ("SabdAyate", "SabdAy", "Sabda"),
])
def test_denominatives(morph, pada, lemma, base):
    a = _first(morph, pada, lemma=lemma)
    assert a.pos == "verb" and a.secondary == ("denominative",) and a.raw.base == base


@needs_data
def test_gender_hint():
    hint = {"jala": {"n"}, "suKa": {"n"}, "deva": {"m"}}.get
    with_hint, plain = Morph(gender_hint=lambda s: hint(s) or set()), Morph()
    for pada in ("jalena", "suKena", "jalam"):
        a = with_hint.analyze(pada)[0]
        assert a.gender == "n", (pada, a.label_en)
        assert all(r.gender != "m" for r in with_hint.analyze(pada) if r.lemma == a.lemma)
    assert plain.analyze("jalena")[0].gender == "m"           # without the hint: the kosha's
    assert with_hint.analyze("devena")[0].gender == "m"
    # an adjective (all three genders) or an unknown stem changes nothing
    every = Morph(gender_hint=lambda s: {"m", "f", "n"})
    assert [a.label_en for a in every.analyze("jalena")] == \
        [a.label_en for a in plain.analyze("jalena")]


@pytest.mark.parametrize("prefixes, root, lemma", [
    (("alam",), "kf", "alaMkf"), (("namas",), "kf", "namaskf"), (("Avis",), "BU", "AvirBU"),
    (("Avis",), "kf", "Avizkf"), (("prAdus",), "BU", "prAdurBU"), (("tiras",), "DA", "tiroDA"),
    (("antar",), "DA", "antarDA"), (("sat",), "kf", "satkf"), (("sAkzAt",), "BU", "sAkzAdBU"),
    (("astam",), "gam", "astaMgam"), (("svI",), "kf", "svIkf"), (("pra",), "eD", "prED"),
    (("upa",), "eD", "upED"), (("upa", "sam"), "gam", "upasaMgam"),
])
def test_join_prefixes_with_gati_and_edh(prefixes, root, lemma):
    assert join_prefixes(prefixes, root) == lemma


def test_peel_gati_and_cvi():
    from sktwords.morph import peel_cvi, peel_gati
    assert ("alam", "karoti") in peel_gati("alaNkaroti")
    assert ("tiras", "daDe") in peel_gati("tirodaDe")
    assert ("Avis", "Bavati") in peel_gati("AvirBavati")
    assert peel_gati("gacCati") == []
    assert ("svI", "karoti") in peel_cvi("svIkaroti")


# --------------------------------------------------------------------------- #
# Gaps found by the splitter and the acceptance run
# --------------------------------------------------------------------------- #

@needs_data
@pytest.mark.parametrize("pada", ["om", "oM", "AUM"])
def test_om_is_an_indeclinable(morph, pada):
    assert morph.is_pada(pada)
    assert (morph.analyze(pada)[0].pos, morph.analyze(pada)[0].lemma) == ("indeclinable", "om")


@needs_data
@pytest.mark.parametrize("pada, lemma", [
    ("nijam", "nija"),          # "own": the kosha has only a vocative of nij
    ("vipras", "vipra"),        # the kosha has viprA only
    ("krimis", "krimi"),
    ("kvApi", "kvApi"),         # an indeclinable the corpus uses as one word
])
def test_corpus_stems_the_kosha_lacks(morph, pada, lemma):
    assert _first(morph, pada, lemma=lemma)


@needs_data
@pytest.mark.parametrize("stem, lemma", [
    ("nija", "nija"), ("vipra", "vipra"), ("paYca", "paYcan"), ("sapta", "saptan"),
])
def test_corpus_stems_are_compound_members(morph, stem, lemma):
    assert morph.is_stem(stem)
    assert any(a.lemma == lemma for a in morph.stem_analyses(stem))


@needs_data
@pytest.mark.parametrize("typed, kosha", [
    ("saNgrAma", "saMgrAma"),   # class nasal for the kosha's anusvara
    ("sanniBa", "saMniBa"),
    ("oNkAra", "oMkAra"),
    ("patra", "pattra"),        # single t for the kosha's tt
])
def test_spelling_variants_of_stems(morph, typed, kosha):
    # is_stem takes the kosha's spelling only; the splitter tries the variants itself
    assert morph.is_stem(kosha)
    assert any(a.lemma == kosha for a in morph.stem_analyses(typed))


@needs_data
def test_spelling_variants_of_words(morph):
    assert any(a.lemma == "pattra" for a in morph.analyze("patram"))
    assert any(a.lemma == "sattva" for a in morph.analyze("satvAs"))


def test_spelling_variants():
    from sktwords.morph import spelling_variants
    assert "saMgrAma" in spelling_variants("saNgrAma")
    assert "saNgrAma" in spelling_variants("saMgrAma")
    assert "pattra" in spelling_variants("patra")
    assert "satva" in spelling_variants("sattva")
    assert spelling_variants("deva") == ()


@needs_data
@pytest.mark.parametrize("pada, lemma, prefixes", [
    ("samparivArya", "saMparivf", ("sam", "pari")),     # two preverbs, causative
    ("samAtizWet", "samAsTA", ("sam", "A")),
    ("sampfcCeTAs", "saMpracC", ("sam",)),              # middle after sam (A. 1.3.29)
    ("prAdurAsIt", "prAduras", ("prAdus",)),            # gati before the augment
])
def test_prefixed_verbs_the_kosha_lacks(morph, pada, lemma, prefixes):
    assert morph.is_pada(pada, derive=True)
    a = _first(morph, pada, lemma=lemma)
    assert a.prefixes == prefixes


@needs_data
@pytest.mark.parametrize("pada, root, pada_type", [
    ("yuDyet", "yuD", "P"),          # yudh is ātmanepada
    ("paSyasva", "dfS", "A"),        # dṛś is parasmaipada
    ("akampat", "kamp", "P"),
])
def test_epic_voice(morph, pada, root, pada_type):
    from sktwords.morph import EPIC_VOICE
    assert morph.is_pada(pada, derive=True)
    a = _first(morph, pada, root=root)
    assert a.pada_type == pada_type and a.label_en.endswith(EPIC_VOICE)
    regular = morph.analyze("yuDyeta")[0]
    assert a.score < regular.score and EPIC_VOICE not in regular.label_en


@needs_data
def test_epic_voice_is_not_offered_beside_another_reading(morph):
    from sktwords.morph import EPIC_VOICE
    for pada in ("vane", "devas", "gacCati"):
        assert not any(EPIC_VOICE in a.label_en for a in morph.analyze(pada)), pada


@needs_data
@pytest.mark.parametrize("pada", ["dadAti", "asti", "iti", "eva"])
def test_no_noun_readings_for_verbs_and_particles(morph, pada):
    assert not any(a.pos == "nominal" for a in morph.analyze(pada))
    assert any(a.pos == "nominal" for a in morph.analyze(pada, full=True)) or pada == "asti"


@needs_data
def test_pronoun_form_is_not_a_noun(morph):
    assert [a.lemma for a in morph.analyze("aham")] == ["asmad"]
    assert not morph.is_stem("dadAti")
    assert not any(a.stem for a in morph.stem_analyses("iti"))


@needs_data
@pytest.mark.parametrize("pada, lemma", [("kara", "kara"), ("Bava", "Bava"), ("jaya", "jaya"),
                                         ("agre", "agra")])
def test_real_homographs_stay(morph, pada, lemma):
    assert any(a.pos == "nominal" and a.lemma == lemma for a in morph.analyze(pada))


@needs_data
@pytest.mark.parametrize("pada, lemma, case, number", [
    ("aprAptitvAt", "aprAptitva", "abl", "sg"),      # a- + noun + tva
    ("aSaktitvena", "aSaktitva", "ins", "sg"),
    ("nityatvAni", "nityatva", "nom", "pl"),
    ("devaputratvAt", "devaputratva", "abl", "sg"),  # a compound of two stems + tva
    ("avivekitayA", "avivekitA", "ins", "sg"),
    ("anityatAyAm", "anityatA", "loc", "sg"),
    ("guhyatamezu", "guhyatama", "loc", "pl"),
    ("budDimatAm", "budDimat", "gen", "pl"),
])
def test_secondary_derivatives_in_every_case(morph, pada, lemma, case, number):
    assert morph.is_pada(pada, derive=True)
    assert _first(morph, pada, lemma=lemma, case=case, number=number)


@needs_data
def test_secondary_derivative_of_an_indeclinable(morph):
    from sktwords.morph import Derived
    a = _first(morph, "muDAtvAt", lemma="muDAtva", case="abl")    # the final -A stays
    assert isinstance(a.raw, Derived) and a.raw.base == "muDA"


@needs_data
def test_failed_fallbacks_are_cheap(morph):
    import time
    junk = ["qzqzqtvAt", "kKgGtayA", "zzzzvatA", "xyzwtamena", "aqqqqtvam"]
    for w in junk:
        assert morph.analyze(w) == []
    fresh = Morph()
    fresh.analyze("devas")
    start = time.perf_counter()
    for w in junk * 20:
        fresh._taddhita(w)
    assert (time.perf_counter() - start) / 100 < 0.005


@needs_data
@pytest.mark.parametrize("pada, noun, root", [
    ("yudDam", "yudDa", "yuD"), ("hitam", "hita", "DA"), ("jIvitam", "jIvita", "jIv"),
    ("BUtAni", "BUta", "BU"), ("vfttam", "vftta", "vft"),
])
def test_lexicalised_participles(morph, pada, noun, root):
    found = morph.analyze(pada)
    assert (found[0].pos, found[0].lemma) == ("nominal", noun)
    assert any(a.pos == "participle" and a.root == root for a in found)


@needs_data
def test_the_commoner_use_of_a_participle_comes_first(morph):
    found = morph.analyze("matam", full=True)
    assert found[0].pos == "participle" and found[0].root == "man"
    assert any(a.pos == "nominal" and a.lemma == "mata" for a in found)
    assert morph.analyze("gatam")[0].root == "gam"


@needs_data
def test_lexicalised_stems_are_members(morph):
    assert morph.stem_analyses("yudDa")[0].lemma == "yudDa"
    assert any(a.root == "yuD" for a in morph.stem_analyses("yudDa"))
