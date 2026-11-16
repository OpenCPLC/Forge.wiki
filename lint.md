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
subject: How make lint checks a chip build with Forge rules, cppcheck and the gcc analyzer, which rules a project turns on, and how to write an exception
keywords: lint, static analysis, make lint, VRTS, interrupt, heap, stack, switch, enum, volatile, MISRA C, CERT C, CWE, BARR-C, cppcheck, gcc -fanalyzer, lint.yaml, Forge, OpenCPLC
-->

# Lint

`make lint` checks a project's chip build: Forge rules on VRTS, stacks, values and headers, then cppcheck and `gcc -fanalyzer`.
Every finding cites norms behind its rule: CWE, CERT C, MISRA C or BARR-C.
Code review then sees a known class of defect, not someone's taste.
Forge basics are in the [readme](https://github.com/OpenCPLC/Forge/blob/main/readme.md).

## Running

```sh
make lint
```

Lint reads the last build, so `make lint` builds first.
On Windows the first run installs cppcheck into Forge tools without asking.
On Linux cppcheck 2.17 or newer has to be on `PATH`.
Findings print like compiler warnings: place, rule, what happens and norms.

```text
projects/app/sensor.c:42:3: heap-owner: `sensor_read` frees every block of the thread calling it [CWE-416, CERT MEM30-C]
ERR Lint checks 15/16 in 35.8s
```

The last line counts checks that found nothing, as `make test` counts its programs.
Any finding left makes exit code `1`, so CI stops.

## After every build

Each chip build prints stack use of every thread below FLASH and RAM.
It also runs Forge rules on its call graph and files, and their findings are warnings that stop nothing.

```text
FLASH 41.7kB / 512kB (8%)
RAM 25.1kB / 192kB (13%)
STACK DBG_Loop 716B / 1024B (69%, at least)
```

Stack use is the deepest call path from the thread function, plus what each thread switch leaves on its stack.
`at least` means the path calls through pointers or into libraries, so real depth can be greater.

## Forge rules

| Rule | Finds | Norms |
| --- | --- | --- |
| `irq-yield` | interrupt calling `let`, `delay` or `timeout` | CWE-479, CERT SIG30-C |
| `irq-heap` | interrupt touching the heap | CWE-364, CERT SIG30-C |
| `irq-log` | interrupt writing to the console buffer that threads use too | CWE-479, CERT SIG30-C |
| `irq-volatile` | variable without `volatile` that an interrupt writes and a thread reads | BARR-C 1.8, CERT DCL22-C, CWE-362 |
| `thread-hold` | thread calling `sleep`, which holds the core | CWE-1322 |
| `heap-owner` | `heap_clear` outside a thread function | CWE-416, CERT MEM30-C |
| `heap-cleared` | thread taking blocks from `heap_new` and never calling `heap_clear` | CWE-401, CERT MEM31-C |
| `recursion` | function calling itself, directly or through others | MISRA C 17.2, CWE-674 |
| `stack-fit` | thread whose deepest path does not fit its stack | CWE-787 |
| `switch-enum` | `switch` without `default` over an open enum | CWE-478 |
| `header-object` | variable defined in a header | MISRA C 8.6, BARR-C 4.2 |
| `header-guard` | header without an `#ifndef` guard, even with `#pragma once` | MISRA C Dir 4.10, CERT PRE06-C |
| `extern-in-c` | `extern` in a `.c` file | MISRA C 8.5, CERT DCL40-C |
| `own-header-first` | source file not starting with its own header | MISRA C 8.4, BARR-C 4.3 |

VRTS and stack rules read the call graph gcc writes with `-fcallgraph-info=su` after inlining.
So they follow indirect calls too and check code that really runs.
Interrupts are handlers from the vector table and functions that drivers take to serve their interrupts, as arguments or in fields, even through casts.
Threads and interrupts started inside macros hide their arguments, so rules skip them and warnings point to where they start.

Panic ends the program, so logging from an interrupt through panic does not break `irq-log`.
`irq-volatile` also takes inlined functions from source, so helpers count in their callers' context.
When gcc inlines a function into an interrupt but keeps a plain copy for other callers, the function counts only where the graph shows that copy.
Writes through pointer fields land in the objects the fields point at, so the fields themselves need no `volatile`.

## Closed enum

`switch` over an enum needs no `default` when the enum is closed in the whole application: every value of another type that enters it is proven to be one of its enumerators.
Proof comes from constants, checks before conversion, or checks in all callers of functions that pass the value on.
Then `-Wswitch` names any enumerator that later changes add and the `switch` misses.

```c
uint8_t raw = frame[0];
if(raw > MODE_Stop) return ERR;  // MODE_Idle = 0, MODE_Run = 1, MODE_Stop = 5
act((MODE_t)raw);                // 2, 3 and 4 still pass, so MODE_t stays open
```

Values of other types enter an enum through assignment, cast, argument or `return`.
Proof assumes every expression of the enum's own type already holds one of its enumerators.
So state machines stepping their own enum need no further proof: `if(e < LAST) e++`, `(E_t)((e + 1) % 3)`, or wrapping past the last enumerator to the first.
A range alone proves nothing when the enum has gaps, as above.
Arithmetic enters too: `state++` is proven only inside a `for` loop bounded below the last enumerator.

Raw bytes reach enum variables and fields through `memcpy`, functions listed under `load` in `lint.yaml` (such as `FLASH_Load` or `UART_Read`), byte pointers, and other members of a union.
Such variables and fields are proven by comparisons later in the same function, or by values their writes give: zero from `memset`, or proven values assigned to union members.
`memcpy` from objects of the same type copies typed values, not raw bytes.
Static objects hold zeros wherever their initializers do not reach, so enums without a zero enumerator are open there.

`switch` over integers without `default` is plain C: values with no label skip it, so only `switch-default` asks for `default` there.

## Rules a project turns on

These rules are off by default, each for its own reason, and a project turns them on under `rules` in its `lint.yaml`:

```yaml
rules: [no-heap, stack-margin, status-used]
```

| Rule | Checks | Off by default because |
| --- | --- | --- |
| `no-heap` | project uses neither the VRTS heap nor the C library one (MISRA C 21.3) | VRTS and Core libraries use the heap |
| `stack-margin` | each thread keeps 25% of its stack free | it is a product requirement, not a framework one |
| `switch-enum-default` | no `default` in a `switch` over a closed enum, so `-Wswitch` keeps watching | `default` does no harm until the enum grows |
| `switch-default` | `default` in every `switch` over an integer (MISRA C 16.4) | a value with no label skipping the `switch` is plain C |
| `status-used` | every returned `status_t` is read (MISRA C 17.7, CERT ERR33-C, CWE-252) | Core ignores a status where failure changes nothing |
| `conversion` | `-Wconversion`, a value narrowed by conversion (MISRA C 10.3) | noise on `uint8_t` arithmetic |
| `double-promotion` | `-Wdouble-promotion`, `double` where `float` was meant | speed, not correctness: the M4 computes `double` in software |
| `static-scope` | `-Wmissing-prototypes` and `-Wmissing-variable-declarations`: what no header declares is `static` (MISRA C 8.7, 8.8) | `main.c` defines threads without a header |
| `cppcheck-style` | cppcheck checks of the `style` category | many notes on form, few on defects |

gcc and cppcheck rules turned on this way check only project code, and Core compiles as always.
Default rules cannot be turned off: exceptions go under `except` in `lint.yaml`, with their reasons.

## gcc warnings

Every chip build compiles with warnings for MISRA C rules that gcc can check:

- `-Wundef`: 20.9
- `-Wvla`: 18.8
- `-Wshadow`: 5.3
- `-Wimplicit-fallthrough`: 16.3
- `-Wwrite-strings`: 7.4
- `-Wstrict-prototypes`: 8.2
- `-Wcast-function-type`: 11.1
- `-Wcast-qual`: 11.8
- `-Wall`: 9.1, 13.2, 17.3 and 17.4

## cppcheck and analyzer

`make lint` runs cppcheck with its warning, performance and portability checks, and compiles every source again with `-fanalyzer`.
Both tools check the application and its bootloader, each program with its own defines.
cppcheck reads copies of sources without chip headers on its include path, which gives the same findings three times faster.
Its dump of types and values feeds value rules.
Forge deletes `.dump` and `.ctu-info` files that cppcheck writes beside the copies as soon as it reads them.
Findings keep names their tools give, such as `comparePointers` or `Wanalyzer-malloc-leak`, with CWE numbers when known.
Sources the analyzer cannot compile are findings of their own, so the check never passes on code nobody analyzed.
Third-party code listed under `vendor` in `lint.yaml` is left out: its own project checks it.

<!-- group -->
## Exceptions

Findings that are right by design get exceptions under `except` in `lint.yaml`: each rule, and under it each place with its reason.

```yaml
except:
  recursion:
    lib/ext/nanopb/: Protocol messages nest three levels at most
  thread-hold:
    main.c:calibrate: Measurement needs 50ms of quiet bus, other threads wait
```
<!-- /group -->

- Places are paths from the folder of `lint.yaml`, written as `.gitignore` patterns.
  `:function` narrows a place to one function, or to one variable for `irq-volatile`.
  Places starting with `*` go in quotes, since YAML reads `*` as an alias.
- Places without a reason are refused, and `make lint` fails.
- Exceptions silencing nothing in compiled code print warnings, so none outlives its code.
- Projects silence only their own code, and Core keeps its own exceptions.

## `lint.yaml`

`lint.yaml` at the root of Core and, when needed, of a project describes that code for `make lint`:

- `roles`: what functions of its API do
- `vendor`: third-party code, which file rules, cppcheck and the analyzer skip
- `rules`: rules the project turns on
- `except`: exceptions with their reasons

<!-- group -->
Core gives all roles: functions that yield or hold the core, use heap memory, start threads, register interrupts, write to the console, end the program or load raw bytes for their caller, plus the status type and the thread switch frame of each CPU.
Projects add their own code to those lists, such as callback fields of their drivers or their own functions loading bytes:

```yaml
rules: [no-heap, stack-margin]
roles:
  irq:
    field: [OnFrame]
  load: [SENSOR_Read]
vendor: [lib/third/*]
```
<!-- /group -->

An unknown key is an error that names it, and roles only Core sets, such as `thread`, have no place in projects.
Without this file Core gets only file rules, cppcheck and the analyzer, with no VRTS, value or stack rules.
