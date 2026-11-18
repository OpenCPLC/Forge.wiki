<!--
id: LINT
title: Lint
version: 0.6.0
author: Emilian Świtalski
status: draft
entity: OpenCPLC
address: https://github.com/OpenCPLC/Forge
created: 2026-11-14
updated: 2026-11-18
logo: opencplc.svg
subject: Jak make lint sprawdza build dla układu regułami Forge, cppcheckiem i analizatorem gcc, które reguły włącza projekt, które znane reguły pozostają poza lintem i jak zapisać wyjątek
keywords: lint, analiza statyczna, make lint, VRTS, przerwanie, sterta, stos, zapas stosu, switch, enum, volatile, static, include, main.h, MISRA C, CERT C, CWE, BARR-C, Power of Ten, cppcheck, gcc -fanalyzer, lint.yaml, Forge, OpenCPLC
-->

# Lint

`make lint` sprawdza w projekcie wątki i przerwania, stosy, wartości oraz nagłówki, a następnie uruchamia cppcheck i analizator gcc.
Wykrywa błędy, których nie zgłasza kompilator: przerwanie, które czeka albo korzysta ze sterty, wątek, któremu nie wystarcza stosu, a także `switch`, do którego może trafić nieobsłużona wartość.
Zgłoszenie podaje nazwę reguły oraz, jeśli reguła wynika z normy, odpowiadające jej pozycje z CWE, CERT C, MISRA C:2012, BARR-C:2018 albo Power of Ten.
Podstawy pracy z Forge opisuje [readme](https://github.com/OpenCPLC/Forge/blob/main/readme.pl.md).

W większości projektów wystarczy sekcja [Uruchomienie](#uruchomienie).
Plik `lint.yaml` jest potrzebny dopiero wtedy, gdy projekt zmienia [zapas stosu](#stos), włącza [dodatkowe reguły](#reguły-włączane-przez-projekt) albo zapisuje [wyjątek](#wyjątki).

## Uruchomienie

```sh
make lint
```

Lint sprawdza ostatni build, dlatego `make lint` najpierw buduje projekt.
Na Windowsie pierwsze uruchomienie instaluje cppcheck wśród narzędzi Forge.
Na Linuksie w `PATH` muszą być dostępne cppcheck 2.17 lub nowszy oraz arm-none-eabi-gcc 14 lub nowszy.

Zgłoszenia mają postać ostrzeżeń kompilatora: miejsce, reguła, opis problemu i normy.

```text
projects/app/sensor.c:42:3: heap-owner: `sensor_read` frees every block of the thread calling it [CWE-416, CERT MEM30-C]
ERR Lint checks 19/20 in 35.8s
```

Ostatni wiersz podaje, ile sprawdzeń zakończyło się bez zgłoszeń, podobnie jak `make test` podsumowuje programy testowe.
Jeśli pozostaje choć jedno zgłoszenie, kod wyjścia wynosi `1`, co zatrzymuje CI.

## Po każdym buildzie

Build dla układu wypisuje, poniżej zajętości FLASH i RAM, zużycie stosu każdego wątku.
Uruchamia też reguły Forge dotyczące wątków i plików, przy czym ich zgłoszenia są wyłącznie ostrzeżeniami i nie przerywają budowania.

```text
FLASH 41.7kB / 512kB (8%)
RAM 25.1kB / 192kB (13%)
STACK DBG_Loop 716B / 1024B (70%, max 75%, at least)
```

Zużycie stosu odpowiada najgłębszej ścieżce wywołań od funkcji wątku, powiększonej o dane, które przełączenie wątku odkłada na jego stosie.
`max` określa, jaką część stosu wątek może zająć przy swoim zapasie, zob. [Stos](#stos).
`at least` oznacza, że ścieżka zawiera wywołania przez wskaźnik albo funkcje biblioteczne, więc rzeczywiste zużycie może być większe.

## Reguły włączone domyślnie

Reguły domyślne wykrywają błędy i sprawdzają zarówno Core, jak i projekt.
Wyjątkiem są `static-scope`, `conversion`, `fixed-width` i `cppcheck-style`, które dotyczą formy zapisu, dlatego sprawdzają wyłącznie kod projektu, podobnie jak reguły włączane przez projekt.

### Wątki i przerwania

| Reguła | Wykrywa | Normy |
| --- | --- | --- |
| `irq-yield` | przerwanie wywołujące `let`, `delay` albo `timeout` | CWE-479, CERT SIG30-C |
| `irq-heap` | przerwanie wywołujące funkcję sterty, np. `heap_new` albo `malloc` | CWE-364, CERT SIG30-C |
| `irq-log` | przerwanie zapisujące do bufora konsoli, z którego korzystają też wątki | CWE-479, CERT SIG30-C |
| `irq-volatile` | zmienna bez `volatile` zapisywana w przerwaniu i odpytywana w pętli wątku | BARR-C 1.8, CERT DCL22-C, CWE-362 |
| `thread-hold` | wątek wywołujący `sleep`, który blokuje rdzeń | CWE-1322 |
| `heap-owner` | `heap_clear` wywołane poza funkcją wątku | CWE-416, CERT MEM30-C |
| `heap-cleared` | wątek, który przydziela bloki przez `heap_new`, ale nigdy nie wywołuje `heap_clear` | CWE-401, CERT MEM31-C |

Przerwaniem jest handler z tablicy wektorów albo funkcja przekazana sterownikowi do obsługi jego przerwania, jako argument albo w polu struktury.
Reguły korzystają z grafu wywołań zapisanego przez gcc po inliningu i pomijają funkcje, których linker nie umieścił w obrazie.
Makro, które uruchamia wątek albo rejestruje przerwanie, ukrywa argumenty wywołania, dlatego reguły pomijają taki wątek albo przerwanie, a ostrzeżenie wskazuje to miejsce.
Funkcja `panic` kończy program, dlatego przerwanie może za jej pośrednictwem zapisać log.

Reguła wymaga `volatile` tylko tam, gdzie wątek odpytuje zmienną: kompilator może przechowywać ją w rejestrze i nie zauważyć zapisu wykonanego w przerwaniu.
`while(!flag) {}` wymaga `volatile`, a `while(!flag) let();` nie, ponieważ wywołanie funkcji z innego pliku zmusza kompilator do ponownego odczytu `flag`.
Tak samo działają wywołanie przez wskaźnik, `asm` oraz `__disable_irq()`.
Nie wymagają go również pojedynczy odczyt w każdym wywołaniu, indeks bufora pierścieniowego ani odczyt przy zamaskowanych przerwaniach.

### Stos

| Reguła | Wykrywa | Normy |
| --- | --- | --- |
| `recursion` | funkcja wywołująca samą siebie, bezpośrednio albo przez inne funkcje | MISRA C 17.2, CWE-674 |
| `stack-fit` | wątek, którego najgłębsza ścieżka wywołań zostawia mniej niż 25% wolnego stosu | CWE-787 |

Zużycie stosu jest oszacowaniem dolnym, ponieważ nie wiadomo, ile dokładają wywołania przez wskaźnik i funkcje biblioteki C, dlatego każdy wątek zachowuje część stosu w zapasie.
Zgłoszenie wskazuje wywołanie `thread()`, ponieważ to w nim projekt określa stos.
`stack-margin: 20` w `lint.yaml` projektu ustawia inny zapas dla wszystkich wątków, a wpisy z nazwami wątków, takimi jak w wierszach `STACK`, ustawiają go osobno dla każdego z nich:

```yaml
stack-margin: # pozostałe wątki zachowują 25%
  DBG_Loop: 10
  loop: 40
```

Zapas podaje się w pełnych procentach od 0 do 99, przy czym 0 oznacza sprawdzenie samego przepełnienia.

### Wartości

| Reguła | Wykrywa | Normy |
| --- | --- | --- |
| `switch-default` | `switch` bez `default`, do którego może trafić wartość nieobsłużona przez żaden `case` | CERT MSC01-C, CWE-478 |
| `status-used` | zwrócony `status_t`, który nie jest odczytywany | CERT EXP12-C, CWE-252 |
| `float-literal` | działanie na `float` ze stałą typu `double`, czyli literałem bez `f` | MISRA C 10.7, BARR-C 5.4.b, CWE-1176 |
| `conversion` | zawężenie albo zmiana znaku bez jawnego rzutowania | MISRA C 10.3, CWE-197 |
| `fixed-width` | zmienna, pole, parametr albo wartość zwracana typu `int`, `short`, `long`, `signed char` albo `unsigned char` | MISRA C Dir 4.6, BARR-C 5.2 |

Każda wartość, która może trafić do `switch`, musi zostać obsłużona przez `case` albo `default`.
`default` nie jest potrzebny, gdy etykiety `case` obejmują wszystkie możliwe wartości: cały zakres typu, np. od 0 do 255 dla `uint8_t`, wszystkie wartości przepuszczane przez maskę albo wszystkie enumeratory zamkniętego enuma.

```c
switch(raw & 3) { case 0: ...; case 1: ...; case 2: ...; case 3: ...; } // wszystkie cztery
switch(mode) { case MODE_Idle: ...; case MODE_Run: ...; case MODE_Stop: ...; } // enum zamknięty
```

Enum jest zamknięty, gdy w całej aplikacji każda wartość innego typu trafia do niego dopiero po sprawdzeniu, że jest jednym z jego enumeratorów.
Otwiera go `mode++` bez ograniczenia albo rzutowanie bez sprawdzenia, a wtedy każdy `switch` po takim enumie wymaga `default`.

```c
uint8_t raw = frame[0];
if(raw > MODE_Stop) return ERR; // MODE_Idle = 0, MODE_Run = 1, MODE_Stop = 5
act((MODE_t)raw); // 2, 3 i 4 nadal przechodzą, więc MODE_t jest otwarty
```

Gdy enum ma luki, jak wyżej, sam zakres niczego nie dowodzi; dowodem jest dopiero stała, sprawdzenie konkretnych wartości albo przycięcie zaraz po konwersji.
Surowe bajty z `memcpy`, z funkcji z listy `load` w `lint.yaml` albo z unii wymagają sprawdzenia w dalszej części tej samej funkcji.

`status-used` wymaga odczytania każdego zwróconego `status_t`: w `if`, w `return` albo w przypisaniu.
Reguła dotyczy wyłącznie typu statusu podanego przez Core w `roles`; tego samego dla każdej zwracanej wartości wymaga `misra-17.7`.
Jeżeli błąd niczego nie zmienia, wskazuje to rzutowanie na `void`, dzięki któremu decyzja pozostaje widoczna w kodzie:

```c
if(EEPROM_Write(&eeprom, KEY, value)) return ERR; // błąd trafia do wywołującego
(void)UART_Send(&dbg_uart, line, len); // utrata wiersza logu niczego nie zmienia
```

`float-literal` pilnuje, aby obliczenia na `float` pozostały w typie `float`.
Literał bez przyrostka `f` ma typ `double`, a działanie z jego udziałem przenosi sąsiedni operand `float` do `double`.
WB55 liczy `double` programowo, a G0, który w ogóle nie ma FPU, również potrzebuje na nie więcej czasu niż na `float`:

```c
if(x > 0.5) ... // porównanie w double; 0.5f pozostawia je we float
y = x * (1.0 / 3.0); // stała jest liczona przy kompilacji, ale iloczyn pozostaje w double
```

Wybór między `float` a `double` należy do aplikacji.
Dlatego zmienna `double` nie jest zgłaszana, podobnie jak logi z `%f` i literał, który jest tylko przypisywany, ponieważ jego konwersja odbywa się raz, podczas kompilacji.
Zawężenie z powrotem do `float` wykrywa `conversion`, która znajduje też `sqrt` użyte zamiast `sqrtf`.
MISRA C 10.7 wymaga tego samego od każdego wyniku działania użytego razem z szerszym operandem.
BARR-C 5.4.b idzie dalej i wymaga przyrostka `f` przy każdej stałej pojedynczej precyzji, również tylko przypisywanej.

`conversion` ponownie kompiluje źródła projektu z `-Wconversion`; Core nie jest przez nią sprawdzany.
Poszerzenie, np. `uint16_t a = b;` przy `b` typu `uint8_t`, nie wymaga rzutowania, ponieważ nie powoduje utraty danych.
Zawężenie i zmiana znaku wymagają rzutowania, które pokazuje, że utrata starszych bitów albo znaku jest zamierzona: `uint8_t low = (uint8_t)value;`.
gcc nie śledzi zakresu wartości po przesunięciu ani przycięciu, dlatego wymaga rzutowania także w takich przypadkach, np. `(uint8_t)(value >> 8)`.
Maska bez przyrostka `u` ma typ ze znakiem, więc `reg &= ~MASK` również zmienia znak; poprawić należy samą maskę: `#define MASK 0x04u`.

`fixed-width` wymaga typów takich jak `int32_t`, ponieważ szerokość `int` i `long` zależy od układu i systemu: `long` ma 32 bity na Windowsie, a 64 bity na Linuksie.
`float` i `double` nie są zgłaszane, ponieważ ich szerokość określa IEEE 754 na każdej platformie OpenCPLC, a `float32_t` byłby jedynie inną nazwą.
Wyjątkiem są `main`, który zwraca `int`, oraz funkcje zadeklarowane w Core, które zachowują typy nadane przez Core.

### Pliki i nagłówki

| Reguła | Wykrywa | Normy |
| --- | --- | --- |
| `header-object` | zmienna zdefiniowana w nagłówku | MISRA C 8.6, BARR-C 4.2 |
| `header-guard` | nagłówek bez strażnika `#ifndef`, nawet z `#pragma once` | MISRA C Dir 4.10, CERT PRE06-C |
| `extern-in-c` | `extern` w pliku `.c` | MISRA C 8.5, CERT DCL40-C |
| `own-header-first` | plik źródłowy, który nie dołącza najpierw własnego nagłówka | MISRA C 8.4, BARR-C 4.3 |
| `static-scope` | funkcja albo zmienna projektu bez `static`, której nie deklaruje żaden nagłówek | MISRA C 8.7, 8.8, CERT DCL15-C |
| `include-form` | `#include` w cudzysłowie dla pliku z innego drzewa albo w nawiasach ostrych dla pliku z własnego | |
| `config-order` | wartość domyślna pod `#ifndef`, nad którą nagłówek nie dołącza `main.h` | CERT DCL40-C |
| `config-unread` | ustawienie w `main.h`, którego żaden plik nie odczytuje albo które jakiś plik definiuje bez `#ifndef` | MISRA C 2.5 |

`static-scope` wymaga `static` przy każdym symbolu, którego nie deklaruje żaden nagłówek: taki symbol pozostaje w swoim pliku, a inne pliki mogą używać tej samej nazwy.
`main` i handlery przerwań pozostają globalne, ponieważ kod startowy wywołuje je po nazwie; Core nie jest sprawdzany.

`include-form` sprawia, że już samo `#include` wskazuje pochodzenie pliku: cudzysłów oznacza to samo drzewo, a nawiasy ostre każde inne.
Drzewami są projekt, Core, kod zewnętrzny z listy `vendor` oraz toolchain, dlatego projekt zapisuje `#include <uart.h>`, a Core `#include <stm32g0xx.h>`.
`main.h` i `boot.h` konfigurują build, dlatego zawsze zapisuje się je w cudzysłowie.
Nie wymaga tego żadna norma; jest to konwencja OpenCPLC.

Ustawienie modułu ma wartość domyślną pod `#ifndef` w nagłówku modułu, a `main.h` może ją zmienić.
`config-order` sprawdza, czy nagłówek dołącza `main.h` przed wartością domyślną, bezpośrednio albo przez inny nagłówek; w przeciwnym razie jeden plik zostanie zbudowany z wartością domyślną, a pozostałe z ustawieniem.
`config-unread` sprawdza, czy każde ustawienie z `main.h` jest odczytywane przez któryś plik, dzięki czemu literówka ani zmieniona nazwa ustawienia nie przejdą niezauważone.
Nazwy zaczynające się od `PRO_` i `BOOT_` należą do Forge i są pomijane.

## Reguły włączane przez projekt

Poniższe reguły są domyślnie wyłączone; projekt włącza je w swoim `lint.yaml`:

```yaml
rules: [no-heap, misra-15.5, function-length]
```

Sprawdzają wyłącznie kod napisany w projekcie.
Core jest frameworkiem testowanym niezależnie i część tych konstrukcji stosuje celowo, np. logi przyjmujące format z argumentami.
Makro z Core albo z nagłówka zewnętrznego pozostaje ich kodem, nawet jeśli jest rozwijane w pliku projektu.
Reguł domyślnych nie można wyłączyć: zgłoszenie dotyczące kodu poprawnego z założenia należy dodać do wyjątków.

### Sterta

| Reguła | Wykrywa | Normy |
| --- | --- | --- |
| `no-heap` | kod projektu wywołujący funkcję sterty, np. `heap_new` albo `malloc` | MISRA C 21.3 |

`no-heap` jest domyślnie wyłączona, ponieważ VRTS, w przeciwieństwie do typowego RTOS-a, nie przełącza wątku w trakcie przydziału pamięci, a przerwania nie korzystają ze sterty.
Wątek VRTS oddaje rdzeń wyłącznie sam, przez `let()`, a `irq-heap` pilnuje, aby przerwania nie korzystały ze sterty.
Blok przydzielony przez `heap_new` zwalnia `heap_clear` wywołane w wątku, który go przydzielił, czego pilnują `heap-owner` i `heap-cleared`.
Gdy zabraknie pamięci, program zatrzymuje się w `vrts_panic`, zamiast otrzymać `NULL`.
Pozostają jednak fragmentacja i zmienny czas przydziału, dlatego produkt, który ma działać wyłącznie na pamięci statycznej, powinien włączyć `no-heap`.

### MISRA C

Każdą regułę MISRA C:2012 obsługiwaną przez `misra.py`, dodatek MISRA do cppchecka, włącza się jej numerem, np. `misra-15.5`.
Zakres obsługiwanych reguł zależy od wersji cppchecka, a `make lint` zgłasza numer, którego dodatek nie obsługuje.
Najczęściej stosowane:

- `misra-15.1`: zakaz `goto` (Power of Ten 1, BARR-C 1.7.c)
- `misra-15.5`: jedno wyjście z funkcji, na jej końcu (BARR-C 6.2.c)
- `misra-15.6`: klamry wokół ciała każdej instrukcji `if`, `else`, `for` i `while` (BARR-C 1.3.a)
- `misra-15.7`: `else` zamykające każdy łańcuch `if` i `else if` (BARR-C 8.2.d)
- `misra-16.4`: `default` w każdym `switch` (BARR-C 8.3.b)
- `misra-14.4`: warunek wyłącznie typu logicznego, np. `if(status != OK)` zamiast `if(status)`
- `misra-17.7`: odczyt każdej zwracanej wartości, nie tylko `status_t` (Power of Ten 7)
- `misra-19.2`: zakaz `union`
- `misra-11.4`: zakaz rzutowania między wskaźnikiem a liczbą całkowitą
- `misra-18.4`: zakaz operatorów `+` i `-` na wskaźnikach
- `misra-17.1`: zakaz `<stdarg.h>`
- `misra-20.10`: zakaz operatorów `#` i `##` w makrach
- `misra-12.1`: jawne nawiasy przy łączeniu operatorów o różnym priorytecie (BARR-C 1.4.a)

### Pozostałe reguły formy

Poniższe reguły sprawdza sam Forge, ponieważ dodatek ich nie obsługuje:

| Reguła | Wykrywa | Normy |
| --- | --- | --- |
| `no-continue` | użycie `continue` | BARR-C 1.7.d |
| `constant-left` | `==` albo `!=` ze stałą po prawej stronie | BARR-C 8.6.a |
| `function-length` | funkcja dłuższa niż 60 linii kodu | Power of Ten 4, BARR-C 6.2.a |
| `no-function-macro` | makro z parametrami | MISRA C Dir 4.9, BARR-C 6.3.a |
| `no-function-pointer` | zmienna, pole albo parametr będący wskaźnikiem na funkcję | Power of Ten 9 |

## Reguły pominięte

Niektóre znane reguły Power of Ten i BARR-C pozostają poza lintem, ponieważ żadne narzędzie nie potrafi ich sprawdzić albo są sprzeczne z nazewnictwem Core.

| Reguła | Powód pominięcia | Normy |
| --- | --- | --- |
| ograniczenie każdej pętli możliwe do udowodnienia narzędziem | ani cppcheck, ani gcc nie dowodzą ograniczeń pętli, a Power of Ten wprost wyłącza z tej reguły nieskończoną pętlę wątku | Power of Ten 2 |
| dwie asercje w każdej funkcji oraz sprawdzanie każdego parametru | dane są sprawdzane w miejscu, w którym trafiają do programu, dalej kod im ufa, a warunki znane podczas kompilacji sprawdza `_Static_assert` | Power of Ten 5, 7 |
| przedrostki `g_`, `p_` i `b_`, nazwy typów pisane małymi literami, nazwy co najmniej trzyznakowe | nazwy z API Core, np. `UART_Send` i `UART_t`, występują w każdym pliku projektu, który łączyłby wtedy dwa style | BARR-C 5.1.a, 7.1 |

<!-- group -->
## Wyjątki

Zgłoszenie wynikające z celowej konstrukcji otrzymuje wyjątek w `lint.yaml`: najpierw podaje się regułę, a pod nią miejsce i powód.

```yaml
except:
  recursion:
    lib/ext/nanopb/: Komunikaty protokołu zagnieżdżają się najwyżej na trzy poziomy
  thread-hold:
    main.c:calibrate: Pomiar wymaga 50ms ciszy na magistrali, pozostałe wątki czekają
```
<!-- /group -->

- Miejsce jest ścieżką względem katalogu z `lint.yaml`, zapisaną jak w `.gitignore`.
  Przyrostek `:nazwa` zawęża je do jednej funkcji, zmiennej albo ustawienia.
  Miejsce zaczynające się od `*` należy ująć w cudzysłów, ponieważ YAML traktuje `*` jako alias.
- W przypadku `switch-default` miejscem może być również punkt, w którym wartość trafia do enuma, dzięki czemu projekt odpowiada za własne wejście, nawet gdy `switch` znajduje się w Core.
- Wyjątek bez powodu jest odrzucany, a `make lint` kończy się błędem.
- Wyjątek, który niczego już nie wycisza, powoduje ostrzeżenie, więc nie pozostaje po usunięciu kodu, dla którego powstał.
- Projekt wycisza wyłącznie własny kod, a Core ma własne wyjątki.

## `lint.yaml`

Plik `lint.yaml` znajduje się w katalogu głównym Core oraz, w razie potrzeby, projektu:

- `roles`: role funkcji API Core albo projektu
- `vendor`: kod zewnętrzny pomijany przez reguły, cppcheck i analizator
- `rules`: reguły włączane przez projekt
- `stack-margin`: zapas stosu wątków projektu, jeśli ma być inny niż 25%
- `except`: wyjątki wraz z powodami

<!-- group -->
Core opisuje całe swoje API: funkcje, które oddają albo zajmują rdzeń, korzystają ze sterty, uruchamiają wątki, rejestrują przerwania, zapisują do konsoli, kończą program albo ładują surowe bajty, a także typ statusu i ramkę przełączenia wątku dla każdego rdzenia.
Projekt uzupełnia te listy o własny kod, np. pola callbacków swoich sterowników albo funkcje ładujące bajty:

```yaml
rules: [no-heap]
stack-margin: 20
roles:
  irq:
    field: [OnFrame]
  load: [SENSOR_Read]
vendor: [lib/third/*]
```
<!-- /group -->

Nieznany klucz powoduje błąd, który podaje jego nazwę.
Projekt nie może ustawiać ról zastrzeżonych dla Core, np. `thread`, a `rules` i `stack-margin` może ustawić wyłącznie projekt.
Jeśli Core nie ma pliku `lint.yaml`, działają tylko cppcheck z `fixed-width`, analizator ze `static-scope` i `conversion` oraz pierwsze cztery reguły plików.

## Szczegóły działania

### Ostrzeżenia gcc

Każdy build dla układu jest kompilowany z ostrzeżeniami odpowiadającymi regułom MISRA C, które potrafi sprawdzić gcc:

- `-Wundef`: 20.9
- `-Wvla`: 18.8
- `-Wshadow`: 5.3
- `-Wimplicit-fallthrough`: 16.3
- `-Wwrite-strings`: 7.4
- `-Wstrict-prototypes`: 8.2
- `-Wcast-function-type`: 11.1
- `-Wcast-qual`: 11.8
- `-Wall`: 9.1, 13.2, 17.3 i 17.4

### cppcheck i analizator

`make lint` uruchamia cppcheck ze sprawdzeniami z kategorii warning, performance, portability i style, a ponadto ponownie kompiluje każdy plik źródłowy z `-fanalyzer`.
Uwagi dotyczące stylu, np. wskaźnik, przez który funkcja niczego nie modyfikuje, więc może wskazywać na `const`, obejmują tylko kod projektu i są zgłaszane jako `cppcheck-style`.
Oba narzędzia sprawdzają aplikację i jej bootloader, każdy program z jego własnymi definicjami.
cppcheck analizuje kopie źródeł bez nagłówków z listy `vendor`, np. nagłówków układu, co daje te same zgłoszenia trzy razy szybciej, a z jego zrzutu typów i wartości korzystają reguły wartości.
Plik, którego analiza bez tych nagłówków zatrzymuje się na `#error` albo nieznanym makrze, np. z powodu komunikatu nanopb sprawdzającego swój `pb.h`, jest analizowany ponownie ze wszystkimi ścieżkami.
Jeśli i wtedy analiza się nie powiedzie, lint wyświetla ostrzeżenie, ponieważ pliku nie widzi ani cppcheck, ani reguły wartości.
Forge usuwa pliki `.dump` i `.ctu-info`, które cppcheck zostawia obok kopii.
Zgłoszenia zachowują nazwy nadane przez narzędzia, np. `comparePointers` albo `Wanalyzer-malloc-leak`, wraz z numerem CWE, jeśli jest znany.
Sprawdzenie `shiftNegativeLHS` jest pominięte, ponieważ gcc definiuje przesunięcie liczby ujemnej.
Pominięte jest również `redundantAssignment`: uznaje `x = (int16_t)x` przy `x` typu `uint16_t` za przypisanie tej samej wartości, choć od `0x8000` rzutowanie ją zmienia, więc zgłasza poprawny kod, a zalecana poprawka by go zepsuła.
Plik, którego analizator nie zdoła skompilować, staje się zgłoszeniem, dzięki czemu sprawdzenie nie przejdzie na nieprzeanalizowanym kodzie.
Kod zewnętrzny z listy `vendor` jest pomijany: sprawdza go jego własny projekt.

Reguły MISRA C włączone przez projekt sprawdza `misra.py`, uruchamiany wyłącznie na zrzutach plików projektu, każdy w osobnym procesie, z wyłączonymi pozostałymi regułami.
Wcześniej Forge usuwa z tych zrzutów dyrektywy Core, co zmniejsza je mniej więcej o połowę.
`opencplc.exe` uruchamia dodatek wbudowanym interpreterem Pythona, więc instalacja Pythona nie jest wymagana.
