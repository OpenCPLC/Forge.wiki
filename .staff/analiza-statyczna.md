# Analiza statyczna w OpenCPLC: wstępny plan

## Cel

Wyłapywać przed wgraniem na sterownik błędy, których zwykłe narzędzia nie widzą, bo nie znają
VRTS: wątek, który nie oddaje procesora, za mały stos, oddawanie procesora w przerwaniu.

## Gdzie co leży

- **Reguły** we frameworku, razem z VRTS. Każda wersja frameworka ma własne.
- **Silnik** w Forge, jako osobny moduł, który nic nie wie o reszcie Forge.
- **clang-tidy** jako dodatek instalowany na życzenie, uruchamiany własnym poleceniem `make`.

## Kolejność

1. **clang-tidy** z własnym zestawem reguł, bez MISRA.
2. **Alokator**: atrybuty `ownership_returns` i `ownership_takes` na `heap_alloc` i `heap_free`.
   Wycieki i podwójne zwalnianie wyłapie wtedy analizator clanga.
3. **Proste reguły VRTS** w `CustomChecks`: nieskończona pętla bez `let`, `delay` lub
   `timeout`, wywołanie `sleep()`, oddanie procesora w przerwaniu, `heap_new` bez `heap_clear`.
4. **Pomiar na żywo**: najdłuższy czas, przez jaki wątek trzyma procesor, i największe zużycie
   stosu. Podgląd w konsoli.
5. **Graf wywołań z gcc** (`-fcallgraph-info=su`): zapas stosu każdego wątku w raporcie po
   kompilacji, obok FLASH i RAM. Z grafu także lista funkcji oddających procesor, żeby reguła
   pętli nie podnosiła fałszywych alarmów.

## Ryzyka

- Wywołania przez wskaźnik na funkcję to dziury w grafie.
- Przy LTO graf powstaje dopiero na etapie linkowania.
- Wynik dla stosu obowiązuje tylko przy tym poziomie optymalizacji, przy którym go liczono.
- Każda zmiana API VRTS pociąga za sobą zmianę reguł.
