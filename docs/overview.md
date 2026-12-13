# Overview

The MIPS processor is a multistage pipelined RISC CPU with a large register
file, used in a variety of applications from scientific computing to 3d
rendering and video games. It now lives on mainly in embedded and rad-hard
applications, but remains of academic interest for it's simplicity and
conceptual similarity to modern superscalar architectures like ARM64. (Kane, 2-2)

## Instruction Pipeline

The instruction pipeline is divided into 5 sequential steps:

1. Fetch
2. Decode
3. Execute
4. Memory
5. Write-back

### Fetch

The fetch stage is rather self-explanatory, this is when the CPU reads the
instruction into the decoder from the instruction cache. This is based on the
program counter, and the cache is populated from main memory.

### Decode

In this stage, the instruction opcode is decoded into individual control signals
that direct the rest of the CPU's components, such as which operation the ALU is
supposed to execute or which register is supposed to latch in a value.

### Execute

This is where instructions are actually executed in the ALU. The ALU is fed from
the decode (for immediate mode arguments) and from any selected registers, if
applicable, and the result is made available to the next stage

Load and store addresses don't go through the ALU. In the R2000, they "are
computed by a data address adder", which adds the sign-extended 16-bit offset to
the base register (Killian et al., col. 11).

### Memory

Updates to the write-through data cache are made here, if relevant, storing
the result of an instruction or reading a cached memory address to provide to
the next stage (Kane, 2-2).

### Write-back

The result of the instruction's execution or memory stage (depending on the
instruction) is written back to the register file here.

## Register file

The MIPS R2000 has 32 32-bit registers (MIPS Assembly Language Instruction Set
Documentation). These registers are:

| Register Index   | Symbolic Name | Description                |
| --               | --            | --                         |
| `0`              | `zero`        | Hardwired to all 0s        |
| `1`              | `at`          | Reserved for the assembler |
| `2`              | `v0`          | Result register 1          |
| `3`              | `v1`          | Result register 2          |
| `4`              | `a0`          | Argument register 1        |
| `5`              | `a1`          | Argument register 2        |
| `6`              | `a2`          | Argument register 3        |      
| `7`              | `a3`          | Argument register 4        |
| `8`              | `t0`          | Temporary register 0       |
| `9`              | `t1`          | Temporary register 1       |
| `10`             | `t2`          | Temporary register 2       |
| `11`             | `t3`          | Temporary register 3       |
| `12`             | `t4`          | Temporary register 4       |
| `13`             | `t5`          | Temporary register 5       |
| `14`             | `t6`          | Temporary register 6       |
| `15`             | `t7`          | Temporary register 7       |
| `16`             | `s0`          | Saved register 0           |
| `17`             | `s1`          | Saved register 1           |
| `18`             | `s2`          | Saved register 2           |
| `19`             | `s3`          | Saved register 3           |
| `20`             | `s4`          | Saved register 4           |
| `21`             | `s5`          | Saved register 5           |
| `22`             | `s6`          | Saved register 6           |
| `23`             | `s7`          | Saved register 7           |
| `24`             | `t8`          | Temporary register 8       |
| `25`             | `t9`          | Temporary register 9       |
| `26`             | `k0`          | Kernel register 0          |
| `27`             | `k1`          | Kernel register 1          |
| `28`             | `gp`          | Global data pointer        |
| `29`             | `sp`          | Stack pointer              |
| `30`             | `fp`          | Frame pointer              |
| `31`             | `ra`          | Return address register    |

### Special purpose registers

| Symbolic Name | Description                |
| --            | --                         |
| `HI`          | Multiplier high register   |
| `LO`          | Multiplier low register    |
| `PC`          | Program counter.           |

## Opcodes

### Opcode formats

Opcodes for the MIPS ISA come in 3 different formats (3-1):

 - Immediate mode instructions
 - Jump instructions
 - Register instructions

#### Immediate mode format

Immediate mode instructions include a 16-bit word that's meant to supply a hard-
coded argument for an opcode. They are laid out thusly:

| 31...26 | 25...21 | 20...16 | 15...0 |
| --      | --      | --      | --     |
| `op`    | `rs`    | `rt`    | `imm`  | 

#### Jump format

Jump instructions are for jumps, and are laid out like this:


| 31...26 | 25...0            |
| --      | --                |
| `op`    | target address    |

#### Register format

Register instructions are for anything that affects or changes a register,
including all the ALU instructions. They are laid out like this:


| 31...26 | 25...21 | 20...16 | 15...11 | 10...6 | 5...0 |
| --      | --      | --      | --      | --     | --    |
| `op`    | `rs`    | `rt`    | `rd`    | `re`   | `func`|

### Instruction types

The instructions themselves come in 5 different varieties (2-4), using the above
opcode formats.

#### Load/Store

L/S instructions operate on main memory, and can move data between memory and
registers. They cannot execute logic. All L/S instructions are in the Immediate
format.

#### Computational

Computational instructions tell the CPU to perform some calculation in the ALU,
such as logical shifts or addition. They can be in either Immediate or Register
formats.

#### Jump/Branch

Jump instructions can take either the Immediate format, where they represent a
jump to an address calculated from the PC and a 26-bit relative address, or in
the Register format, where a register specifies an absolute 32-bit address to
jump to. Branch instructions are in the Immediate format, and take a relative
16-bit address to jump to.

#### Coprocessor instructions

Coprocessor instructions are frequently given mnemonics ending in `z`, like
`MTCz`, with `z` standing for one of 4 coprocessors targetted. These
instructions target a specific coprocessor and can be used to interface with
them. Coprocessors higher than 0 are not guaranteed to be available on any
given MIPS system. Coprocessor 0 is always the System Control Coprocessor, and
is hosted on the same chip.

#### Special instructions

These are Register type instructions for syscalls and breakpoints.

## Coprocessors

The MIPS architecture supports coprocessors that share a bus with the main CPU,
and can fill a variety of roles like floating point calculation or to support
geometry transformations. The first one is the System Control Coprocessor, and
is on the same die as the CPU.

### COP0

The system control processor is responsible for memory virtualization and
exception handling, supported by a translation lookaside buffer and a set of
control registers. (2-10)

#### Register file

| Register Index   | Symbolic Name | Description                            |
| --               | --            | --                                     |
| `0`              | `EntryHi`     | TLB entry high                         |
| `1`              | `EntryLo`     | TLB entry low                          |
| `2`              | `Index`       | TLB index register                     |
| `3`              | `Random`      | Pseudorandom TLB index                 |
| `4`              | `Status`      | Mode, interrupts, and processor status |
| `5`              | `Cause`       | Reason for the last exception          |
| `6`              | `EPC`         | PC when the last execption occurred    |
| `7`              | `Context`     | Pointer to kernel page table           |
| `8`              | `BadVA`       | Most recent bad virtual address        |
| `9`              | `PRId`        | Hardcoded processor info               |

#### Virtual memory

COP0 handles laying out the virtual memory space and mediating between it and
physical address space. The MIPS R2000 supports 4gb of address space, and it is
divided into 2gb chunks. One is reserved for the kernel, while the other is user
space. A write-through TLB accelerates reads and writes into main memory for
mapped addresses, intended for multitasking operating systems to allow each
process fast access to it's physical memory space. (2-11)

| Address start | Address end   | Segment | Size  | Description                         |
| --            | --            | --      | --    | --                                  |
| `0x0000_0000` | `0x7fff_ffff` | `kuseg` | 2gb   | Userspace addresses                 |
| `0x8000_0000` | `0x9fff_ffff` | `kseg0` | 0.5gb | Cacheable unmapped kernel space     |
| `0xa000_0000` | `0xbfff_ffff` | `kseg1` | 0.5gb | Uncacheable unmapped kernel space   |
| `0xc000_0000` | `0xffff_ffff` | `kseg2` | 1gb   | Cacheable mapped kernel space       |

`kseg0` and `kseg1` virtual addresses always map to the same physical address
range, in `0x0000_0000` to `0x1fff_ffff`, and do not map through the virtual
memory TLB. The only difference between the two is whether they are eligible to
be cached by data/instruction caches. `kseg2`, on the contrary, is mapped by the
virtual memory TLB and can point to anywhere in physical memory.

##### Virtual address segment mapping

The 3 most significant bits of the address dictate the segment that the address
is read from (4-1). If the most significant bit of the virtual address is 0,
this always maps to `kuseg`. If the 3 MSBs are `0b100`, this always maps to
`kseg0`. If the 3 MSBs are `0b101`, this always maps to `kseg1`. If the first
2 MSBs are `0b11`, this maps to `kseg2`. The 20 MSBs together define the
"virtual page number", while the 12 least significant bits define the aligned
physical address offset within that page.

##### Translation Lookaside Buffer

The TLB has 64 pages of 4kb each (4-4), and is key to how virtual addresses are
managed by the kernel. Each entry includes the VPN, as well as a 6-bit process
ID, a physical page frame number (similar to VPN but for real memory), and 4
status flags: N (whether the address is cacheable), D ("dirty", but more
precisely whether the page is writable), V (whether this TLB entry is valid or
not. If not, accessing it will trigger an exception), and G (whether this TLB
entry is global to all processes, or requires an exact PID match). In kseg2, G
lets the kernel access mapped memory without needing to care about the PID.

##### Instruction micro-TLB

Instruction fetches use a second, much smaller TLB (Freitas et al., col. 5).
IDT documents the same arrangement for its R30xx family, where the micro-TLB
holds "the two most recently referenced pages" (Integrated Device Technology, *IDT
R30xx Family* F-8).

When a page isn't in the micro-TLB, the CPU stalls while the 64-entry TLB
translates the address, and the result is saved in the micro-TLB (Freitas et
al., col. 7). On the R3051 and R3052 this stall takes one cycle (Integrated
Device Technology, *IDTR3051* 6-4). Loading `EntryHi` flushes the micro-TLB
(Integrated Device Technology, *IDT R30xx Family* 13-3).

#### Exception handling

Certain operations can trigger exceptions to be raised, which flip the processor
into Kernel mode and abandons execution of any instructions still in the
pipeline (Kane 5-1). The kernel can then read exception status registers from
COP0 to determine how to respond to the exception, and an address where it can
resume execution.

##### Exception types

The Cause register will be populated with a number of details about the
exception (5-4), including a 4-bit exception code describing what happened:

| #     | Mnemonic  | Exception name            | Description                                                                                                   |
|     --| --        | --                        | --                                                                                                            |
| `0`   | `Int`     | Interrupt                 | A hardware or software interrupt was fired                                                                    |
| `1`   | `Mod`     | TLB Modified              | During a store, `Valid` was true but `Dirty` wasn't                                                           |
| `2`   | `TLBL`    | TLB miss (load)           | Either a referenced address's `Valid` bit wasn't set, or a reference was made in `kseg2` without a TLB entry  |
| `3`   | `TLBS`    | TLB miss (store)          | Ditto, but for stores instead of loads                                                                        |
| `4`   | `AdEL`    | Address error (load)      | Misaligned memory access, or attempt to access the kernel segments from user mode                             |
| `5`   | `AdES`    | Address error (store)     | Ditto, but for stores instead of loads                                                                        |
| `6`   | `IBE`     | Bus error (instruction)   | Assertion of external BERR signal due to an issue with bus devices (eg, timeouts, bad physical addrs, etc)    |
| `7`   | `DBE`     | Bus error (data)          | Ditto, but for the data bus instead of the instruction bus                                                    |
| `8`   | `Sys`     | Syscall                   | A syscall was fired with a `syscall` instruction                                                              |
| `9`   | `Bp`      | Breakpoint                | A breakpoint was hit during execution with a `break` instruction                                              |
| `10`  | `RI`      | Reserved instruction      | An illegal opcode was encountered- specifically when bits 31..26 (or 5..0 for special instrs) don't map       |
| `11`  | `CpU`     | Coprocessor unusable      | Fired when attempting to execute a coprocessor instruction when that coprocessor doesn't have `CU` set        |
| `12`  | `Ovf`     | Overflow                  | Twos-compliment overflow during addition or subtraction                                                       |
| `13`  | N/A       | Reserved                  | Reserved                                                                                                      |
| `14`  | N/A       | Reserved                  | Reserved                                                                                                      |
| `15`  | N/A       | Reserved                  | Reserved                                                                                                      |

##### Exception Cause register

The Cause register is laid out thusly:

| 31 | 30 | 29..28 | 27..16 | 15..10 | 9..8 | 7..6 | 5..2      | 1..0 |
| -- | -- | --     | --     | --     | --   | --   | --        | --   |
|`BD`|`0` | `CE`   | `0`    | `IP`   | `Sw` | `0`  | `ExcCode` | `0`  |

where `BD` is whether the processor was in a branch delay slot when the
exception fired, `CE` is the coprocessor number for coprocessor exceptions,
`IP` is the state of hardware interrupt lines, `Sw` is whether any of the soft
interrupts have fired, and `ExcCode` maps to the exception table above.

##### Status register

This register reflects the status of the processor, including the usability of
a given coprocessor, interrupt masks, and kernel mode settings. Some flags are
also intended for use in debugging. (5-5)

| 31..28 | 27..23 | 22      | 21    | 20    | 19    | 18    | 17    | 16    | 15..8     | 7..6 | 5     | 4     | 3     | 2     | 1     | 0     |
| --     | --     | --      | --    | --    | --    | --    | --    | --    | --        | --   | --    | --    | --    | --    | --    | --    |
| `CU`   | `0`    | `BEV`*  | `TS`* | `PE`* | `CM`* | `PZ`* | `SwC`*| `IsC`*| `IntMask` | `0`  | `KUo` | `IEo` | `KUp` | `IEp` | `KUc` | `IEc` |

*Indicates a status flag meant for diagnostics, debugging, and testing

Flag definitions:

 - `CU`: Coprocessor Usable. The nth bit whether that nth coprocessor is
   available.
 - `BEV`*: Bootstrap Exception Vector. If set, flips the CPU into using
   alternate vectors for UTLB misses and exceptions. This is intended to help
   debug or handle issues that happen during bootstrap- for instance, these
   alternate handlers might log BIOS exceptions or power on self-test issues.
 - `TS`*: TLB Shutdown. Set to 1 when bad TLB accesses (specifically, attempting
   to access multiple TLB entries at once) force the CPU to shut down the TLB.
   This is usually caused by software errors, and exists to protect the silicon-
   if the CPU were to allow this, it could lead to damage to the CPU. Software
   cannot clear it, only a hard reset can do that.
 - `PE`*: Parity Error. Set to 1 if a cache parity error occurs. Can be reset by
   writing a 1 to it.
 - `CM`*: Cache Miss. Set to 1 if the most recent data cache load resulted in a
   miss.
 - `PZ`*: Parity Zero. When set to 1, replaces outgoing parity bits on store
   operations with 0.
 - `SwC`*: Swap Caches. When set, swaps the Instruction and Data cache control
   signals.
 - `IsC`*: Isolate Cache. When set, isolates the data cache from main memory.
 - `IntMask`: Interrupt Mask. The 6 most significant bits control the masks for
   hardware interrupts, and the 2 least significant bits control the masks for
   soft interrupts.

There's also flags for whether the CPU is in Kernel or User mode (`KUx` - `0` if
by ~~land~~ kernelspace, `1` if by ~~sea~~ userland), and whether interrupts are
enabled (`IEx`). These are further broken down into 3 groups:

 - "old" flags (o)
 - "previous" flags (p)
 - "current" flags (c)

This is to remember the state of these flags during transitions between kernel
and userspace for exceptions and syscalls. When an exception is handled, the
CPU will move the "current" flags into the "previous" slot, the "previous" flags
into the "old" spot, and then it will tell the "old" flags to move out and get
a job. The `rfe` (return from exception) instruction undoes this- "previous"
moves back to "current", "old" is copied back to "previous" (while retaining
it's spot in the "old" slot), and the "current" values are thrown out. (5-9)

##### Context and BadVA registers

The Context and BadVA registers are meant to support a UTLB handler. The BadVA
register contains the virtual address that triggered the most recent addressing
exception, and the Context register has some details relevant to the TLB. (5-10)

The context register is laid out thusly:

| 31..21    | 20..2     | 1..0  |
| --        | --        | --    |
| `PTEBase` | `BadVPN`  | `0`   |

`PTEBase` is the base address for the page table entry, and `BadVPN` is the
offending virtual page number that led to the fault.
