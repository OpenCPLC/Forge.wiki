# Testy jednostkowe i modułowe

Cel: najprostsza droga do testów, które pilnują jakości Core i projektów klientów.
Test to plik w katalogu `.tests/` projektu, a `make test` buduje każdy taki plik jako program na komputer i uruchamia go.
Test dołącza moduł, który sprawdza, więc wykonuje kod produkcyjny, a nie skopiowany algorytm: test kopii dowodzi poprawności kopii, a nie kodu firmware'u.
Ten sam mechanizm służy Core i klientowi, a jedno i drugie biegnie na GitHubie przy każdym pushu.
Obok testów na komputerze stoją testy na płytce i E2E, bo zegarów, flasha i radia komputer nie widzi.
Testy samego Forge, czyli pytest tego repo, nie są częścią tego planu.

## Stan dziś

Każdy, kto dziś testuje, buduje wszystko od zera, więc powstały trzy osobne zestawy:

- **`projects/test/`**: pięć projektów HOST, każdy z własną kopią makra `check()`, i projekty `g081`, `g0c1` i `wb55` jako testy kompilacji.
  Leżą poza gitem i bez CI, a `projects/test/core` już się nie kompiluje, bo woła `PWM_ARR`, a Core ma dziś `pwm_arr`.
- **`projects/boot/test`**: prawdziwy `boot.c` na hoście z zanikiem zasilania przed każdą operacją flash, na własnym stubie flasha i własnym makefile'u.
- **`ectra/foc-tests`**: 434 sprawdzenia na własnym runnerze, z kopią pętli `RENDER_Main`, która rozjechała się z oryginałem.

Testy z `projects/test/` i `foc-tests` to aplikacje HOST, które same liczą `pass` i `fail`.
Reset firmware'u kończy je więc kodem `0`, a zawieszenie wisi bez końca.
Na GitHubie nie biegnie nic z tego.

## Test w projekcie

```text
reader/
├─ main.c
├─ main.h
├─ com/frame.c
└─ .tests/
   ├─ test_frame.c  # program testowy modułu frame
   ├─ fake/link.c   # podróbka modułu link
   └─ data/         # stałe wejścia i oczekiwane wartości
```

- **`.tests/` leży tylko w katalogu głównym projektu, nigdy głębiej**, więc od razu widać, że to nie część firmware'u.
- **Plik bezpośrednio w `.tests/` to jeden program i jeden proces.**
  Stan `static` firmware'u nie przechodzi z pliku do pliku, a przypadki w jednym pliku biegną w kolejności z listy.
- **Test dołącza moduł, który sprawdza, przez `#include` po samej nazwie, np. `#include "frame.c"`.**
  Moduły mają jedną płaską przestrzeń nazw jak w firmware, więc program nie nosi nazwy żadnego modułu, bo cudzysłów szuka najpierw obok pliku i `.tests/ramp.c` zastąpiłby moduł w każdym teście.
  Domyślnie program to `test_<moduł>.c`, ale pasuje każda nazwa, której nie ma żaden moduł.
  Kompiluje się tylko to, co test dołączył, więc reszta projektu nie musi kompilować się na komputerze, a moduł pełen rejestrów niczego nie blokuje.
  Test widzi przy tym funkcje i zmienne `static` modułu.
- **Brakujący symbol innego modułu projektu to decyzja testu**: dołącza ten moduł po nazwie albo jego podróbkę z podkatalogu, np. `#include "fake/link.c"`.
  Podróbka nosi nazwę modułu i zastępuje go w całości, bo o brakujący symbol linker dociągnąłby oryginał z archiwum i zdublował resztę.
  Odróżnia ją tylko katalog, więc nie może leżeć na `-I` ani luzem w `.tests/`, bo wtedy `"link.c"` dałoby podróbkę także testowi prawdziwego modułu.
- **Archiwum Core w teście to tylko `hal/host` i `lib`**, skompilowane z `main.h` projektu, a linker bierze z niego tylko to, czego program potrzebuje.
  Moduł z `plc/`, `brd/` albo `dvr/` test dołącza przez `#include` po ścieżce od korzenia Core, bo host nie ma dziś I2C, SPI ani `sleep_us`, których drivery, `twi`, `one_wire` i pliki płytek wymagają.
- Build testu ma flagi ostrzeżeń i pokrętła z `main.h` jak firmware.
  Z define'ów firmware'u zostają chip, `FORGE_VERSION`, bez którego `xdef.h` zatrzymuje build, `BOOT_*` i `OpenCPLC`, a platformę i rodzinę, np. `STM32` i `STM32G0`, zastępują `HOST` i `HOST_TEST`.
- **Test ustawia pokrętło sam, `#define` przed `#include`, tylko gdy zmienia ono wyłącznie kod dołączony do jego pliku**, np. `LOG_LEVEL` przed `lib/sys/cron.c` albo geometrię flasha przed `hal/stm32/sys/boot.c`.
  Pokrętło, które kształtuje typ albo rozmiar wspólny z archiwum, np. `BUFF_MSG_LIMIT` w `BUFF_t`, rozjechałoby się po cichu z resztą programu, więc takie należy do `main.h`.
- `main()` daje harness, więc `main.c` nigdy nie wchodzi do testu.
- Projekt bez urządzenia, np. biblioteka albo symulacja, to zwykły projekt z `main.c` i `main.h`, a jego treść leży w `.tests/`.

```c
// reader/.tests/test_frame.c

#include "test.h"
#include "frame.c"
#include "fake/link.c"

// `wire` holds one frame from `FRAME_Send`, `garbage` bytes that never form one

static void sync_after_garbage(void)
{
  LINK_Push(garbage, sizeof(garbage));
  LINK_Push(wire, wire_len);
  FRAME_Poll(&frame);
  TEST_Equal(FRAME_MessageCount(&frame), 1, "frame after garbage decodes");
}

static void unfinished_frame_expires(void)
{
  LINK_Push(wire, 5); // header and one payload byte
  FRAME_Poll(&frame);
  TEST_Run(frame.timeout_ms + 1);
  FRAME_Poll(&frame); // drops the unfinished frame
  LINK_Push(wire, wire_len);
  FRAME_Poll(&frame);
  TEST_Equal(FRAME_MessageCount(&frame), 1, "parser starts over after timeout");
}

void TEST_Cases(void)
{
  TEST(sync_after_garbage);
  TEST(unfinished_frame_expires);
}
```

## Harness w Core

Harness to moduł `test` w `lib/sh/`, obok `dbg` i `log`, bo jego werdykty idą na konsolę.

- `TEST_Cases()` wymienia przypadki, jedna linia `TEST(name)` na przypadek, w kolejności wykonania.
  Lista zamiast samorejestracji, bo kolejności konstruktorów GCC nie obiecuje, a MinGW gcc 16.1 woła je od końca.
- `TEST_Check(cond)` albo `TEST_Check(cond, fmt, ...)` to werdykt, bez komunikatu chybienie pokazuje sam warunek.
  `TEST_Equal`, `TEST_Near` i `TEST_Bytes` przy chybieniu pokazują wyrażenie tak, jak je napisano, jego wartość i oczekiwaną, np. `CRON_Add(&task) is 0, expected 1`.
  `TEST_Equal` dobiera format przez `_Generic`, więc nie ma osobnego makra na każdy typ.
- **Chybienie przerywa przypadek przez `longjmp`, a harness idzie do następnego.**
  Nieudany warunek wstępny nie kończy się wtedy segfaultem i podsumowanie zostaje, a mechanizm jest już znany z testu bootloadera, który tak samo ucina zasilanie.
- `TEST_Logged(text)`: firmware zalogował linię z tym tekstem od początku przypadku albo od poprzedniego `TEST_Logged`.
  Harness czyta bufor `DbgFile` sam, bo w teście nie ma wątku `DBG_Loop`, który na układzie wysyła go na port.
- `TEST_Run(ms)` robi `ms` kroków czasu wirtualnego, a krok to tick w przód i należne zadania `TASK`.
  Zadanie okresowe wykona się więc w jednym skoku tyle razy co na układzie, a nie raz na jego końcu.

Lista jest zamknięta: nowe makro wchodzi z testem, którego bez niego nie da się napisać.

Harness pilnuje też wyniku:

- Werdykty pisze prosto na wyjście, więc nie znikają przy `LOG_LEVEL_NIL`, a logi firmware'u wcina, żeby jego `ERR` nie udawał werdyktu.
- Wyjście przed końcem przypadków to błąd, także z kodem `0`, bo reset firmware'u na hoście to `exit(0)`, i łapie je `atexit`.
- Program kończy się jedną linią z liczbami, np. `8 OK, 2 ERR`.

Programy uruchamia Forge, `opencplc --test`, wołany przez `make test`:

- każdy program startuje we własnym czystym katalogu i ma minutę, więc zawieszenie ucina Forge, a harness nie potrzebuje stróża ani `#ifdef`,
- z każdego programu zostaje jedna linia z udanymi sprawdzeniami na tle wszystkich, pod nią przy błędzie wyjście programu tak, jak je wypisał, przy jednym programie, `T=`, zawsze, a na końcu suma programów, sprawdzeń i czas.

## Tryb testu hosta

`hal/host` ma dwa tryby, a wybiera je define `HOST_TEST`.
Bez niego to platforma aplikacji HOST jak dziś, z nim zegar wirtualny i modele.
`HOST_TEST` czytają tylko `hal/host` i harness, bo gałąź testowa w reszcie Core albo w projekcie sprawdzałaby inny kod niż ten na układzie.

**Czekanie w testowanym kodzie przesuwa czas.**
`delay()` i `timeout()` kręcą się w `let()`, a pod `HOST_TEST` `let()` robi jeden krok harnessu, ten sam co `TEST_Run`.
Bez tego `delay()` czekałby na zegar, którego nikt nie rusza, i test wisiałby, aż utnie go Forge.
`let()` wołane z wnętrza zadania tylko przesuwa tick, żeby zadania się nie zagnieżdżały, bo na układzie czekające zadanie blokuje jedynie wątek zadań.
`sleep()` trzyma rdzeń, więc przesuwa zegar bez zadań, a wątki VRTS pod `HOST_TEST` nie startują do czasu ich modelu.
`UART_Send` pod `HOST_TEST` oddaje bajty harnessowi zamiast na konsolę, więc `TEST_Logged` widzi też linie krytyczne i paniki, które idą prosto na port.
Harness bierze tylko port konsoli, `DbgUart`, a ramki innych portów, np. Modbusa, zostają w buforze modułu, skąd czyta je test.
Logi i przedwczesne wyjście obsługuje harness, a zawieszenie Forge, więc w `hal/host` zostaje tylko zegar i modele.

**Model sprzętu przychodzi z pierwszym testem, który go potrzebuje, a nie na zapas.**
API modeli trzyma konwencję `USB_Host*` i `WPAN_Host*`, np. `FLASH_HostCut` albo `UART_HostPush`.
Najbliższe modele i testy, które je przyniosą:

| Model | Co daje | Pierwszy test |
| --- | --- | --- |
| flash | adresy, strony i ECC podwójnych słów układu, rzędy jak sterownik, zanik zasilania przed operacją i w jej połowie | `test_boot`, dalej `pdb`, `eeprom`, `jrn` |
| UART | bufor TX każdego portu i bajty wpychane na RX | Modbus FC15, komendy shella |
| GPIO, ADC | wejścia i próbki ustawiane przez test | warstwa PLC |
| I2C, SPI | magistrala z urządzeniem granym przez test | drivery z `dvr/` |
| VRTS, timery | wątki jako włókna i przerwania timerów pod `TEST_Run` | pętla `RENDER_Main` w ectra |

Kod hosta i harnessu pisze się przenośnie.
Windows i Linux będą się różnić tylko włóknami modelu VRTS, za jednym `#ifdef` w `hal/host`.
CI na Linuksie nie ma, więc działanie tam jest możliwe, ale niesprawdzane.

## Forge i `make test`

- `project_sources` pomija `.tests/` w katalogu głównym projektu, a nie każdy katalog o tej nazwie, bo projekty testowe Core same leżą w `.tests/`.
  To wymaga kodu, bo `DIR.iter_files` z xaeian wchodzi do katalogów z kropką i dziś taki plik trafiłby do obrazu.
- Makefile projektu dostaje cel `test`: archiwum Core w trybie testu raz na projekt, w `test/` jego katalogu buildu, a potem program z każdego pliku `.tests/*.c`.
  Listę programów daje `$(wildcard)` w makefile'u, więc nowy plik w `.tests/` nie wymaga przeładowania projektu.
- Ścieżki `-I` programu testowego to `.tests/`, katalogi projektu i drzew testu Core, więc test dołącza moduł po nazwie, np. `#include "task.c"`.
  Korzeń Core na końcu służy modułom spoza drzew testu, które przychodzą po ścieżce, np. `hal/stm32/sys/boot.c`.
- Dołączony moduł z `hal/stm32*` szuka nagłówków najpierw obok siebie, np. `boot.c` wziąłby rejestrowy `pwr.h` zamiast hostowego.
  Nagłówek hosta z tym samym strażnikiem, dołączony przed modułem, wyłącza taki nagłówek bez `-I-`, np. hostowy `pwr.h` przed `hal/stm32/sys/boot.c`.
- Każdy program startuje we własnym czystym katalogu pod `build/`.
- `make test` nie staje na pierwszym błędzie, a jego kod wyjścia to wynik całości.
- Dispatcher workspace'u przepuszcza `test` do aktywnego projektu.
- Projekt STM32 z `.tests/` dostaje MinGW obok `arm-gcc`.

```sh
make test               # wszystkie programy aktywnego projektu
make test T=test_frame  # jeden program, pełne wyjście
```

```text
INF test_frame 12/12 OK
INF test_verify 31/31 OK
ERR test_proto 8/10
ERR Test programs 2/3, checks 51/53 in 0.2s
```

## Testy Core

Testy Core leżą w `.tests/` w katalogu głównym Core, tak jak testy klienta w `.tests/` jego projektu:

```text
opencplc/develop/.tests/
├─ test_log.c    # program testowy modułu log
├─ test_boot.c
├─ data/forge.h  # klucz i podpis Forge z forge.py
├─ g081/         # projekt: test kompilacji STM32G081
├─ g0c1/
├─ wb55/
└─ uno/          # projekt: warstwa PLC na płytce Uno
```

- Plik `.c` bezpośrednio w `.tests/` to program testowy, katalog z `main.h` to projekt, czyli test kompilacji i test na płytce, `e2e/` to skrypty E2E, a każdy inny katalog to pomocnicy: `fake/` z podróbkami i `data/` ze stałymi wejściami i oczekiwanymi wartościami.
  Sam Core podróbek nie ma, bo jego modelem układu jest `hal/host`, a `fake/` służy modułom projektu klienta.
  `data/` pisze się ręcznie albo skryptem obok i commituje, a przebieg nic tam nie zapisuje, bo jego pliki zostają w czystym katalogu programu pod `build/`.
  Projekt testowy nie ma własnego `.tests/`, bo `.tests/` leży tylko w katalogu głównym.
- **`opencplc opencplc/<wersja>` ładuje sam Core**, a `make test` uruchamia jego programy testowe na komputerze z domyślnymi pokrętłami Core.
  Core nie ma własnego `main.h`, więc Forge generuje go do builda archiwum w katalogu buildu, a makefile kładzie w `.tests/`, pod tym samym `.gitignore` co projekty testowe.
- `make` projektu testowego buduje każdy plik Core, który wciąga jego konfiguracja, a `main.c` to szkielet, który ma się tylko zlinkować.
- **Projekt pod `opencplc/<wersja>/` nie ma `PRO_FRAMEWORK` i buduje się tym Core, w którym leży**, np. `opencplc opencplc/develop/.tests/g081`.
  Wersja w `main.h` kłamałaby na checkoucie taga, więc o Core decyduje położenie.
  Build idzie do `build/opencplc/<wersja>/...`, makefile i `flash.ld` lądują obok `main.h`, a Core dostaje na nie `.gitignore`.
- Nowy moduł albo poprawka błędu przychodzi z testem, który go sprawdza.
- Nowy chip albo płytka przychodzi z projektem w `.tests/`.
- Czysta logika z `hal/stm32*` trafia do testu przez osobny plik obok rejestrów, który dołącza bliźniak hosta, jak `hal/host/rf/ble_wb.c` albo rekordy flasha w `hal/stm32/per/flash_record.c`.
  Wydzielenie przychodzi przy najbliższej zmianie modułu, nie jako warunek wstępny, np. rozplatanie próbek w `ADC_LastSamples` przy porcie G4.
- **Port hosta z przepisanym algorytmem to kopia, a test kopii nic nie mówi o firmware.**
  Dziś tak jest z `pdb` i `eeprom`: `hal/host/per/pdb.c` to port `hal/stm32/per/pdb.c` z tym samym algorytmem i innym dostępem do flasha.
  Algorytm idzie do jednego pliku, host i STM32 różnią się już tylko dostępem do flasha, i dopiero wtedy te moduły dostają testy.

### Regresje z historii

Każdy z tych testów pilnuje błędu albo reguły, które już raz były w Core, a szczegóły przypadków niesie nagłówek pliku testu.

| Test | Sprawdza | Skąd | Czeka na |
| --- | --- | --- | --- |
| `test_log` | wyciszony poziom nie liczy argumentów | `8c82702` | logi w harnessie |
| `test_task` | pełna kolejka zwraca `false` | `f567eb2` | czas wirtualny |
| `test_cron` | odmowa wpisu bez handlera albo z pustym polem | `3006450` | czas wirtualny |
| `test_buff` | przepełnienie gubi najnowszą ramkę | `b51fdbf` | nic |
| `test_xmath` | odrzut próbek poza 1.5 × IQR | `b51fdbf` | nic |
| `test_ble_wb` | UUID zostaje w ogłoszeniu przy długiej nazwie | `fb260f1` | nic |
| `test_modbus_slave` | FC15 przez granicę rejestrów | `f567eb2` | model UART |
| `test_pdb`, `test_eeprom` | zanik zasilania i błąd zapisu w środku rekordu | `3f22f00`, `b51fdbf` | jeden algorytm, model flash |
| `test_boot` | scenariusze z `projects/boot/test` | prace nad `plain` i `key` | nic |
| zegary | wait states z tabel RM w obu zakresach | 2026-10-06 | wydzielenie tabel z `pwr_*.c` |

### Bez błędu w historii, z wysokim ryzykiem

- `print` ze wszystkimi `%` i wartościami granicznymi, bo przez niego idzie każdy log i każda odpowiedź shella.
- Makra z nasyceniem z `xdef.h` na granicach typów, bo przepełnienie w sterowaniu nie daje błędu, tylko złą wartość.

### Testy kompilacji

`make` w `.tests/g081`, `g0c1`, `wb55` i `uno` łapie rozjazd API, zanim trafi do klienta.
Te same projekty rosną w testy na płytce, opisane niżej.
`projects/test/core` nie kompiluje się do dziś, bo `PWM_ARR` zmieniło nazwę na `pwm_arr`, a `3a742ee` poprawiał include'y w 25 plikach.

## Testy na GitHubie

- **Core**, przy każdym pushu i PR: `make` w każdym projekcie testowym z `.tests/` i `make test` samego Core.
  Workflow robi checkout Core do `opencplc/ci/` w pustym katalogu i woła Forge jak człowiek.
  Nazwa jest stała, bo ref PR-a ma ukośniki, a ukośnik w nazwie wersji tworzyłby podkatalogi.
  Forge pochodzi z PyPI w wersji przypiętej w workflow, więc czerwony przebieg mówi o zmianie w Core, a nie w Forge.
  Build projektów Demo na Core z checkoutu przez `-f` dochodzi, gdy Demo przejdzie na obecne API, bo dziś na `develop` buduje się 5 z 16.
- **Projekt** woła reusable workflow `project.yml` z Forge, przypięty dokładnym tagiem wydania, które go przynosi:

```yaml
# .github/workflows/test.yml
name: Test
on: [push, pull_request]
jobs:
  test:
    uses: OpenCPLC/Forge/.github/workflows/project.yml@0.5.0
```

`project.yml` robi to, co człowiek w świeżym workspace: checkout repo do `projects/<nazwa repo>`, Python i Forge z PyPI w wersji z tagu, narzędzia z cache, ich `make` na PATH jak w nowej konsoli, a potem dla każdego projektu z repo `opencplc <nazwa> -y`, `make test` i `make`.
Wersję Forge `project.yml` ma wpisaną na sztywno, a pytest Forge pilnuje, żeby była tą z wydania.
Forge sam klonuje Core z `PRO_FRAMEWORK`, więc projekt nie potrzebuje w workflow nic więcej.

Obie strony trzymają się tych samych zasad:

- **CI wykonuje te same polecenia co człowiek**, więc w YAML nie ma logiki testów.
- **Jeden runner: Windows z narzędziami Forge.**
  Te same arm-gcc, MinGW i make co na komputerze dewelopera dają te same ostrzeżenia i ten sam wynik.
  W prywatnym repo minuta Windows kosztuje więcej niż Linuksa, o czym `tests.md` Forge mówi klientowi.

## Testy na płytce

Komputer robi testy jednostkowe i modułowe, ale nie widzi zegarów, sekwencji flasha, RTC, radia ani wejść i wyjść PLC.
To sprawdza firmware, który na prawdziwej płytce testuje się sam i podaje wynik na konsolę, bez logiki po stronie komputera.
Projekty `.tests/g081`, `g0c1`, `wb55` i `uno` przestają być wtedy samymi szkieletami do kompilacji.

- **Test na płytce to projekt z `#define PRO_TEST true` w `main.h`.**
  Harness z `lib/sh/` jest w każdym buildzie, a `--gc-sections` zostawia go tylko tam, gdzie firmware go woła; poza tym to zwykły projekt, który CI kompiluje przy każdym pushu.
- **Jedno polecenie: `make run` wgrywa firmware, czeka na wynik z konsoli i kończy się kodem `0` albo `1`.**
  Forge otwiera konsolę przed wgraniem, więc żadna linia nie ginie.
  CI nigdy nie woła `make run`, więc brak płytki w CI niczego nie psuje.
- **Harness i wynik są te same co na komputerze**: `TEST_Cases()`, makra `TEST_*`, linie `OK` i `ERR`, a na końcu `8 OK, 2 ERR`.
  Na układzie przypadki woła wątek `TEST_Main` obok `DBG_Loop`, bo `main()` należy do firmware'u.
- **Reset w trakcie to błąd**, jak `exit(0)` na komputerze: harness zaczyna od linii startu, więc drugi start Forge widzi i zgłasza.
  Test, który resetuje płytkę celowo, przynosi ze sobą zapis fazy, np. w domenie backup.
- **Limit to minuta ciszy na konsoli**, a nie minuta całości, bo test na płytce może trwać długo i mówić po drodze.
- **Port konsoli Forge znajduje jak programator**: port przypięty do projektu, a bez przypięcia wirtualny COM ST-Linka, który wgrywa płytkę.
  Nucleo z konsolą na VCP daje więc programator i konsolę jednym kablem.
- **Co podpiąć, mówi nagłówek `main.c` projektu**: płytka, kable i pętle, np. wyjście `TO1` na wejście `DI1` na Uno.
  Brak pętli test zgłasza wprost, np. `DI1 nie widzi TO1, brak pętli?`.
- Klient robi to samo osobnym projektem z `PRO_TEST` dla swojej płytki.

| Projekt | Płytka | Pierwsze testy |
| --- | --- | --- |
| `g081/` | Nucleo z G0 | zegary, w tym `RCC_16MHz` po `RCC_2MHz` |
| `wb55/` | płytka z WB55 | zapis flasha obok pracującego CPU2, RTC i LSE |
| `uno/` | sterownik Uno | wejścia i wyjścia PLC przez pętle |

Każdy test na płytce przychodzi z błędem albo zmianą, która go potrzebuje, tak jak modele hosta.

## Testy end-to-end

- **E2E steruje płytką z zewnątrz**: skrypt Python wgrywa firmware przez Forge, rozmawia z nim przez konsolę, BLE albo Modbus i sprawdza całość, razem z Forge i narzędziami produktu.
  Tak działa dziś `projects/boot/lock_test.py`: blokada przez `--lock` i aktualizacja pod nią.
- To osobna warstwa, bo potrzebuje logiki po stronie komputera, a test na płytce ma jej nie mieć.
- **Forge nie dostaje dla E2E celu make ani runnera**: skrypt to zwykły program z kodem wyjścia, a jego ostatnia linia ma ten sam format, np. `3 OK`.
  Z Forge bierze klocki, które już są: `--program`, `--lock` i przypięty ST-Link.
- E2E Core leży w `.tests/e2e/`, a E2E produktu w jego repo, np. aktualizacja Readera przy działającym BLE.
- Uruchamia je człowiek przed wydaniem, na tych samych płytkach co testy na płytce.

## Warunek wydania

`develop` Core przechodzi na `main` i dostaje tag tylko przy zielonym CI na tym commicie, po testach na płytce i po E2E.
Host nie widzi zegarów, sekwencji rejestrów flasha ani radia, a tam leży połowa błędów z historii:

| Test | Sprawdza | Skąd | Warstwa |
| --- | --- | --- | --- |
| `projects/boot/lock_test.py` na G081 i WB55 | blokada i aktualizacja pod nią | `4f26c41` | E2E Core |
| aktualizacja Readera przy działającym BLE | zapis flasha obok pracującego CPU2 | `a12e464`, `8af0576` | E2E Readera, sam zapis na płytce w `wb55/` |
| BLE Readera pod `key` po ciepłym i zimnym resecie | zegar bootloadera, flagi IPCC | 2026-10-06 | E2E Readera |
| RTC po ustawieniu i po odcięciu zasilania | `DBP`, `PRER`, `RSF`, siła LSE | `68983cd`, `0ab7656` | na płytce, odcięcie zasilania ręcznie |

Znany błąd bez testu: na G0 `RCC_16MHz` po `RCC_2MHz` zostaje w trybie low-power run, a poprawka przychodzi razem z testem na płytce w `g081/`.

## Przejście istniejących testów

- **`projects/test/`**:
  - `core`, `usb` i `ble` przechodzą do `.tests/` Core, po jednym programie na moduł, na harnessie zamiast makra `check()`,
  - `pdb` przechodzi dopiero ze scaleniem algorytmu, bo dziś sprawdza port hosta, nie firmware, i z tego samego powodu czekają przypadki `crc` i `pwm` z `core`: host ma własny CRC programowy i własne kopie presetów oraz makr PWM,
  - `g081`, `g0c1` i `wb55` zostają `main.c` projektów `.tests/g081`, `g0c1` i `wb55`,
  - `clock` zostaje w workspace, bo mierzy sprzęt, a `vrts` do czasu modelu VRTS.
- **reader** dostaje `.tests/` dla `frame.c`, `verify.c` i `proto.c`, czystej logiki, która psuje się po cichu, oraz workflow `test.yml`.
  Dzięki dołączaniu modułów nie czeka na żaden model.
- **`projects/boot/test`** przechodzi w etapie 1 do `.tests/test_boot.c` Core, a jego stub flasha staje się modelem flasha w `hal/host`.
  `forge.h` z `forge.py` trafia do `.tests/data/` jako commitowane dane testu, generowane na nowo przy zmianie formatu obrazu.
- **ectra**, falownik, jest pierwszym klientem, bo testy ma już jako osobny projekt `foc-tests`.
  Przypadki jednostkowe, np. `cases/math.c`, idą do `.tests/` w `foc-sig` i `foc-ifc`, a cały `foc-tests` zostaje na własnym runnerze do czasu modelu VRTS i timerów.

## Celowo poza planem

- Testy samego Forge: pytest tego repo to jego własna sprawa.
- Test jako aplikacja HOST z własnym `main()` i licznikiem `pass`, bo nie złapie resetu, zawieszenia ani logów.
- Mocki, generowane jak w CMock albo przez `--wrap` linkera: sprawdzają, czy moduł zawołał funkcję z takimi argumentami, więc sypią się przy refaktorze.
  Model hosta odpowiada jak sprzęt, a test sprawdza stan, czyli zachowanie firmware'u.
- Zewnętrzny framework:
  - Ceedling to drugi system budowania w Ruby obok Forge i make, z własną kopią ścieżek i define'ów, a źródło linkuje po nagłówku, więc `static` zostaje niewidoczne,
  - Unity, cmocka i biblioteki z jednego nagłówka dałyby tylko makra sprawdzeń, a czas wirtualny, logi, stróż i łapanie resetu i tak zostają nasze,
  - frameworki C++ nie skompilują dołączonego źródła C.
- Symulator STM32 z blokami rejestrów.
- Pokrycie, adnotacje w PR i podsumowania joba: linia z plikiem i numerem w logu wystarczy.
- CI na Linuksie i szablony innych CI.
- Płytki w CI, np. self-hosted runner z podpiętym sprzętem: testy na płytce i E2E uruchamia człowiek przed wydaniem.
- Inne pokrętła w testach niż w firmware: `.tests/defines.h` z blokiem na końcu `main.h` przyjdzie z pierwszym testem, który tego potrzebuje, np. sprawdzającym komunikaty DBG.

## Etapy

0. **CI na tym, co już jest**:
   - Forge: projekt spod katalogu wersji, budowany tym Core, w którym leży, i wydanie z tagiem, bo CI Core przypina Forge z PyPI,
   - Core: `.tests/g081`, `g0c1`, `wb55` i `uno` z `.gitignore`, a CI robi na nich `make` przy każdym pushu,
   - od tego etapu obowiązuje warunek wydania.
1. **Pierwszy zielony `make test`**:
   - Forge: `.tests/` poza firmware'em, cel `test`, `--test` z limitem czasu, MinGW dla STM32 i sam Core jako cel `make test`,
   - Core: harness z przechwytywaniem logów i łapaniem wyjścia, a `HOST_TEST` z zegarem wirtualnym i krokiem w `let()`,
   - Core: `.tests/` z testami `core`, `usb` i `ble` z `projects/test/` i testy regresji, które nie czekają na model: `log`, `task`, `cron`, `buff`, `xmath` i `ble_wb`,
   - Core: bootloader z `projects/boot/test` w `.tests/test_boot.c`, na modelu flasha w `hal/host`,
   - CI: `make test` w Core i `project.yml` dla projektów,
   - `tests.md` w Forge, osobno jak `boot-lock.md`, a w readme Forge krótka sekcja z linkiem, readme Core bez zmian,
   - ectra jako pierwszy klient: `.tests/` i workflow, po niej reader.
2. **Modele po kolei, każdy z testem, który go przynosi**:
   - `pdb` i `eeprom` na modelu flasha po scaleniu ich algorytmu,
   - UART z Modbusem FC15 i shellem,
   - GPIO i ADC z warstwą PLC,
   - I2C i SPI z driverami,
   - VRTS i timery z ectra,
   - tabele zegarów przy najbliższej zmianie `pwr_*.c`.
3. **Testy na płytce**:
   - Core: harness na układ, z linią startu i wątkiem `TEST_Main`,
   - Forge: `PRO_TEST`, `make run` z wynikiem z konsoli i port konsoli przypięty albo z ST-Linka,
   - pierwszy test: zegary G0 w `g081/` razem z poprawką `RCC_16MHz` po `RCC_2MHz`,
   - `uno/` z pętlami wyjść na wejścia.
4. **E2E**: `.tests/e2e/` w Core, a pierwszy `lock_test.py` przy najbliższej zmianie blokady.

Forge z nową funkcją wychodzi przed Core, który jej potrzebuje, więc CI Core zawsze przypina wydanie.
Etap 0 nie czeka na nic, po etapie 1 modele idą w dowolnej kolejności, a etapy 3 i 4 nie czekają na modele.
