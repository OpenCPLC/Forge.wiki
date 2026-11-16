<!--
id: LINT
title: Lint
version: 0.5.3
author: Emilian Świtalski
status: draft
entity: OpenCPLC
address: https://github.com/OpenCPLC/Forge
created: 2026-11-14
updated: 2026-11-17
logo: opencplc.svg
subject: Jak make lint sprawdza build dla układu regułami Forge, cppcheckiem i analizatorem gcc, które reguły projekt włącza sam i jak zapisać wyjątek
keywords: lint, analiza statyczna, make lint, VRTS, przerwanie, sterta, stos, switch, enum, volatile, MISRA C, CERT C, CWE, BARR-C, cppcheck, gcc -fanalyzer, lint.yaml, Forge, OpenCPLC
-->

# Lint

`make lint` sprawdza build projektu dla układu: najpierw reguły Forge dla VRTS, stosów, wartości i nagłówków, potem cppcheck i analizator gcc.
Każde zgłoszenie podaje normy, na których opiera się jego reguła: CWE, CERT C, MISRA C albo BARR-C.
Dzięki temu w przeglądzie kodu widać znany rodzaj błędu, a nie czyjś gust.
Podstawy Forge są w [readme](https://github.com/OpenCPLC/Forge/blob/main/readme.pl.md).

## Uruchamianie

```sh
make lint
```

Lint czyta ostatni build, więc `make lint` najpierw buduje projekt.
Na Windowsie pierwsze uruchomienie bez pytania dokłada cppcheck do narzędzi Forge.
Na Linuksie cppcheck 2.17 albo nowszy musi być w `PATH`.
Zgłoszenie wygląda jak ostrzeżenie kompilatora: miejsce, reguła, opis problemu i normy.

```text
projects/app/sensor.c:42:3: heap-owner: `sensor_read` frees every block of the thread calling it [CWE-416, CERT MEM30-C]
ERR Lint checks 15/16 in 35.8s
```

Ostatnia linia liczy sprawdzenia bez zgłoszeń, tak jak `make test` liczy swoje programy.
Gdy zostaje choć jedno zgłoszenie, kod wyjścia to `1` i CI się zatrzymuje.

## Po każdym buildzie

Build dla układu wypisuje pod FLASH i RAM zużycie stosu każdego wątku.
Uruchamia też reguły Forge oparte na grafie wywołań i na plikach, ale ich zgłoszenia są tylko ostrzeżeniami i niczego nie zatrzymują.

```text
FLASH 41.7kB / 512kB (8%)
RAM 25.1kB / 192kB (13%)
STACK DBG_Loop 716B / 1024B (69%, at least)
```

Zużycie stosu to najgłębsza ścieżka wywołań od funkcji wątku plus to, co przełączenie wątku zostawia na jego stosie.
`at least` znaczy, że ścieżka woła coś przez wskaźnik albo z biblioteki, więc rzeczywista głębokość może być większa.

## Reguły Forge

| Reguła | Wykrywa | Normy |
| --- | --- | --- |
| `irq-yield` | przerwanie, które woła `let`, `delay` albo `timeout` | CWE-479, CERT SIG30-C |
| `irq-heap` | przerwanie, które sięga do sterty | CWE-364, CERT SIG30-C |
| `irq-log` | przerwanie, które pisze do bufora konsoli używanego też przez wątki | CWE-479, CERT SIG30-C |
| `irq-volatile` | zmienna bez `volatile`, którą przerwanie zapisuje, a wątek czyta | BARR-C 1.8, CERT DCL22-C, CWE-362 |
| `thread-hold` | wątek, który woła `sleep` i blokuje rdzeń | CWE-1322 |
| `heap-owner` | `heap_clear` poza funkcją wątku | CWE-416, CERT MEM30-C |
| `heap-cleared` | wątek, który bierze bloki z `heap_new` i nigdy nie woła `heap_clear` | CWE-401, CERT MEM31-C |
| `recursion` | funkcja, która woła samą siebie, wprost albo przez inne | MISRA C 17.2, CWE-674 |
| `stack-fit` | wątek, którego najgłębsza ścieżka nie mieści się w stosie | CWE-787 |
| `switch-enum` | `switch` bez `default` po otwartym enumie | CWE-478 |
| `header-object` | zmienna zdefiniowana w nagłówku | MISRA C 8.6, BARR-C 4.2 |
| `header-guard` | nagłówek bez strażnika `#ifndef`, nawet z `#pragma once` | MISRA C Dir 4.10, CERT PRE06-C |
| `extern-in-c` | `extern` w pliku `.c` | MISRA C 8.5, CERT DCL40-C |
| `own-header-first` | plik źródłowy, który nie zaczyna się od własnego nagłówka | MISRA C 8.4, BARR-C 4.3 |

Reguły VRTS i stosu czytają graf wywołań, który gcc zapisuje z `-fcallgraph-info=su` już po inliningu.
Widzą więc także wywołania pośrednie i sprawdzają kod, który naprawdę się wykonuje.
Za przerwanie Forge uznaje handler z tablicy wektorów i każdą funkcję, którą sterownik dostaje do obsługi swojego przerwania, w argumencie albo w polu, także po rzutowaniu.
Start wątku albo przerwania wewnątrz makra ukrywa argumenty, więc reguły go pomijają, a ostrzeżenie wskazuje to miejsce.

Panika kończy program, więc przerwanie, które pisze do logu przez panikę, nie łamie `irq-log`.
`irq-volatile` bierze ze źródła także funkcje, które gcc rozwinął w miejscu wywołania, więc funkcja pomocnicza liczy się w kontekście tej, która ją woła.
Gdy gcc rozwija funkcję w przerwaniu, a dla innych wywołań zostawia jej zwykłą kopię, funkcja liczy się tylko tam, gdzie graf pokazuje tę kopię.
Zapis przez pole wskaźnikowe trafia do obiektu, na który to pole wskazuje, więc samo pole nie potrzebuje `volatile`.

## Zamknięty enum

`switch` po enumie nie potrzebuje `default`, gdy enum jest zamknięty w całej aplikacji: wszędzie, gdzie trafia do niego wartość innego typu, da się udowodnić, że to jeden z jego enumeratorów.
Dowodem jest stała, sprawdzenie przed konwersją albo sprawdzenie u każdego, kto woła funkcję przekazującą wartość dalej.
Wtedy `-Wswitch` wskaże każdy enumerator, który przybędzie później, a `switch` go pominie.

```c
uint8_t raw = frame[0];
if(raw > MODE_Stop) return ERR;  // MODE_Idle = 0, MODE_Run = 1, MODE_Stop = 5
act((MODE_t)raw);                // 2, 3 i 4 nadal przechodzą, więc MODE_t jest otwarty
```

Wartość innego typu trafia do enuma przez przypisanie, rzutowanie, argument albo `return`.
Dowód zakłada, że każde wyrażenie, którego typem jest sam enum, ma już wartość jednego z jego enumeratorów.
Dlatego maszyna stanów, która przestawia własny enum, nie potrzebuje dodatkowego dowodu: `if(e < LAST) e++`, `(E_t)((e + 1) % 3)` albo powrót z ostatniego enumeratora na pierwszy.
Sam zakres niczego nie dowodzi, gdy enum ma luki, jak w przykładzie wyżej.
Arytmetyka też jest wejściem: `state++` ma dowód tylko w pętli `for` ograniczonej poniżej ostatniego enumeratora.

Surowe bajty trafiają do zmiennych i pól typu enum przez `memcpy`, funkcje z listy `load` w `lint.yaml` (np. `FLASH_Load` albo `UART_Read`), wskaźniki bajtowe i inne pola unii.
Takie zmienne i pola mają dowód, gdy dalej w tej samej funkcji jest porównanie albo gdy sam zapis podaje wartość: zero z `memset` albo pole unii, któremu przypisano wartość z dowodem.
`memcpy` z obiektu tego samego typu kopiuje wartości tego typu, a nie surowe bajty.
Obiekt statyczny ma zera wszędzie tam, dokąd nie sięga jego inicjalizator, więc enum bez enumeratora o wartości zero jest w nim otwarty.

`switch` po liczbie bez `default` to zwykłe C: wartość bez etykiety po prostu go pomija, więc `default` wymaga tam tylko reguła `switch-default`.

## Reguły, które projekt włącza sam

Te reguły są domyślnie wyłączone, każda z własnego powodu, a projekt włącza je listą `rules` w swoim `lint.yaml`:

```yaml
rules: [no-heap, stack-margin, status-used]
```

| Reguła | Sprawdza | Domyślnie wyłączona, bo |
| --- | --- | --- |
| `no-heap` | projekt nie korzysta ze sterty VRTS ani biblioteki C (MISRA C 21.3) | VRTS i biblioteki Core korzystają ze sterty |
| `stack-margin` | każdy wątek zostawia wolne 25% swojego stosu | to wymóg produktu, nie frameworku |
| `switch-enum-default` | brak `default` w `switch` po zamkniętym enumie, żeby `-Wswitch` nadal pilnował | `default` nie szkodzi, dopóki enum nie urośnie |
| `switch-default` | `default` w każdym `switch` po liczbie (MISRA C 16.4) | wartość bez etykiety, która pomija `switch`, to zwykłe C |
| `status-used` | każdy zwrócony `status_t` jest czytany (MISRA C 17.7, CERT ERR33-C, CWE-252) | Core pomija status tam, gdzie błąd niczego nie zmienia |
| `conversion` | `-Wconversion`, zawężenie wartości przy konwersji (MISRA C 10.3) | dużo szumu w arytmetyce na `uint8_t` |
| `double-promotion` | `-Wdouble-promotion`, `double` tam, gdzie miał być `float` | to sprawa szybkości, nie poprawności: M4 liczy `double` programowo |
| `static-scope` | `-Wmissing-prototypes` i `-Wmissing-variable-declarations`: to, czego nie deklaruje żaden nagłówek, jest `static` (MISRA C 8.7, 8.8) | `main.c` definiuje wątki bez nagłówka |
| `cppcheck-style` | sprawdzenia cppchecka z kategorii `style` | dużo uwag o formie, mało o błędach |

Włączone w ten sposób reguły gcc i cppchecka sprawdzają tylko kod projektu, a Core kompiluje się jak zawsze.
Reguł domyślnych nie da się wyłączyć: wyjątek trafia do sekcji `except` w `lint.yaml` razem z powodem.

## Ostrzeżenia gcc

Każdy build dla układu kompiluje się z ostrzeżeniami dla tych reguł MISRA C, które potrafi sprawdzić gcc:

- `-Wundef`: 20.9
- `-Wvla`: 18.8
- `-Wshadow`: 5.3
- `-Wimplicit-fallthrough`: 16.3
- `-Wwrite-strings`: 7.4
- `-Wstrict-prototypes`: 8.2
- `-Wcast-function-type`: 11.1
- `-Wcast-qual`: 11.8
- `-Wall`: 9.1, 13.2, 17.3 i 17.4

## cppcheck i analizator

`make lint` uruchamia cppcheck ze sprawdzeniami ostrzeżeń, wydajności i przenośności, a każdy plik źródłowy kompiluje drugi raz z `-fanalyzer`.
Oba narzędzia sprawdzają aplikację i jej bootloader, każdy program z własnymi definicjami.
cppcheck czyta kopie źródeł bez nagłówków układu w ścieżkach include, więc te same zgłoszenia daje trzy razy szybciej.
Jego zrzut typów i wartości dostarcza danych regułom wartości.
Pliki `.dump` i `.ctu-info`, które cppcheck zapisuje obok kopii, Forge usuwa zaraz po odczycie.
Zgłoszenie zachowuje nazwę nadaną przez narzędzie, np. `comparePointers` albo `Wanalyzer-malloc-leak`, i numer CWE, jeśli narzędzie go podaje.
Plik, którego analizator nie skompiluje, sam staje się zgłoszeniem, więc sprawdzenie nigdy nie przejdzie na kodzie, którego nikt nie przeanalizował.
Kod zewnętrzny z listy `vendor` w `lint.yaml` jest pomijany: sprawdza go jego własny projekt.

<!-- group -->
## Wyjątki

Zgłoszenie, które wynika z celowej konstrukcji, dostaje wyjątek w sekcji `except` pliku `lint.yaml`: najpierw reguła, a pod nią każde miejsce z powodem.

```yaml
except:
  recursion:
    lib/ext/nanopb/: Komunikaty protokołu zagnieżdżają się najwyżej na trzy poziomy
  thread-hold:
    main.c:calibrate: Pomiar wymaga 50ms ciszy na magistrali, pozostałe wątki czekają
```
<!-- /group -->

- Miejsce to ścieżka względem katalogu z `lint.yaml`, zapisana wzorcem jak w `.gitignore`.
  Dopisek `:funkcja` zawęża je do jednej funkcji, a przy `irq-volatile` do jednej zmiennej.
  Miejsce zaczynające się od `*` trzeba wziąć w cudzysłów, bo YAML czyta `*` jako alias.
- Miejsce bez powodu jest odrzucane i `make lint` kończy się błędem.
- Wyjątek, który niczego nie wycisza w skompilowanym kodzie, daje ostrzeżenie, więc nie zostaje dłużej niż kod, dla którego powstał.
- Projekt wycisza tylko swój kod, a Core ma własne wyjątki.

## `lint.yaml`

`lint.yaml` w katalogu głównym Core i, gdy trzeba, także projektu opisuje ten kod dla `make lint`:

- `roles`: co robią funkcje z API
- `vendor`: kod zewnętrzny, który pomijają reguły plików, cppcheck i analizator
- `rules`: reguły, które włącza projekt
- `except`: wyjątki z powodami

<!-- group -->
Core podaje wszystkie role: które funkcje oddają albo blokują rdzeń, sięgają do sterty, uruchamiają wątki, rejestrują przerwania, piszą do konsoli, kończą program albo ładują surowe bajty dla wołającego, a także typ statusu i ramkę przełączenia wątku dla każdego CPU.
Projekt dopisuje do tych list swój kod, np. pole callbacka własnego sterownika albo własną funkcję ładującą bajty:

```yaml
rules: [no-heap, stack-margin]
roles:
  irq:
    field: [OnFrame]
  load: [SENSOR_Read]
vendor: [lib/third/*]
```
<!-- /group -->

Nieznany klucz to błąd z jego nazwą, a roli ustawianej tylko przez Core, np. `thread`, projekt nie może wpisać.
Gdy Core nie ma tego pliku, działają tylko reguły plików, cppcheck i analizator, bez reguł VRTS, wartości i stosu.
