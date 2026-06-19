# Obvestila za Nepremičnine.net prek ntfy

Projekt vsakih 30 minut preveri 12 nastavljenih iskanj in pošlje obvestilo v aplikacijo ntfy. Ob prvem zagonu samo shrani trenutno vidne oglase, zato telefon ni preplavljen s starimi objavami.

## 1. Priprava ntfy na iPhonu

1. Namesti aplikacijo **ntfy** iz App Store.
2. Izberi **Subscribe to topic**.
3. Ustvari dolgo, težko uganljivo ime, na primer `nep-7f3a...` (vsaj 25 naključnih znakov).
4. Isto ime boš vnesel v GitHub kot skrivnost `NTFY_TOPIC`.

Tema na javnem strežniku ntfy.sh ni zasebna samo zato, ker poznaš njeno ime. Zato uporabi dolgo naključno ime in ga ne objavljaj v kodi ali sporočilih.

## 2. Ustvari GitHub repozitorij

1. Prijavi se v GitHub in izberi **New repository**.
2. Ime naj bo na primer `nepremicnine-obvestila`.
3. Priporočena nastavitev je **Public**, ker imajo javni repozitoriji ugodnejšo uporabo GitHub Actions. V kodi ni imena ntfy teme; ta je shranjena kot skrivnost.
4. Naloži vse datoteke iz te mape, vključno s skrito mapo `.github`.

Če želiš zasebni repozitorij, preverjanje raje spremeni na enkrat na uro, da zmanjšaš porabo brezplačnih minut.

## 3. Dodaj skrivnost za ntfy

V repozitoriju odpri:

**Settings → Secrets and variables → Actions → New repository secret**

- Name: `NTFY_TOPIC`
- Secret: tvoje dolgo ime teme iz aplikacije ntfy

`NTFY_TOKEN` ni potreben pri običajni temi na ntfy.sh. Uporabi ga samo, če pozneje nastaviš zaščiteno temo ali lasten ntfy strežnik.

## 4. Omogoči in prvič zaženi

1. Odpri zavihek **Actions**.
2. Po potrebi potrdi **I understand my workflows, go ahead and enable them**.
3. Izberi **Preveri nove nepremičnine**.
4. Izberi **Run workflow → Run workflow**.
5. Prvi uspešen zagon bo v `state.json` evidentiral obstoječe oglase brez pošiljanja obvestil.

Po prvem zagonu se bo preverjanje izvajalo približno vsake pol ure. GitHub lahko načrtovani zagon ob večji obremenitvi za nekaj minut zamakne. Pri javnem repozitoriju se lahko urnik po 60 dneh brez aktivnosti samodejno ustavi; običajne posodobitve `state.json` štejejo kot aktivnost, vseeno pa ob daljšem mirovanju preveri zavihek **Actions**.

## Preizkus obvestil

Ko je prvi zagon uspešen, lahko dostavo ntfy preveriš na iPhonu ali z ročnim HTTP-sporočilom. Crawler sam ne pošilja testnega obvestila, da ne razkrije teme in ne ustvarja lažnih oglasov.

## Spreminjanje intervala

Urnik je v `.github/workflows/crawler.yml`:

```yaml
- cron: "7,37 * * * *"
```

To pomeni dvakrat na uro, približno ob 7. in 37. minuti. Za enkrat na uro uporabi:

```yaml
- cron: "17 * * * *"
```

## Pomembno

- Program med posameznimi iskanji počaka 2–5 sekund.
- Če katero iskanje ne uspe, stanja ne spremeni; tako ne izgubi novega oglasa.
- Isti oglas, najden prek več filtrov, sproži samo eno obvestilo.
- Spremembe strani Nepremičnine.net lahko v prihodnosti zahtevajo prilagoditev prepoznavanja oglasov.
- Uporabljaj zmeren interval ter upoštevaj pogoje uporabe in pravila portala.
