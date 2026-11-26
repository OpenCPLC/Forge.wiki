<!--
id: TESTS
title: Tests
version: 0.6.3
author: Emilian Świtalski
status: draft
entity: OpenCPLC
address: https://github.com/OpenCPLC/Forge
created: 2026-10-11
updated: 2026-11-18
logo: opencplc.svg
subject: How tests check the firmware code itself on the computer, with make test locally and on GitHub on every push, and on the board
keywords: tests, test program, harness, make test, .tests, hal/host, virtual time, fake, GitHub Actions, workflow, CI, board test, E2E, release, Forge, OpenCPLC
-->

# Tests

Tests run on your computer, in STM32 projects too, and check firmware code itself, not a copy of it.
`make test` builds every program in `.tests/` and runs it, and one workflow file does the same on GitHub at every push.
Forge basics are in the [readme](https://github.com/OpenCPLC/Forge/blob/main/readme.md).

## Test program

Every `.c` file directly in `.tests/` of a project is one test program, by default `test_<module>.c` after the module it checks.
`.tests/` never lies deeper, so it is plainly no part of firmware.

```text
myapp/
├─ main.c
├─ main.h
├─ ctrl/ramp.c
└─ .tests/
   ├─ test_ramp.c  # test program of module ramp
   ├─ fake/link.c  # fake of module link, not a program
   └─ data/        # fixed inputs and expected values, committed
```

Tests include the module they check by name, `#include "ramp.c"`, since modules share one flat namespace, as in firmware.
So they run firmware code itself, `static` functions included.
Only what they include compiles, so registers elsewhere in the project never get in the way.
`main()` comes from the harness, so `main.c` never enters tests.

![One module, two builds](.img/tests-build-EN.svg)

No program bears a module's name: quotes look beside the including file first, so `.tests/ramp.c` would stand in for that module in every test.
Prefix `test_` is the simple way out, and any name no module has works as well.

```c
// .tests/test_ramp.c

#include "test.h"
#include "ramp.c"

static void ramp_starts_at_zero(void)
{
  RAMP_t ramp = { .target = 100, .step = 30 };
  TEST_Equal(ramp.value, 0, "value before the first step");
}

static void ramp_stops_at_target(void)
{
  RAMP_t ramp = { .target = 100, .step = 30 };
  for(int i = 0; i < 5; i++) RAMP_Step(&ramp);
  TEST_Equal(ramp.value, 100, "no overshoot");
}

void TEST_Cases(void)
{
  TEST(ramp_starts_at_zero);
  TEST(ramp_stops_at_target);
}
```

- `TEST_Cases()` lists cases in run order, `TEST(name)` each.
- `TEST_Check(cond)` or `TEST_Check(cond, fmt, ...)` is a verdict, while `TEST_Equal`, `TEST_Near` and `TEST_Bytes` show on a miss the expression as written, its value and expected value.
- `TEST_Logged(text)`: firmware logged a line holding `text` since the case began or since previous `TEST_Logged`.
- `TEST_Run(ms)` makes `ms` steps of virtual time, each a tick forward and every task due by then.

## Running

```sh
make test              # every program in `.tests/`
make test T=test_ramp  # only `.tests/test_ramp.c`, with its output
```

Each program runs in its own clean folder and gets a line with checks passed out of all, and each run ends with totals:

```text
INF test_frame 12/12 OK
INF test_ramp 2/2 OK
INF Test programs 2/2, checks 14/14 in 0.2s OK
```

Failed programs show their output below their line, as printed.
Misses name their file and line and the expression with its value, end their case, and the next case runs:

```text
INF test_frame 12/12 OK
ERR test_ramp 1/2
OK ramp_starts_at_zero
ERR projects/myapp/.tests/test_ramp.c:16 ramp_stops_at_target: no overshoot
  ramp.value is 150, expected 100
ERR Test programs 1/2, checks 13/14 in 0.5s
```

Running one program, through `T=` or in a project with just one, shows its output even when it passes.
Programs that end early fail, `exit(0)` of a firmware reset too, and ones that hang are cut after a minute.
`make test` goes through all programs and fails when any of them did.
New files in `.tests/` need no reload.

## Rules

- Waiting moves the clock: `delay()` and `timeout()` step virtual time, so testing a timeout takes no time at all.
  `sleep()` holds the core, so time passes and no task runs.
- Modules the tested code calls come in the same way, or as fakes of whole modules from a folder in `.tests/`, `#include "fake/link.c"`, since fakes bear the names of their modules.
  Faking only part of a Core module fails: the linker pulls the original from its archive, and both clash.
- Fixed inputs and expected values, such as recorded frames or signatures made by Forge, lie in `data/` and come by folder too, `#include "data/forge.h"`.
  They are written by hand or by a script beside them and committed, while runs never write there: what programs save stays in their clean folders under `build/`.
- `#define` before `#include` may tune the included module, such as `LOG_LEVEL`.
  Sizes or types the rest of Core shares, such as `BUFF_MSG_LIMIT`, belong in `main.h`, or test and Core quietly disagree.
- Core comes compiled for tests from `hal/host` and `lib`, and their modules come by name.
  Headers of drivers the project selects come by name too, as its board takes them.
  Modules from `plc/`, `brd/`, `drv/` or `hal/stm32*` come by path from Core root, such as `#include "hal/stm32/sys/bld.c"`.
- STM32 projects with tests get MinGW beside `arm-gcc`.

## GitHub

Project repositories run `make test` and `make` at every push with one file:

```yaml
# .github/workflows/test.yml
name: Test
on: [push, pull_request]
jobs:
  test:
    uses: OpenCPLC/Forge/.github/workflows/project.yml@0.6.3
```

It does what you do in a fresh workspace, for every project in the repository, on Windows with tools Forge installs.
Each project loads as its `main.h` sets it up, so projects naming no board or chip stay out of this workflow.
Core comes from `PRO_FRAMEWORK`, as on your computer.
Its tag pins the Forge release, so new Forge versions never change results on their own.

> [!NOTE]
> In a private repository runs use the free minutes of your plan, and a Windows minute costs more than a Linux one.

## On the board

Your computer sees no clocks, flash sequences, RTC or radio, and no board inputs or outputs.
Tests on the board check them: projects in `.tests/` whose firmware runs cases itself and prints results to the console like any log.

```c
void TEST_Cases(void)
{
  TEST(rtc_keeps_time_over_reset);
  TEST(clocks_fit_their_range);
}

static void test(void) // a thread of its own, the console runs in another
{
  TEST_Suite(TEST_Cases);
  while(1) let();
}
```

```sh
opencplc opencplc/develop/.tests/wb55  # test project of a WB55 board
make flash                             # builds it and flashes the board
```

Last console line is the verdict, such as `17 OK` or `8 OK, 2 ERR`.
Header of the project's `main.c` says what to connect: console, cables or loops.
GitHub only builds these projects: board tests run by hand, so `make flash` and the console are all it takes.

E2E tests are Python scripts that flash firmware through Forge, talk to it over console, BLE or Modbus, and end with a line in the same format, such as `3 OK`.
They use what Forge already has: `--program`, `--lock`, `make update` and the ST-Link bound to the project.
They sit beside the projects they flash, so E2E tests of a product belong in its repository.

## Core

Core tests itself the same way, from `.tests/` at its top:

```text
opencplc/develop/.tests/
├─ test_bld.c    # test program of module bld
├─ test_cron.c
├─ data/forge.h  # keys and signature made by Forge, from forge.py
├─ g081/         # project: STM32G081 build and clocks on the board
├─ g0c1/
├─ wb55/         # clocks and RTC on the board
└─ uno/          # project: PLC layer on the Uno board
```

`.c` files directly in `.tests/` are test programs, folders with `main.h` are projects, and other folders help tests, such as `fake/` and `data/`.
Core keeps no fakes, since `hal/host` is its model of the chip: flash there erases, programs and loses power as the chip does, and tests cut that power with `FLASH_HostCut`.

```sh
opencplc opencplc/develop              # Core itself
make test                              # its test programs
opencplc opencplc/develop/.tests/g081  # compile test
make                                   # builds it
```

GitHub runs `make` in every project of `.tests/` and `make test` of Core at every push and pull request.
New modules and bug fixes come with tests that check them, and new chips or boards with their project in `.tests/`.

Every Core release has green CI on its tagged commit, and the CI log shows computer tests and the build of each project.
Releases that change clocks, flash, RTC, radio, bootloader, lock or board drivers also pass a board test or an E2E of that area before tagging.
Its last line goes into the release notes.
