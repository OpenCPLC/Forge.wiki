<!--
id: BOOTLOCK
title: Bootloader and Lock
version: 0.6.3
author: Emilian Świtalski
status: draft
entity: OpenCPLC
address: https://github.com/OpenCPLC/Forge
created: 2026-10-06
updated: 2026-11-26
logo: opencplc.svg
subject: How to turn on the bootloader of Core, sign and encrypt updates with your own keys, release them and lock the board of a product
keywords: bootloader, lock, plain, key, sign key, development key, signature, Ed25519, epoch, OTP, update, release, encryption, cipher key, XChaCha20, fingerprint, RDP, write protection, option bytes, factory, security, CRA, Forge, OpenCPLC
-->

# Bootloader and Lock

The bootloader lets boards take new firmware without a programmer, and starts only whole images meant for them.
The lock closes boards to programmers, so nobody reads or overwrites their flash.
Each works without the other, and together they protect products, as Security describes.
Forge basics are in the [readme](https://github.com/OpenCPLC/Forge/blob/main/readme.md).
Bootloader insides are in [Bootloader and Firmware Update](https://github.com/OpenCPLC/Core/wiki/boot) of Core wiki.

Prototypes need only [Switching on](#switching-on).
Products go on through [Keys](#keys), [Daily work](#daily-work) and [Release](#release), and end in [Factory](#factory).

## 🥾 Bootloader

### How it works

The bootloader is a small program at flash start, running before your application after every reset.
Forge builds it from Core together with your application, with settings from `boot.h` of your project.

Behind it Forge splits the rest of `PRO_FLASH_kB` into two equal slots: application slot, where your firmware runs, and staging slot, where updates land first.
Last page of the bootloader region is the mailbox: your application reports updates there, and the bootloader leaves results.
Images reach the application slot only whole and checked, so interrupted transfers and power cuts mid-copy do no harm: the old version keeps running, or copying repeats at next start.

![Slots under the bootloader](.img/boot-slots-EN.svg)

The bootloader has two modes:

| | `plain` | `key` |
| --- | --- | --- |
| Starts | image with a valid CRC | image signed with your key |
| Bootloader region | 12kB on G0, 16kB on WB | 32kB |
| Cost | none | smaller slots, longer start, keys to guard |
| For | prototypes, learning | a product that takes updates |

`plain` guards against accidents only: interrupted or damaged updates, power cuts, files for other devices.
It is no secure product setup: anyone who reaches the update link of your application can install any image built for this board.
`key` also checks Ed25519 signatures at every start, so only images signed with your keys run.

### Switching on

Bootloader settings lie in `boot.h` beside `main.h`, and one line of `main.h` switches it on:

```c
#include "boot.h"
```

New projects get both right away through `opencplc -n myapp -b uno --boot`.
Existing ones get them through `opencplc myapp --boot`, or `opencplc --boot` for the active one.

```sh
make run # bootloader and application over ST-Link
```

The bootloader now runs before your application, as `plain` until you add keys.
To see what it did, add command `boot` to the console:

```c
#define CMD_BOOT ON
```

`boot info` shows `mode:plain`, what happened at this start in `result`, and outcome of the last update in `last`.
To switch it off, remove `#include "boot.h"` and run `make run` again: a plain image replaces it.

### Keys

Signed updates need keys, made once per product:

```sh
opencplc --sign acme 3 # sign key and two spare ones
```

`--sign` makes keys `acme`, `acme-1` and `acme-2` in the key folder of this computer, `%LOCALAPPDATA%/OpenCPLC/keys`, and writes their public parts into `boot.h`:

```c
#define BOOT_KEYS \
  "bffaf48c944589091627837a361bda7ab914aa87bf0b396d868788d305cc8d80" \
  "74f466497f944fe491df8c5653c28041b71dfe815f8ed291397b0825b0f598e6" \
  "c9191a33dda22d8ca8b1784ca20f8d3e3c34d4256b8fc7362ee08a0b356daed8"
```

With `BOOT_KEYS` the bootloader is `key`: from now on it starts only images signed with one of these keys.
Projects without bootloader get `boot.h` and its `#include` in `main.h` along with their first keys.
Without a number `--sign` makes one key, and `acme` is an example: name keys after your product.

Spare keys are there for the worst case.
Bootloaders in devices are never replaced, so they trust only keys they got in the factory, and keys added later never reach devices already shipped.
When your first key leaks, you sign with the second, and devices drop the first, see [Leaked key](#leaked-key).

Public parts may go into git, as they sit in every device anyway.
Only `.key` files and the `.cipher` files of [Encryption](#encryption) are secret, each `.key` with its public part beside it in a `.pub` file.
On Linux the key folder is `~/.local/share/OpenCPLC/keys`, and `OPENCPLC_KEYS` points to another one.
`--sign` asks for an optional password, and an empty one stores keys without it.

> [!WARNING]
> A leaked key lets anyone sign software your devices take, and losing all keys ends their updates.
> Keep the `.key` files in two offline copies, the spare ones away from the first, under a password or on an encrypted drive.

### Daily work

```sh
make run     # build and flash
make update  # the image of this build over the console
```

Under `key` you need no sign key on your desk.
On first build Forge makes a development key for this computer, signs your builds with it and puts it into the bootloader in place of your keys, so the board on your desk takes everything you build here.
Nothing on that board is permanent: its bootloader takes epoch and key floors from the image in the slot, not from OTP, so `make run` always brings the board back.

![Keys of a build and of a release](.img/boot-builds-EN.svg)

`make update` sends your build's image over the console, as field devices get it, so `main.h` needs `#define CMD_BOOT ON`.
The board resets, its bootloader installs the image, and `make update` ends with `boot info` showing `result:installed`.
`make update FILE=<file>` sends another image, e.g. `.bin` of a release.

F5 has bootloader symbols beside application ones, so the debugger steps from one into the other.
On the computer `make test` models flash and OTP in RAM, so epoch, keys and power cuts are tested without limits, see [🧪 Tests](tests).

### Release

```sh
make dist TAG=1.2.0
```

`projects/myapp/` gets three files:

- `myapp-1.2.0.hex`: bootloader with your keys and image, for programmers
- `myapp-1.2.0.bin`: image alone, for updates
- `myapp-1.2.0.json`: what the release was made of

Under `key` both are signed with the first key of `BOOT_KEYS`, and `make dist` asks for its password, if it has one.
The bootloader in this `.hex` keeps epoch and key floors in OTP, where they stay for good.
A board on your desk refuses this `.bin` with `signature`, as its bootloader has the development key.

`make dist` builds in its own tree, `build/projects/myapp/release`, from nothing and dated by its commit: one commit gives one image on every computer, and `make` keeps its own build untouched.
The record names tag, firmware version and board variant, then keeps commit, versions of Forge, Core and compiler, image and file hashes and key fingerprints, never keys themselves.
Version comes from `FW_VERSION "x.y.z"` in main.h, or else from numbers `FW_VERSION_MAJOR`, `FW_VERSION_MINOR` and `FW_VERSION_PATCH`.
Variant is `BOOT_BOARD_VARIANT` of boot.h read from the image header, `0x0000` when boot.h does not set it.
Without a tag or a version the record leaves that field out.
On uncommitted changes `make dist` warns: its image carries the last commit's date, and no commit rebuilds it.
`make verify TAG=1.2.0` builds the same way and compares its image with that record, so anyone checks without keys that releases come from their sources.

Without the key on this computer `make dist` stops before its build with `No sign key ...`, and with a wrong password with `wrong password for sign key acme`, leaving no file in both cases.
In CI key and password come from variables:

```sh
export OPENCPLC_KEYS=/secure/keys  # acme.key and acme.pub, a .cipher for encryption too
export OPENCPLC_SIGN_PASSWORD=...  # only for a key with a password
opencplc myapp
make dist TAG=1.2.0
```

`OPENCPLC_KEYS` moves sign and cipher keys alone, development keys stay on each computer, so their folder may be read-only.

To put a release on a board, flash its `.hex`:

```sh
opencplc --program projects/myapp/myapp-1.2.0.hex # no lock
```

The board now has your keys: it takes only files from `make dist`, and refuses builds of `make` with `signature`.
`boot info` shows `mode:key` and `rdp:0`, and `make run` brings the development key back.
Units for customers get the same file, only with `--lock`, see [Factory](#factory).

### Update over the link

Your application receives `myapp-1.2.0.bin` over its own link, e.g. BLE, RS or USB, and hands bytes to `BLD_Begin`, `BLD_Write` and `BLD_End` of `hal/stm32/sys/bld.h`, and the signature to `BLD_Signature`.
`BLD_End` reports the image in the mailbox, then the board resets and its bootloader checks, copies and starts it.
The application does not check images: the bootloader decides.
Who may start updates and whether the link is encrypted is up to your application, and the file itself can come encrypted, see [Encryption](#encryption).

Your application updates STM32WB radio stack too: it receives ST's binary over its link and has FUS install it, while the bootloader never touches the stack.
It should also start without the stack and keep taking updates over USB, since a power cut mid-install leaves CPU2 without a stack.
`WPAN_Start` then returns `ERR`, and the copy in staging slot lets the install finish.

A refused update leaves the previous version running, and `boot info` gives its reason in `result` at that start and in `last` until next update:

- `installed`: new image installed, `none` when the start had no update
- `crc`: image damaged or other than reported
- `size`: image larger than its slot
- `origin`: image for another slot, e.g. built for `plain` under a `key` bootloader
- `chip`: image for another chip
- `board`: image for another board variant
- `signature`: no signature, or one by another or revoked key
- `epoch`: epoch below its floor

Beside them `boot info` shows `mode`, `epoch` and `revoked` with floors, `loader` with bootloader fingerprint and `rdp` with lock level.

### Encryption

Signatures keep foreign images out, but `.bin` files stay readable: every app, phone and server on their way holds your whole firmware.
To prevent that, make a cipher key of your product once:

```sh
opencplc --cipher acme-enc # cipher key and its fingerprint
```

`--cipher` puts `acme-enc.cipher` into your key folder, with an optional password, and shows its fingerprint, 16 hex digits.
Run again, it shows the fingerprint and, once you confirm and give the password, the key itself, which your application puts into each unit, e.g. in production.
Without a console to confirm, as in CI, the key never prints, and `-y` confirms ahead.
Fingerprints prove which key a unit holds without showing it, as `BLD_CipherId` gives the same digits on devices.

```sh
make dist TAG=1.2.0 CIPHER=acme-enc
```

`myapp-1.2.0.acme-enc.bin` comes in place of `myapp-1.2.0.bin`, and the `.hex` for programmers stays plain.
The plain `.bin` goes even when encryption fails, e.g. at a wrong password, so no release ships it by mistake.
Image bytes go through XChaCha20 with the first 24 bytes of their signature as nonce, so `CIPHER=` works only under `key`.
Without `key`, or without the cipher key on this computer, `make dist` stops before its build.
The last 72 bytes, CRC and signature, stay plain, so clients read size, CRC and signature as before.
`make dist` run again with another `CIPHER=` encrypts the same signed image with that key.
When the image of another key comes from an earlier build, `make dist` warns, since their plain trailers differ.
In CI `OPENCPLC_CIPHER_PASSWORD` gives cipher keys their own password, apart from that of sign keys.

Your application hands the key to `BLD_Cipher` after `BLD_Signature`, and `BLD_Write` decrypts pieces of any length as they come.
The bootloader checks plain images as always, so a wrong key ends in `crc`, and keys leave RAM when transfers end.
`make update` refuses encrypted files, since only your application holds their key.

> [!WARNING]
> Anyone with a cipher key reads every image it encrypts, and losing it ends updates of devices that hold it.
> Keep `.cipher` files like `.key` files, in two offline copies.
> When one leaks, make a new key for units to come, and release each version once per key.

### Security fix

Releases closing a security hole raise the epoch:

```sh
# in main.h: #define PRO_SECURITY_EPOCH 1
make dist TAG=1.2.1
```

Devices that install it, or start it fresh from a programmer, write the new floor into OTP and no longer take images of epoch 0, so nobody brings back versions with that hole.
Raise the epoch only with fixes: it blocks going back past that hole, not every return to older versions, e.g. after failed releases.

### Leaked key

When the first key leaks or gets lost, sign with the next:

```sh
# in main.h: #define PRO_SIGNING_KEY 1
make dist TAG=1.2.2
```

`PRO_SIGNING_KEY` is the key's position in `BOOT_KEYS`, counted from `0`.
Devices that install this image write into OTP that keys below `1` are revoked, and from then on neither take nor start images signed with the leaked key.
Devices that install this release before the attacker's image are protected, so put it out at once.

<!-- group -->
### Applications of one product

All applications of a product give their bootloaders the same keys in the same order, as every image carries its key number.
Load your next application and run the same command: `--sign` takes existing keys from your key folder and writes the same list:

```sh
opencplc panel
opencplc --sign acme 3
```
<!-- /group -->

On computers without the keys copy `BOOT_KEYS` lines into `boot.h` of the next application instead.

### Power hold

When the processor holds board power itself, as on battery boards switched on by a button, it must take that hold right after reset or lose power.
The bootloader does it: after every reset it sets the hold output first, before clock and signature check, and never releases it, even with nothing to start.
`boot.h` names the output:

```c
#define BOOT_HOLD { .port = GPIOB, .pin = 5, .reverse = true }
```

The pin is `GPIO_t`, as everywhere in Core.
`.reverse = true` holds power at low level, without it at high level.
Your application finds the pin active and must not release it.
Its `GPIO_t` there takes `.mode = GPIO_Mode_Output` and `.set = true`, as `GPIO_Init` sets the pin to `set` level.

### Board variants

Other hardware versions on the same chip that need other binaries get their own variant in `boot.h`:

```c
#define BOOT_BOARD_VARIANT 2
```

The bootloader of that version starts only images of variant 2, and the one with variant 0 only images of variant 0.
So you support both side by side: each gets its own releases, and files of one never install on the other.
That sets variants apart from the epoch, which only rises and closes the way to older images.
Application code can use the variant too, e.g. `#if BOOT_BOARD_VARIANT == 2`.

### Erasing

```sh
make erase  # erases the bootloader too
make stack  # STM32WB radio stack, erases the bootloader too
make flash  # bootloader and image back
```

Without bootloader or with empty slot the board does not start your application, and outputs stay as after reset: whether that is safe for your machine depends on board design.
`make erase` takes no write protection off, so it leaves pages firmware protects through `FLASH_Protect`, while `--lock 0` takes it off.

<!-- group -->
### Settings

Settings of this guide lie in two files of the project.
`main.h` describes your application and how Forge builds and signs it:

- `#include "boot.h"`: puts your application behind the bootloader
- `PRO_SIGNING_KEY`: position of the key `make dist` signs with, `0` by default
- `PRO_SECURITY_EPOCH`: image epoch, `0` by default
- `CMD_BOOT`: `ON` adds console command `boot`, for `boot info` and `make update`

`boot.h` is read by application and bootloader alike:

- `BOOT_KEYS`: public parts of your keys, written by `--sign`; without them the bootloader is `plain`
- `BOOT_BOARD_VARIANT`: board variant, `0` by default
- `BOOT_HOLD`: power hold output the bootloader sets right after reset and never releases

Forge keeps them apart: settings in the wrong file stop it with a hint where they belong.
<!-- /group -->

## 🔒 Lock

`--lock` changes chip settings (option bytes) over the programmer:

- RDP1: debugger and programmer lose access to flash, and lifting the lock erases all flash
- starting ST's bootloader in ROM is off, whatever `BOOT0` pin says
- with a bootloader, write protection of its code comes on top, in area A without the mailbox, while area B stays for data firmware protects itself through `FLASH_Protect`

The lock works under `plain`, under `key` and without bootloader.
It checks only that the programmer sees your project's chip, not what is in flash: `--program` decides content, so in factories both go in one command.

| | `--lock`, RDP1 | `--lock 2`, RDP2 |
| --- | --- | --- |
| Debugger | cut off, `--lock 0` erases flash and gives it back | cut off for good |
| Bootloader write protection | a hole in the application lifts it by rewriting option bytes | frozen |
| Failure analysis of a unit at ST | possible | impossible |
| Radio stack on WB | `make stack` before the lock | only FUS from the application |

### Factory

```sh
opencplc myapp
opencplc --program projects/myapp/myapp-1.2.0.hex --lock     # full image from dist, then RDP1
opencplc --program projects/myapp/myapp-1.2.0.hex --lock -y  # production line, no question
```

Under `key` always flash files of `make dist`: builds of `make run` have the development key, and units with it would take updates only from the developer's computer.
After the lock `make flash`, F5 and `--program` no longer reach flash, updates still pass over the application link, and `boot info` shows `rdp:1`.
With several ST-Links, `opencplc -s <serial>` binds the right one to the active project, or `--lock` hits a foreign chip and refuses.

<!-- group -->
On STM32WB radio stack goes before the image, as `make stack` uses SWD and erases the bootloader:

```sh
make stack
opencplc --program projects/myapp/myapp-1.2.0.hex --lock
```
<!-- /group -->

> [!NOTE]
> After the lock switch the power off completely and on again, as a chip locked with the debugger attached does not start the application.
> A USB-UART adapter on the console pins can power the chip, so unplug it too, and on a Nucleo move the power jumper to `CHG`.

### Lock for good

```sh
opencplc --program projects/myapp/myapp-1.2.0.hex --lock 2
```

> [!WARNING]
> RDP2 shuts the programmer port for good, for the manufacturer too.
> The unit can no longer be unlocked, reprogrammed or examined with a debugger, only updates over the link of the application remain.

Forge asks twice, with `-y` too.
RDP2 goes only to products whose customer or standard requires an unchangeable bootloader.

### Service

```sh
opencplc myapp
opencplc --lock 0  # lifts the lock and every write protection, erasing all of flash
make flash         # bootloader and image back
```

After `make flash` switch power off completely, as STM32G0 starts from ROM after its flash is erased, until a full restart.
STM32WB lifts its lock through STM32CubeProgrammer, which `make stack` needs too, and erasing takes a few seconds.
All flash goes with the lock, so analyzing units from the field relies on logs collected before.

## 🛡️ Security

The bootloader is responsible for **what** starts: signature, CRC and epoch, checked at every start.
The lock is responsible for whether the bootloader can be bypassed: programmer port, start from ROM and bootloader write protection.
Your application is responsible for **who** sends updates and **how**: access to its link, authentication, e.g. pairing, and cipher keys in units.

Encryption stays out of the bootloader, as the bootloader never changes, so neither its key nor its algorithm could be replaced there.
Applications decrypt update files on their way into staging slot, in internal memory under the lock, and signatures cover plain content, so the bootloader checks decryption results anyway.
One cipher key per product, read out of one taken-apart unit, opens every file encrypted with it, so a leaked key gives way to a new one for units to come.

<!-- group -->
✅ protects, ❌ does not protect, ⚠️ partly.

| Threat | `plain` | `plain` + `--lock` | `key` | `key` + `--lock` |
| --- | :---: | :---: | :---: | :---: |
| Interrupted or damaged update | ✅ | ✅ | ✅ | ✅ |
| Power loss during the install | ✅ | ✅ | ✅ | ✅ |
| Update for another device | ✅ | ✅ | ✅ | ✅ |
| Foreign software over the update link | ❌ | ❌ | ✅ | ✅ |
| Development version through an update on a production unit | ❌ | ❌ | ✅ | ✅ |
| Going back to an old version with a known hole | ❌ | ❌ | ✅¹ | ✅¹ |
| Image signed with a leaked key | ❌ | ❌ | ⚠️² | ⚠️² |
| Foreign software flashed with a programmer | ❌ | ✅ | ❌ | ✅ |
| Copying the software out of the device | ❌ | ✅ | ❌ | ✅ |
| Start of the ST bootloader in ROM (`BOOT0` pin) | ❌ | ✅ | ❌ | ✅ |
| Bootloader overwritten by a bug in the application | ❌ | ✅ | ❌ | ✅ |
| Lasting takeover through a hole in the running application | ❌ | ❌ | ❌ | ⚠️³ |
| Learning the software content from an update file | ❌ | ❌ | ⚠️⁴ | ✅⁴ |
| Hardware attacks: power glitching, power analysis | ❌ | ❌ | ❌ | ❌ |
<!-- /group -->

¹ Once a release with raised epoch closed the hole.
² From releases signed with a spare key on, on devices that install them before the attacker's image, and on units flashed with them in the factory.
³ Holes that run foreign code can rewrite option bytes and lift bootloader write protection, and only RDP2 freezes them.
⁴ With `make dist CIPHER=`, while cipher keys stay in units: a programmer reads them out of unlocked ones.

A project without bootloader but with the lock is protected from programmers, copying and start from ROM, and has no updates.

Deliberately missing:

- **bootloader updates in the field**, as interrupted swaps would leave dead devices, so bootloader bugs are fixed by service,
- **adding keys in the field**, for that reason too, so spare keys go into bootloaders from the first unit on,
- **a hardware secure area**, as STM32G0 has one and STM32WB does not, and one way for both families is simpler to verify,
- **an automatic lock at first start**, as every release test on a board would end with erasing flash,
- **a watchdog in the bootloader**, as it clashes with sleep modes, so applications start it themselves.

<!-- group -->
EU Cyber Resilience Act (CRA), IEC 62443-4-2 for automation components, and for radio devices RED directive with EN 18031 standards expect, among other things, authentic software, secure updates and closed service interfaces:

| Expectation | Ready | On the manufacturer's side |
| --- | --- | --- |
| Authentic software only | signature checked at every start | protecting the sign keys |
| Secure updates | signature, power loss resistance, result report | who may start an update, issuing fixes |
| Protection against rollback | epoch | raising the epoch with every fix |
| Cutting off a leaked key | spare keys and revocation in OTP | spare keys offline from the first unit |
| Closed service interfaces | `--lock`: programmer port and `BOOT0` | locking every unit before shipping |
| Secure factory configuration | `key` and `--lock`, one command each | `key` + `--lock` for a product |
| Software confidentiality | update files encrypted with `make dist CIPHER=` | the cipher key in each unit, a new one after a leak |
| Vulnerability handling | outside the bootloader | reports, fixes, informing customers |
<!-- /group -->

> [!NOTE]
> This document is no declaration of conformity.
> It shows what the mechanisms help with, and the manufacturer decides which regulations cover the product.
