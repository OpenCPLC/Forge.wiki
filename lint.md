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
subject: How make lint checks a chip build with Forge rules, cppcheck and the gcc analyzer, which rules a project turns on, which known rules stay out, and how to write an exception
keywords: lint, static analysis, make lint, VRTS, interrupt, heap, stack, stack margin, switch, enum, volatile, static, include, main.h, MISRA C, CERT C, CWE, BARR-C, Power of Ten, cppcheck, gcc -fanalyzer, lint.yaml, Forge, OpenCPLC
-->

# Lint

`make lint` checks threads and interrupts, stacks, values and headers of a project, then runs cppcheck and the gcc analyzer.
It looks for defects the compiler does not report: an interrupt that waits or uses the heap, a thread that outgrows its stack, a `switch` getting a value nothing handles.
Findings name their rule and its norms, if any: CWE, CERT C, MISRA C:2012, BARR-C:2018 or Power of Ten.
Forge basics are in the [readme](https://github.com/OpenCPLC/Forge/blob/main/readme.md).

Most projects need only [Running](#running).
`lint.yaml` comes in only to change [stack margins](#stack), turn on [more rules](#rules-a-project-turns-on) or keep [exceptions](#exceptions).

## Running

```sh
make lint
```

Lint checks the last build, so `make lint` builds first.
On Windows the first run installs cppcheck into Forge tools.
On Linux cppcheck 2.17 or newer and arm-none-eabi-gcc 14 or newer have to be on `PATH`.

Findings print like compiler warnings: place, rule, what is wrong and norms.

```text
projects/app/sensor.c:42:3: heap-owner: `sensor_read` frees every block of the thread calling it [CWE-416, CERT MEM30-C]
ERR Lint checks 19/20 in 35.8s
```

The last line counts checks that found nothing, as `make test` counts its programs.
Any finding left gives exit code `1`, so CI stops.

## After every build

Each chip build prints stack use of every thread below FLASH and RAM.
Forge rules on threads and files run there too, as warnings that stop nothing.

```text
FLASH 41.7kB / 512kB (8%)
RAM 25.1kB / 192kB (13%)
STACK DBG_Loop 716B / 1024B (70%, max 75%, at least)
```

Stack use is the deepest call path from the thread function, plus what each thread switch leaves on its stack.
`max` is what the thread margin allows, see [Stack](#stack).
`at least` means the path calls through pointers or into libraries, so real depth can be greater.

## Rules on by default

These rules look for defects in Core and the project alike.
`static-scope`, `conversion`, `fixed-width` and `cppcheck-style` ask for a form instead, so they check project code alone, as every rule a project turns on does.

### Threads and interrupts

| Rule | Finds | Norms |
| --- | --- | --- |
| `irq-yield` | interrupt calling `let`, `delay` or `timeout` | CWE-479, CERT SIG30-C |
| `irq-heap` | interrupt calling a heap function: `heap_new`, `malloc` and the like | CWE-364, CERT SIG30-C |
| `irq-log` | interrupt writing to the console buffer threads use too | CWE-479, CERT SIG30-C |
| `irq-volatile` | variable an interrupt writes and a thread polls in a loop, without `volatile` | BARR-C 1.8, CERT DCL22-C, CWE-362 |
| `thread-hold` | thread calling `sleep`, which holds the core | CWE-1322 |
| `heap-owner` | `heap_clear` outside a thread function | CWE-416, CERT MEM30-C |
| `heap-cleared` | thread taking blocks from `heap_new` and never calling `heap_clear` | CWE-401, CERT MEM31-C |

Interrupts are handlers from the vector table and functions drivers get for their interrupts, as arguments or in fields.
Rules follow the call graph gcc writes after inlining and skip functions the linker leaves out of the image.
Threads and interrupts started inside macros hide their arguments, so rules skip them and a warning says where.
Panic ends the program, so interrupts may log through `panic`.

`volatile` is asked for only where a thread polls: the compiler may keep a variable in a register and never see an interrupt write it.
`while(!flag) {}` needs `volatile`, `while(!flag) let();` does not, since calling into another file makes the compiler read `flag` again.
So do calls through pointers, `asm` and `__disable_irq()`.
Single reads per call, ring indexes and reads with interrupts masked need nothing either.

### Stack

| Rule | Finds | Norms |
| --- | --- | --- |
| `recursion` | function calling itself, directly or through others | MISRA C 17.2, CWE-674 |
| `stack-fit` | thread whose deepest path leaves less than 25% of its stack free | CWE-787 |

Stack use is a floor, as calls through pointers and into C library functions hide what they add, so each thread keeps part of its stack free.
Findings point at `thread()` calls, where projects choose stacks.
`stack-margin: 20` in project `lint.yaml` sets another margin for every thread, and entries with thread names from `STACK` lines set it per thread:

```yaml
stack-margin: # the other threads keep 25%
  DBG_Loop: 10
  loop: 40
```

Margins are whole percents from 0 to 99, and 0 checks overflow alone.

### Values

| Rule | Finds | Norms |
| --- | --- | --- |
| `switch-default` | `switch` without `default` that may get a value no `case` names | CERT MSC01-C, CWE-478 |
| `status-used` | returned `status_t` nobody reads | CERT EXP12-C, CWE-252 |
| `float-literal` | `float` math meeting a `double` constant, a literal without `f` | MISRA C 10.7, BARR-C 5.4.b, CWE-1176 |
| `conversion` | narrowing or change of sign without an explicit cast | MISRA C 10.3, CWE-197 |
| `fixed-width` | variable, field, parameter or return typed `int`, `short`, `long`, `signed char` or `unsigned char` | MISRA C Dir 4.6, BARR-C 5.2 |

Every value a `switch` may get needs its handling: a `case` or `default`.
`default` is not needed when cases cover them all: every value of its type, such as 0 to 255 of `uint8_t`, every value a mask leaves, or every enumerator of a closed enum.

```c
switch(raw & 3) { case 0: ...; case 1: ...; case 2: ...; case 3: ...; } // all four, no default
switch(mode) { case MODE_Idle: ...; case MODE_Run: ...; case MODE_Stop: ...; } // closed enum
```

An enum is closed when every value entering it from another type, anywhere in the application, is checked to be one of its enumerators.
`mode++` without a bound or an unchecked cast opens it, and then each `switch` over it needs `default`.

```c
uint8_t raw = frame[0];
if(raw > MODE_Stop) return ERR; // MODE_Idle = 0, MODE_Run = 1, MODE_Stop = 5
act((MODE_t)raw); // 2, 3 and 4 still pass, so MODE_t stays open
```

A range proves nothing when the enum has gaps, as above, while constants, checks of exact values or a clamp right after conversion do.
Raw bytes from `memcpy`, from `load` functions of `lint.yaml` or from unions need a check later in the same function.

`status-used` wants every returned `status_t` read: by `if`, `return` or assignment.
Only the status type from `roles` of Core counts, and `misra-17.7` asks the same of every returned value.
Where failure changes nothing, a cast to `void` says so and keeps that decision in sight:

```c
if(EEPROM_Write(&eeprom, KEY, value)) return ERR; // the caller hears of it
(void)UART_Send(&dbg_uart, line, len); // a lost log line changes nothing
```

`float-literal` keeps `float` math in `float`.
A literal without `f` is `double`, and an operation with it takes the `float` beside it to `double`.
WB55 computes `double` in software, and G0, with no FPU at all, still takes longer for it than for `float`:

```c
if(x > 0.5) ... // a double comparison, 0.5f keeps it float
y = x * (1.0 / 3.0); // the constant folds, yet the product stays double
```

Whether an application computes in `float` or `double` is its own choice.
So a `double` variable passes, and so do logs with `%f` and a literal only assigned, which converts once, when compiling.
Narrowing back to `float` is left to `conversion`, which also catches `sqrt` where `sqrtf` was meant.
MISRA C 10.7 asks the same of any result of an operation meeting a wider operand.
BARR-C 5.4.b goes further and wants `f` on every single-precision constant, even one only assigned.

`conversion` compiles project sources again with `-Wconversion`, and Core stays out of it.
Widening, such as `uint16_t a = b;` with `b` of `uint8_t`, passes without a cast, since it loses nothing.
Narrowing and a change of sign need a cast, which shows that losing upper bits or the sign is intended: `uint8_t low = (uint8_t)value;`.
gcc tracks no range through a shift or a clamp, so it asks for a cast after them too, such as `(uint8_t)(value >> 8)`.
A mask without the `u` suffix is signed, so `reg &= ~MASK` changes the sign as well, and the fix belongs to the mask itself: `#define MASK 0x04u`.

`fixed-width` asks for `int32_t` and its kin, since the width of `int` and `long` differs between chips and systems: `long` has 32 bits on Windows and 64 on Linux.
`float` and `double` pass, as IEEE 754 fixes their width wherever OpenCPLC runs, and `float32_t` would only rename them.
`main` keeps its `int`, and a function Core declares keeps the types Core gave it.

### Files and headers

| Rule | Finds | Norms |
| --- | --- | --- |
| `header-object` | variable defined in a header | MISRA C 8.6, BARR-C 4.2 |
| `header-guard` | header without an `#ifndef` guard, even with `#pragma once` | MISRA C Dir 4.10, CERT PRE06-C |
| `extern-in-c` | `extern` in a `.c` file | MISRA C 8.5, CERT DCL40-C |
| `own-header-first` | source file not starting with its own header | MISRA C 8.4, BARR-C 4.3 |
| `static-scope` | project function or variable no header declares, without `static` | MISRA C 8.7, 8.8, CERT DCL15-C |
| `include-form` | `#include` in quotes for another tree, or in angle brackets for its own | |
| `config-order` | default under `#ifndef` in a header that `main.h` cannot reach | CERT DCL40-C |
| `config-unread` | setting in `main.h` that no file reads, or that a file defines without `#ifndef` | MISRA C 2.5 |

`static-scope` wants `static` on what no header declares: it stays in its file, and other files may reuse its name.
`main` and interrupt handlers stay global, since startup code calls them by name, and Core is not checked.

`include-form` lets each `#include` show where its file comes from: quotes for the same tree, angle brackets for any other.
Trees are the project, Core, code of others under `vendor` and the toolchain, so projects write `#include <uart.h>` and Core writes `#include <stm32g0xx.h>`.
`main.h` and `boot.h` configure the build, so they always come in quotes.
No norm asks for this: it is OpenCPLC house style.

Module settings have defaults under `#ifndef` in their headers, and `main.h` changes them.
`config-order` checks that each such header includes `main.h` above its defaults, directly or through another header: otherwise one file builds with a default and the rest with the setting.
`config-unread` checks that each setting in `main.h` reaches a file that reads it, so typos and renamed settings never pass silently.
Names starting with `PRO_` and `BOOT_` belong to Forge and stay out.

## Rules a project turns on

These rules are off by default, and a project turns them on in its `lint.yaml`:

```yaml
rules: [no-heap, misra-15.5, function-length]
```

They check only code the project writes.
Core is the framework, tested on its own, and writes some of these forms on purpose, such as logs taking a format with arguments.
A macro of Core or of a header of others stays theirs, even where a file of the project expands it.
Default rules cannot be turned off: findings that are right go to exceptions.

### Heap

| Rule | Finds | Norms |
| --- | --- | --- |
| `no-heap` | project code calling a heap function: `heap_new`, `malloc` and the like | MISRA C 21.3 |

`no-heap` is off by default: unlike a typical RTOS, VRTS never switches threads in the middle of an allocation, and interrupts stay out of the heap.
A VRTS thread gives up the core only itself, through `let()`, and `irq-heap` keeps interrupts out of the heap.
A block from `heap_new` is freed by `heap_clear` of the thread that took it, which `heap-owner` and `heap-cleared` check.
When memory runs out, the program stops in `vrts_panic` instead of getting `NULL`.
Fragmentation and a varying allocation time remain, so a product that must run on static memory alone turns on `no-heap`.

### MISRA C

Each rule of MISRA C:2012 that `misra.py`, the MISRA addon of cppcheck, checks turns on by its number, such as `misra-15.5`.
The version of cppcheck decides which rules the addon knows, and `make lint` names a number it does not know.
Rules asked for most:

- `misra-15.1`: no `goto` (Power of Ten 1, BARR-C 1.7.c)
- `misra-15.5`: one `return`, at the end of a function (BARR-C 6.2.c)
- `misra-15.6`: braces around every body of `if`, `else`, `for` and `while` (BARR-C 1.3.a)
- `misra-15.7`: `else` closing every chain of `if` and `else if` (BARR-C 8.2.d)
- `misra-16.4`: `default` in every `switch` (BARR-C 8.3.b)
- `misra-14.4`: only Boolean conditions, `if(status != OK)` in place of `if(status)`
- `misra-17.7`: every returned value read, not only `status_t` (Power of Ten 7)
- `misra-19.2`: no `union`
- `misra-11.4`: no cast between pointer and integer
- `misra-18.4`: no `+` or `-` on pointers
- `misra-17.1`: no features of `<stdarg.h>`
- `misra-20.10`: no `#` or `##` in macros
- `misra-12.1`: parentheses in every mix of operators (BARR-C 1.4.a)

### Other rules of form

Forge checks these itself, since the addon lacks them:

| Rule | Finds | Norms |
| --- | --- | --- |
| `no-continue` | `continue` | BARR-C 1.7.d |
| `constant-left` | `==` or `!=` with its constant on the right | BARR-C 8.6.a |
| `function-length` | function holding over 60 lines of code | Power of Ten 4, BARR-C 6.2.a |
| `no-function-macro` | macro with parameters | MISRA C Dir 4.9, BARR-C 6.3.a |
| `no-function-pointer` | variable, field or parameter pointing to a function | Power of Ten 9 |

## Rules left out

Well-known rules of Power of Ten and BARR-C stay out of lint when no tool can check them, or when names of Core would clash with them.

| Rule | Left out because | Norms |
| --- | --- | --- |
| a bound on every loop that a tool proves | neither cppcheck nor gcc proves loop bounds, and Power of Ten itself exempts the endless loop of a thread | Power of Ten 2 |
| two assertions in each function and every parameter checked | data is checked where it enters the program, code past that trusts it, and what is known at build time goes to `_Static_assert` | Power of Ten 5, 7 |
| `g_`, `p_` and `b_` prefixes, lowercase type names, names of 3 characters or more | names of the API of Core, such as `UART_Send` and `UART_t`, stand in every file of a project, which would then mix two styles | BARR-C 5.1.a, 7.1 |

<!-- group -->
## Exceptions

Findings that are right by design get exceptions in `lint.yaml`: rule, then place and reason.

```yaml
except:
  recursion:
    lib/ext/nanopb/: Protocol messages nest three levels at most
  thread-hold:
    main.c:calibrate: Measurement needs 50ms of quiet bus, other threads wait
```
<!-- /group -->

- Places are paths from the folder of `lint.yaml`, written as in `.gitignore`.
  `:name` narrows a place to one function, variable or setting.
  Places starting with `*` go in quotes, since YAML reads `*` as an alias.
- For `switch-default` a place may also be where a value enters the enum, so projects vouch for their own entries even when the `switch` lies in Core.
- Exceptions without reasons are refused, and `make lint` fails.
- Exceptions silencing nothing print warnings, so none outlives its code.
- Projects silence only their own code, and Core keeps its own exceptions.

## `lint.yaml`

`lint.yaml` sits at the root of Core and, when needed, of a project:

- `roles`: what functions of its API do
- `vendor`: code of others, which rules, cppcheck and the analyzer skip
- `rules`: rules the project turns on
- `stack-margin`: stack margin of its threads, when not 25%
- `except`: exceptions with reasons

<!-- group -->
Core describes its whole API: functions that yield or hold the core, use the heap, start threads, register interrupts, write to the console, end the program or load raw bytes, plus the status type and the thread switch frame of each CPU.
Projects add their own code to those lists, such as callback fields of their drivers or their functions loading bytes:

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

Unknown keys are errors naming them.
Roles only Core sets, such as `thread`, have no place in projects, while `rules` and `stack-margin` belong to projects alone.
Without `lint.yaml` in Core, only cppcheck with `fixed-width`, the analyzer with `static-scope` and `conversion`, and the first four file rules run.

## Under the hood

### gcc warnings

Every chip build compiles with warnings for MISRA C rules gcc can check:

- `-Wundef`: 20.9
- `-Wvla`: 18.8
- `-Wshadow`: 5.3
- `-Wimplicit-fallthrough`: 16.3
- `-Wwrite-strings`: 7.4
- `-Wstrict-prototypes`: 8.2
- `-Wcast-function-type`: 11.1
- `-Wcast-qual`: 11.8
- `-Wall`: 9.1, 13.2, 17.3 and 17.4

### cppcheck and analyzer

`make lint` runs cppcheck with its warning, performance, portability and style checks, and compiles every source again with `-fanalyzer`.
Style notes, such as a pointer a function writes nothing through, which may then point to `const`, come only from project code and show under `cppcheck-style`.
Both check the application and its bootloader, each with its own defines.
cppcheck reads copies of sources without headers under `vendor`, such as chip headers, which gives the same findings three times faster, and its dump of types and values feeds value rules.
Sources stopped without them by `#error` or unknown macros, such as nanopb messages checking their `pb.h`, go again with every include path.
Those still unread print warnings, since neither cppcheck nor value rules see them.
Forge deletes `.dump` and `.ctu-info` files cppcheck leaves beside the copies.
Findings keep names their tools give, such as `comparePointers` or `Wanalyzer-malloc-leak`, with CWE numbers when known.
`shiftNegativeLHS` stays out, since gcc defines shifts of negative values.
`redundantAssignment` stays out too: it takes `x = (int16_t)x` of a `uint16_t x` for the value `x` had, though the cast changes every value from `0x8000`, so it flags correct code and its fix would break it.
Sources the analyzer cannot compile are findings of their own, so the check never passes on code nobody analyzed.
Code of others under `vendor` is left out: its own project checks it.

Rules of MISRA C a project turns on come from `misra.py` over the dumps of project sources alone, one process each, with every other rule suppressed.
Directives of Core leave those dumps first, which halves them.
`opencplc.exe` runs the addon with the Python it holds, so none has to be installed.
