"""The countries of the market snapshot: code, name, currency and capital."""

_ROWS = """AE|United Arab Emirates|AED|Abu Dhabi
AR|Argentina|ARS|Buenos Aires
AU|Australia|AUD|Canberra
AT|Austria|EUR|Vienna
BD|Bangladesh|BDT|Dhaka
BE|Belgium|EUR|Brussels
BR|Brazil|BRL|Brasília
CA|Canada|CAD|Ottawa
CH|Switzerland|CHF|Bern
CL|Chile|CLP|Santiago
CN|China|CNY|Beijing
CO|Colombia|COP|Bogotá
CZ|Czechia|CZK|Prague
DE|Germany|EUR|Berlin
DK|Denmark|DKK|Copenhagen
EG|Egypt|EGP|Cairo
ES|Spain|EUR|Madrid
FI|Finland|EUR|Helsinki
FR|France|EUR|Paris
GB|United Kingdom|GBP|London
GR|Greece|EUR|Athens
ID|Indonesia|IDR|Jakarta
IE|Ireland|EUR|Dublin
IN|India|INR|New Delhi
IT|Italy|EUR|Rome
JP|Japan|JPY|Tokyo
KE|Kenya|KES|Nairobi
KR|South Korea|KRW|Seoul
KW|Kuwait|KWD|Kuwait City
MA|Morocco|MAD|Rabat
MX|Mexico|MXN|Mexico City
MY|Malaysia|MYR|Kuala Lumpur
NG|Nigeria|NGN|Abuja
NL|Netherlands|EUR|Amsterdam
NO|Norway|NOK|Oslo
NZ|New Zealand|NZD|Wellington
OM|Oman|OMR|Muscat
PH|Philippines|PHP|Manila
PK|Pakistan|PKR|Islamabad
PL|Poland|PLN|Warsaw
PT|Portugal|EUR|Lisbon
QA|Qatar|QAR|Doha
SA|Saudi Arabia|SAR|Riyadh
SE|Sweden|SEK|Stockholm
SG|Singapore|SGD|Singapore
TH|Thailand|THB|Bangkok
TR|Türkiye|TRY|Ankara
US|United States|USD|Washington
VN|Vietnam|VND|Hanoi
ZA|South Africa|ZAR|Pretoria"""

COUNTRIES = {code: {"code": code, "name": name, "currency": currency, "capital": capital}
             for code, name, currency, capital in (line.split("|") for line in _ROWS.splitlines())}  # fmt: skip
