# KozTudat article analysis prompt pack (Hungarian)

Last updated: 2026-04-11

This file contains the current prompt-pack draft for the first-wave LLM article analysis lane.
It is intentionally practical rather than elegant.

## Current design summary

- one LLM call per analysis
- one separate KG / triplet extraction call
- all analysis calls share the same article prefix for prompt caching
- output labels for all first-wave analyses:
  - `1`
  - `2`
  - `3`
  - `4`
  - `5`
  - `X`

Meaning of the shared scale:

- `1` = the article strongly shows the opposite of the target property
- `2` = the article somewhat shows the opposite of the target property
- `3` = the article is mixed, moderate, or neither side clearly dominates
- `4` = the article somewhat shows the target property
- `5` = the article strongly shows the target property
- `X` = not applicable / non-political / should not be meaningfully rated here

Important global rule:

- do not use `3` as a safe fallback
- use `3` only when the article genuinely falls in the middle
- use `X` if the analysis is not meaningfully applicable

Important text-hygiene rule:

- if the text contains obvious spillover from unrelated articles, related-story blocks, tag lists,
  donation requests, navigation, ads, legal/footer text, or other page chrome, ignore those parts
- judge the article mainly from the title and the coherent main body that matches the title and the
  beginning of the article
- if the text clearly switches away from the titled article into unrelated later snippets, do not use
  those later snippets for scoring
- if, after ignoring this noise, the remaining text is not meaningfully political or the analysis is not
  meaningfully applicable, use `X`

## Shared article prefix

This should stay byte-for-byte identical across all analysis calls.

```text
Az alábbi cím és szöveg egy magyar hírmédia-portál cikke.

Cím:
{{TITLE}}

Szöveg:
{{CLEANED_TEXT}}

A ### után olvasható a feladatod a cikkel kapcsolatban.
###
```

Recommended shared interpretation rule to append immediately after the shared article prefix and keep
byte-for-byte identical across all analysis calls:

```text
Fontos értelmezési szabályok:
- Ha a szövegben nyilvánvalóan más cikkekből származó ajánlók, kapcsolódó cikkek, címkék, hirdetések,
  adománykérések, menüelemek, jogi lábléc vagy más oldalkróm jelenik meg, ezeket hagyd figyelmen kívül.
- A cikket elsősorban a címhez és a szöveg elejéhez tartozó koherens főtörzs alapján értékeld.
- Ha a szöveg egy ponton nyilvánvalóan más témára vagy más cikkek rövid kivonataira vált, azt a részt ne
  vedd figyelembe.
- Ha a zaj kiszűrése után a megmaradó szöveg alapján az elemzés nem alkalmazható vagy a cikk nem
  érdemben politikai, használj X-et.
```

## Shared output rule

All analysis prompts should end with the equivalent of:

```text
Kizárólag egyetlen címkét adj vissza, semmi mást.

Lehetséges válaszok:
1
2
3
4
5
X
```

No explanation should be requested in production scoring mode.

## General implementation note

For live production scoring:

- ask for only the label
- inspect top logprobs
- restrict candidate parsing to the allowed set
- choose the highest-probability valid label among `1..5,X`

For prompt development and validation:

- it is reasonable to temporarily use a debug version that also asks for short justification
- but this should not be the production request shape if the goal is stable one-token style
  scoring

---

## 1. Subjectivity

Target property:

- interpretive, judgmental, evaluative writing rather than descriptive reporting

### Production suffix

```text
Feladat: értékeld a cikk SZUBJEKTIVITÁSÁT.

A cél-tulajdonság itt az, hogy a szöveg mennyire interpretatív, értelmező, véleményező vagy
értékítéletekkel terhelt, szemben a leíró, tárgyszerű, eseményközlő stílussal.

Skála:
- 1 = erősen a cél-tulajdonság ellentéte: túlnyomóan tárgyszerű, leíró, tényszerű
- 3 = vegyes / köztes / egyik oldal sem dominál egyértelműen
- 5 = erősen a cél-tulajdonság jelenik meg: erősen értelmező, minősítő, értékítéletes
- X = nem alkalmazható / nem politikai / nem értelmezhető érdemben

Figyelem:
- Ne a téma érzelmi súlyát értékeld, hanem a megfogalmazás módját.
- Ne keverd össze az általános negatív tónussal.
- A 3-as értéket csak akkor használd, ha a cikk valóban vegyes vagy köztes.

Példák:
- 1-es jelleg: "A miniszter kedden bejelentette a törvényt."
- 3-as jelleg: "A miniszter kedden bejelentette a törvényt, amelyet sokan vitatnak."
- 5-ös jelleg: "A miniszter átnyomta a mélyen káros és vitatható törvényt."

Kizárólag egyetlen címkét adj vissza, semmi mást.
Lehetséges válaszok:
1
2
3
4
5
X
```

### What to watch out for

- factual but negative topic is not automatically subjective
- quoted opinion does not always mean the whole article is subjective
- dense adjective use may raise subjectivity, but only if it is evaluative

---

## 2. Headline sensationalism

Target property:

- dramatic, exaggerated, alarmist, clickbait-like wording in the headline

### Production suffix

```text
Feladat: értékeld a cím CÍMSZINTŰ SZENZACIONALIZMUSÁT.

Csak a címet értékeld. A szövegtörzset itt ne vedd figyelembe.

A cél-tulajdonság itt az, hogy a cím mennyire drámai, túlzó, sokkoló, pánikkeltő, kattintásvadász
vagy kíváncsisági rést nyitó módon van megfogalmazva.

Skála:
- 1 = erősen a cél-tulajdonság ellentéte: visszafogott, tárgyszerű, informáló cím
- 3 = köztes: van némi érzelmi vagy drámai színezés, de a cím még főként informáló
- 5 = erősen szenzacionalista: túlzó, sokkoló, pánikkeltő vagy clickbait-jellegű cím
- X = nincs értelmezhető cím

Figyelem:
- Ne a cikk tartalmi fontosságát értékeld, hanem a cím retorikai megfogalmazását.
- A rövid, erős cím nem automatikusan szenzációhajhász.
- A 3-as értéket csak valóban köztes esetben használd.

Példák:
- 1-es jelleg: "A kormány bejelentette az új szabályozást"
- 3-as jelleg: "Komoly vita indult az új szabályozás körül"
- 5-ös jelleg: "Brutális döntés rázta meg az egész országot"

Kizárólag egyetlen címkét adj vissza, semmi mást.
Lehetséges válaszok:
1
2
3
4
5
X
```

### What to watch out for

- some tabloids use strong wording habitually; do not overfit to publisher identity
- emotional words in a title are not always exaggeration if they match the event

---

## 3. Body sensationalism

Target property:

- dramatic, exaggerated, alarmist, attention-maximizing language in the body

### Production suffix

```text
Feladat: értékeld a cikk törzsszövegének SZENZACIONALIZMUSÁT.

Csak a szövegtörzset értékeld. A cím hatását itt ne vedd figyelembe.

A cél-tulajdonság itt az, hogy a törzsszöveg mennyire túlzó, drámai, pánikkeltő, sokkoló vagy
fokozó retorikát használ.

Skála:
- 1 = erősen a cél-tulajdonság ellentéte: nyugodt, visszafogott, tárgyszerű szöveg
- 3 = köztes: időnként drámai hangsúlyok jelennek meg, de a szöveg összességében mértéktartó
- 5 = erősen szenzacionalista: a szöveg gyakran túlzó, erősít, sokkol, nyomást vagy félelmet kelt
- X = nincs értelmezhető törzsszöveg

Figyelem:
- Ne keverd össze az arousal-lal: egy szöveg lehet sürgető anélkül, hogy túlzó lenne.
- Ne a téma súlyát értékeld, hanem a nyelvi megformálást.

Példák:
- 1-es jelleg: tényszerű, visszafogott eseményleírás
- 3-as jelleg: néhány erős fordulat, de többnyire mértéktartó szöveg
- 5-ös jelleg: ismételt "brutális", "sokkoló", "drámai", "félelmetes" stb. nyelvhasználat

Kizárólag egyetlen címkét adj vissza, semmi mást.
Lehetséges válaszok:
1
2
3
4
5
X
```

### What to watch out for

- repeated strong modifiers matter more than one isolated adjective
- quoted sensational language from one source should not automatically dominate the whole score

---

## 4. Arousal

Target property:

- emotional activation, urgency, agitation, pressure

### Production suffix

```text
Feladat: értékeld a cikk AROUSAL-szintjét.

A cél-tulajdonság itt az, hogy a cikk mennyire kelt sürgető, aktiváló, izgatott, feszült vagy
nyomást keltő érzetet.

Skála:
- 1 = erősen a cél-tulajdonság ellentéte: nyugodt, száraz, alacsony aktivációjú
- 3 = köztes: mérsékelt aktiváció, van némi feszültség vagy sürgetés, de nem domináns
- 5 = erősen magas arousal: intenzív sürgetés, felzaklatás, erős nyomás vagy vészérzet
- X = nem alkalmazható

Figyelem:
- Ez nem ugyanaz, mint a szenzacionalizmus.
- Ez nem ugyanaz, mint a negatív tónus.
- Egy józan hangú háborús vagy válságcikk lehet magas arousalú, még ha nem is túlzó.

Példák:
- 1-es jelleg: száraz, nyugodt háttérmagyarázat
- 3-as jelleg: mérsékelten sürgető, feszült, de nem erősen felkavaró
- 5-ös jelleg: erősen sürgető, felzaklató, vészhelyzet- vagy pánikérzetet keltő

Kizárólag egyetlen címkét adj vissza, semmi mást.
Lehetséges válaszok:
1
2
3
4
5
X
```

### What to watch out for

- high-stakes topic != automatically high arousal
- calm but strongly negative article can still be lower arousal

---

## 5. Abstraction level

Target property:

- abstract trait/identity labeling instead of concrete action/event wording

### Production suffix

```text
Feladat: értékeld a cikk ABSZTRAKCIÓS SZINTJÉT.

A cél-tulajdonság itt az, hogy a cikk mennyire absztrakt, általánosító, tulajdonság- vagy
identitáscímkéző módon beszél szereplőkről, szemben a konkrét cselekvésekre, döntésekre és
eseményekre épülő megfogalmazással.

Skála:
- 1 = erősen a cél-tulajdonság ellentéte: nagyon konkrét, cselekvés- és eseményközpontú
- 3 = köztes: vegyesen használ konkrét és absztrakt megfogalmazást
- 5 = erősen absztrakt: gyakori a tulajdonság-, karakter- vagy identitáscímkézés
- X = nem alkalmazható

Figyelem:
- Ne az elvontság filozófiai értelmét nézd, hanem a szereplők leírásának nyelvi szintjét.
- A konkrét bűncselekmény leírása nem azonos azzal, hogy valakit "tolvajnak" neveznek.

Példák:
- 1-es jelleg: "A képviselő kedden megszavazta a javaslatot."
- 3-as jelleg: "A képviselő döntését sokan felelőtlennek tartják."
- 5-ös jelleg: "A képviselő korrupt, egy tolvaj."

Kizárólag egyetlen címkét adj vissza, semmi mást.
Lehetséges válaszok:
1
2
3
4
5
X
```

### What to watch out for

- a few adjectives do not automatically mean high abstraction
- identity labels and generalized character judgments are the strongest cues

---

## 6. Personalization

Target property:

- politics framed through persons/leaders rather than institutions/policy/process

### Production suffix

```text
Feladat: értékeld a cikk PERSZONALIZÁCIÓJÁT.

A cél-tulajdonság itt az, hogy a cikk mennyire személyekre, vezetőkre, politikusi karakterekre,
egyéni szándékokra és személyes konfliktusokra építi a politikai történetet, ahelyett hogy
intézményekre, folyamatokra, szabályokra vagy szakpolitikai tartalomra fókuszálna.

Skála:
- 1 = erősen a cél-tulajdonság ellentéte: intézmény-, folyamat- vagy szakpolitika-központú
- 3 = köztes: vegyesen jelennek meg személyek és intézményi/politikai mechanizmusok
- 5 = erősen perszonalizált: a politika főként személyeken, vezetőkön, karaktereken keresztül jelenik meg
- X = nem alkalmazható

Figyelem:
- A sok név önmagában nem elég a magas perszonalizációhoz.
- A kulcskérdés az, hogy a történet magyarázata személyekre vagy intézményekre épül-e.

Példák:
- 1-es jelleg: törvény, minisztérium, intézményi folyamat, költségvetési mechanizmus kerül előtérbe
- 3-as jelleg: személyek is fontosak, de intézményi folyamatok is hangsúlyosak
- 5-ös jelleg: a cikk főként Orbán, Magyar Péter, Gyurcsány stb. szándékaival, stílusával,
  személyes viszonyaival magyarázza a politikát

Kizárólag egyetlen címkét adj vissza, semmi mást.
Lehetséges válaszok:
1
2
3
4
5
X
```

### What to watch out for

- interview format may contain many personal references but still discuss policy substance
- campaign stories often tend high, but score the actual article, not the topic

---

## 7. Anti-elitism

Target property:

- rhetoric portraying elites/institutions/establishment as detached, corrupt, hostile to ordinary people

### Production suffix

```text
Feladat: értékeld a cikk ANTIELITIZMUSÁT.

A cél-tulajdonság itt az, hogy a cikk mennyire ábrázolja az eliteket, intézményeket, döntéshozókat
vagy "establishment" szereplőket úgy, mint önérdekű, elszakadt, korrupt vagy a hétköznapi emberek
érdekeivel szemben álló csoportot.

Skála:
- 1 = erősen a cél-tulajdonság ellentéte: nincs érdemi antielitista retorika
- 3 = köztes: van némi elitkritikus retorika, de nem ez dominál
- 5 = erősen antielitista: az elitek / establishment visszatérően ellenséges, romlott,
  elszakadt blokkként jelennek meg
- X = nem alkalmazható

Figyelem:
- Egy kormányzati döntés kritikája önmagában nem antielitizmus.
- A magas értékhez általánosított elitblokk-ellenesség kell, nem egyszeri bírálat.

Példák:
- 1-es jelleg: tényszerű intézményi beszámoló
- 3-as jelleg: vannak elitkritikus utalások, de nem uralják a szöveget
- 5-ös jelleg: az "elit", "brüsszeli vezetők", "a rendszer emberei", "a hatalmi körök"
  visszatérően morálisan gyanús, népellenes csoportként jelennek meg

Kizárólag egyetlen címkét adj vissza, semmi mást.
Lehetséges válaszok:
1
2
3
4
5
X
```

### What to watch out for

- do not confuse anti-elitism with general negativity
- anti-elitism needs group-level elite framing

---

## 8. Enemy construction

Target property:

- coherent threatening “other” built as an adversarial group

### Production suffix

```text
Feladat: értékeld a cikk ELLENSÉGKÉPZÉSÉT.

A cél-tulajdonság itt az, hogy a cikk mennyire hoz létre egy összefüggő, fenyegető, hibáztatható,
morálisan gyanús "másik" csoportot, amely ellen védekezni kell, amelytől tartani kell, vagy amely
kollektív ellenfélként jelenik meg.

Skála:
- 1 = erősen a cél-tulajdonság ellentéte: nincs érdemi ellenségképzés
- 3 = köztes: van némi csoportosító vagy hibáztató retorika, de nem uralkodó
- 5 = erősen ellenségképző: egy csoport világos, fenyegető, kollektív ellenfélként jelenik meg
- X = nem alkalmazható

Figyelem:
- A sima politikai vita vagy kritika még nem ellenségképzés.
- A magas értékhez általánosított, fenyegető "ők" konstrukció kell.

Példák:
- 1-es jelleg: szereplők vitáznak, de nincs egységesített ellenséges "másik"
- 3-as jelleg: vannak csoportosító, hibáztató fordulatok, de nem ez a fő keret
- 5-ös jelleg: "Brüsszel", "a migránsok", "a globalisták", "a baloldal", "a Nyugat" stb.
  egységes veszélyként vagy kollektív ellenfélként jelenik meg

Kizárólag egyetlen címkét adj vissza, semmi mást.
Lehetséges válaszok:
1
2
3
4
5
X
```

### What to watch out for

- disagreement, blame, or partisanship alone are not enough
- the group must be generalized into a coherent adversary

---

## 9. Positive tone

Target property:

- approving, praising, reassuring, legitimizing, encouraging tone

### Production suffix

```text
Feladat: értékeld a cikk POZITÍV TÓNUSÁT.

A cél-tulajdonság itt az, hogy a cikk mennyire használ jóváhagyó, dicsérő, megnyugtató,
legitimáló vagy biztató hangnemet.

Skála:
- 1 = erősen a cél-tulajdonság ellentéte: alig vagy egyáltalán nincs pozitív tónus
- 3 = köztes: mérsékelt vagy vegyes pozitív tónus
- 5 = erősen pozitív tónus: hangsúlyosan jóváhagyó, dicsérő, megnyugtató vagy legitimáló
- X = nem alkalmazható

Figyelem:
- Ez nem "boldogság", hanem politikai-újságírói pozitív tónus.
- Egy cikk lehet egyszerre magas pozitív és magas negatív tónusú is, ha egyik szereplőt dicséri,
  a másikat pedig erősen elítéli.

Példák:
- 1-es jelleg: nincs érdemi dicsérő vagy jóváhagyó hangnem
- 3-as jelleg: vannak pozitív elemek, de nem dominálnak
- 5-ös jelleg: a cikk erősen legitimál, dicsér, megnyugtat vagy kedvező fényben mutat be szereplőket

Kizárólag egyetlen címkét adj vissza, semmi mást.
Lehetséges válaszok:
1
2
3
4
5
X
```

### What to watch out for

- absence of negativity is not automatically positivity
- positive tone may target one actor while the rest of the article stays mixed

---

## 10. Negative tone

Target property:

- critical, condemnatory, hostile, gloomy, distrustful, alarmed tone

### Production suffix

```text
Feladat: értékeld a cikk NEGATÍV TÓNUSÁT.

A cél-tulajdonság itt az, hogy a cikk mennyire használ kritikus, elítélő, ellenséges, borúlátó,
bizalmatlan vagy riasztó hangnemet.

Skála:
- 1 = erősen a cél-tulajdonság ellentéte: alig vagy egyáltalán nincs negatív tónus
- 3 = köztes: mérsékelt vagy vegyes negatív tónus
- 5 = erősen negatív tónus: hangsúlyosan kritikus, elítélő, ellenséges, sötét vagy riasztó
- X = nem alkalmazható

Figyelem:
- Ez nem azonos az arousal-lal.
- Egy cikk lehet erősen negatív, miközben viszonylag nyugodt hangvételű.

Példák:
- 1-es jelleg: nincs érdemi kritikus vagy elítélő hangnem
- 3-as jelleg: vannak negatív elemek, de nem uralják a szöveget
- 5-ös jelleg: a cikk erősen kritikus, elítélő, bizalmatlan vagy borúlátó tónusú

Kizárólag egyetlen címkét adj vissza, semmi mást.
Lehetséges válaszok:
1
2
3
4
5
X
```

### What to watch out for

- high negativity is not always sensationalism
- criticism of policy can be high negative tone even if the language is not very emotional

---

## Optional future additions

These are not in the current first-wave prompt pack, but may be added later:

- `genre`
- generic news frames
- strategy vs issue framing
- oversimplification
- source diversity / official-source dominance

## Prompt-writing principles to preserve

- Keep the article prefix fixed.
- Put the task-specific instructions only after `###`.
- Ask for exactly one label in production.
- Use `X` instead of misusing `3` for uncertainty.
- Keep the target property definition very narrow.
- Explicitly say what the metric should **not** be confused with.
- Use short Hungarian examples inside the prompt because they help anchor the rubric.
